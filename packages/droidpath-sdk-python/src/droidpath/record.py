"""``record``: do a task once, step by step, and get a verified recipe.

Each short command becomes one DroidPath tool call. The server writes its usual
redacted trace, and :func:`~droidpath.recipes.recipe_from_trace` compiles it, so
the rules are the same as for any other trace: a step that needs a person ends
the recording, nothing is ever confirmed, and typed text becomes a parameter.
"""

from __future__ import annotations

import contextlib
import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from .errors import DroidPathError
from .models import ToolResult
from .recipes import (
    FAILURE_STATUSES,
    HAZARD_STATUSES,
    HELPER_HINT,
    Postcondition,
    _elements,
    _failure_hint,
    _failure_text,
    _package,
    _row_title,
    _screen_in_result,
    evaluate_check,
    label_present,
)

STEP_HELP = """\
  launch PACKAGE     open an app on its first page; closes its open pages
  tap LABEL          tap the element with this label; scrolls to find it
  type NAME=TEXT     type TEXT into the focused field; NAME becomes a parameter
  key NAME           press a key, for example: key BACK
  wait LABEL         wait until the label is on screen
  open URL           open a link without '?' or '#'
  check LABEL        the recipe must end with this label on screen
  screen             show what is on screen now
  help               show this list
  done               save the recipe
  quit               leave without saving"""

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_SHOWN_LABELS = 12
#: The trace hides typed text of at least this length wherever it comes up again.
_SCRUBBED_FROM = 3


class NeedsPerson(DroidPathError):
    """A gated action or a protected screen ended the recording."""


class StepError(DroidPathError):
    """One step did not work. Nothing was added to the recipe."""


def _say(text: str) -> None:
    print(text, flush=True)


class Recorder:
    """Runs step commands on a client that was started with ``trace_dir``."""

    def __init__(self, client: Any, say: Callable[[str], None] = _say) -> None:
        self.client, self.say = client, say
        self.parameters: Dict[str, str] = {}
        self._typed: Dict[str, str] = {}  # what was typed; kept in memory, never written
        self.checks: List[Postcondition] = []
        self.steps = 0
        self.screen = ""

    def run(self, line: str) -> None:
        """Run one command such as ``tap Battery``."""
        verb, _, rest = line.strip().partition(" ")
        verb, rest = verb.lower(), rest.strip()
        if verb == "screen" and not rest:
            self.say(self.look())
            return
        actions: Dict[str, Callable[[str], None]] = {
            # From the first page, or a repeat would start on the page this run ends on.
            "launch": lambda value: self._act(
                "android_launch_app", {"package": value, "first_page": True}
            ),
            "tap": self._tap,
            "type": self._type,
            "key": lambda value: self._act("android_keyevent", {"keycode": value.upper()}),
            "wait": lambda value: self._act("android_wait_for", {"text": value}),
            "open": self._open,
            "check": self._check,
        }
        if verb not in actions:
            raise StepError(f"unknown step {verb!r}; use one of:\n{STEP_HELP}")
        if not rest:
            raise StepError(f"{verb} needs a value; the steps are:\n{STEP_HELP}")
        if verb in ("tap", "wait") and len(self._typed) > 1 and self._names_in(rest) != rest:
            raise StepError(
                "this label contains a typed text, and after more than one typed text the trace "
                "does not show which; use another label, or `key` to move on"
            )
        actions[verb](rest)

    def look(self) -> str:
        result = self._call("android_get_ui_tree", {"format": "compact"})
        text = str(result.text)
        if text.startswith("secure_screen_active"):
            raise NeedsPerson(_person_message("secure_screen_active"))
        if result.is_error or _package(text) is None:
            raise StepError(HELPER_HINT.replace("run the recipe again", "record again"))
        self.screen = text
        return text

    def labels(self) -> List[str]:
        """Labels of the elements on screen that can be tapped."""
        elements = _elements(self.screen)
        found = [
            element.title or _row_title(element, elements)
            for element in elements
            if {"tap", "edit", "on", "off"} & set(element.flags)
        ]
        return list(dict.fromkeys(label for label in found if label))

    def _names_in(self, label: str) -> str:
        """*label* with every typed text replaced by its parameter."""
        for name, text in self._typed.items():
            parts = re.split(re.escape(text), label, flags=re.IGNORECASE)
            label = ("${" + name + "}").join(parts)
        return label

    def _call(self, tool: str, arguments: Dict[str, Any]) -> ToolResult:
        result: ToolResult = self.client.call_tool(tool, arguments)
        if result.status in HAZARD_STATUSES:
            raise NeedsPerson(_person_message(str(result.status), result))
        return result

    def _act(self, tool: str, arguments: Dict[str, Any]) -> None:
        result = self._call(tool, {**arguments, "include_screen": True})
        if result.is_error or result.status in FAILURE_STATUSES:
            raise StepError(_step_problem(result, arguments.get("text")))
        self.steps += 1
        # The trace hides the result of typing, so the screen has to be read for it.
        shown = None if tool == "android_type_text" else _screen_in_result(result.text)
        if shown is None or _package(shown) is None:
            self.look()
        else:
            self.screen = shown

    def _tap(self, label: str) -> None:
        wanted = label.casefold()
        elements = _elements(self.screen)
        switches = [
            element
            for element in elements
            if element.state is not None
            and (element.title or _row_title(element, elements)).casefold() == wanted
        ]
        if len(switches) == 1:
            # By position, so that the recipe knows the switch and does not flip it back later.
            point = {"x": switches[0].x, "y": switches[0].y}
            self._act("android_tap_element", point)
            return
        # Not over a remembered route: a tap means this screen.
        self._act("android_explore_and_click", {"target": label, "prefer_graph_route": False})

    def _type(self, value: str) -> None:
        name, separator, text = value.partition("=")
        name = name.strip()
        if not separator or not _NAME.fullmatch(name) or not text:
            raise StepError("type needs NAME=TEXT, for example: type city=Vienna")
        if name in self.parameters:
            raise StepError(f"{name!r} is already used; give each typed text its own name")
        self._act("android_type_text", {"text": text})
        self.parameters[name] = "***"
        if len(text) >= _SCRUBBED_FROM:
            self._typed[name] = text

    def _open(self, url: str) -> None:
        if "?" in url or "#" in url or url.lower().startswith(("mailto:", "tel:", "sms:")):
            raise StepError(
                "a trace hides this part of a link, so a recipe cannot repeat it; "
                "open the start page and tap from there"
            )
        self._act("android_open_url", {"url": url})

    def _check(self, label: str) -> None:
        check = label_present(label)
        if not evaluate_check(check, self.look(), {}):
            shown = list(dict.fromkeys(e.title for e in _elements(self.screen) if e.title))
            raise StepError(
                f"{label!r} is not on screen now. On screen: {', '.join(shown[:_SHOWN_LABELS])}"
            )
        self.checks.append(label_present(self._names_in(label)))


def _person_message(status: str, result: Optional[ToolResult] = None) -> str:
    data = result.data if result is not None else None
    reason = data.get("hazard_reason") if isinstance(data, dict) else None
    return (
        f"stopped: {status}"
        + (f" ({reason})" if isinstance(reason, str) else "")
        + ". A person has to decide here, so this step cannot be part of a recipe. "
        "Nothing was confirmed and nothing was saved"
    )


def _step_problem(result: ToolResult, typed: Any = None) -> str:
    data = result.data
    message = f"{result.status or 'error'}: " + _failure_text(result.text, typed)
    if isinstance(data, dict) and result.status == "needs_selection":
        candidates = data.get("candidates")
        labels = [
            str(item.get("label") or item.get("text"))
            for item in (candidates if isinstance(candidates, list) else [])
            if isinstance(item, dict) and (item.get("label") or item.get("text"))
        ]
        return "no exact match for that label; on screen: " + ", ".join(
            list(dict.fromkeys(labels))[:_SHOWN_LABELS]
        )
    hint = _failure_hint(result.text)
    if hint.startswith("the app, its language"):  # nothing was recorded yet, so it cannot be old
        return message
    return f"{message}\n{hint}"


def record_steps(recorder: Recorder, lines: Iterable[Tuple[str, str]], *, keep_going: bool) -> bool:
    """Run ``(source, command)`` pairs. False when the person quit.

    With ``keep_going`` a step that fails is reported and the next one is read,
    for a person at a prompt. Otherwise the first failure ends the recording.
    """
    for source, line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        word = line.strip().lower()
        if word == "quit":
            return False
        if word == "done":
            return True
        if word == "help":
            recorder.say(STEP_HELP)
            continue
        try:
            recorder.run(line)
        except StepError as error:
            if not keep_going:
                raise StepError(f"{source}: {line.strip()}: {error}") from error
            recorder.say(f"  not recorded: {error}")
            with contextlib.suppress(StepError):
                recorder.look()  # the step may have scrolled, and the next one starts here
            continue
        if word != "screen":
            name = line.strip()
            if name.lower().startswith("type "):
                name = name.split("=", 1)[0] + "=***"
            recorder.say(f"  ok: {name}")
        if keep_going:
            labels = recorder.labels()
            more = f" and {len(labels) - _SHOWN_LABELS} more" if len(labels) > _SHOWN_LABELS else ""
            recorder.say("  can be tapped: " + ", ".join(labels[:_SHOWN_LABELS]) + more)
    return True
