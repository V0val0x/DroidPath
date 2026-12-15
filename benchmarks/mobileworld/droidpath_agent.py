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
from tool_loop import READ_ONLY_TOOLS, TASK_COMPLETE_TOOL, ToolLoop, load_tools  # noqa: E402

MAX_READS_PER_STEP = 5
ASK_USER_TOOL = {
    "name": "ask_user",
    "description": "Ask the user one question when the goal lacks information that is not on the phone.",
    "input_schema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]},
}
SYSTEM_EXTRA = "\n- If the goal is ambiguous or lacks a detail you cannot find on the phone, call ask_user."


class DroidPathMobileWorldAgent(BaseAgent):
    def __init__(self, model_name: str, llm_base_url: str = "", api_key: str = "", env: Any = None, llm: Any = None,
                 guard: Any = None, **kwargs: Any) -> None:
        super().__init__()
        if llm is None:
            import anthropic

            # llm_base_url is meant for OpenAI-style servers and is not used: this agent speaks the Anthropic API.
            llm = anthropic.Anthropic()
        setting = os.environ.get
        vision = setting("DROIDPATH_MW_VISION", "1") == "1"
        self.loop = ToolLoop(
            llm, model_name,
            load_tools(os.path.join(REPO, "schemas", "anthropic-tools.json"), vision=vision,
                       extra=(TASK_COMPLETE_TOOL, ASK_USER_TOOL)),
            auto_confirm=setting("DROIDPATH_MW_AUTO_CONFIRM", "0") == "1", vision=vision,
            effort=setting("DROIDPATH_MW_EFFORT"), one_call_per_turn=True, system_extra=SYSTEM_EXTRA,
        )
        self.max_steps = int(setting("DROIDPATH_MW_MAX_ROUND", "50"))
        self._guard = guard or _guard_for(env)
        self._client: Any = None
        self._question: Any = None
        self._step = 0

    def initialize_hook(self, instruction: str) -> None:
        self._release()
        self._question, self._step = None, 0
        self._client = self._guard.make_client(
            os.environ.get("DROIDPATH_BINARY") or os.path.join(REPO, "target", "release", "droidpath-mcp"),
            os.environ.get("DROIDPATH_DAEMON_JAR")
            or os.path.join(REPO, "android-daemon", "build", "dist", "android-daemon.jar"),
        )
        self.loop.start(instruction, self._client.call_tool("android_get_ui_tree", {"format": "compact"}).text)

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
            turn = self.loop.turn(self._client.call_tool)
            self._total_prompt_tokens += turn.usage["input_tokens"] + turn.usage["cache_read_tokens"] + turn.usage["cache_write_tokens"]
            self._total_cached_tokens += turn.usage["cache_read_tokens"]
            self._total_completion_tokens += turn.usage["output_tokens"]
            log.append({"text": turn.text, "stop_reason": turn.stop_reason, "calls": [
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
