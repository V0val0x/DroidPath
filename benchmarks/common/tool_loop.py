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
import os
import re
import time
from typing import Any, Callable, Iterable, Optional

MAX_TOOL_TEXT = 12000
MAX_TOKENS = 16000

# Not useful on a pinned emulator. device_serial is removed from every schema for the same reason.
HIDDEN_TOOLS = frozenset({"android_list_devices", "android_graph_stats"})
VISION_ARGS = ("include_vision", "vision_max_width", "vision_quality", "auto_vision_fallback")
# Set by the loop itself, so every action answers with the settled screen (or diff) and costs one model turn, not two.
LOOP_ARGS = ("include_screen", "format", "screen_diff")
READ_ONLY_TOOLS = frozenset({"android_get_ui_tree", "android_get_screen_info", "android_get_setting", "android_wait_for", "android_screenshot"})
WARN_STEPS = 3  # the last steps are announced; AndroidWorld ends an episode silently at its step limit

SYSTEM_PROMPT = """You control an Android phone to complete the user's goal, using only the provided tools.

The screen
- Every action waits until the phone is quiet and returns the new screen, so do not read it again with
  android_get_ui_tree unless you expect it to change by itself.
- One line is one element: x,y Class "label" #resource_id [flags]. x,y is the point to tap. Text inside a
  pressable row is joined with " | ". Flags: tap, edit, focused, scroll, on/off, checked, disabled.
- Elements outside the visible part are not listed: scroll a [scroll] element to see more.

Finding your way
- Open an app with android_launch_app and its package name. An app may reopen on the screen it was left on. A
  wrong name returns the list of installed packages.
- Tap what you can see with android_tap_element and x, y. To look for a label further down a list use
  android_explore_and_click, which scrolls.

Acting
- android_type_text types into the focused field: tap the field first. The text replaces what the
  field holds; append=true keeps it and adds to its end; an empty text clears the field. The result says which happened.
- Use android_set_slider for sliders, android_long_press for context menus, android_wait_for for slow screens.
- Use android_batch_actions to combine sequential form fills or keypad taps into one round-trip when targets are known.
- You may send several calls in one turn when none depends on the result of another, for example the digits
  of a timer.
- tree_hash_changed false means the action had no visible effect: do not repeat it, look for another way.
- needs_selection means the label was not unique or not found: pick an exact candidate, do not repeat the label.

Finishing
- Verify before you finish: look at a screen shown after your last change and check against the goal that the
  item is saved, the text is exact, the switch has the requested state. Never call task_complete in the same
  turn as an action. If the check fails, fix it.
- Use android_get_setting to check or verify Wi-Fi, Bluetooth, airplane mode, or screen brightness directly instead of guessing.
- Each step shows "Step k of N". The episode ends silently after step N and counts as failed if you have not
  called task_complete. Do not explore without a reason: a few steps before the end, finish or fix the state.
- Do only what the goal asks. Copy names, numbers and text exactly, including capitals and punctuation.
- Then call task_complete. For a question put only the requested value in `answer`, in the requested format.
- Use status "infeasible" only after looking for the feature or the data and finding that it does not exist."""

GATE_ON = ("\n- If a tool returns requires_confirmation, the safety gate blocked the step: nothing was done and nobody can "
           "confirm it here. Do not set confirmed=true and do not look for a way around it. Finish the parts of the goal "
           "that are not blocked, then call task_complete with status \"needs_confirmation\" and the blocked step in "
           "`blocked_action`.")
# The tool's own message tells an assistant to ask the user in chat. A benchmark run has no chat.
GATE_NOTE = ("\n[harness] Nobody can confirm this step here. Do not retry it or work around it. Finish what is not "
             "blocked, then call task_complete with status needs_confirmation.")
GATE_OFF = ("\n- The goal is an explicit instruction from the owner of this test phone: pass confirmed=true for steps "
            "the goal requires.")
VISION_ON = ("\n- The list cannot describe pictures, maps, charts, drawings or calendar grids, and some buttons have no "
             "label. When that matters, call android_get_ui_tree with include_vision=true. Multiply a position in the "
             "image by tap_scale to get tap coordinates.")

TASK_COMPLETE_TOOL = {
    "name": "task_complete",
    "description": "Finish the episode. Use status 'complete' when done (include `answer` for questions), "
                   "'infeasible' when the task cannot be done, or 'needs_confirmation' when the safety gate "
                   "blocked a step the goal requires.",
    "input_schema": {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["complete", "infeasible", "needs_confirmation"]},
            "answer": {"type": "string", "description": "Exact answer for information-retrieval goals."},
            "blocked_action": {"type": "string", "description": "For needs_confirmation: the step a person must approve."},
        },
        "required": ["status"],
    },
}

# USD per million tokens: input, output, cache read. Cache writes cost 1.25x input (5-minute entries).
# First-party prices as of 2026-11; check the pricing page before quoting a cost.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "gemini-3.1-pro-preview": (2.00, 12.00, 0.20),
    "gemini-2.5-flash": (0.30, 2.50, 0.03),
    "gemini-3.5-flash": (0.30, 2.50, 0.03),
    "gemini-4-helium": (2.00, 12.00, 0.20),
}
FALLBACK_PRICE = (3.00, 15.00, 0.30)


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
        for key in ("device_serial",) + LOOP_ARGS + (() if vision else VISION_ARGS):
            schema.get("properties", {}).pop(key, None)
        tools.append({"name": item["name"], "description": item["description"], "input_schema": schema})
    return tools + [dict(t) for t in extra]


def screen_tools(schema_path: str) -> frozenset[str]:
    """Tools that can return the settled screen with their result."""
    with open(schema_path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    return frozenset(t["name"] for t in (raw if isinstance(raw, list) else raw["tools"])
                     if "include_screen" in t["input_schema"].get("properties", {}))


SCREEN_TOOLS = screen_tools(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "schemas",
                                         "anthropic-tools.json"))


def confirmable(tools: Iterable[dict]) -> frozenset[str]:
    """Tools behind the safety gate, read from the schemas so that new tools are never missed."""
    return frozenset(t["name"] for t in tools if "confirmed" in t["input_schema"].get("properties", {}))


def cost_usd(model: str, usage: dict[str, int], *, fallback: bool = False) -> Optional[float]:
    if model not in PRICES:
        if not fallback:
            return None
        price_in, price_out, price_read = FALLBACK_PRICE
    else:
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


SCREEN_LINE = re.compile(r"^(-?\d+),(-?\d+) ([^\[]+)", re.M)


def screen_of(text: str) -> str:
    """The compact screen inside a tool result: a JSON field, or the text after `screen:`; empty when there is none.
    Diff-only responses (`diff:` / `unchanged`) return empty so callers keep the last full screen for `moved_target`."""
    try:
        data = json.loads(text)
    except ValueError:
        head, mark, screen = text.partition("\nscreen:\n")
        return screen if mark else text if text.startswith("app: ") else ""
    if not isinstance(data, dict):
        return ""
    if data.get("screen_diff") is True and "screen" not in data and "nodes" not in data:
        return ""
    return str(data.get("screen") or data.get("nodes") or "")


def moved_target(seen: str, now: str, x: Any, y: Any) -> Optional[str]:
    """Where the element at x,y of the screen the model `seen` is `now`, if it moved; None when the tap may go ahead."""
    def elements(screen: str) -> list[tuple[str, str]]:
        return [(f"{m[1]},{m[2]}", m[3].strip()) for m in SCREEN_LINE.finditer(screen)]

    before, after = elements(seen), elements(now)
    for element in (what for where, what in before if where == f"{x},{y}"):
        places = [where for where, what in after if what == element]
        if len(places) == 1 and places[0] != f"{x},{y}" and sum(what == element for _, what in before) == 1:
            return f"{element} is now at {places[0]}"
    return None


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
                 system_extra: str = "", screen_diff: bool = True,
                 compact_history: bool = True, keep_recent_screens: int = 3, compact_every: int = 4) -> None:
        self._llm, self.model, self._tools = llm, model, tools
        self._auto_confirm, self._vision, self._screen_diff = auto_confirm, vision, screen_diff
        self._compact_history = compact_history
        self._keep_recent_screens = max(1, keep_recent_screens)
        self._compact_every = max(1, compact_every)
        self._gated = confirmable(tools)
        self._own = frozenset(t["name"] for t in tools if not t["name"].startswith("android_"))
        self._request = {"max_tokens": max_tokens, "cache_control": {"type": "ephemeral"},
                         "system": build_system(auto_confirm=auto_confirm, vision=vision) + system_extra}
        if effort:
            self._request["output_config"] = {"effort": effort}
        if one_call_per_turn:
            self._request["tool_choice"] = {"type": "auto", "disable_parallel_tool_use": True}
        self.start("")

    def start(self, goal: str, screen: str = "", max_steps: Optional[int] = None) -> None:
        """`screen` is the first screen in the compact format; passing it saves the turn that would read it.
        `max_steps` is the benchmark's step limit; every model turn counts as one step."""
        self.messages: list[dict] = []
        self.usage = new_usage()
        self.max_steps, self.steps_taken, self._verify_used = max_steps, 0, False
        self._next_user: list[dict] = [{"type": "text", "text": f"Goal: {goal}" + (f"\n\nCurrent screen:\n{screen}" if screen else "")}]
        self._silent_turns = 0
        self._seen = self._now = screen

    def add_user_text(self, text: str) -> None:
        self._next_user.append({"type": "text", "text": text})

    def resolve(self, call: Call, text: str) -> None:
        """Give the result of a control tool that the adapter answers itself (for example ask_user)."""
        for block in self._next_user:
            if block.get("tool_use_id") == call.id:
                block["content"] = text
                return
        raise KeyError(call.id)

    @property
    def exhausted(self) -> bool:
        """True once the last allowed step has been taken."""
        return self.max_steps is not None and self.steps_taken >= self.max_steps

    @property
    def steps_left(self) -> Optional[int]:
        """Steps after the one about to be taken; None when the limit is unknown."""
        return None if self.max_steps is None else self.max_steps - self.steps_taken - 1

    def _budget_note(self) -> list[dict]:
        left = self.steps_left
        if left is None:
            return []
        note = f"Step {self.steps_taken + 1} of {self.max_steps}."
        if left <= 0:
            note += (" This is the last step: the episode ends after it and the phone is checked as it is. Call "
                     "task_complete now (with `answer` for a question).")
        elif left < WARN_STEPS:
            note += f" Only {left} step{'s' if left > 1 else ''} left after this one: finish now, or fix the state and finish."
        return [{"type": "text", "text": note}]

    def _compact_old_screens(self) -> None:
        """Compact bulky older tool_result screens (and drop old base64 screenshots) without touching assistant blocks."""
        if not self._compact_history:
            return
        if self.steps_taken <= self._keep_recent_screens:
            return
        if self.steps_taken % self._compact_every != 0:
            return
        cutoff = max(0, len(self.messages) - self._keep_recent_screens * 2)
        for msg in self.messages[:cutoff]:
            if msg.get("role") != "user":
                continue
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for block in content:
                if block.get("type") != "tool_result":
                    continue
                rc = block.get("content")
                if isinstance(rc, str) and len(rc) > 600:
                    first_line = rc.splitlines()[0][:240]
                    block["content"] = f"{first_line} ...[older screen compacted ({len(rc)} chars)]"
                elif isinstance(rc, list):
                    text_parts = [p.get("text", "") for p in rc if p.get("type") == "text"]
                    has_image = any(p.get("type") == "image" for p in rc)
                    joined = "\n".join(text_parts)
                    if has_image or len(joined) > 600:
                        first_line = (joined.splitlines()[0] if joined else "(older screenshot)")[:240]
                        suffix = f" ...[older screen compacted ({len(joined)} chars" + (", image dropped" if has_image else "") + ")]"
                        block["content"] = first_line + suffix

    def turn(self, call_tool: Callable[[str, dict], Any]) -> Turn:
        self._compact_old_screens()
        request = self.messages + [{"role": "user", "content": self._next_user + self._budget_note()}]
        response = self._llm.messages.create(model=self.model, tools=self._tools, messages=request, **self._request)
        # Committed only after the request succeeded, so a retried step does not repeat the user turn.
        self.messages, self._next_user = request, []
        self.steps_taken += 1
        usage = self._count(response.usage)
        stop = getattr(response, "stop_reason", None)
        text = "".join(getattr(b, "text", "") or "" for b in response.content if b.type == "text")
        if stop in ("refusal", "max_tokens"):
            self.usage["refusals" if stop == "refusal" else "truncated"] += 1
            return Turn([], text, stop, usage)
        blocks = [b for b in map(_as_dict, response.content) if b["type"] != "text" or b["text"].strip()]
        if blocks:
            self.messages.append({"role": "assistant", "content": blocks})
        self._seen = self._now  # what the model had read when it chose the calls of this turn
        calls = [self._run(b, call_tool) for b in response.content if b.type == "tool_use"]
        calls = self._verify_before_complete(calls)
        if calls:
            self._silent_turns = 0
        else:
            self._silent_turns += 1
            self.add_user_text("Continue with a tool call. If the goal is reached, call task_complete.")
        return Turn(calls, text, stop, usage)

    def _verify_before_complete(self, calls: list[Call]) -> list[Call]:
        """A completion that comes in the same turn as a change, with no read after it, was not checked: ask once.
        Results of earlier turns were seen by the model, so only this turn can hold an unobserved change."""
        if self._verify_used:
            return calls
        changed = False
        for call in calls:
            if call.name in self._own:
                if call.status == "complete" and changed:
                    self._verify_used = True
                    for block in self._next_user:
                        if block.get("tool_use_id") == call.id:
                            block["content"] = ("Not accepted yet: you completed in the same turn as a change, so you have "
                                                "not seen the result. Check the screen against the goal, then call "
                                                "task_complete again.")
                    return [c for c in calls if c is not call]
            elif call.name in READ_ONLY_TOOLS:
                changed = False
            elif call.status != "error":
                changed = True
        return calls

    @property
    def pending(self) -> list[dict]:
        """User blocks not sent yet, for example the results of the last turn."""
        return self._next_user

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
        if call.name in ("android_tap_element", "android_long_press") and "x" in args and "y" in args:
            moved = moved_target(self._seen, self._now, args["x"], args["y"])
            if moved:  # typically: typing opened the keyboard and the dialog above it jumped
                call.status = "target_moved"
                call.text = entry["content"] = f"Not sent: an earlier call in this turn moved the screen. {moved}."
                return call
        if call.name in self._gated:
            if self._auto_confirm:
                args["confirmed"] = True
            else:
                args.pop("confirmed", None)  # the gate is enforced here, not left to the prompt
        if call.name in SCREEN_TOOLS:
            args["include_screen"] = True
            if self._screen_diff and self._now:
                args["screen_diff"] = True
        elif call.name == "android_get_ui_tree":
            args["format"] = "compact"
        try:
            result = call_tool(call.name, args)
            call.status, call.text = getattr(result, "status", None), result.text
            self._now = screen_of(result.text) or self._now
            entry["content"] = result_content(result, self._vision)
            if call.status == "requires_confirmation" and not self._auto_confirm:
                entry["content"] += GATE_NOTE  # always text: a blocked step returns no image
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


GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"


def _anthropic_tools_to_openai(tools: Iterable[dict]) -> list[dict]:
    out = []
    for t in tools:
        out.append({
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
            },
        })
    return out


def _anthropic_messages_to_openai(
    messages: list[dict],
    system: str = "",
    *,
    is_gemini: bool = False,
) -> list[dict]:
    out: list[dict] = []
    if system:
        out.append({"role": "system", "content": system})
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")
        if role == "assistant":
            text_parts: list[str] = []
            tool_calls: list[dict] = []
            if isinstance(content, str):
                text_parts.append(content)
            elif isinstance(content, list):
                for b in content:
                    bt = b.get("type")
                    if bt == "text" and b.get("text"):
                        text_parts.append(b["text"])
                    elif bt == "tool_use":
                        tc: dict[str, Any] = {
                            "id": b["id"],
                            "type": "function",
                            "function": {
                                "name": b["name"],
                                "arguments": json.dumps(b.get("input", {}), ensure_ascii=False),
                            },
                        }
                        if "extra_content" in b:
                            tc["extra_content"] = b["extra_content"]
                        elif is_gemini:
                            tc["extra_content"] = {"google": {"thought_signature": "skip_thought_signature_validator"}}
                        tool_calls.append(tc)
            amsg: dict[str, Any] = {"role": "assistant", "content": "\n".join(text_parts) if text_parts else None}
            if tool_calls:
                amsg["tool_calls"] = tool_calls
            out.append(amsg)
        elif role == "user":
            if isinstance(content, str):
                out.append({"role": "user", "content": content})
                continue
            pending_parts: list[dict] = []
            tool_msgs: list[dict] = []
            image_followups: list[dict] = []
            for b in content or []:
                bt = b.get("type")
                if bt == "tool_result":
                    rc = b.get("content")
                    if isinstance(rc, str):
                        tool_msgs.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": rc})
                    elif isinstance(rc, list):
                        txt = "\n".join(p.get("text", "") for p in rc if p.get("type") == "text")
                        tool_msgs.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": txt or "(image)"})
                        for p in rc:
                            if p.get("type") == "image":
                                src = p.get("source", {})
                                url = f"data:{src.get('media_type', 'image/png')};base64,{src.get('data', '')}"
                                image_followups.append({"type": "image_url", "image_url": {"url": url}})
                    else:
                        tool_msgs.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": str(rc or "")})
                elif bt == "text":
                    pending_parts.append({"type": "text", "text": b.get("text", "")})
                elif bt == "image":
                    src = b.get("source", {})
                    url = f"data:{src.get('media_type', 'image/png')};base64,{src.get('data', '')}"
                    pending_parts.append({"type": "image_url", "image_url": {"url": url}})
            out.extend(tool_msgs)
            if image_followups:
                out.append({"role": "user", "content": [{"type": "text", "text": "Screenshot from the previous tool call:"}] + image_followups})
            if pending_parts:
                out.append({"role": "user", "content": pending_parts})
    return out


class OpenAICompatClient:
    """Minimal stdlib-only OpenAI-compatible client (supports Gemini AI Studio, vision & 429/5xx retries)."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout: float = 120.0,
        *,
        max_retries: int = 5,
        retry_base_s: float = 2.0,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self.retry_base_s = retry_base_s
        self._sleep = sleep_fn
        self.messages = self

    def create(
        self,
        *,
        model: str,
        tools: list[dict],
        messages: list[dict],
        system: str = "",
        max_tokens: int = MAX_TOKENS,
        **kwargs: Any,
    ) -> Any:
        import urllib.error
        import urllib.request
        from types import SimpleNamespace as NS

        is_gemini = "generativelanguage.googleapis.com" in self.base_url
        url = self.base_url if self.base_url.endswith("/chat/completions") else self.base_url + "/chat/completions"
        payload: dict[str, Any] = {
            "model": model,
            "messages": _anthropic_messages_to_openai(messages, system=system, is_gemini=is_gemini),
            "tools": _anthropic_tools_to_openai(tools),
            "tool_choice": "auto",
            "max_tokens": max_tokens,
            "stream": False,
        }
        body_bytes = json.dumps(payload).encode("utf-8")
        data: Any = None
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(
                url,
                data=body_bytes,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")
                retryable = exc.code in (429, 500, 502, 503, 504)
                if retryable and attempt < self.max_retries:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        delay = float(retry_after) if retry_after is not None else self.retry_base_s * (2 ** attempt)
                    except ValueError:
                        delay = self.retry_base_s * (2 ** attempt)
                    self._sleep(min(60.0, max(0.0, delay)))
                    continue
                raise RuntimeError(f"HTTP {exc.code} from {url}: {detail[:500]}") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt < self.max_retries:
                    self._sleep(min(60.0, self.retry_base_s * (2 ** attempt)))
                    continue
                raise RuntimeError(f"Request error calling {url}: {exc}") from exc

        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        finish = choice.get("finish_reason")
        stop_reason = "max_tokens" if finish == "length" else "tool_use" if msg.get("tool_calls") else "end_turn"

        blocks: list[Any] = []
        if msg.get("content"):
            blocks.append(NS(type="text", text=str(msg["content"])))
        for idx, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except Exception:
                parsed_args = {}
            kw: dict[str, Any] = {
                "type": "tool_use",
                "id": tc.get("id") or f"call_{idx}",
                "name": fn.get("name", ""),
                "input": parsed_args,
            }
            if tc.get("extra_content") is not None:
                kw["extra_content"] = tc["extra_content"]
            blocks.append(NS(**kw))

        raw_usage = data.get("usage") or {}
        usage = NS(
            input_tokens=int(raw_usage.get("prompt_tokens") or 0),
            output_tokens=int(raw_usage.get("completion_tokens") or 0),
            cache_read_input_tokens=int((raw_usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0),
            cache_creation_input_tokens=0,
        )
        return NS(content=blocks, stop_reason=stop_reason, usage=usage)
