"""Portable, parameterized Android macros recorded and replayed through the SDK.

A macro is a versioned JSON document: an ordered list of DroidPath tool calls
with ``${parameter}`` placeholders. Macros are transport-agnostic - the same
document runs over stdio, HTTP, or the cloud relay - and never auto-confirm
hazardous actions.

    with client.recording("open_night_light") as recording:
        client.navigate_to_node("Night Light", auto_explore=True)
    macro = recording.finish()
    client.run_macro(macro)

The schema intentionally lives in the SDK, not the MCP server, so no wire
protocol change is required: WP2.2 transports macros as ordinary tool calls.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .errors import DroidPathError
from .models import ToolResult

MACRO_SCHEMA_VERSION = 1
DEFAULT_MACRO_DIR = Path.home() / ".droidpath" / "macros"

KNOWN_TOOLS: Tuple[str, ...] = (
    "android_navigate_to_node",
    "android_explore_and_click",
    "android_get_ui_tree",
    "android_graph_stats",
    "android_list_devices",
    "android_tap_element",
    "android_swipe",
    "android_type_text",
    "android_keyevent",
    "android_launch_app",
    "android_wait_for",
    "android_set_slider",
    "android_long_press",
    "android_open_url",
    "android_get_screen_info",
    "android_get_setting",
)

#: Statuses that mean the step did not achieve its goal and a macro must stop.
STOP_STATUSES = frozenset(
    {
        "requires_confirmation",
        "secure_screen_active",
        "needs_selection",
        # android_explore_and_click found the label or the screen but sent no tap.
        "not_tapped",
        "no_route",
        "target_not_found",
        "path_deviation",
        # A saved route reached a step that typed text; the text is not saved.
        "needs_text",
        "element_not_found",
        # android_wait_for: the expected label never came (or never left).
        "timeout",
    }
)

_PLACEHOLDER = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_PARAMETER_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DEVICE_SPECIFIC_ARGUMENTS = frozenset({"device_serial", "serial"})


class MacroError(DroidPathError):
    """Base class for macro model, recording, and storage failures."""


class MacroValidationError(MacroError):
    """A macro document is malformed, unsupported, or missing parameters."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return cleaned or "macro"


@dataclass(frozen=True)
class MacroParameter:
    """One declared ``${name}`` placeholder."""

    name: str
    description: str = ""
    required: bool = True
    default: Any = None
    example: Any = None

    def validate(self) -> None:
        if not _PARAMETER_NAME.match(self.name):
            raise MacroValidationError(
                f"parameter name {self.name!r} must be an identifier (letters, digits, _)"
            )
        if self.required and self.default is not None:
            raise MacroValidationError(
                f"parameter {self.name!r} is required and must not declare a default"
            )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "required": self.required,
            "default": self.default,
            "example": self.example,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> MacroParameter:
        name = payload.get("name")
        if not isinstance(name, str) or not name:
            raise MacroValidationError("macro parameter is missing a string name")
        required = payload.get("required", True)
        if not isinstance(required, bool):
            raise MacroValidationError(f"parameter {name!r} 'required' must be a boolean")
        description = payload.get("description", "")
        return cls(
            name=name,
            description=description if isinstance(description, str) else "",
            required=required,
            default=payload.get("default"),
            example=payload.get("example"),
        )


@dataclass(frozen=True)
class MacroStep:
    """One DroidPath tool call inside a macro."""

    tool: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    note: str = ""

    def validate(self, index: int) -> None:
        if not self.tool.strip():
            raise MacroValidationError(f"step {index} has an empty tool name")
        if not isinstance(self.arguments, dict):
            raise MacroValidationError(f"step {index} arguments must be an object")
        try:
            json.dumps(self.arguments)
        except (TypeError, ValueError) as error:
            raise MacroValidationError(
                f"step {index} arguments are not JSON-serializable: {error}"
            ) from error

    def to_dict(self) -> Dict[str, Any]:
        return {"tool": self.tool, "arguments": dict(self.arguments), "note": self.note}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> MacroStep:
        tool = payload.get("tool")
        if not isinstance(tool, str) or not tool:
            raise MacroValidationError("macro step is missing a string tool name")
        arguments = payload.get("arguments", {})
        if not isinstance(arguments, dict):
            raise MacroValidationError(f"step {tool!r} arguments must be an object")
        note = payload.get("note", "")
        return cls(tool=tool, arguments=dict(arguments), note=note if isinstance(note, str) else "")


@dataclass(frozen=True)
class Macro:
    """A portable, parameterized sequence of DroidPath tool calls."""

    name: str
    steps: Tuple[MacroStep, ...]
    schema_version: int = MACRO_SCHEMA_VERSION
    macro_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    description: str = ""
    parameters: Tuple[MacroParameter, ...] = ()
    tags: Tuple[str, ...] = ()
    created_at: str = field(default_factory=_utc_now)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def validate(self) -> Macro:
        if self.schema_version != MACRO_SCHEMA_VERSION:
            raise MacroValidationError(
                f"unsupported macro schema_version {self.schema_version}; "
                f"this SDK supports {MACRO_SCHEMA_VERSION}"
            )
        if not self.name.strip():
            raise MacroValidationError("macro name must not be empty")
        if len(self.name) > 128:
            raise MacroValidationError("macro name must be at most 128 characters")
        if not self.steps:
            raise MacroValidationError("macro must contain at least one step")
        if not self.macro_id.strip():
            raise MacroValidationError("macro id must not be empty")
        seen = set()
        for parameter in self.parameters:
            parameter.validate()
            if parameter.name in seen:
                raise MacroValidationError(f"duplicate macro parameter {parameter.name!r}")
            seen.add(parameter.name)
        for index, step in enumerate(self.steps):
            step.validate(index)
        try:
            json.dumps(self.metadata)
        except (TypeError, ValueError) as error:
            raise MacroValidationError(
                f"macro metadata is not JSON-serializable: {error}"
            ) from error
        declared = {parameter.name for parameter in self.parameters}
        for step in self.steps:
            for placeholder in _placeholders(step.arguments):
                if placeholder not in declared:
                    raise MacroValidationError(
                        f"step {step.tool!r} references undeclared parameter {placeholder!r}"
                    )
        return self

    def to_dict(self) -> Dict[str, Any]:
        self.validate()
        return {
            "schema_version": self.schema_version,
            "id": self.macro_id,
            "name": self.name,
            "description": self.description,
            "created_at": self.created_at,
            "parameters": [parameter.to_dict() for parameter in self.parameters],
            "tags": list(self.tags),
            "steps": [step.to_dict() for step in self.steps],
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> Macro:
        if not isinstance(payload, Mapping):
            raise MacroValidationError("macro document must be a JSON object")
        raw_version = payload.get("schema_version", MACRO_SCHEMA_VERSION)
        if not isinstance(raw_version, int) or isinstance(raw_version, bool):
            raise MacroValidationError("schema_version must be an integer")
        if raw_version != MACRO_SCHEMA_VERSION:
            raise MacroValidationError(
                f"unsupported macro schema_version {raw_version}; "
                f"this SDK supports {MACRO_SCHEMA_VERSION}"
            )
        name = payload.get("name")
        if not isinstance(name, str) or not name:
            raise MacroValidationError("macro document is missing a string name")
        raw_steps = payload.get("steps")
        if not isinstance(raw_steps, list):
            raise MacroValidationError("macro document is missing a steps array")
        raw_parameters = payload.get("parameters", [])
        if not isinstance(raw_parameters, list):
            raise MacroValidationError("macro parameters must be an array")
        raw_tags = payload.get("tags", [])
        metadata = payload.get("metadata", {})
        macro = cls(
            schema_version=raw_version,
            macro_id=str(payload.get("id") or uuid.uuid4()),
            name=name,
            description=str(payload.get("description", "")),
            created_at=str(payload.get("created_at") or _utc_now()),
            parameters=tuple(
                MacroParameter.from_dict(item)
                for item in raw_parameters
                if isinstance(item, Mapping)
            ),
            tags=tuple(str(tag) for tag in raw_tags) if isinstance(raw_tags, list) else (),
            steps=tuple(
                MacroStep.from_dict(item) for item in raw_steps if isinstance(item, Mapping)
            ),
            metadata=dict(metadata) if isinstance(metadata, dict) else {},
        )
        return macro.validate()

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n"

    @classmethod
    def from_json(cls, raw: str) -> Macro:
        try:
            payload = json.loads(raw)
        except ValueError as error:
            raise MacroValidationError(f"macro document is not valid JSON: {error}") from error
        return cls.from_dict(payload)

    def save(self, path: Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(self.to_json(), encoding="utf-8")
        temporary.replace(target)
        return target

    @classmethod
    def load(cls, path: Path) -> Macro:
        return cls.from_json(Path(path).read_text(encoding="utf-8"))

    def with_parameters(self, parameters: Iterable[MacroParameter]) -> Macro:
        return replace(self, parameters=tuple(parameters))

    def resolve_parameters(self, values: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        """Merge caller values over declared defaults and validate required ones."""
        provided = dict(values or {})
        resolved: Dict[str, Any] = {}
        declared = {parameter.name: parameter for parameter in self.parameters}
        unknown = set(provided) - set(declared)
        if unknown:
            raise MacroValidationError(f"unknown macro parameters: {', '.join(sorted(unknown))}")
        for parameter in self.parameters:
            if parameter.name in provided:
                resolved[parameter.name] = provided[parameter.name]
            elif parameter.default is not None:
                resolved[parameter.name] = parameter.default
            elif parameter.required:
                raise MacroValidationError(f"missing required macro parameter {parameter.name!r}")
        return resolved

    def plan(self, values: Optional[Mapping[str, Any]] = None) -> List[MacroStep]:
        """Return the concrete steps for these parameter values."""
        resolved = self.resolve_parameters(values)
        return [
            MacroStep(
                tool=step.tool,
                arguments=_substitute(step.arguments, resolved),
                note=step.note,
            )
            for step in self.steps
        ]


def _placeholders(value: Any) -> List[str]:
    found: List[str] = []
    if isinstance(value, str):
        found.extend(_PLACEHOLDER.findall(value))
    elif isinstance(value, dict):
        for item in value.values():
            found.extend(_placeholders(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_placeholders(item))
    return found


def typed_parameters(macro: Macro) -> Tuple[str, ...]:
    """Names of the parameters that *macro* types into a field."""
    names: List[str] = []
    for step in macro.steps:
        if step.tool == "android_type_text":
            names.extend(_placeholders(step.arguments.get("text")))
    return tuple(dict.fromkeys(names))


def _substitute(value: Any, parameters: Mapping[str, Any]) -> Any:
    if isinstance(value, str):
        exact = _PLACEHOLDER.fullmatch(value)
        if exact is not None:
            name = exact.group(1)
            if name not in parameters:
                raise MacroValidationError(f"missing macro parameter {name!r}")
            return parameters[name]

        def replace(match: re.Match[str]) -> str:
            name = match.group(1)
            if name not in parameters:
                raise MacroValidationError(f"missing macro parameter {name!r}")
            return str(parameters[name])

        return _PLACEHOLDER.sub(replace, value)
    if isinstance(value, dict):
        return {key: _substitute(item, parameters) for key, item in value.items()}
    if isinstance(value, list):
        return [_substitute(item, parameters) for item in value]
    return value


class MacroRecorder:
    """Attach to a client and capture successful tool calls into a macro.

    Use :meth:`DroidPathClient.recording` rather than constructing this
    directly. Only calls that return a non-error, non-blocked result are kept;
    the rest are available in :attr:`skipped` for diagnostics.

    Typed text is not stored: every ``android_type_text`` step gets a required
    parameter ``text_1``, ``text_2``, ... that the replay has to fill.
    :attr:`typed_text` holds the recorded values, in memory only, for an
    immediate ``client.run_macro(macro, recording.typed_text)``.
    """

    def __init__(
        self,
        client: Any,
        name: str,
        *,
        description: str = "",
        parameters: Sequence[MacroParameter] = (),
        tags: Sequence[str] = (),
        include_device_serial: bool = False,
    ) -> None:
        if not name.strip():
            raise MacroValidationError("macro name must not be empty")
        self._client = client
        self._name = name
        self._description = description
        self._parameters = tuple(parameters)
        self._tags = tuple(tags)
        self._include_device_serial = include_device_serial
        self._steps: List[MacroStep] = []
        self._skipped: List[Tuple[str, str]] = []
        self._typed: Dict[str, str] = {}
        self._previous: Any = None
        self._active = False
        self._finished = False

    @property
    def steps(self) -> List[MacroStep]:
        return list(self._steps)

    @property
    def skipped(self) -> List[Tuple[str, str]]:
        return list(self._skipped)

    @property
    def typed_text(self) -> Dict[str, str]:
        """What was typed, by parameter name. Never saved with the macro."""
        return dict(self._typed)

    def _typed_parameter(self, text: str) -> str:
        declared = {parameter.name for parameter in self._parameters} | set(self._typed)
        number = len(self._typed) + 1
        while f"text_{number}" in declared:
            number += 1
        self._typed[f"text_{number}"] = text
        return "${" + f"text_{number}" + "}"

    def __enter__(self) -> MacroRecorder:
        if self._active or self._finished:
            raise MacroError("this recorder has already been used")
        self._previous = getattr(self._client, "_macro_recorder", None)
        self._client._macro_recorder = self
        self._active = True
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self._client._macro_recorder = self._previous
        self._previous = None
        self._active = False

    def _record(self, tool: str, arguments: Mapping[str, Any], result: ToolResult) -> None:
        if not self._active:
            return
        if result.is_error:
            self._skipped.append((tool, "tool error"))
            return
        if result.status in STOP_STATUSES:
            self._skipped.append((tool, f"status {result.status}"))
            return
        cleaned = {
            key: value
            for key, value in arguments.items()
            # An approval covers one action, so it is never stored.
            if key != "confirmed"
            and (self._include_device_serial or key not in _DEVICE_SPECIFIC_ARGUMENTS)
        }
        text = cleaned.get("text")
        # An empty text only clears the field.
        if tool == "android_type_text" and isinstance(text, str) and text:
            cleaned["text"] = self._typed_parameter(text)
        self._steps.append(MacroStep(tool=tool, arguments=cleaned))

    def finish(self) -> Macro:
        """Finalize and validate the recorded macro."""
        if self._active:
            raise MacroError("finish() cannot be called while recording")
        if self._finished:
            raise MacroError("this recorder has already been finalized")
        if not self._steps:
            raise MacroValidationError(
                "nothing was recorded; call at least one tool while recording"
            )
        self._finished = True
        return Macro(
            name=self._name,
            description=self._description,
            parameters=self._parameters
            + tuple(
                MacroParameter(name, description="typed text, not saved with the recording")
                for name in self._typed
            ),
            tags=self._tags,
            steps=tuple(self._steps),
            metadata={"recorder": "droidpath-sdk"},
        ).validate()


@dataclass(frozen=True)
class MacroStepOutcome:
    """Result of one replayed step."""

    index: int
    step: MacroStep
    result: Optional[ToolResult] = None
    elapsed_ms: float = 0.0

    @property
    def status(self) -> Optional[str]:
        return self.result.status if self.result is not None else None


@dataclass(frozen=True)
class MacroRun:
    """Outcome of replaying a macro."""

    macro_id: str
    name: str
    parameters: Dict[str, Any]
    outcomes: Tuple[MacroStepOutcome, ...]
    success: bool
    dry_run: bool = False
    stopped_reason: Optional[str] = None
    elapsed_ms: float = 0.0

    @property
    def last_result(self) -> Optional[ToolResult]:
        for outcome in reversed(self.outcomes):
            if outcome.result is not None:
                return outcome.result
        return None

    def require_success(self) -> MacroRun:
        if not self.success:
            raise MacroError(
                f"macro {self.name!r} failed at step "
                f"{len(self.outcomes)}: {self.stopped_reason or 'unknown reason'}"
            )
        return self


def run_macro(
    client: Any,
    macro: Macro,
    parameters: Optional[Mapping[str, Any]] = None,
    *,
    dry_run: bool = False,
    stop_on_error: bool = True,
    stop_statuses: Iterable[str] = STOP_STATUSES,
) -> MacroRun:
    """Replay *macro* through any client exposing ``call_tool``.

    Hazardous or secure-screen statuses always stop the run; confirmation is
    never sent automatically.
    """
    macro.validate()
    resolved = macro.resolve_parameters(parameters)
    planned = macro.plan(resolved)
    stop_set = set(stop_statuses)
    outcomes: List[MacroStepOutcome] = []
    stopped_reason: Optional[str] = None
    success = True
    started = datetime.now(timezone.utc)

    for index, step in enumerate(planned):
        if dry_run:
            outcomes.append(MacroStepOutcome(index=index, step=step))
            continue
        step_started = datetime.now(timezone.utc)
        arguments = {k: v for k, v in step.arguments.items() if k != "confirmed"}
        result = client.call_tool(step.tool, arguments)
        elapsed = (datetime.now(timezone.utc) - step_started).total_seconds() * 1000.0
        outcomes.append(MacroStepOutcome(index=index, step=step, result=result, elapsed_ms=elapsed))
        if result.is_error and stop_on_error:
            success = False
            stopped_reason = f"step {index} {step.tool} returned isError"
            break
        if result.status in stop_set:
            success = False
            stopped_reason = f"step {index} {step.tool} returned status {result.status}"
            break

    total_ms = (datetime.now(timezone.utc) - started).total_seconds() * 1000.0
    return MacroRun(
        macro_id=macro.macro_id,
        name=macro.name,
        parameters=resolved,
        outcomes=tuple(outcomes),
        success=success,
        dry_run=dry_run,
        stopped_reason=stopped_reason,
        elapsed_ms=total_ms,
    )


class MacroStore:
    """Local macro library under ``~/.droidpath/macros`` (one JSON file per macro)."""

    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root) if root is not None else DEFAULT_MACRO_DIR

    def path_for(self, macro: Macro) -> Path:
        return self.root / f"{macro.macro_id}.json"

    def save(self, macro: Macro) -> Path:
        macro.validate()
        return macro.save(self.path_for(macro))

    def load(self, reference: str) -> Macro:
        ref = reference.strip()
        if not ref:
            raise MacroValidationError("macro reference must not be empty")
        direct = Path(ref)
        if direct.suffix == ".json" and direct.is_file():
            return Macro.load(direct)
        for macro in self.list():
            if macro.macro_id == ref or macro.name.lower() == ref.lower():
                return macro
        raise MacroError(f"macro {reference!r} not found in {self.root}")

    def list(self) -> List[Macro]:
        if not self.root.is_dir():
            return []
        macros = []
        for path in sorted(self.root.glob("*.json")):
            try:
                macros.append(Macro.load(path))
            except (MacroValidationError, OSError):
                continue
        return sorted(macros, key=lambda macro: (macro.created_at, macro.name))

    def delete(self, reference: str) -> bool:
        macro = self.load(reference)
        path = self.path_for(macro)
        if path.is_file():
            path.unlink()
            return True
        return False

    def export(self, reference: str, path: Path) -> Path:
        return self.load(reference).save(Path(path))

    def import_macro(self, path: Path) -> Macro:
        macro = Macro.load(Path(path))
        self.save(macro)
        return macro
