"""DroidPath agent for MobileWorld (https://github.com/Tongyi-MAI/MobileWorld).

  mw eval --agent_type <this file> --model_name claude-sonnet-5-5 --max_round 50 ...

NOT YET RUN against the real benchmark: MobileWorld needs Linux, Docker and KVM. Only the plumbing is tested,
with stubs (test_droidpath_agent.py).

How a MobileWorld step maps to DroidPath: one step is one acting DroidPath call. The agent performs it over adb
and returns `wait`, so MobileWorld only takes the next screenshot. Reading the screen costs no step, as for the
other agents, which get a screenshot for free. The `prediction` text of each step holds the real tool calls.
Read "Open question" in README.md before submitting a result made this way.

MobileWorld loads the first BaseAgent subclass it finds in this module, so import no other one here.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any

from mobile_world.agents.base import BaseAgent
from mobile_world.runtime.utils.models import JSONAction

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, "..", "common"))
from device_guard import DeviceGuard, find_adb  # noqa: E402
from tool_loop import (  # noqa: E402
    GEMINI_OPENAI_BASE_URL,
    OPENAI_DEFAULT_BASE_URL,
    READ_ONLY_TOOLS,
    TASK_COMPLETE_TOOL,
    OpenAICompatClient,
    ToolLoop,
    cost_usd,
    load_tools,
)

MAX_READS_PER_STEP = 5
ASK_USER_TOOL = {
    "name": "ask_user",
    "description": "Ask the user one question when the goal lacks information that is not on the phone.",
    "input_schema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]},
}
SYSTEM_EXTRA = (
    "\n- BEFORE acting, check whether the goal is missing required details (for example, a recipient email "
    "address not in Contacts) OR contains a contradiction (for example, 'morning' and '9:45 p.m.'). If anything "
    "is missing or contradictory, call ask_user immediately — NEVER guess or send to an incomplete name."
    "\n- When scrolling a document or list, swipe at most 2-3 times per turn near the middle of the screen "
    "(avoid top/bottom toolbars) and inspect the new screen before swiping again."
)


class DroidPathMobileWorldAgent(BaseAgent):
    def __init__(self, model_name: str, llm_base_url: str = "", api_key: str = "", env: Any = None, llm: Any = None,
                 guard: Any = None, **kwargs: Any) -> None:
        super().__init__()
        setting = os.environ.get
        if llm is None:
            provider = (setting("DROIDPATH_MW_PROVIDER") or "").strip().lower()
            is_gemini = provider == "gemini" or model_name.lower().startswith("gemini")
            is_openai = provider == "openai" or (llm_base_url or "").startswith(("http://", "https://"))
            if is_gemini:
                base = (llm_base_url if (llm_base_url or "").startswith(("http://", "https://")) else "") or GEMINI_OPENAI_BASE_URL
                key = api_key or setting("GEMINI_API_KEY") or setting("GOOGLE_API_KEY") or ""
                if not key:
                    raise ValueError("GEMINI_API_KEY is required for Gemini models in DroidPathMobileWorldAgent")
                llm = OpenAICompatClient(base_url=base, api_key=key)
            elif is_openai:
                base = (llm_base_url if (llm_base_url or "").startswith(("http://", "https://")) else "") or OPENAI_DEFAULT_BASE_URL
                key = api_key or setting("OPENAI_API_KEY") or setting("OPENROUTER_API_KEY") or ""
                if not key:
                    raise ValueError("OPENAI_API_KEY (or api_key) is required for OpenAI-compatible endpoints")
                llm = OpenAICompatClient(base_url=base, api_key=key)
            else:
                import anthropic

                llm = anthropic.Anthropic()
        vision = setting("DROIDPATH_MW_VISION", "1") == "1"
        compact_history = setting("DROIDPATH_MW_COMPACT_HISTORY", "1") == "1"
        self.loop = ToolLoop(
            llm, model_name,
            load_tools(os.path.join(REPO, "schemas", "anthropic-tools.json"), vision=vision,
                       extra=(TASK_COMPLETE_TOOL, ASK_USER_TOOL)),
            auto_confirm=setting("DROIDPATH_MW_AUTO_CONFIRM", "0") == "1", vision=vision,
            effort=setting("DROIDPATH_MW_EFFORT"), one_call_per_turn=True, system_extra=SYSTEM_EXTRA,
            compact_history=compact_history,
        )
        self.max_steps = int(setting("DROIDPATH_MW_MAX_ROUND", "50"))
        self.max_prompt_tokens = int(setting("DROIDPATH_MW_MAX_PROMPT_TOKENS", "1500000"))
        self.max_usd = float(setting("DROIDPATH_MW_MAX_USD", "2.0"))
        self.max_errors = int(setting("DROIDPATH_MW_MAX_ERRORS", "3"))
        self._spent_usd = 0.0
        self._consecutive_errors = 0
        self._guard = guard or _guard_for(env)
        self._client: Any = None
        self._question: Any = None
        self._step = 0

    def initialize_hook(self, instruction: str) -> None:
        self._release()
        self._question, self._step = None, 0
        built_jar = os.path.join(REPO, "android-daemon", "build", "dist", "android-daemon.jar")
        bundled_jar = os.path.join(REPO, "packages", "droidpath-cli", "assets", "android-daemon.jar")
        default_jar = built_jar if os.path.isfile(built_jar) else bundled_jar
        self._client = self._guard.make_client(
            os.environ.get("DROIDPATH_BINARY") or os.path.join(REPO, "target", "release", "droidpath-mcp"),
            os.environ.get("DROIDPATH_DAEMON_JAR") or default_jar,
        )
        self.loop.start(
            instruction,
            self._client.call_tool("android_get_ui_tree", {"format": "compact"}).text,
            max_steps=self.max_steps,
        )

    def predict(self, observation: dict[str, Any]) -> tuple[str, JSONAction]:
        self._step += 1
        if self._question is not None:
            self.loop.resolve(self._question, str(observation.get("ask_user_response") or "(no answer)"))
            self._question = None
        log: list[dict] = []
        action = self._act(log)
        # After `finished`, `answer` or the last allowed step MobileWorld grades without calling the agent again.
        if action.action_type in ("finished", "answer", "unknown") or self._step >= self.max_steps:
            self._release()
        return json.dumps(log, ensure_ascii=False), action

    def _act(self, log: list[dict]) -> JSONAction:
        for _ in range(MAX_READS_PER_STEP):
            if self.max_usd > 0 and self._spent_usd >= self.max_usd:
                log.append({"stop_reason": "budget_exceeded", "spent_usd": round(self._spent_usd, 6), "max_usd": self.max_usd})
                return JSONAction(action_type="unknown")
            if self.max_errors > 0 and self._consecutive_errors >= self.max_errors:
                log.append({"stop_reason": "circuit_breaker_open", "consecutive_errors": self._consecutive_errors, "max_errors": self.max_errors})
                return JSONAction(action_type="unknown")
            if self._total_prompt_tokens >= self.max_prompt_tokens:
                return JSONAction(action_type="unknown")
            try:
                turn = self.loop.turn(self._client.call_tool)
            except Exception as exc:
                self._consecutive_errors += 1
                log.append({"stop_reason": "api_error", "error": str(exc)[:500], "consecutive_errors": self._consecutive_errors})
                return JSONAction(action_type="unknown")
            self._consecutive_errors = 0
            turn_cost = cost_usd(self.loop.model, turn.usage, fallback=True) or 0.0
            self._spent_usd += turn_cost
            self._total_prompt_tokens += turn.usage["input_tokens"] + turn.usage["cache_read_tokens"] + turn.usage["cache_write_tokens"]
            self._total_cached_tokens += turn.usage["cache_read_tokens"]
            self._total_completion_tokens += turn.usage["output_tokens"]
            log.append({"text": turn.text, "stop_reason": turn.stop_reason, "turn_cost_usd": round(turn_cost, 6), "spent_usd": round(self._spent_usd, 6), "calls": [
                {"tool": c.name, "args": c.args, "status": c.status, "result": c.text[:2000]} for c in turn.calls]})
            if turn.stop_reason in ("refusal", "max_tokens") or self.loop.stalled:
                return JSONAction(action_type="unknown")
            finish, question = turn.control("task_complete"), turn.control("ask_user")
            if finish is not None:
                answer = finish.args.get("answer")
                return JSONAction(action_type="answer", text=str(answer)) if answer else JSONAction(action_type="finished")
            if question is not None:
                self._question = question
                return JSONAction(action_type="ask_user", text=str(question.args.get("question", "")))
            if any(c.name not in READ_ONLY_TOOLS for c in turn.calls):
                break
        return JSONAction(action_type="wait")

    def _release(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            client.close()
            self._guard.stop_daemon()

    def reset(self) -> None:
        self._release()


def _guard_for(env: Any) -> DeviceGuard:
    """The emulator inside the container that serves this env, reached through its published adb port."""
    from urllib.parse import urlparse

    from mobile_world.core.api.env import docker_ps, get_container_info

    port = urlparse(env.base_url).port
    for row in docker_ps(include_all=False):
        info = get_container_info(row.get("Names", ""))
        if info and info.backend_port == port and info.adb_port:
            serial = f"localhost:{info.adb_port}"
            subprocess.run([find_adb(), "connect", serial], check=True, capture_output=True, timeout=30)
            return DeviceGuard(serial)
    raise RuntimeError(f"no running MobileWorld container publishes backend port {port}")
