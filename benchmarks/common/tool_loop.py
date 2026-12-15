"""The model loop shared by the benchmark adapters: one Claude conversation driving DroidPath tools.

Two rules of the current models shape this file:
* Thinking is on by default and its blocks must come back unchanged, so the history is append-only. Nothing
  is pruned or rewritten; prompt caching keeps the repeated prefix cheap instead.
* A response can stop for reasons other than a tool call (`max_tokens`, `refusal`). Tools from such a
  response are not run, and the reason is recorded instead of being counted as an ordinary failure.
"""
from __future__ import annotations

import copy
import dataclasses
import json
from typing import Any, Callable, Iterable, Optional

MAX_TOOL_TEXT = 12000
MAX_TOKENS = 16000

# Not useful on a pinned emulator. device_serial is removed from every schema for the same reason.
HIDDEN_TOOLS = frozenset({"android_list_devices", "android_graph_stats"})
VISION_ARGS = ("include_vision", "vision_max_width", "vision_quality", "auto_vision_fallback")
READ_ONLY_TOOLS = frozenset({"android_get_ui_tree", "android_get_screen_info", "android_wait_for"})

SYSTEM_PROMPT = """You control an Android phone to complete the user's goal, using only the provided tools.

Finding your way
- Open an app with android_launch_app and its package name. An app may reopen on the screen it was left on.
- android_explore_and_click finds an element by label, scrolls to it and taps it. For a destination several
  screens away use android_navigate_to_node with auto_explore=true.
- Read the screen with android_get_ui_tree before relying on it. Icon buttons often have no label: use their
  resource_id, or tap center_x, center_y with android_tap_element.
- The tree omits `checked` when a switch or checkbox is off, and lists it when it is on.

Acting
- android_type_text types into the focused field: tap the field first. It does not clear existing text.
- Use android_set_slider for sliders, android_long_press for context menus, android_wait_for for slow screens.
- needs_selection means the label was not unique or not found: pick an exact candidate, do not repeat the label.
- state_after can be read before the screen has changed. If the next step depends on it, read the tree again.

Finishing
- Check the result on the screen before finishing: the item is saved, the switch has the requested state.
- Do only what the goal asks. Copy names, numbers and text exactly, including capitals and punctuation.
- Then call task_complete. For a question put only the requested value in `answer`, in the requested format.
- Use status "infeasible" only after looking for the feature or the data and finding that it does not exist."""

GATE_ON = "\n- If a tool returns requires_confirmation, the step is blocked. Do not set confirmed=true."
GATE_OFF = ("\n- The goal is an explicit instruction from the owner of this test phone: pass confirmed=true for steps "
            "the goal requires.")
VISION_ON = ("\n- When the tree does not describe what you need (images, maps, canvases), call android_get_ui_tree with "
             "include_vision=true to get a screenshot as well.")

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

# USD per million tokens: input, output, cache read. Cache writes cost 1.25x input (5-minute entries).
# First-party prices as of 2026-11; check the pricing page before quoting a cost.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
}


def build_system(*, auto_confirm: bool, vision: bool) -> str:
    return SYSTEM_PROMPT + (GATE_OFF if auto_confirm else GATE_ON) + (VISION_ON if vision else "")


def load_tools(schema_path: str, *, vision: bool = False, extra: Iterable[dict] = (TASK_COMPLETE_TOOL,)) -> list[dict]:
    """Tool definitions exported by `droidpath-mcp schemas --format anthropic`, trimmed for one pinned device."""
    with open(schema_path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    tools = []
    for item in raw if isinstance(raw, list) else raw["tools"]:
        if item["name"] in HIDDEN_TOOLS:
            continue
        schema = copy.deepcopy(item["input_schema"])
        for key in ("device_serial",) + (() if vision else VISION_ARGS):
            schema.get("properties", {}).pop(key, None)
        tools.append({"name": item["name"], "description": item["description"], "input_schema": schema})
    return tools + [dict(t) for t in extra]


def confirmable(tools: Iterable[dict]) -> frozenset[str]:
    """Tools behind the safety gate, read from the schemas so that new tools are never missed."""
    return frozenset(t["name"] for t in tools if "confirmed" in t["input_schema"].get("properties", {}))


def cost_usd(model: str, usage: dict[str, int]) -> Optional[float]:
    if model not in PRICES:
        return None
    price_in, price_out, price_read = PRICES[model]
    return (usage["input_tokens"] * price_in + usage["cache_write_tokens"] * price_in * 1.25
            + usage["cache_read_tokens"] * price_read + usage["output_tokens"] * price_out) / 1e6


def new_usage() -> dict[str, int]:
    return dict.fromkeys(("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens",
                          "confirmation_stops", "tool_errors", "refusals", "truncated"), 0)


def result_content(result: Any, vision: bool) -> Any:
    """DroidPath tool result -> tool_result content. Images are passed on only in vision mode."""
    text = result.text
    if len(text) > MAX_TOOL_TEXT:
        text = text[:MAX_TOOL_TEXT] + f"\n...[truncated {len(text) - MAX_TOOL_TEXT} chars]"
    images = [b for b in getattr(result, "blocks", ()) or () if b.get("type") == "image"] if vision else []
    if not images:
        return text or "(empty result)"
    return [{"type": "text", "text": text or "(screenshot)"}] + [
        {"type": "image", "source": {"type": "base64", "media_type": b.get("mimeType", "image/png"), "data": b["data"]}}
        for b in images]


@dataclasses.dataclass
class Call:
    id: str
    name: str
    args: dict
    status: Optional[str] = None
    text: str = ""


@dataclasses.dataclass
class Turn:
    calls: list[Call]
    text: str
    stop_reason: Optional[str]
    usage: dict[str, int]

    def control(self, name: str) -> Optional[Call]:
        return next((c for c in self.calls if c.name == name), None)


class ToolLoop:
    """`turn()` is one model request plus the DroidPath calls it asked for."""

    def __init__(self, llm: Any, model: str, tools: list[dict], *, auto_confirm: bool = False, vision: bool = False,
                 effort: Optional[str] = None, max_tokens: int = MAX_TOKENS, one_call_per_turn: bool = False,
                 system_extra: str = "") -> None:
        self._llm, self.model, self._tools = llm, model, tools
        self._auto_confirm, self._vision = auto_confirm, vision
        self._gated = confirmable(tools)
        self._own = frozenset(t["name"] for t in tools if not t["name"].startswith("android_"))
        self._request = {"max_tokens": max_tokens, "cache_control": {"type": "ephemeral"},
                         "system": build_system(auto_confirm=auto_confirm, vision=vision) + system_extra}
        if effort:
            self._request["output_config"] = {"effort": effort}
        if one_call_per_turn:
            self._request["tool_choice"] = {"type": "auto", "disable_parallel_tool_use": True}
        self.start("")

    def start(self, goal: str) -> None:
        self.messages: list[dict] = []
        self.usage = new_usage()
        self._next_user: list[dict] = [{"type": "text", "text": f"Goal: {goal}"}]
        self._silent_turns = 0

    def add_user_text(self, text: str) -> None:
        self._next_user.append({"type": "text", "text": text})

    def resolve(self, call: Call, text: str) -> None:
        """Give the result of a control tool that the adapter answers itself (for example ask_user)."""
        for block in self._next_user:
            if block.get("tool_use_id") == call.id:
                block["content"] = text
                return
        raise KeyError(call.id)

    def turn(self, call_tool: Callable[[str, dict], Any]) -> Turn:
        request = self.messages + [{"role": "user", "content": self._next_user}]
        response = self._llm.messages.create(model=self.model, tools=self._tools, messages=request, **self._request)
        # Committed only after the request succeeded, so a retried step does not repeat the user turn.
        self.messages, self._next_user = request, []
        usage = self._count(response.usage)
        stop = getattr(response, "stop_reason", None)
        text = "".join(getattr(b, "text", "") or "" for b in response.content if b.type == "text")
        if stop in ("refusal", "max_tokens"):
            self.usage["refusals" if stop == "refusal" else "truncated"] += 1
            return Turn([], text, stop, usage)
        blocks = [b for b in map(_as_dict, response.content) if b["type"] != "text" or b["text"].strip()]
        if blocks:
            self.messages.append({"role": "assistant", "content": blocks})
        calls = [self._run(b, call_tool) for b in response.content if b.type == "tool_use"]
        if calls:
            self._silent_turns = 0
        else:
            self._silent_turns += 1
            self.add_user_text("Continue with a tool call. If the goal is reached, call task_complete.")
        return Turn(calls, text, stop, usage)

    @property
    def stalled(self) -> bool:
        return self._silent_turns >= 2

    def _run(self, block: Any, call_tool: Callable[[str, dict], Any]) -> Call:
        call = Call(block.id, block.name, dict(block.input))
        entry = {"type": "tool_result", "tool_use_id": block.id, "content": "ok"}
        self._next_user.append(entry)
        if call.name in self._own:
            call.status = call.args.get("status")
            return call
        args = dict(call.args)
        if call.name in self._gated:
            if self._auto_confirm:
                args["confirmed"] = True
            else:
                args.pop("confirmed", None)  # the gate is enforced here, not left to the prompt
        try:
            result = call_tool(call.name, args)
            call.status, call.text = getattr(result, "status", None), result.text
            entry["content"] = result_content(result, self._vision)
            if getattr(result, "is_error", False):
                entry["is_error"] = True
        except Exception as exc:  # a failed tool is information for the model, not the end of the episode
            call.status, call.text = "error", f"tool error: {exc}"
            entry.update(content=call.text, is_error=True)
        self.usage["tool_errors"] += int(entry.get("is_error", False))
        self.usage["confirmation_stops"] += int(call.status == "requires_confirmation")
        return call

    def _count(self, usage: Any) -> dict[str, int]:
        fields = {"input_tokens": "input_tokens", "output_tokens": "output_tokens",
                  "cache_read_tokens": "cache_read_input_tokens", "cache_write_tokens": "cache_creation_input_tokens"}
        step = {ours: int(getattr(usage, theirs, 0) or 0) for ours, theirs in fields.items()}
        for key, value in step.items():
            self.usage[key] += value
        return step


def _as_dict(block: Any) -> dict:
    """Every field back as it came: thinking blocks carry a signature that must not change."""
    if hasattr(block, "model_dump"):
        return block.model_dump(mode="json", exclude_none=True)
    return dict(vars(block))
