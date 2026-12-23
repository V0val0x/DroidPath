"""Computer-use action translation and observation formatting for DroidPath."""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Protocol, Sequence, Tuple

from droidpath import ImageContent, ToolResult

BLOCKED_STATUSES = {"requires_confirmation", "secure_screen_active"}
FAILED_STATUSES = {
    "no_route",
    "target_not_found",
    "needs_selection",
    "not_tapped",
    "path_deviation",
    "needs_text",
    "secure_screen_active",
    "requires_confirmation",
}

_KEY_ALIASES: Dict[str, str] = {
    "return": "ENTER",
    "enter": "ENTER",
    "backspace": "DELETE",
    "delete": "DELETE",
    "del": "DELETE",
    "escape": "111",
    "esc": "111",
    "tab": "61",
    "space": "62",
    "arrowup": "19",
    "up": "19",
    "arrowdown": "20",
    "down": "20",
    "arrowleft": "21",
    "left": "21",
    "arrowright": "22",
    "right": "22",
    "pageup": "92",
    "pagedown": "93",
    "home": "HOME",
    "back": "BACK",
    "menu": "82",
    "search": "84",
    "forwarddelete": "112",
}

_UNSUPPORTED_KEY_COMBOS = {"ctrl", "cmd", "meta", "alt", "shift", "+"}

COMPUTER_TOOLSET_TYPE = "computer_toolset_20260801"
#: Member tools served by ``computer_toolset_20260801``.
COMPUTER_TOOLSET_MEMBERS = frozenset(
    {
        "left_click",
        "right_click",
        "middle_click",
        "double_click",
        "triple_click",
        "left_click_drag",
        "left_mouse_down",
        "left_mouse_up",
        "mouse_move",
        "cursor_position",
        "screenshot",
        "type",
        "key",
        "hold_key",
        "scroll",
        "wait",
        "zoom",
    }
)


class DroidPathClientLike(Protocol):
    def get_ui_tree(
        self,
        *,
        include_vision: bool = ...,
        vision_max_width: int = ...,
        vision_quality: int = ...,
        device_serial: Optional[str] = ...,
        timeout: Optional[float] = ...,
    ) -> ToolResult: ...

    def tap_element(
        self,
        *,
        x: Optional[int] = ...,
        y: Optional[int] = ...,
        text: Optional[str] = ...,
        resource_id: Optional[str] = ...,
        content_desc: Optional[str] = ...,
        device_serial: Optional[str] = ...,
        timeout: Optional[float] = ...,
    ) -> ToolResult: ...

    def swipe(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        *,
        duration_ms: Optional[int] = ...,
        device_serial: Optional[str] = ...,
        timeout: Optional[float] = ...,
    ) -> ToolResult: ...

    def type_text(
        self,
        text: str,
        *,
        press_enter: bool = ...,
        device_serial: Optional[str] = ...,
        timeout: Optional[float] = ...,
    ) -> ToolResult: ...

    def keyevent(
        self,
        keycode: str,
        *,
        device_serial: Optional[str] = ...,
        timeout: Optional[float] = ...,
    ) -> ToolResult: ...


@dataclass(frozen=True)
class ScreenState:
    """One observation: structured nodes plus an optional compressed screenshot."""

    nodes: List[Dict[str, Any]]
    text: str
    screenshot: Optional[ImageContent]
    device_width: int
    device_height: int
    screenshot_width: int
    screenshot_height: int
    secure: bool
    vision: Dict[str, Any] = field(default_factory=dict)

    @property
    def has_image(self) -> bool:
        return self.screenshot is not None

    def content_blocks(self) -> List[Dict[str, Any]]:
        """Build Anthropic computer-use ``tool_result`` content blocks."""
        blocks: List[Dict[str, Any]] = []
        if self.screenshot is not None:
            blocks.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": self.screenshot.mime_type,
                        "data": self.screenshot.data,
                    },
                }
            )
        header = (
            f"Android screen {self.device_width}x{self.device_height} "
            f"(image {self.screenshot_width}x{self.screenshot_height}). "
        )
        if self.secure:
            header += "FLAG_SECURE is active: no screenshot is available. Do not tap or swipe. "
        blocks.append({"type": "text", "text": header + "\n" + self.text})
        return blocks


@dataclass(frozen=True)
class ActionResult:
    """Normalized outcome of one computer-use action."""

    action: str
    ok: bool
    detail: str
    status: Optional[str] = None
    blocked: bool = False
    payload: Any = None
    elapsed_ms: float = 0.0

    def tool_result(
        self, tool_use_id: str, *, toolset_name: Optional[str] = None
    ) -> Dict[str, Any]:
        content: List[Dict[str, Any]] = [{"type": "text", "text": self.detail}]
        if isinstance(self.payload, ScreenState):
            content = self.payload.content_blocks()
        result: Dict[str, Any] = {
            "type": "tool_result",
            "tool_use_id": tool_use_id,
            "content": content,
            "is_error": not self.ok,
        }
        if toolset_name:
            result["toolset_name"] = toolset_name
        return result


def parse_android_bounds(bounds: str) -> Optional[Tuple[int, int, int, int]]:
    """Parse ``[left,top][right,bottom]`` into a tuple, or return ``None``."""
    try:
        first_end = bounds.index("]")
        left_s, top_s = bounds[1:first_end].split(",")
        right_s, bottom_s = bounds[first_end + 2 : -1].split(",")
        values = (int(left_s), int(top_s), int(right_s), int(bottom_s))
    except (ValueError, IndexError):
        return None
    if values[2] < values[0] or values[3] < values[1]:
        return None
    return values


def compact_tree(nodes: Sequence[Mapping[str, Any]], *, max_nodes: int = 80) -> str:
    """Render compact nodes as a token-efficient, coordinate-annotated tree."""
    lines: List[str] = []
    for node in list(nodes)[:max_nodes]:
        index = node.get("index", "?")
        label = node.get("text") or node.get("content_desc") or node.get("resource_id") or ""
        label = str(label).replace("\n", " ")[:64]
        class_name = str(node.get("class", "")).rsplit(".", 1)[-1]
        x = node.get("center_x", "?")
        y = node.get("center_y", "?")
        flags: List[str] = []
        if node.get("clickable"):
            flags.append("click")
        if node.get("scrollable"):
            flags.append("scroll")
        if node.get("editable"):
            flags.append("edit")
        if node.get("checked"):
            flags.append("checked")
        suffix = f" [{'/'.join(flags)}]" if flags else ""
        resource = node.get("resource_id")
        resource_part = f" id={str(resource).rsplit('/', 1)[-1]}" if resource else ""
        lines.append(f'[{index}] "{label}" {class_name} @({x},{y}){suffix}{resource_part}')
    if len(nodes) > max_nodes:
        lines.append(f"... {len(nodes) - max_nodes} more nodes")
    return "\n".join(lines)


def computer_tool_definition(
    display_width: int, display_height: int, *, model: str = "computer_20250124"
) -> Dict[str, Any]:
    """Return a legacy Anthropic ``computer`` tool declaration for these dimensions."""
    if display_width <= 0 or display_height <= 0:
        raise ValueError("display dimensions must be positive")
    return {
        "type": model,
        "name": "computer",
        "display_width_px": int(display_width),
        "display_height_px": int(display_height),
    }


def computer_toolset_definition(*, configs: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """Return the current Anthropic ``computer_toolset_20260801`` declaration.

    The toolset carries no display dimensions; the model reads them from the
    screenshot or the observation text. ``configs`` can disable individual
    member tools (for example ``{"zoom": {"enabled": False}}``).
    """
    definition: Dict[str, Any] = {"type": COMPUTER_TOOLSET_TYPE}
    if configs is not None:
        definition["configs"] = dict(configs)
    return definition


class ComputerUseAdapter:
    """Execute Anthropic-style computer-use actions through DroidPath.

    Parameters
    ----------
    client:
        A started :class:`droidpath.DroidPathClient` (or any compatible object).
    default_width / default_height:
        Fallback device dimensions when the accessibility tree has no bounds yet.
    screenshot_width / screenshot_quality:
        Hybrid-vision downscale and JPEG quality, forwarded to DroidPath.
    """

    def __init__(
        self,
        client: DroidPathClientLike,
        *,
        default_width: int = 1080,
        default_height: int = 2400,
        screenshot_width: int = 540,
        screenshot_quality: int = 50,
        settle_seconds: float = 0.0,
    ) -> None:
        if default_width <= 0 or default_height <= 0:
            raise ValueError("default dimensions must be positive")
        if not 160 <= screenshot_width <= 1080:
            raise ValueError("screenshot_width must be in 160..1080")
        if not 10 <= screenshot_quality <= 85:
            raise ValueError("screenshot_quality must be in 10..85")
        self._client = client
        self._default_width = default_width
        self._default_height = default_height
        self._screenshot_width = screenshot_width
        self._screenshot_quality = screenshot_quality
        self._settle_seconds = max(0.0, min(settle_seconds, 5.0))
        self._last_state: Optional[ScreenState] = None
        self._last_point: Optional[Tuple[int, int]] = None

    @property
    def last_state(self) -> Optional[ScreenState]:
        return self._last_state

    def screen_state(self, *, refresh: bool = True) -> ScreenState:
        """Observe the device: accessibility tree plus optional screenshot."""
        if refresh or self._last_state is None:
            result = self._client.get_ui_tree(
                include_vision=True,
                vision_max_width=self._screenshot_width,
                vision_quality=self._screenshot_quality,
            )
            state = self._state_from_result(result)
            self._last_state = state
        return self._last_state

    def toolset_definition(self, *, configs: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        """Current ``computer_toolset_20260801`` declaration (recommended)."""
        return computer_toolset_definition(configs=configs)

    def tool_definition(self, *, model: str = "computer_20250124") -> Dict[str, Any]:
        """Legacy ``computer`` tool declaration matching the latest observation."""
        state = self._last_state
        if state is None:
            return computer_tool_definition(self._default_width, self._default_height, model=model)
        if state.screenshot is not None:
            return computer_tool_definition(
                state.screenshot_width, state.screenshot_height, model=model
            )
        return computer_tool_definition(state.device_width, state.device_height, model=model)

    def execute_action(self, action: Mapping[str, Any]) -> ActionResult:
        """Translate and execute one Anthropic computer-use action."""
        started = time.perf_counter()
        name = str(action.get("action", "")).strip().lower()
        try:
            result = self._dispatch(name, action)
        except (TypeError, ValueError) as exc:
            result = ActionResult(action=name or "unknown", ok=False, detail=str(exc))
        return ActionResult(
            action=result.action,
            ok=result.ok,
            detail=result.detail,
            status=result.status,
            blocked=result.blocked,
            payload=result.payload,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
        )

    def execute_tool_use(self, block: Mapping[str, Any]) -> Dict[str, Any]:
        """Execute an Anthropic ``tool_use`` block and return a ``tool_result``."""
        tool_use_id = str(block.get("id", "unknown"))
        name = str(block.get("name", ""))
        action = block.get("input")
        if not isinstance(action, Mapping):
            return {
                "type": "tool_result",
                "tool_use_id": tool_use_id,
                "content": [{"type": "text", "text": f"{name or 'tool'} input must be an object"}],
                "is_error": True,
            }
        if name == "computer":
            return self.execute_action(action).tool_result(tool_use_id)
        if name in COMPUTER_TOOLSET_MEMBERS:
            toolset_name = str(block.get("toolset_name") or "computer")
            return self.execute_action({"action": name, **action}).tool_result(
                tool_use_id, toolset_name=toolset_name
            )
        return {
            "type": "tool_result",
            "tool_use_id": tool_use_id,
            "content": [
                {
                    "type": "text",
                    "text": (
                        f"Unsupported tool {name!r}; expected 'computer' or a "
                        f"{COMPUTER_TOOLSET_TYPE} member."
                    ),
                }
            ],
            "is_error": True,
        }

    # ------------------------------------------------------------------ dispatch

    def _dispatch(self, name: str, action: Mapping[str, Any]) -> ActionResult:
        if name in {"wait", "screenshot", "cursor_position"}:
            return self._dispatch_passive(name, action)
        if self._last_state is None:
            self.screen_state()
        if self._last_state is not None and self._last_state.secure:
            return ActionResult(
                action=name,
                ok=False,
                status="secure_screen_active",
                blocked=True,
                detail=(
                    "FLAG_SECURE / biometric screen is active; refusing input. "
                    "Ask the user to unlock the device."
                ),
            )
        if name in {"left_click", "click"}:
            return self._click(action)
        if name == "double_click":
            return self._double_click(action)
        if name == "triple_click":
            return self._triple_click(action)
        if name in {"hold_key", "left_mouse_down", "left_mouse_up", "zoom"}:
            return ActionResult(
                action=name,
                ok=False,
                detail=f"{name} has no Android equivalent through DroidPath.",
            )
        if name in {"left_click_drag", "drag"}:
            return self._drag(action)
        if name == "mouse_move":
            return self._move(action)
        if name in {"right_click", "middle_click"}:
            return ActionResult(
                action=name,
                ok=False,
                detail=f"{name} is not supported on Android; use left_click or a long-press flow.",
            )
        if name == "type":
            return self._type(action)
        if name == "key":
            return self._key(action)
        if name == "scroll":
            return self._scroll(action)
        return ActionResult(action=name or "unknown", ok=False, detail=f"unknown action {name!r}")

    def _dispatch_passive(self, name: str, action: Mapping[str, Any]) -> ActionResult:
        if name == "wait":
            raw = action.get("duration", action.get("seconds", 1.0))
            seconds = max(0.0, min(float(raw), 5.0))
            time.sleep(seconds)
            return ActionResult(action=name, ok=True, detail=f"waited {seconds:.2f}s")
        if name == "screenshot":
            state = self.screen_state()
            return ActionResult(
                action=name,
                ok=True,
                detail="screen captured" if state.screenshot else "screen text captured",
                payload=state,
            )
        point = self._last_point
        return ActionResult(
            action=name,
            ok=True,
            detail=json.dumps({"x": point[0], "y": point[1]}) if point else "cursor unknown",
            payload={"x": point[0], "y": point[1]} if point else None,
        )

    def _click(self, action: Mapping[str, Any]) -> ActionResult:
        if str(action.get("button", "left")).lower() != "left":
            return ActionResult(
                action="left_click", ok=False, detail="only left clicks are supported"
            )
        point = self._device_point(action.get("coordinate"))
        self._last_point = point
        result = self._client.tap_element(x=point[0], y=point[1])
        return self._from_tool_result("left_click", result)

    def _double_click(self, action: Mapping[str, Any]) -> ActionResult:
        point = self._device_point(action.get("coordinate"))
        self._last_point = point
        first = self._client.tap_element(x=point[0], y=point[1])
        if first.is_error:
            return self._from_tool_result("double_click", first)
        time.sleep(0.08)
        second = self._client.tap_element(x=point[0], y=point[1])
        return self._from_tool_result("double_click", second)

    def _triple_click(self, action: Mapping[str, Any]) -> ActionResult:
        point = self._device_point(action.get("coordinate"))
        self._last_point = point
        result = None
        for index in range(3):
            result = self._client.tap_element(x=point[0], y=point[1])
            if result.is_error:
                break
            if index < 2:
                time.sleep(0.08)
        assert result is not None
        return self._from_tool_result("triple_click", result)

    def _drag(self, action: Mapping[str, Any]) -> ActionResult:
        start_raw = action.get("start_coordinate")
        end_raw = action.get("coordinate")
        if start_raw is None:
            if self._last_point is None:
                raise ValueError("left_click_drag requires start_coordinate or a prior click")
            start = self._last_point
        else:
            start = self._device_point(start_raw)
        end = self._device_point(end_raw)
        result = self._client.swipe(start[0], start[1], end[0], end[1], duration_ms=600)
        self._last_point = end
        return self._from_tool_result("left_click_drag", result)

    def _move(self, action: Mapping[str, Any]) -> ActionResult:
        point = self._device_point(action.get("coordinate"))
        self._last_point = point
        return ActionResult(
            action="mouse_move",
            ok=True,
            detail=f"cursor tracked at ({point[0]}, {point[1]}); Android has no hover input",
        )

    def _type(self, action: Mapping[str, Any]) -> ActionResult:
        text = action.get("text")
        if not isinstance(text, str) or not text:
            raise ValueError("type action requires non-empty 'text'")
        result = self._client.type_text(text)
        return self._from_tool_result("type", result)

    def _key(self, action: Mapping[str, Any]) -> ActionResult:
        raw = action.get("text", action.get("key"))
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("key action requires 'text'")
        normalized = raw.strip().lower().replace("keycode_", "")
        if any(token in normalized for token in _UNSUPPORTED_KEY_COMBOS):
            return ActionResult(
                action="key",
                ok=False,
                detail=f"key combination {raw!r} is not supported; send single keyevents",
            )
        keycode = _KEY_ALIASES.get(normalized, raw.strip())
        result = self._client.keyevent(keycode)
        return self._from_tool_result("key", result)

    def _scroll(self, action: Mapping[str, Any]) -> ActionResult:
        direction = str(action.get("scroll_direction", action.get("direction", "down"))).lower()
        if direction not in {"up", "down", "left", "right"}:
            raise ValueError("scroll_direction must be up/down/left/right")
        raw_amount = action.get("scroll_amount", action.get("amount", 3))
        amount = max(1, min(int(raw_amount), 20))
        state = self._last_state or self.screen_state()
        if action.get("coordinate") is not None:
            anchor = self._device_point(action.get("coordinate"))
        else:
            anchor = (state.device_width // 2, state.device_height // 2)
        if direction in {"up", "down"}:
            distance = min(int(state.device_height * 0.6), 180 * amount)
            if direction == "down":
                start = (anchor[0], min(anchor[1] + distance // 2, state.device_height - 1))
                end = (anchor[0], max(anchor[1] - distance // 2, 0))
            else:
                start = (anchor[0], max(anchor[1] - distance // 2, 0))
                end = (anchor[0], min(anchor[1] + distance // 2, state.device_height - 1))
        else:
            distance = min(int(state.device_width * 0.6), 180 * amount)
            if direction == "right":
                start = (min(anchor[0] + distance // 2, state.device_width - 1), anchor[1])
                end = (max(anchor[0] - distance // 2, 0), anchor[1])
            else:
                start = (max(anchor[0] - distance // 2, 0), anchor[1])
                end = (min(anchor[0] + distance // 2, state.device_width - 1), anchor[1])
        result = self._client.swipe(start[0], start[1], end[0], end[1], duration_ms=300)
        return self._from_tool_result("scroll", result)

    # ------------------------------------------------------------------ helpers

    def _state_from_result(self, result: ToolResult) -> ScreenState:
        nodes = result.nodes
        vision = result.vision or {}
        blocked_reason = str(vision.get("blocked_reason") or "")
        secure = "FLAG_SECURE" in blocked_reason or result.status == "secure_screen_active"
        screenshot = None if secure else result.image
        device_width, device_height = self._infer_device_size(nodes)
        if screenshot is not None:
            shot_width = int(vision.get("width") or self._screenshot_width)
            shot_height = int(
                vision.get("height") or round(shot_width * device_height / device_width)
            )
        else:
            shot_width, shot_height = device_width, device_height
        text = compact_tree(nodes)
        if not text:
            text = result.text[:2000]
        return ScreenState(
            nodes=nodes,
            text=text,
            screenshot=screenshot,
            device_width=device_width,
            device_height=device_height,
            screenshot_width=max(1, shot_width),
            screenshot_height=max(1, shot_height),
            secure=secure,
            vision=vision,
        )

    def _infer_device_size(self, nodes: Sequence[Mapping[str, Any]]) -> Tuple[int, int]:
        width = 0
        height = 0
        for node in nodes:
            bounds = parse_android_bounds(str(node.get("bounds", "")))
            if bounds is None:
                continue
            width = max(width, bounds[2])
            height = max(height, bounds[3])
        if width <= 0 or height <= 0:
            return self._default_width, self._default_height
        return width, height

    def _device_point(self, coordinate: Any) -> Tuple[int, int]:
        if not isinstance(coordinate, (list, tuple)) or len(coordinate) != 2:
            raise ValueError("coordinate must be [x, y]")
        raw_x, raw_y = coordinate
        for name, value in (("x", raw_x), ("y", raw_y)):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"coordinate {name} must be numeric")
            if not math.isfinite(float(value)):
                raise ValueError(f"coordinate {name} must be finite")
            if value < 0:
                raise ValueError(f"coordinate {name} must be >= 0")
        state = self._last_state or self.screen_state(refresh=False)
        x = float(raw_x) * state.device_width / max(1, state.screenshot_width)
        y = float(raw_y) * state.device_height / max(1, state.screenshot_height)
        return (
            min(round(x), state.device_width - 1),
            min(round(y), state.device_height - 1),
        )

    @staticmethod
    def _from_tool_result(action: str, result: ToolResult) -> ActionResult:
        status = result.status
        blocked = status in BLOCKED_STATUSES
        ok = not result.is_error and status not in FAILED_STATUSES
        detail = result.text
        if status == "requires_confirmation":
            detail = (
                "BLOCKED: hazardous action requires explicit human confirmation. "
                "Do not retry with confirmed=true on your own. " + result.text
            )
        elif status == "needs_selection":
            detail = "Ambiguous target; choose from candidates. " + result.text
        return ActionResult(
            action=action,
            ok=ok,
            status=status,
            blocked=blocked,
            detail=detail,
            payload=result.data,
        )
