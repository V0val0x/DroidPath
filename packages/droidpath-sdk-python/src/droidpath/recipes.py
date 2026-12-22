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

This is a prototype: it has not been validated on a real device, and it lowers
the cost of repeats, not the first-run success rate.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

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
        "android_graph_stats",
        "android_list_devices",
    }
)
#: Statuses that end a replay at once, with no fallback.
HAZARD_STATUSES = frozenset({"requires_confirmation", "secure_screen_active"})
#: Non-hazard statuses that mean a step did not reach its goal (drift).
FAILURE_STATUSES = STOP_STATUSES - HAZARD_STATUSES

CHECK_KINDS = ("label_present", "label_absent", "text_contains")
_STATUS_RE = re.compile(r'"status"\s*:\s*"([a-z_]+)"')
_LABEL_KEYS = ("text", "label", "content_desc", "contentDescription", "desc", "name")
_REDACTED = "***"


class RecipeError(DroidPathError):
    """A recipe cannot be compiled, loaded, or run."""


@dataclass(frozen=True)
class Postcondition:
    """One declarative check on the final screen text.

    ``value`` may contain ``${name}`` placeholders filled from the run values.
    """

    kind: str
    value: str

    def validate(self) -> None:
        if self.kind not in CHECK_KINDS:
            raise RecipeError(f"unknown postcondition kind {self.kind!r}; use one of {CHECK_KINDS}")
        if not isinstance(self.value, str) or not self.value.strip():
            raise RecipeError("postcondition value must be a non-empty string")

    def to_dict(self) -> Dict[str, str]:
        return {"kind": self.kind, "value": self.value}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> Postcondition:
        kind, value = payload.get("kind"), payload.get("value")
        if not isinstance(kind, str) or not isinstance(value, str):
            raise RecipeError("postcondition needs string 'kind' and 'value'")
        check = cls(kind=kind, value=value)
        check.validate()
        return check


def label_present(label: str) -> Postcondition:
    return Postcondition("label_present", label)


def label_absent(label: str) -> Postcondition:
    return Postcondition("label_absent", label)


def text_contains(text: str) -> Postcondition:
    return Postcondition("text_contains", text)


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


def evaluate_check(check: Postcondition, screen: str, values: Mapping[str, Any]) -> bool:
    """Evaluate one postcondition on screen text (case-insensitive)."""
    wanted = _fill(check.value, values).casefold()
    if check.kind == "text_contains":
        return wanted in screen.casefold()
    labels = [label.casefold() for label in _screen_labels(screen)]
    # Compact text lines carry state suffixes, so a line may merely contain the label.
    try:
        json.loads(screen)
        hit = wanted in labels
    except ValueError:
        hit = any(wanted == label or wanted in label for label in labels)
    return hit if check.kind == "label_present" else not hit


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
            if step.tool not in STATE_CHANGING_TOOLS:
                raise RecipeError(f"step {step.tool!r} is not a state-changing tool")
        for check in self.postconditions:
            check.validate()
            for name in re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", check.value):
                if name not in declared:
                    raise RecipeError(f"postcondition uses undeclared parameter {name!r}")
        return self

    def with_postconditions(self, checks: Sequence[Postcondition]) -> Recipe:
        return Recipe(
            name=self.name,
            goal=self.goal,
            macro=self.macro,
            postconditions=tuple(checks),
            schema_version=self.schema_version,
            metadata=dict(self.metadata),
        ).validate()

    def to_dict(self) -> Dict[str, Any]:
        self.validate()
        return {
            "recipe_schema_version": self.schema_version,
            "name": self.name,
            "goal": self.goal,
            "verified": self.verified,
            "postconditions": [check.to_dict() for check in self.postconditions],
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
        return cls(
            name=str(payload.get("name", "")),
            goal=str(payload.get("goal", "")),
            macro=macro,
            postconditions=tuple(Postcondition.from_dict(item) for item in checks),
            schema_version=version,
            metadata=dict(metadata) if isinstance(metadata, dict) else {},
        ).validate()

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n"

    @classmethod
    def from_json(cls, raw: str) -> Recipe:
        try:
            payload = json.loads(raw)
        except ValueError as error:
            raise RecipeError(f"recipe document is not valid JSON: {error}") from error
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


def _trace_status(preview: Any) -> Optional[str]:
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
        return None
    if isinstance(payload, dict) and isinstance(payload.get("status"), str):
        return str(payload["status"])
    return None


def _parameterize(value: Any, literals: Mapping[str, Any]) -> Any:
    if isinstance(value, str):
        for name, literal in literals.items():
            if isinstance(literal, str) and literal:
                if value == literal:
                    return "${" + name + "}"
                if literal != _REDACTED and literal in value:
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
        return value == _REDACTED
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
) -> Recipe:
    """Compile a successful JSONL trace into a :class:`Recipe`.

    ``parameters`` maps a parameter name to the literal value seen in the trace;
    every occurrence of that literal in step arguments becomes ``${name}``.
    Typed text is redacted to ``"***"`` in traces, so a ``type_text`` step must
    be covered by a parameter whose literal is ``"***"``.

    Raises :class:`RecipeError` if the trace contains an unconfirmed stop
    (``requires_confirmation`` / ``secure_screen_active``), a ``confirmed``
    argument, an unknown tool, or a redacted value no parameter covers.
    """
    events = _read_trace(path)
    literals = dict(parameters or {})
    steps: List[MacroStep] = []
    for event in events:
        tool = str(event["tool"])
        raw_arguments = event.get("arguments")
        arguments: Dict[str, Any] = dict(raw_arguments) if isinstance(raw_arguments, dict) else {}
        status = _trace_status(event.get("result_preview"))
        seq = event.get("seq", "?")
        if status in HAZARD_STATUSES:
            raise RecipeError(
                f"trace step {seq} ({tool}) stopped with {status}; "
                "a hazardous or secure-screen step is never compiled into a recipe"
            )
        if "confirmed" in arguments:
            raise RecipeError(
                f"trace step {seq} ({tool}) was sent with 'confirmed'; "
                "approved steps are never replayed silently"
            )
        if tool in READ_TOOLS:
            continue
        if tool not in STATE_CHANGING_TOOLS:
            raise RecipeError(f"trace step {seq} uses unknown tool {tool!r}; refusing to guess")
        if event.get("is_error") is True or status in FAILURE_STATUSES:
            continue
        cleaned = {
            key: value for key, value in arguments.items() if key not in ("device_serial", "serial")
        }
        cleaned = {key: _parameterize(value, literals) for key, value in cleaned.items()}
        if _has_redacted(cleaned):
            raise RecipeError(
                f"trace step {seq} ({tool}) has a redacted value; "
                'pass parameters={"name": "***"} to make it a parameter'
            )
        steps.append(MacroStep(tool=tool, arguments=cleaned))
    if not steps:
        raise RecipeError("trace has no successful state-changing steps")
    declared = tuple(
        MacroParameter(
            name=param,
            example=None if literal == _REDACTED else literal,
            description="value to substitute at replay time",
        )
        for param, literal in literals.items()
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
        postconditions=tuple(postconditions),
        metadata={"source_trace": Path(path).name, "kept_steps": len(steps)},
    ).validate()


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


def _audit_arguments(tool: str, arguments: Mapping[str, Any]) -> Dict[str, Any]:
    shown = dict(arguments)
    if tool == "android_type_text" and "text" in shown:
        shown["text"] = _REDACTED
    return shown


def _default_read_screen(client: Any) -> str:
    result = client.call_tool("android_get_ui_tree", {})
    return str(result.text)


def run_recipe(
    client: Any,
    recipe: Recipe,
    values: Optional[Mapping[str, Any]] = None,
    fallback: Optional[Callable[[str, str], Any]] = None,
    *,
    allow_unverified: bool = False,
    read_screen: Optional[Callable[[Any], str]] = None,
) -> RecipeResult:
    """Replay *recipe* through ``client.call_tool`` with no model.

    ``fallback(goal, screen)`` is called at most once, only after a step error,
    a drift status or a failed postcondition, never after a hazard stop. Its
    return value is ignored: success is decided by re-running the postconditions
    (or, for an unverified recipe, is False after a failed step).
    """
    recipe.validate()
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
    reader = read_screen or _default_read_screen
    audit: List[Dict[str, Any]] = []
    steps_run = 0
    failure: Optional[str] = None

    def screen_text() -> str:
        audit.append({"phase": "read_screen", "tool": "android_get_ui_tree", "arguments": {}})
        try:
            return reader(client)
        except DroidPathError as error:
            audit[-1]["error"] = str(error)
            return ""

    def finish(
        success: bool, used: bool, checks: Tuple[CheckOutcome, ...], reason: Optional[str]
    ) -> RecipeResult:
        return RecipeResult(
            success=success,
            verified=recipe.verified and success and all(c.passed for c in checks),
            steps_run=steps_run,
            used_fallback=used,
            checks=checks,
            audit=tuple(audit),
            stopped_reason=reason,
        )

    for index, step in enumerate(planned):
        arguments = {key: value for key, value in step.arguments.items() if key != "confirmed"}
        entry: Dict[str, Any] = {
            "phase": "step",
            "index": index,
            "tool": step.tool,
            "arguments": _audit_arguments(step.tool, arguments),
        }
        audit.append(entry)
        try:
            result = client.call_tool(step.tool, arguments)
        except DroidPathError as error:
            entry["error"] = str(error)
            failure = f"step {index} {step.tool} raised: {error}"
            break
        steps_run += 1
        entry["is_error"] = result.is_error
        entry["status"] = result.status
        if result.status in HAZARD_STATUSES:
            halted = RecipeResult(
                success=False,
                verified=False,
                steps_run=steps_run,
                used_fallback=False,
                checks=(),
                audit=tuple(audit),
                stopped_reason=f"step {index} {step.tool} returned {result.status}",
                halted=True,
            )
            return halted
        if result.is_error:
            failure = f"step {index} {step.tool} returned isError"
            break
        if result.status in FAILURE_STATUSES:
            failure = f"step {index} {step.tool} returned status {result.status}"
            break

    def run_checks() -> Tuple[CheckOutcome, ...]:
        if not recipe.postconditions:
            return ()
        screen = screen_text()
        return tuple(
            CheckOutcome(check, evaluate_check(check, screen, resolved))
            for check in recipe.postconditions
        )

    checks: Tuple[CheckOutcome, ...] = ()
    if failure is None:
        checks = run_checks()
        if all(outcome.passed for outcome in checks):
            return finish(True, False, checks, None)
        failure = "postcondition failed: " + ", ".join(
            f"{o.check.kind} {o.check.value!r}" for o in checks if not o.passed
        )
    if fallback is None:
        return finish(False, False, checks, failure)

    screen = screen_text()
    audit.append({"phase": "fallback", "goal": recipe.goal, "reason": failure})
    fallback(recipe.goal, screen)
    after = run_checks()
    ok = bool(after) and all(outcome.passed for outcome in after)
    return finish(ok, True, after, None if ok else f"fallback did not satisfy checks ({failure})")
