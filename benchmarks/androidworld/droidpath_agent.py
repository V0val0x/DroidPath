"""DroidPath-backed agent for AndroidWorld (https://github.com/google-research/android_world).

The agent drives the emulator through DroidPath's nine MCP tools (UI tree and A* routing) instead of
screenshots, and lets an Anthropic model choose the tools. One model turn equals one AndroidWorld step,
so AndroidWorld's per-task step budget applies unchanged.

Design notes for honest comparison:
* The same model, prompt budget and step budget are used for the baseline arm (M3A + Claude, see
  claude_wrapper.py). Only the observation/action layer differs.
* DroidPath's safety gate (requires_confirmation) is on by default. `auto_confirm=True` makes the harness
  act as the user who wrote the goal and pass confirmed=true; report both settings separately.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Mapping, Optional, Sequence

from android_world.agents import base_agent

CONFIRMABLE_TOOLS = frozenset({"android_navigate_to_node", "android_explore_and_click", "android_tap_element"})
MAX_TOOL_TEXT = 12000
KEEP_FULL_TREES = 2  # older UI-tree results are replaced by a stub to bound context growth

SYSTEM_PROMPT = """You control an Android phone to complete the user's goal. Use only the provided tools.
- For any known screen or multi-step destination call android_navigate_to_node with auto_explore=true first.
- To find and tap one element on the current screen call android_explore_and_click.
- Use android_get_ui_tree only when you must inspect labels or coordinates. Never ask for screenshots.
- If a tool returns status needs_selection, choose an exact candidate; do not retry the same missing label.
- If a tool returns requires_confirmation, do not set confirmed=true unless the harness told you it is allowed.
- When the goal is achieved, call task_complete with status "complete". If the question asks for information,
  put the exact answer in `answer`. If the task is impossible in the available apps, call task_complete
  with status "infeasible". Be concise; every step counts."""

TASK_COMPLETE_TOOL = {
    "name": "task_complete",
    "description": "Finish the episode. Use status 'complete' when done (include `answer` for questions) "
                   "or 'infeasible' when the task cannot be done.",
    "input_schema": {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["complete", "infeasible"]},
            "answer": {"type": "string", "description": "Exact answer for information-retrieval goals."},
        },
        "required": ["status"],
    },
}


def load_tools(schema_path: str) -> list[dict[str, Any]]:
    """Load Anthropic tool definitions exported by `droidpath-mcp schemas --format anthropic`."""
    with open(schema_path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    items = raw if isinstance(raw, list) else raw["tools"]
    tools = [{"name": t["name"], "description": t["description"], "input_schema": t["input_schema"]} for t in items]
    return tools + [TASK_COMPLETE_TOOL]


def _clip(text: str) -> str:
    if len(text) <= MAX_TOOL_TEXT:
        return text
    return text[:MAX_TOOL_TEXT] + f"\n...[truncated {len(text) - MAX_TOOL_TEXT} chars]"


class DroidPathAgent(base_agent.EnvironmentInteractingAgent):
    """One Anthropic tool-use turn per AndroidWorld step."""

    def __init__(
        self,
        env: Any,
        client: Any,
        llm: Any,
        model: str,
        tools: Sequence[Mapping[str, Any]],
        *,
        auto_confirm: bool = False,
        max_tokens: int = 1024,
        name: str = "DroidPath",
        client_factory: Any = None,
        stop_daemon: Any = None,
        trace_dir: Optional[str] = None,
    ) -> None:
        super().__init__(env, name=name)
        self._client = client
        self._llm = llm
        self._model = model
        self._tools = [dict(t) for t in tools]
        self._auto_confirm = auto_confirm
        self._max_tokens = max_tokens
        self._messages: list[dict[str, Any]] = []
        self._tool_names: dict[str, str] = {}
        self._usage = {"input_tokens": 0, "output_tokens": 0, "confirmation_stops": 0}
        # AndroidWorld's a11y forwarder and DroidPath's UiAutomation daemon cannot run together, so with a
        # factory the daemon lives only for one episode: started in reset(), stopped in end_episode().
        self._client_factory = client_factory
        self._stop_daemon = stop_daemon
        self._trace_dir = trace_dir
        self._episode_no = 0
        self._goal = ""

    # -- lifecycle ---------------------------------------------------------------------------------
    def reset(self, go_home: bool = False) -> None:
        super().reset(go_home)
        if self._client_factory is not None:
            self._close_client()
            self._client = self._client_factory()
        self._messages = []
        self._tool_names = {}
        self._usage = {"input_tokens": 0, "output_tokens": 0, "confirmation_stops": 0}

    def _close_client(self) -> None:
        if self._client_factory is None:
            return
        client, self._client = self._client, None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        if self._stop_daemon is not None:
            try:
                self._stop_daemon()
            except Exception:
                pass

    def end_episode(self) -> None:
        """Called by the runner after every episode: dump the trace, release UiAutomation."""
        self._episode_no += 1
        if self._trace_dir:
            os.makedirs(self._trace_dir, exist_ok=True)
            path = os.path.join(self._trace_dir, f"episode_{self._episode_no:03d}.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"goal": self._goal, "usage": self._usage, "messages": self._messages}, handle, indent=1, default=str)
        self._close_client()

    @property
    def usage(self) -> dict[str, int]:
        return dict(self._usage)

    # -- helpers -----------------------------------------------------------------------------------
    def _system(self) -> str:
        extra = ""
        if self._auto_confirm:
            extra = "\nThe user's goal is an explicit instruction: you may pass confirmed=true for steps the goal requires."
        return SYSTEM_PROMPT + extra

    def _prune_old_trees(self) -> None:
        tree_ids = [
            block["tool_use_id"]
            for message in self._messages
            if message["role"] == "user" and isinstance(message["content"], list)
            for block in message["content"]
            if block.get("type") == "tool_result" and self._tool_names.get(block.get("tool_use_id")) == "android_get_ui_tree"
        ]
        stale = set(tree_ids[:-KEEP_FULL_TREES]) if len(tree_ids) > KEEP_FULL_TREES else set()
        for message in self._messages:
            if message["role"] != "user" or not isinstance(message["content"], list):
                continue
            for block in message["content"]:
                if block.get("type") == "tool_result" and block.get("tool_use_id") in stale:
                    block["content"] = "[older UI tree omitted]"

    def _run_tool(self, name: str, arguments: Mapping[str, Any]) -> tuple[str, Optional[str]]:
        """Execute one DroidPath tool. Returns (text for the model, status)."""
        args = dict(arguments)
        if self._auto_confirm and name in CONFIRMABLE_TOOLS:
            args.setdefault("confirmed", True)
        result = self._client.call_tool(name, args)
        status = getattr(result, "status", None)
        if status == "requires_confirmation":
            self._usage["confirmation_stops"] += 1
        return _clip(result.text), status

    # -- main step ---------------------------------------------------------------------------------
    def step(self, goal: str) -> base_agent.AgentInteractionResult:
        started = time.time()
        self._goal = goal
        if not self._messages:
            self._messages = [{"role": "user", "content": f"Goal: {goal}"}]
        self._prune_old_trees()
        response = self._llm.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            system=self._system(),
            tools=self._tools,
            messages=self._messages,
        )
        usage = getattr(response, "usage", None)
        in_tok = int(getattr(usage, "input_tokens", 0) or 0)
        out_tok = int(getattr(usage, "output_tokens", 0) or 0)
        self._usage["input_tokens"] += in_tok
        self._usage["output_tokens"] += out_tok

        assistant_blocks = [d for d in (_block_to_dict(b) for b in response.content) if d is not None]
        if assistant_blocks:
            self._messages.append({"role": "assistant", "content": assistant_blocks})
        results: list[dict[str, Any]] = []
        called: list[str] = []
        statuses: list[Optional[str]] = []
        done = False
        for block in response.content:
            if getattr(block, "type", None) != "tool_use":
                continue
            self._tool_names[block.id] = block.name
            called.append(block.name)
            if block.name == "task_complete":
                payload = dict(block.input)
                if payload.get("answer"):
                    self.env.interaction_cache = str(payload["answer"])
                done = True
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": "ok"})
                statuses.append(payload.get("status"))
                continue
            try:
                text, status = self._run_tool(block.name, block.input)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": text})
            except Exception as exc:  # tool failure is data for the model, not a crash of the episode
                text, status = f"tool error: {exc}", "error"
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": text, "is_error": True})
            statuses.append(status)
        if not called:  # plain text answer without a tool call ends the episode
            done = True
        elif results and not done:
            self._messages.append({"role": "user", "content": results})
        return base_agent.AgentInteractionResult(
            done,
            {
                "tools": called,
                "statuses": statuses,
                "input_tokens": in_tok,
                "output_tokens": out_tok,
                "step_seconds": time.time() - started,
            },
        )


def _block_to_dict(block: Any) -> Optional[dict[str, Any]]:
    kind = getattr(block, "type", "text")
    if kind == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": dict(block.input)}
    text = getattr(block, "text", "") or ""
    return {"type": "text", "text": text} if text.strip() else None  # API rejects empty text blocks
