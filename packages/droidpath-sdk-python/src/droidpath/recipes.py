"""Verified recipes: successful traces compiled into model-free, checked replays.

A recipe is a :class:`~droidpath.macros.Macro` made from the state-changing
calls of one successful run, plus declarative postconditions that tell a replay
whether it reached the goal. Replay needs no model. When a step errors or a
postcondition fails, an optional ``fallback(goal, screen)`` callable (for
example a model-driven agent) is invoked exactly once.

Safety rules, none of which can be switched off:

* a trace that contains a ``requires_confirmation`` or ``secure_screen_active``
  stop, or a step sent with ``confirmed``, is refused at compile time;
* ``confirmed`` is never stored in a recipe and never sent on replay;
* replay stops at once on ``requires_confirmation`` / ``secure_screen_active``
  and does not call the fallback;
* a recipe with no postcondition is ``unverified`` and only runs with
  ``allow_unverified=True``.

Coordinate taps are not replayed blindly. The compiler looks up which element
the trace tapped and stores it as an :class:`Anchor`; the replay finds that
element on the live screen and taps where it is now, or stops when it is gone.

Nothing is concluded from one look. A screen that the server marks as old or still
moving is read again, the checks at the end must hold on two reads in a row, and a
switch that is "already off" is watched for a while before its tap is left out. On an
overloaded phone a switch proves nothing, and the run stops and says so. A check on a
switch can also name the stored setting behind it (:class:`SettingCheck`), which is read
in addition to the screen.

An optional ``repair`` callable (see :mod:`droidpath.repair`) may name another element for
a step whose element is missing. It can change nothing else: not the checks, not the tool
that taps, and it is never asked about a step that the safety gate stopped.

A recipe lowers the cost of repeats, not the first-run success rate. Measured on
a stock emulator only: see ``docs/recipes-benchmark.md``.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple

from .errors import DroidPathError
from .macros import (
    STOP_STATUSES,
    Macro,
    MacroParameter,
    MacroStep,
    MacroValidationError,
)

RECIPE_SCHEMA_VERSION = 1

#: Tools whose calls change device state and are kept when compiling a trace.
STATE_CHANGING_TOOLS = frozenset(
    {
        "android_navigate_to_node",
        "android_explore_and_click",
        "android_tap_element",
        "android_long_press",
        "android_swipe",
        "android_type_text",
        "android_keyevent",
        "android_launch_app",
        "android_open_url",
        "android_set_slider",
        # Not a state change, but a pacing step a replay needs.
        "android_wait_for",
    }
)
#: Read-only tools, dropped when compiling.
READ_TOOLS = frozenset(
    {
        "android_get_ui_tree",
        "android_get_screen_info",
        "android_get_setting",
        "android_graph_stats",
        "android_list_devices",
    }
)
#: Statuses that end a replay at once, with no fallback.
HAZARD_STATUSES = frozenset({"requires_confirmation", "secure_screen_active"})
#: Non-hazard statuses that mean a step did not reach its goal (drift).
FAILURE_STATUSES = STOP_STATUSES - HAZARD_STATUSES

CHECK_KINDS = ("label_present", "label_absent", "text_contains", "package", "element_state")
#: Stored settings a switch check can name. ``android_get_setting`` reads no others but the
#: screen brightness, which is not on or off.
SWITCH_SETTINGS = ("bluetooth_on", "wifi_on", "airplane_mode_on")
#: What to press after a failed replay: nothing, one BACK, or HOME.
CLEANUP_ACTIONS = ("none", "back", "home")
RERECORD_HINT = (
    "the app, its language or its layout may have changed since the recording; "
    "do the task again and compile a new recipe"
)
HELPER_HINT = (
    "the screen could not be read, so the on-device helper is probably not running; start it "
    "with `npx -y droidpath start` (same --serial and --daemon-port), then run the recipe again"
)
RESUMED_HINT = (
    "an app that is already open shows the page it was left on; go back to its first page and run "
    "the recipe again. If that page is open, the app or its language has changed: do the task "
    "again and compile a new recipe"
)
DEVICE_HINT = "check the phone and the connection with `npx -y droidpath doctor`"
SLOW_HINT = (
    "the phone or the computer is overloaded, or a system service keeps restarting; wait until "
    "it is quiet and run the recipe again"
)
#: Tools that take x and y and act on the element at that point.
_POINT_TOOLS = frozenset({"android_tap_element", "android_long_press"})
#: How often a replay looks again before it calls an element or a check missing.
_ATTEMPTS = 6
_RETRY_SECONDS = 0.5
#: A switch that already shows the wanted state is watched for three times the slowest call of
#: the run, at least 3 s: Android can switch a restarted service back on by itself.
_HOLD_FACTOR, _HOLD_MIN_SECONDS = 3.0, 3.0
#: From here on the end state of a switch is watched for as long, too.
_SLOW_SECONDS = 2.0
#: With a call slower than this the phone is overloaded. A service can then take longer to come
#: back than anyone would watch, so what a switch shows is not accepted as proof at all. The
#: server itself waits up to 5 s for a page that never stops moving.
_OVERLOAD_SECONDS = 6.0
#: These wait for something on purpose, or do several steps in one call.
_LONG_TOOLS = frozenset(
    {"android_wait_for", "android_navigate_to_node", "android_explore_and_click"}
)
_now = time.monotonic
_CENTER_TOLERANCE = 2
#: Labels that say nothing about which page is open.
_EVERY_PAGE = frozenset({"navigate up", "back", "more options"})
_STATUS_RE = re.compile(r'"status"\s*:\s*"([a-z_]+)"')
_UNSETTLED_RESULT_RE = re.compile(r'"(?:stale|still_changing)"\s*:\s*true')
_LABEL_KEYS = ("text", "label", "content_desc", "contentDescription", "desc", "name")
_REDACTED = "***"


class RecipeError(DroidPathError):
    """A recipe cannot be compiled, loaded, or run."""


@dataclass(frozen=True)
class SettingCheck:
    """The stored setting behind a switch, read with ``android_get_setting``.

    The switch shows what is running now, the setting what Android was told to keep.
    """

    key: str
    expected: str

    def validate(self) -> None:
        if self.key not in SWITCH_SETTINGS:
            raise RecipeError(f"setting key must be one of {', '.join(SWITCH_SETTINGS)}")
        if self.expected not in ("on", "off"):
            raise RecipeError("setting 'expected' must be 'on' or 'off'")

    def to_dict(self) -> Dict[str, str]:
        return {"key": self.key, "expected": self.expected}

    @classmethod
    def from_dict(cls, payload: Any) -> SettingCheck:
        if not isinstance(payload, Mapping):
            raise RecipeError("postcondition 'setting' must be an object")
        key, expected = payload.get("key"), payload.get("expected")
        if not isinstance(key, str) or not isinstance(expected, str):
            raise RecipeError("setting needs string 'key' and 'expected'")
        check = cls(key=key, expected=expected)
        check.validate()
        return check


@dataclass(frozen=True)
class Postcondition:
    """One declarative check on the final screen text.

    ``value`` may contain ``${name}`` placeholders filled from the run values.
    ``setting`` adds a second check to ``element_state``; both must hold.
    """

    kind: str
    value: str
    setting: Optional[SettingCheck] = None

    def validate(self) -> None:
        if self.kind not in CHECK_KINDS:
            raise RecipeError(f"unknown postcondition kind {self.kind!r}; use one of {CHECK_KINDS}")
        if not isinstance(self.value, str) or not self.value.strip():
            raise RecipeError("postcondition value must be a non-empty string")
        if self.kind == "element_state" and not re.search(r".=(on|off)$", self.value):
            raise RecipeError("element_state value must look like 'Wi-Fi=on' or 'Wi-Fi=off'")
        if self.setting is not None:
            if self.kind != "element_state":
                raise RecipeError("only an element_state postcondition takes a 'setting'")
            self.setting.validate()

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"kind": self.kind, "value": self.value}
        if self.setting is not None:
            payload["setting"] = self.setting.to_dict()
        return payload

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> Postcondition:
        kind, value = payload.get("kind"), payload.get("value")
        if not isinstance(kind, str) or not isinstance(value, str):
            raise RecipeError("postcondition needs string 'kind' and 'value'")
        setting = payload.get("setting")
        check = cls(
            kind=kind,
            value=value,
            setting=None if setting is None else SettingCheck.from_dict(setting),
        )
        check.validate()
        return check


def label_present(label: str) -> Postcondition:
    return Postcondition("label_present", label)


def label_absent(label: str) -> Postcondition:
    return Postcondition("label_absent", label)


def text_contains(text: str) -> Postcondition:
    return Postcondition("text_contains", text)


def package_is(package: str) -> Postcondition:
    """The app in front."""
    return Postcondition("package", package)


def element_state(label: str, on: bool) -> Postcondition:
    """The switch called *label*, or the one in the row called *label*, is on or off."""
    return Postcondition("element_state", f"{label}={'on' if on else 'off'}")


# ------------------------------------------------------------------ compact screens

_ELEMENT_LINE = re.compile(
    r'^(-?\d+),(-?\d+) ([^\s"]+)(?: "([^"]*)")?(?: #(\S+))?(?: \[([a-z,]+)\])?'
    r"(?: \[-?\d+,-?\d+\]\[-?\d+,-?\d+\])?$"
)


@dataclass(frozen=True)
class _Element:
    """One line of ``android_get_ui_tree(format="compact")``."""

    x: int
    y: int
    class_name: str
    label: str
    resource_id: str
    flags: Tuple[str, ...]

    @property
    def title(self) -> str:
        """The label without the summary texts of its row, which change more often."""
        return self.label.split(" | ")[0]

    @property
    def state(self) -> Optional[str]:
        return next((flag for flag in self.flags if flag in ("on", "off")), None)

    @property
    def switching(self) -> bool:
        """A greyed-out switch: Android shows this while the service behind it starts or stops."""
        return self.state is not None and "disabled" in self.flags


def _elements(screen: str) -> List[_Element]:
    found = []
    for line in screen.splitlines():
        match = _ELEMENT_LINE.match(line.strip())
        if match:
            x, y, class_name, label, resource_id, flags = match.groups()
            found.append(
                _Element(
                    int(x),
                    int(y),
                    class_name,
                    label or "",
                    resource_id or "",
                    tuple((flags or "").split(",")),
                )
            )
    return found


def _package(screen: str) -> Optional[str]:
    match = re.match(r"\s*app: (\S+)", screen)
    return match.group(1) if match else None


def _is_stale(screen: str) -> bool:
    """The server got no newer screen from the phone and sent the last one it had."""
    if screen.startswith("stale:"):
        return True
    try:
        payload = json.loads(screen) if screen.startswith("{") else None
    except ValueError:
        return False
    return isinstance(payload, dict) and payload.get("stale") is True


def _screen_in_result(text: Any) -> Optional[str]:
    """The compact screen inside a tool result, also when a trace cut the result short."""
    if not isinstance(text, str):
        return None
    if text.startswith("app: "):
        return text
    if "\nscreen:\napp: " in text:
        return text.split("\nscreen:\n", 1)[1]
    try:
        payload = json.loads(text)
    except ValueError:
        match = re.search(r'"screen"\s*:\s*"', text)
        if match is None:
            return None
        start = match.end() - 1
        for cut in range(min(8, len(text) - start)):
            try:  # the cut may fall inside an escape such as \\u00e9
                closed = text[start:] if cut == 0 else text[start : len(text) - cut + 1] + '"'
                return str(json.JSONDecoder().raw_decode(closed)[0])
            except ValueError:
                continue
        return None
    screen = payload.get("screen") if isinstance(payload, dict) else None
    return screen if isinstance(screen, str) and screen.startswith("app: ") else None


def _failure_text(text: Any, typed: Any = None) -> str:
    """The first line of a tool error, short and without the text that was typed."""
    if not isinstance(text, str) or not text.strip():
        return ""
    try:
        payload = json.loads(text)
    except ValueError:
        payload = None
    fields = payload if isinstance(payload, dict) else {}
    message = fields.get("message") or fields.get("detail")
    packages = fields.get("launchable_packages")
    if isinstance(packages, list) and packages:
        message = f"{message or 'app not found'}; installed: {', '.join(map(str, packages))}"
    line = (message if isinstance(message, str) and message.strip() else text).strip()
    line = line.splitlines()[0]
    if isinstance(typed, str) and typed:
        line = line.replace(typed, _REDACTED)
    return line if len(line) <= 200 else line[:200] + "..."


def _failure_hint(text: Any) -> str:
    """What to do about a tool error: not every one means that the app changed."""
    shown = text if isinstance(text, str) else ""
    if "shadow_stream_unavailable" in shown or "Shadow DOM state is unavailable" in shown:
        return HELPER_HINT
    if re.search(r"\bADB\b|\badb\b|[Nn]o authorized|device '[^']*' not found", shown):
        return DEVICE_HINT
    return RERECORD_HINT


def _row_title(element: _Element, elements: Sequence[_Element]) -> str:
    """Name an unlabelled control by the labelled element on the same line."""
    beside = [
        other
        for other in elements
        if other.label and other != element and abs(other.y - element.y) <= _CENTER_TOLERANCE
    ]
    return min(beside, key=lambda other: abs(other.x - element.x)).title if beside else ""


_ANCHOR_TEXTS = ("class_name", "label", "resource_id", "row", "page")


def _is_page(element: _Element, page: str) -> bool:
    return element.title == page and "tap" not in element.flags


def _page_title(anchor: _Element, elements: Sequence[_Element]) -> str:
    """The heading of the page: the first text above *anchor* that cannot be pressed."""
    for element in elements:
        title = element.title
        if title and element.y < anchor.y and _is_page(element, title):
            usable = len(title) <= 40 and not re.search(r"\d|\*\*\*", title)
            return title if usable else ""
    return ""


@dataclass(frozen=True)
class Anchor:
    """The element a coordinate step acted on, as the trace showed it."""

    class_name: str
    label: str = ""
    resource_id: str = ""
    row: str = ""
    state: Optional[str] = None
    #: For a switch: the heading of the page it was on. Older recipes do not have it.
    page: str = ""

    def describe(self) -> str:
        name = f"{self.class_name} {self.label or self.row or '#' + self.resource_id!r}"
        return f"{name} (row)" if self.row and not self.label else name

    def to_dict(self) -> Dict[str, Any]:
        payload = {
            "class_name": self.class_name,
            "label": self.label,
            "resource_id": self.resource_id,
            "row": self.row,
            "state": self.state,
        }
        return {**payload, "page": self.page} if self.page else payload

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> Anchor:
        state = payload.get("state")
        texts = {k: payload.get(k, "") for k in _ANCHOR_TEXTS}
        if not all(isinstance(value, str) for value in texts.values()):
            raise RecipeError("anchor fields must be strings")
        if state not in (None, "on", "off"):
            raise RecipeError("anchor state must be 'on', 'off' or null")
        anchor = cls(state=state, **texts)
        anchor.validate()
        return anchor

    def validate(self) -> None:
        if not self.class_name or not (self.label or self.resource_id or self.row):
            raise RecipeError("anchor needs a class_name and a label, resource_id or row")

    def matches(self, elements: Sequence[_Element], values: Mapping[str, Any]) -> List[_Element]:
        label, row = _fill(self.label, values), _fill(self.row, values)
        return [
            element
            for element in elements
            if element.class_name == self.class_name
            and element.title == label
            and element.resource_id == self.resource_id
            and (not row or _row_title(element, elements) == row)
        ]


def _anchor_at(x: Any, y: Any, elements: Sequence[_Element]) -> Optional[Anchor]:
    hits = [
        element
        for element in elements
        if isinstance(x, int)
        and isinstance(y, int)
        and abs(element.x - x) <= _CENTER_TOLERANCE
        and abs(element.y - y) <= _CENTER_TOLERANCE
        and {"tap", "edit", "on", "off"} & set(element.flags)
    ]
    if len(hits) != 1:
        return None
    hit = hits[0]
    row = "" if hit.label else _row_title(hit, elements)
    if _REDACTED in hit.title + row:  # the trace hides what the element was called
        return None
    if not (hit.label or hit.resource_id or row):
        return None
    page = _page_title(hit, elements) if hit.state else ""
    return Anchor(hit.class_name, hit.title, hit.resource_id, row, hit.state, page)


def _screen_labels(screen: str) -> List[str]:
    """Labels on a screen: JSON node labels when parseable, else text lines."""
    try:
        payload: Any = json.loads(screen)
    except ValueError:
        return [line.strip() for line in screen.splitlines() if line.strip()]
    found: List[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key in _LABEL_KEYS and isinstance(item, str):
                    found.append(item)
                else:
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(payload)
    return found


def _named_switches(name: str, elements: Sequence[_Element]) -> List[_Element]:
    return [
        element
        for element in elements
        if element.state and (element.title or _row_title(element, elements)).casefold() == name
    ]


def _switching(check: Postcondition, screen: str, values: Mapping[str, Any]) -> bool:
    """The switch a check asks about is greyed out, so its state is not final."""
    if check.kind != "element_state":
        return False
    name = _fill(check.value, values).casefold().rpartition("=")[0]
    return any(element.switching for element in _named_switches(name, _elements(screen)))


def evaluate_check(check: Postcondition, screen: str, values: Mapping[str, Any]) -> bool:
    """Evaluate one postcondition on screen text (case-insensitive)."""
    wanted = _fill(check.value, values).casefold()
    if check.kind == "text_contains":
        return wanted in screen.casefold()
    if check.kind == "package":
        return (_package(screen) or "").casefold() == wanted
    elements = _elements(screen)
    if check.kind == "element_state":
        name, _, state = wanted.rpartition("=")
        return {element.state for element in _named_switches(name, elements)} == {state}
    if elements:
        shown = {element.label.casefold() for element in elements}
        shown |= {part for label in shown for part in label.split(" | ")}
        return (wanted in shown) == (check.kind == "label_present")
    labels = [label.casefold() for label in _screen_labels(screen)]
    # Compact text lines carry state suffixes, so a line may merely contain the label.
    try:
        json.loads(screen)
        hit = wanted in labels
    except ValueError:
        hit = any(wanted == label or wanted in label for label in labels)
    return hit if check.kind == "label_present" else not hit


def _names(text: str) -> List[str]:
    return re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", text)


def _fill(text: str, values: Mapping[str, Any]) -> str:
    def sub(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in values:
            raise RecipeError(f"missing recipe value {name!r}")
        return str(values[name])

    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", sub, text)


@dataclass(frozen=True)
class Recipe:
    """A macro plus a goal and postconditions."""

    name: str
    goal: str
    macro: Macro
    postconditions: Tuple[Postcondition, ...] = ()
    schema_version: int = RECIPE_SCHEMA_VERSION
    metadata: Dict[str, Any] = field(default_factory=dict)
    #: Step index to the element that step acts on.
    anchors: Dict[int, Anchor] = field(default_factory=dict)

    @property
    def verified(self) -> bool:
        return bool(self.postconditions)

    @property
    def unverified(self) -> bool:
        return not self.postconditions

    def validate(self) -> Recipe:
        if self.schema_version != RECIPE_SCHEMA_VERSION:
            raise RecipeError(
                f"unsupported recipe schema_version {self.schema_version}; "
                f"this SDK supports {RECIPE_SCHEMA_VERSION}"
            )
        if not self.name.strip() or not self.goal.strip():
            raise RecipeError("recipe name and goal must not be empty")
        try:
            self.macro.validate()
        except MacroValidationError as error:
            raise RecipeError(f"recipe macro is invalid: {error}") from error
        declared = {parameter.name for parameter in self.macro.parameters}
        for step in self.macro.steps:
            if "confirmed" in step.arguments:
                raise RecipeError(f"step {step.tool!r} stores 'confirmed'; recipes never do")
            if step.tool not in STATE_CHANGING_TOOLS | READ_TOOLS:
                raise RecipeError(f"step uses unknown tool {step.tool!r}")
        for index, anchor in self.anchors.items():
            if not 0 <= index < len(self.macro.steps):
                raise RecipeError(f"anchor for step {index}, which does not exist")
            if self.macro.steps[index].tool not in _POINT_TOOLS:
                raise RecipeError(f"step {index} does not act on a point; it takes no anchor")
            anchor.validate()
            for name in _names(anchor.label) + _names(anchor.row) + _names(anchor.page):
                if name not in declared:
                    raise RecipeError(f"anchor uses undeclared parameter {name!r}")
        for check in self.postconditions:
            check.validate()
            for name in _names(check.value):
                if name not in declared:
                    raise RecipeError(f"postcondition uses undeclared parameter {name!r}")
        return self

    def with_postconditions(self, checks: Sequence[Postcondition]) -> Recipe:
        return replace(self, postconditions=tuple(checks)).validate()

    def to_dict(self) -> Dict[str, Any]:
        self.validate()
        return {
            "recipe_schema_version": self.schema_version,
            "name": self.name,
            "goal": self.goal,
            "verified": self.verified,
            "postconditions": [check.to_dict() for check in self.postconditions],
            "anchors": [
                {"step": index, **anchor.to_dict()}
                for index, anchor in sorted(self.anchors.items())
            ],
            "macro": self.macro.to_dict(),
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> Recipe:
        if not isinstance(payload, Mapping):
            raise RecipeError("recipe document must be a JSON object")
        version = payload.get("recipe_schema_version")
        if not isinstance(version, int) or isinstance(version, bool):
            raise RecipeError("recipe_schema_version must be an integer")
        if version != RECIPE_SCHEMA_VERSION:
            raise RecipeError(
                f"unsupported recipe schema_version {version}; "
                f"this SDK supports {RECIPE_SCHEMA_VERSION}"
            )
        macro_payload = payload.get("macro")
        checks = payload.get("postconditions", [])
        if not isinstance(macro_payload, Mapping) or not isinstance(checks, list):
            raise RecipeError("recipe needs a 'macro' object and a 'postconditions' array")
        try:
            macro = Macro.from_dict(macro_payload)
        except MacroValidationError as error:
            raise RecipeError(f"recipe macro is invalid: {error}") from error
        metadata = payload.get("metadata", {})
        anchors: Dict[int, Anchor] = {}
        for item in payload.get("anchors") or []:
            step = item.get("step") if isinstance(item, Mapping) else None
            if not isinstance(step, int) or isinstance(step, bool):
                raise RecipeError("each anchor needs an integer 'step'")
            anchors[step] = Anchor.from_dict(item)
        return cls(
            name=str(payload.get("name", "")),
            goal=str(payload.get("goal", "")),
            macro=macro,
            postconditions=tuple(Postcondition.from_dict(item) for item in checks),
            schema_version=version,
            metadata=dict(metadata) if isinstance(metadata, dict) else {},
            anchors=anchors,
        ).validate()

    @classmethod
    def from_macro(cls, macro: Macro) -> Recipe:
        """Wrap a plain macro. It has no postconditions, so it is unverified."""
        return cls(name=macro.name, goal=macro.description or macro.name, macro=macro).validate()

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n"

    @classmethod
    def from_json(cls, raw: str) -> Recipe:
        try:
            payload = json.loads(raw)
        except ValueError as error:
            raise RecipeError(f"recipe document is not valid JSON: {error}") from error
        is_recipe = not isinstance(payload, dict) or "recipe_schema_version" in payload
        if not is_recipe and isinstance(payload.get("steps"), list):  # a plain macro file
            try:
                return cls.from_macro(Macro.from_dict(payload))
            except MacroValidationError as error:
                raise RecipeError(f"macro is invalid: {error}") from error
        return cls.from_dict(payload)

    def save(self, path: Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(self.to_json(), encoding="utf-8")
        temporary.replace(target)
        return target

    @classmethod
    def load(cls, path: Path) -> Recipe:
        return cls.from_json(Path(path).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- compile


def _trace_status(event: Mapping[str, Any]) -> Optional[str]:
    recorded = event.get("status")
    if isinstance(recorded, str):
        return recorded
    preview = event.get("result_preview")  # traces from older servers have no status field
    if not isinstance(preview, str):
        return None
    try:
        payload = json.loads(preview)
    except ValueError:
        match = _STATUS_RE.search(preview)
        if match:
            return match.group(1)
        # Truncated previews may cut the JSON; a bare stop word still counts.
        for status in HAZARD_STATUSES:
            if status in preview:
                return status
        if '"blocked_action"' in preview:
            return "requires_confirmation"
        return "needs_selection" if '"candidates"' in preview else None
    if isinstance(payload, dict) and isinstance(payload.get("status"), str):
        return str(payload["status"])
    return None


def _parameterize(value: Any, literals: Mapping[str, Any]) -> Any:
    if isinstance(value, str):
        for name, literal in literals.items():
            if isinstance(literal, str) and literal:
                if value == literal:
                    return "${" + name + "}"
                if literal in value:
                    value = value.replace(literal, "${" + name + "}")
        return value
    if isinstance(value, dict):
        return {key: _parameterize(item, literals) for key, item in value.items()}
    if isinstance(value, list):
        return [_parameterize(item, literals) for item in value]
    for name, literal in literals.items():
        if not isinstance(literal, str) and type(value) is type(literal) and value == literal:
            return "${" + name + "}"
    return value


def _has_redacted(value: Any) -> bool:
    if isinstance(value, str):
        return _REDACTED in value
    if isinstance(value, dict):
        return any(_has_redacted(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_redacted(item) for item in value)
    return False


def _read_trace(path: Path) -> List[Dict[str, Any]]:
    events: List[Dict[str, Any]] = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise RecipeError(f"cannot read trace {path}: {error}") from error
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError as error:
            raise RecipeError(f"trace line {number} is not valid JSON: {error}") from error
        if not isinstance(event, dict) or not isinstance(event.get("tool"), str):
            raise RecipeError(f"trace line {number} is not a trace record with a tool")
        events.append(event)
    return events


def recipe_from_trace(
    path: Path,
    name: str,
    goal: str,
    parameters: Optional[Mapping[str, Any]] = None,
    postconditions: Sequence[Postcondition] = (),
    *,
    derive: bool = False,
    drop: Sequence[int] = (),
    allow_raw_coordinates: bool = False,
) -> Recipe:
    """Compile a successful JSONL trace into a :class:`Recipe`.

    ``derive=True`` adds postconditions read from the last recorded screen (see
    :func:`derive_postconditions`). ``drop`` lists ``seq`` numbers to leave out,
    for a slip and its repair that a repeat does not need.

    A tap or long press by coordinates needs the screen before it in the trace
    (``include_screen=True`` or ``android_get_ui_tree(format="compact")``), so
    that the element can be recognised on replay. Otherwise compilation fails
    unless ``allow_raw_coordinates=True``.

    ``parameters`` maps a parameter name to the literal value seen in the trace;
    every occurrence of that literal in step arguments becomes ``${name}``.
    Typed text is redacted to ``"***"`` in traces, so each ``type_text`` step
    needs a parameter of its own whose literal is ``"***"``, in typing order.

    Raises :class:`RecipeError` if the trace contains an unconfirmed stop
    (``requires_confirmation`` / ``secure_screen_active``), a ``confirmed``
    argument, an unknown tool, a redacted value no parameter covers, a tap on
    nothing recognisable, or a postcondition that the recorded end does not meet.
    """
    events = _read_trace(path)
    values = dict(parameters or {})
    typed = [name for name, literal in values.items() if literal == _REDACTED]
    literals = {name: literal for name, literal in values.items() if literal != _REDACTED}
    typed_steps = 0
    steps: List[MacroStep] = []
    anchors: Dict[int, Anchor] = {}
    dropped = set(drop)
    missing = dropped - {event.get("seq") for event in events}
    if missing:
        raise RecipeError(f"no trace step with seq {sorted(missing)} to drop")
    screen: Optional[str] = None  # what the device showed before the current event
    before_last: Optional[str] = None
    for event in events:
        tool = str(event["tool"])
        raw_arguments = event.get("arguments")
        arguments: Dict[str, Any] = dict(raw_arguments) if isinstance(raw_arguments, dict) else {}
        status = _trace_status(event)
        seq = event.get("seq", "?")
        if status in HAZARD_STATUSES:
            raise RecipeError(
                f"trace step {seq} ({tool}) stopped with {status}; "
                "a hazardous or secure-screen step is never compiled into a recipe"
            )
        # The SDK writes ``confirmed: false`` on some calls. That is no approval; it is dropped.
        if arguments.get("confirmed", False) is not False:
            raise RecipeError(
                f"trace step {seq} ({tool}) was sent with 'confirmed'; "
                "approved steps are never replayed silently"
            )
        before = screen
        seen = _screen_in_result(event.get("result_preview"))
        if tool in READ_TOOLS:
            screen = seen or screen
            continue
        # After an action without a recorded screen the old one is no longer true.
        screen = seen
        if tool not in STATE_CHANGING_TOOLS:
            raise RecipeError(f"trace step {seq} uses unknown tool {tool!r}; refusing to guess")
        if event.get("is_error") is True or status in FAILURE_STATUSES or seq in dropped:
            continue
        cleaned = {
            key: value
            for key, value in arguments.items()
            if key not in ("device_serial", "serial", "confirmed")
        }
        cleaned = {key: _parameterize(value, literals) for key, value in cleaned.items()}
        if tool == "android_type_text" and cleaned.get("text") == _REDACTED:
            if typed_steps < len(typed):
                cleaned["text"] = "${" + typed[typed_steps] + "}"
            typed_steps += 1
        if tool != "android_type_text" and typed_steps == 1 and typed:
            # The trace hides typed text wherever it comes up again. With one typed text so
            # far it is clear which one that is, for example the search hit to tap.
            cleaned = {
                key: value.replace(_REDACTED, "${" + typed[0] + "}")
                if isinstance(value, str) and tool != "android_open_url"
                else value
                for key, value in cleaned.items()
            }
        if tool == "android_open_url" and _REDACTED in str(cleaned.get("url", "")):
            raise RecipeError(
                f"trace step {seq} (android_open_url): the trace hides the part of the URL after "
                "'?' or '#', or the address, so the step cannot be repeated; open the page by "
                "taps, or drop the step"
            )
        if _has_redacted(cleaned):
            raise RecipeError(
                f"trace step {seq} ({tool}) has a redacted value; "
                'pass parameters={"name": "***"} to make it a parameter, '
                "one for each typed text, in the order they were typed"
            )
        if tool in _POINT_TOOLS and "x" in arguments:
            anchor = _anchor_at(arguments["x"], arguments.get("y"), _elements(before or ""))
            if anchor is not None:
                anchors[len(steps)] = replace(
                    anchor,
                    label=_parameterize(anchor.label, literals),
                    row=_parameterize(anchor.row, literals),
                    page=_parameterize(anchor.page, literals),
                )
            elif not allow_raw_coordinates:
                raise RecipeError(
                    f"trace step {seq} ({tool}) acted on ({arguments['x']}, {arguments.get('y')}), "
                    + (
                        "where the screen before it shows no element"
                        if before
                        else "and the trace has no screen before it"
                    )
                    + "; drop the step if it was a slip, record with include_screen=True, "
                    "or pass allow_raw_coordinates=True to replay it blindly"
                )
        before_last = before
        steps.append(MacroStep(tool=tool, arguments=cleaned))
    if not steps:
        raise RecipeError("trace has no successful state-changing steps")
    if len(typed) > typed_steps:
        raise RecipeError(f"no typed text in the trace for {', '.join(typed[typed_steps:])}")
    checks = list(postconditions)
    if screen is not None:
        for check in checks:
            check.validate()
            unknown = any(name not in literals for name in _names(check.value))
            if not unknown and not evaluate_check(check, screen, literals):
                raise RecipeError(
                    f"postcondition {check.kind} {check.value!r} does not hold on the last "
                    "screen of the trace"
                )
        if derive:
            last = anchors.get(len(steps) - 1)
            derived = derive_postconditions(
                screen, before_last, literals, last, guess_labels=not checks
            )
            checks += [check for check in derived if check not in checks]
    declared = tuple(
        MacroParameter(
            name=param,
            example=None if literal == _REDACTED else literal,
            description="value to substitute at replay time",
        )
        for param, literal in values.items()
    )
    macro = Macro(
        name=name,
        description=goal,
        parameters=declared,
        steps=tuple(steps),
        tags=("recipe",),
        metadata={"source": "trace", "trace_events": len(events)},
    )
    return Recipe(
        name=name,
        goal=goal,
        macro=macro,
        postconditions=tuple(checks),
        metadata={
            "source_trace": Path(path).name,
            "kept_steps": len(steps),
            "dropped_by_hand": sorted(dropped),
        },
        anchors=anchors,
    ).validate()


def derive_postconditions(
    screen: str,
    before: Optional[str],
    literals: Mapping[str, Any],
    last_anchor: Optional[Anchor] = None,
    *,
    guess_labels: bool = True,
) -> Tuple[Postcondition, ...]:
    """Propose checks from the last recorded screen.

    In order: the state of the switch the last step flipped, a label that holds
    parameter values, and otherwise up to two short labels without digits that
    the last step brought up. The app in front is added to these. When only the
    app is known the result is empty, because that says nothing about the goal.
    ``guess_labels=False`` skips the short labels, for a caller with own checks.
    The proposals need a human look: a label can appear without the goal being met.
    """
    elements = _elements(screen)
    checks: List[Postcondition] = []
    if last_anchor is not None and last_anchor.state is not None:
        after = last_anchor.matches(elements, literals)
        name = last_anchor.label or last_anchor.row
        if name and len(after) == 1 and after[0].state is not None:
            checks.append(element_state(name, after[0].state == "on"))
    if not checks:
        titles = [(element.title, _parameterize(element.title, literals)) for element in elements]
        best = max(titles, key=lambda pair: len(set(_names(pair[1]))), default=("", ""))
        if _names(best[1]):
            checks.append(label_present(best[1]))
    if not checks and guess_labels and before is not None:
        old = {element.title for element in _elements(before)}
        fresh = [
            element.title
            for element in elements
            if element.title
            and element.title not in old
            and element.title.casefold() not in _EVERY_PAGE
            and len(element.title) <= 40
            and not re.search(r"\d|\$\{|\*\*\*", element.title)
        ]
        checks.extend(label_present(title) for title in list(dict.fromkeys(fresh))[:2])
    package = _package(screen)
    if package and (checks or not guess_labels):
        checks.append(package_is(package))
    return tuple(checks)


# ----------------------------------------------------------------------------- run


@dataclass(frozen=True)
class CheckOutcome:
    check: Postcondition
    passed: bool


@dataclass(frozen=True)
class RecipeResult:
    """Outcome of :func:`run_recipe`."""

    success: bool
    verified: bool
    steps_run: int
    used_fallback: bool
    checks: Tuple[CheckOutcome, ...]
    audit: Tuple[Dict[str, Any], ...]
    stopped_reason: Optional[str] = None
    halted: bool = False  # True when a hazard / secure-screen status stopped the replay
    failed_step: Optional[int] = None  # index of the step that failed, None for a failed check
    hint: Optional[str] = None
    cleanup: Optional[str] = None  # "back" or "home" when that key was pressed after a failure
    tool_calls: int = 0
    slowest_call_seconds: float = 0.0
    notes: Tuple[str, ...] = ()  # checks that were left out, and why
    repaired_steps: Tuple[int, ...] = ()  # steps that ran on an element ``repair`` named
    #: The recipe as it ran, when a repaired run passed without the fallback. Not saved
    #: anywhere: a person has to review it first.
    repaired_recipe: Optional[Recipe] = None


@dataclass(frozen=True)
class RepairRequest:
    """A step whose element is missing or ambiguous, and the screen that shows it."""

    recipe: Recipe
    index: int
    reason: str
    screen: str
    values: Mapping[str, Any]


@dataclass(frozen=True)
class Repair:
    """The answer to a :class:`RepairRequest`: another element, or none and why."""

    note: str
    anchor: Optional[Anchor] = None
    x: int = 0
    y: int = 0


def _audit_arguments(tool: str, arguments: Mapping[str, Any]) -> Dict[str, Any]:
    shown = dict(arguments)
    if tool == "android_type_text" and "text" in shown:
        shown["text"] = _REDACTED
    return shown


class _Halt(Exception):
    """A gated action or a protected screen: a person has to decide."""


class _StepFailed(Exception):
    def __init__(
        self, reason: str, hint: Optional[str] = None, screen: Optional[str] = None
    ) -> None:
        super().__init__(reason)
        self.hint = hint
        self.screen = screen  # set only when another element could take the step


class _Replay:
    """State of one :func:`run_recipe` call."""

    def __init__(
        self,
        client: Any,
        recipe: Recipe,
        values: Mapping[str, Any],
        read_screen: Optional[Callable[[Any], str]],
    ) -> None:
        self.client, self.recipe, self.values = client, recipe, values
        self.read_screen = read_screen
        self.audit: List[Dict[str, Any]] = []
        self.steps_run = 0
        self.tool_calls = 0
        self.screen: Optional[str] = None  # from the last result, if it carried a settled one
        self.took = 0.0  # seconds of the last call
        self.slowest = 0.0  # seconds of the slowest call so far that did not wait on purpose
        self.doubt = ""  # why a check that looked right was not accepted
        self.stale = False  # the last look returned an old screen
        self.notes: List[str] = []
        self.repaired_steps: List[int] = []

    def timed(self, call: Callable[[], Any]) -> Any:
        began = _now()
        result = call()
        self.took = _now() - began
        return result

    @property
    def overload(self) -> str:
        """Why the phone is too slow to trust a switch, or an empty text."""
        slow = self.slowest > _OVERLOAD_SECONDS
        return f"the phone is overloaded, one call took {self.slowest:.0f} s" if slow else ""

    def look(self) -> str:
        screen = self.read()
        self.stale = _is_stale(screen)
        return screen

    def read(self) -> str:
        entry: Dict[str, Any] = {
            "phase": "read_screen",
            "tool": "android_get_ui_tree",
            "arguments": {},
        }
        self.audit.append(entry)
        self.tool_calls += 1
        try:
            if self.read_screen is not None:
                read = self.read_screen
                screen = str(self.timed(lambda: read(self.client)))
                self.slowest = max(self.slowest, self.took)
                return screen
            arguments = {"format": "compact"}
            result = self.timed(lambda: self.client.call_tool("android_get_ui_tree", arguments))
            self.slowest = max(self.slowest, self.took)
        except DroidPathError as error:
            entry["error"] = str(error)
            return ""
        if result.status in HAZARD_STATUSES:
            entry["status"] = result.status
            raise _Halt(f"reading the screen returned {result.status}")
        if str(result.text).startswith("secure_screen_active"):  # the compact form of that status
            entry["status"] = "secure_screen_active"
            raise _Halt("reading the screen returned secure_screen_active")
        return "" if result.is_error else str(result.text)

    def looks(self) -> Iterator[Tuple[str, bool]]:
        """Up to ``_ATTEMPTS`` screens to judge, the last result first, and whether each is fresh.

        An old screen proves nothing. It does not use up an attempt, but there is a limit.
        """
        seen = old = 0
        while seen < _ATTEMPTS and old < 2 * _ATTEMPTS:
            if seen or old:
                time.sleep(_RETRY_SECONDS)
            screen = self.screen if not (seen or old) and self.screen else self.look()
            fresh = not _is_stale(screen)
            seen, old = seen + fresh, old + (not fresh)
            yield screen, fresh

    def locate(self, index: int, anchor: Anchor) -> _Element:
        """Find the recorded element on the live screen, waiting a little for it."""
        what, hint = "was not looked for", RERECORD_HINT
        changed: Optional[str] = None
        for screen, fresh in self.looks():
            found = anchor.matches(_elements(screen), self.values) if fresh else []
            if len(found) == 1 and not (anchor.state and found[0].switching):
                return found[0]
            # Without the helper the server answers with a plain JSON tree, not the short text.
            hint = RERECORD_HINT if _package(screen) is not None else HELPER_HINT
            changed = screen if fresh and len(found) != 1 and hint == RERECORD_HINT else None
            if not fresh:
                what, hint = "cannot be looked for: the phone sends no new screen", SLOW_HINT
            elif len(found) == 1:
                what, hint = "stays greyed out", SLOW_HINT
            else:
                what = "is not on screen" if not found else f"is on screen {len(found)} times"
        steps = self.recipe.macro.steps
        launch = steps[index - 1] if index else None
        resumed = launch is not None and launch.tool == "android_launch_app"
        if hint == RERECORD_HINT and resumed and launch and not launch.arguments.get("first_page"):
            hint = RESUMED_HINT
        raise _StepFailed(f"step {index}: {anchor.describe()} {what}", hint, changed)

    def confirm_flipped(self, index: int, anchor: Anchor, wanted: str) -> Optional[_Element]:
        """Watch a switch that already shows *wanted* before its tap is left out.

        Returns ``None`` when it held on the recorded page, or the element when it went back
        and needs the tap after all. A switch shows what is running now, not what is set:
        while Android restarts a service it reads "off" and then goes on by itself. On an
        overloaded phone that takes too long to watch, and the run stops instead.
        """
        page = _fill(anchor.page, self.values)
        began, held = _now(), 0
        while True:
            time.sleep(_RETRY_SECONDS)
            screen = self.look()
            elements = _elements(screen)
            found = anchor.matches(elements, self.values)
            if _is_stale(screen):
                doubt = "the phone sends no new screen"
            elif len(found) != 1:
                doubt = "it left the screen"
            elif page and not any(_is_page(element, page) for element in elements):
                doubt = f"the page {page!r} is not open"
            elif found[0].switching:
                doubt = "it is greyed out"
            elif found[0].state != wanted:
                return found[0]
            else:
                doubt = ""
            held = 0 if doubt else held + 1
            doubt = doubt or self.overload
            hold = max(_HOLD_FACTOR * min(self.slowest, _OVERLOAD_SECONDS), _HOLD_MIN_SECONDS)
            watched = _now() - began
            if not doubt and held >= 2 and watched >= hold:
                return None
            if doubt and watched >= 2 * hold:
                raise _StepFailed(
                    f"step {index}: {anchor.describe()} already shows {wanted!r}, "
                    f"but that could not be confirmed: {doubt}",
                    SLOW_HINT,
                )

    def step(self, index: int, step: MacroStep, want_screen: bool) -> None:
        arguments = {key: value for key, value in step.arguments.items() if key != "confirmed"}
        anchor = self.recipe.anchors.get(index)
        entry: Dict[str, Any] = {"phase": "step", "index": index, "tool": step.tool}
        if anchor is not None:
            element = self.locate(index, anchor)
            # Tapping a switch that is already flipped would undo what the recording did.
            flipped = None
            if anchor.state and element.state and step.tool == "android_tap_element":
                flipped = element.state if element.state != anchor.state else None
            if flipped:
                back = self.confirm_flipped(index, anchor, flipped)
                element, flipped = back or element, None if back else flipped
            arguments["x"], arguments["y"] = element.x, element.y
            entry["element"] = anchor.describe()
            if flipped:
                entry.update(arguments=arguments, skipped=f"already {flipped}")
                self.audit.append(entry)
                self.screen = None  # the end is judged on new reads, not on the one used here
                return
        if want_screen and step.tool in STATE_CHANGING_TOOLS:
            arguments["include_screen"] = True
        entry["arguments"] = _audit_arguments(step.tool, arguments)
        self.audit.append(entry)
        self.screen = None
        self.tool_calls += 1
        try:
            result = self.timed(lambda: self.client.call_tool(step.tool, arguments))
        except DroidPathError as error:
            entry["error"] = str(error)
            raise _StepFailed(f"step {index} {step.tool} raised: {error}") from error
        self.steps_run += 1
        entry["is_error"] = result.is_error
        entry["status"] = result.status
        if result.status in HAZARD_STATUSES:
            raise _Halt(f"step {index} {step.tool} returned {result.status}")
        if result.is_error:
            typed = arguments.get("text") if step.tool == "android_type_text" else None
            detail = _failure_text(result.text, typed)
            raise _StepFailed(
                f"step {index} {step.tool} returned isError" + (f": {detail}" if detail else ""),
                _failure_hint(result.text),
            )
        if result.status in FAILURE_STATUSES:
            wanted = self.recipe.macro.steps[index].arguments.get("target")
            screen = None
            if (
                step.tool == "android_explore_and_click"
                and result.status in ("needs_selection", "target_not_found")
                and ">" not in str(wanted)  # a path of several taps
            ):
                shown = self.look()
                screen = shown if _package(shown) is not None and not self.stale else None
            raise _StepFailed(
                f"step {index} {step.tool} returned status {result.status}"
                + (f" for {wanted!r}" if wanted else ""),
                RERECORD_HINT,
                screen,
            )
        head = str(result.text).partition("\nscreen:\n")[0]
        if not _UNSETTLED_RESULT_RE.search(head):
            self.screen = _screen_in_result(result.text)
        if step.tool not in _LONG_TOOLS and '"still_changing":true' not in head:
            self.slowest = max(self.slowest, self.took)

    def repaired(
        self, index: int, error: _StepFailed, repair: Callable[[RepairRequest], Repair]
    ) -> MacroStep:
        """Ask for another element and point the step at it, or raise *error* again.

        Only the element changes. The step then runs like any other: the element is looked
        up on a new screen and the server's gate judges the tap.
        """
        if error.screen is None:
            raise error
        answer = repair(RepairRequest(self.recipe, index, str(error), error.screen, self.values))
        entry = {"phase": "repair", "index": index, "reason": str(error), "note": answer.note}
        self.audit.append(entry)
        self.notes.append(f"repair of step {index}: {answer.note}")
        if answer.anchor is None:
            raise error
        steps = list(self.recipe.macro.steps)
        old = steps[index]
        tool = old.tool if old.tool in _POINT_TOOLS else "android_tap_element"
        kept = old.arguments if old.tool in _POINT_TOOLS else {}
        steps[index] = replace(old, tool=tool, arguments={**kept, "x": answer.x, "y": answer.y})
        self.recipe = replace(
            self.recipe,
            macro=replace(self.recipe.macro, steps=tuple(steps)),
            anchors={**self.recipe.anchors, index: answer.anchor},
        ).validate()
        self.repaired_steps.append(index)
        self.screen = None  # the answer took time; look again
        return self.recipe.macro.plan(self.values)[index]

    def checks(self) -> Tuple[CheckOutcome, ...]:
        """The checks on the screen and, once all of them hold, on the stored settings."""
        outcomes = self.screen_checks()
        if not all(outcome.passed for outcome in outcomes):
            return outcomes
        judged = []
        for outcome in outcomes:
            setting = outcome.check.setting
            doubt = self.setting_doubt(setting) if setting is not None else ""
            self.doubt = self.doubt or doubt
            judged.append(replace(outcome, passed=not doubt))
        return tuple(judged)

    def setting_doubt(self, wanted: SettingCheck) -> str:
        """Why the stored setting contradicts the screen, or an empty text.

        A server or a phone that cannot tell leaves the screen checks as they are, with a
        note. A read that fails is not taken for a yes.
        """
        doubt = ""
        for attempt in range(_ATTEMPTS):
            if attempt:
                time.sleep(_RETRY_SECONDS)
            arguments = {"key": wanted.key}
            entry: Dict[str, Any] = {
                "phase": "check_setting",
                "tool": "android_get_setting",
                "arguments": arguments,
            }
            self.audit.append(entry)
            self.tool_calls += 1
            try:
                result = self.client.call_tool("android_get_setting", arguments)
            except DroidPathError as error:
                entry["error"] = str(error)
                doubt = f"the stored setting {wanted.key} could not be read"
                continue
            entry["is_error"], entry["status"] = result.is_error, result.status
            if result.status in HAZARD_STATUSES:
                raise _Halt(f"reading a setting returned {result.status}")
            text, data = str(result.text), result.data
            missing = ""
            if result.is_error and text.startswith("Unknown tool"):
                missing = "this server is older and has no android_get_setting"
            elif result.is_error and "needs a local adb connection" in text:
                missing = "the server has no adb connection (relay mode)"
            elif result.is_error or not isinstance(data, dict) or data.get("key") != wanted.key:
                doubt = f"the stored setting {wanted.key} could not be read"
                continue
            elif data.get("value") is None:
                missing = "the phone does not store it"
            if missing:
                entry["skipped"] = missing
                note = f"stored setting {wanted.key} not checked: {missing}"
                if note not in self.notes:
                    self.notes.append(note)
                return ""
            entry["value"] = data["value"]
            if data.get("on") is (wanted.expected == "on"):
                return ""
            doubt = f"the stored setting {wanted.key} is {data['value']}, not {wanted.expected}"
        return doubt

    def screen_checks(self) -> Tuple[CheckOutcome, ...]:
        """Evaluate the postconditions, giving a slow screen time to catch up.

        They pass when all of them hold on two fresh reads in a row. At least the second is
        read for this purpose, so a screen that a step was decided on never proves the end.
        The state of a switch needs more on a slow phone, see :meth:`confirm_flipped`: "off"
        can come from a service that is restarting and not from the tap.
        """
        self.doubt = ""
        wanted = self.recipe.postconditions
        if not wanted:
            return ()

        def judge(screen: str) -> Tuple[CheckOutcome, ...]:
            fresh = not _is_stale(screen)
            return tuple(
                CheckOutcome(
                    check,
                    fresh
                    and evaluate_check(check, screen, self.values)
                    and not _switching(check, screen, self.values),
                )
                for check in wanted
            )

        outcomes: Tuple[CheckOutcome, ...] = ()
        held = False
        for screen, _ in self.looks():
            outcomes = judge(screen)
            passed = all(outcome.passed for outcome in outcomes)
            if passed and held:
                break
            held = passed
        else:
            if held:  # the last look was the first good one
                time.sleep(_RETRY_SECONDS)
                outcomes = judge(self.look())
        switches = any(check.kind == "element_state" for check in wanted)
        if switches and all(outcome.passed for outcome in outcomes):
            return self.watch_end(judge, outcomes)
        return outcomes

    def watch_end(
        self,
        judge: Callable[[str], Tuple[CheckOutcome, ...]],
        outcomes: Tuple[CheckOutcome, ...],
    ) -> Tuple[CheckOutcome, ...]:
        """Accept the end state of a switch only if a slow phone keeps showing it."""
        began = _now()
        while not self.overload and self.slowest > _SLOW_SECONDS:
            if _now() - began >= _HOLD_FACTOR * self.slowest and not self.stale:
                return outcomes
            if _now() - began >= 2 * _HOLD_FACTOR * self.slowest:
                break  # nothing but old screens
            time.sleep(_RETRY_SECONDS)
            screen = self.look()
            if not self.stale:
                outcomes = judge(screen)
                if not all(outcome.passed for outcome in outcomes):
                    self.doubt = "it did not last"
                    return outcomes
        self.doubt = self.overload
        if not self.doubt and not self.stale:
            return outcomes
        return tuple(
            replace(outcome, passed=outcome.check.kind != "element_state") for outcome in outcomes
        )

    def clean_up(self, action: str) -> Optional[str]:
        """Press one key after a failure. The original failure stays the result."""
        if action == "none":
            return None
        arguments = {"keycode": action.upper()}
        entry = {"phase": "cleanup", "tool": "android_keyevent", "arguments": arguments}
        self.audit.append(entry)
        self.tool_calls += 1
        try:
            result = self.client.call_tool("android_keyevent", arguments)
        except DroidPathError as error:
            entry["error"] = str(error)
            return None
        return None if result.is_error or result.status in STOP_STATUSES else action


def run_recipe(
    client: Any,
    recipe: Recipe,
    values: Optional[Mapping[str, Any]] = None,
    fallback: Optional[Callable[[str, str], Any]] = None,
    *,
    allow_unverified: bool = False,
    read_screen: Optional[Callable[[Any], str]] = None,
    on_failure: str = "none",
    repair: Optional[Callable[[RepairRequest], Repair]] = None,
) -> RecipeResult:
    """Replay *recipe* through ``client.call_tool`` with no model.

    The replay stops at the first step that fails; no later step is sent.
    ``fallback(goal, screen)`` is called at most once, only after a step error,
    a drift status or a failed postcondition, never after a hazard stop. Its
    return value is ignored: success is decided by re-running the postconditions
    (or, for an unverified recipe, is False after a failed step).

    ``on_failure`` is ``"none"``, ``"back"`` or ``"home"``: the key to press once
    when the run has failed. It leaves the screen, it does not undo finished
    steps. After a hazard or secure-screen stop nothing is pressed, because the
    screen is waiting for a person.

    ``repair`` is asked at most once per step, and only when the element of the step is
    missing or ambiguous on a fresh screen. It names another element there; the step, the
    gate and the postconditions work as before. A recipe without postconditions is refused,
    because nothing could tell a good repair from a bad one.
    """
    recipe.validate()
    if repair is not None and recipe.unverified:
        raise RecipeError("repair needs a recipe with a postcondition")
    if on_failure not in CLEANUP_ACTIONS:
        raise RecipeError(f"on_failure must be one of {', '.join(CLEANUP_ACTIONS)}")
    if recipe.unverified and not allow_unverified:
        raise RecipeError(
            f"recipe {recipe.name!r} has no postcondition and is unverified; "
            "add one or pass allow_unverified=True"
        )
    try:
        resolved = recipe.macro.resolve_parameters(values)
        planned = recipe.macro.plan(resolved)
    except MacroValidationError as error:
        raise RecipeError(str(error)) from error
    replay = _Replay(client, recipe, resolved, read_screen)
    checks: Tuple[CheckOutcome, ...] = ()
    failed_step: Optional[int] = None
    hint: Optional[str] = None
    used_fallback = False

    def result(reason: Optional[str], halted: bool = False) -> RecipeResult:
        success = reason is None
        cleanup = None if success or halted else replay.clean_up(on_failure)
        return RecipeResult(
            success=success,
            verified=success and recipe.verified,
            steps_run=replay.steps_run,
            used_fallback=used_fallback,
            checks=checks,
            audit=tuple(replay.audit),
            stopped_reason=reason,
            halted=halted,
            failed_step=failed_step,
            hint=None if success or halted else hint,
            cleanup=cleanup,
            tool_calls=replay.tool_calls,
            slowest_call_seconds=round(replay.slowest, 2),
            notes=tuple(replay.notes),
            repaired_steps=tuple(replay.repaired_steps),
            repaired_recipe=(
                replay.recipe if success and replay.repaired_steps and not used_fallback else None
            ),
        )

    index = 0
    try:
        try:
            for index, step in enumerate(planned):
                # The next step looks for its element, or the checks read the end.
                want_screen = index + 1 in recipe.anchors or (
                    index + 1 == len(planned) and recipe.verified and read_screen is None
                )
                try:
                    replay.step(index, step, want_screen)
                except _StepFailed as error:
                    if repair is None:
                        raise
                    replay.step(index, replay.repaired(index, error, repair), want_screen)
            index = -1
            checks = replay.checks()
            if all(outcome.passed for outcome in checks):
                return result(None)
            failure = "postcondition failed: " + ", ".join(
                f"{o.check.kind} {o.check.value!r}" for o in checks if not o.passed
            )
            doubt = "the phone sends no new screen" if replay.stale else replay.doubt
            failure += f" ({doubt})" if doubt else ""
            hint = SLOW_HINT if doubt else RERECORD_HINT
        except _StepFailed as error:
            failure, hint, failed_step = str(error), error.hint, index
        if fallback is None:
            return result(failure)
        replay.screen = None
        screen = replay.look()
        replay.audit.append({"phase": "fallback", "goal": recipe.goal, "reason": failure})
        used_fallback = True
        fallback(recipe.goal, screen)
        checks = replay.checks()
        ok = bool(checks) and all(outcome.passed for outcome in checks)
        return result(None if ok else f"fallback did not satisfy checks ({failure})")
    except _Halt as error:
        failed_step = index if index >= 0 else None
        return result(str(error), halted=True)
