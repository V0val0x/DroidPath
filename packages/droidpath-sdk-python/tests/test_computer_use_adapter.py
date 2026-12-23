"""Action-mapping, scaling, and safety-gate tests for the computer-use adapter."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Mapping, Optional

import pytest

from droidpath import ImageContent, ToolResult
from droidpath_computer_use import (
    COMPUTER_TOOLSET_TYPE,
    ActionResult,
    ComputerUseAdapter,
    compact_tree,
    computer_tool_definition,
    computer_toolset_definition,
    parse_android_bounds,
)

NODES = [
    {
        "index": 0,
        "text": "Settings",
        "content_desc": "",
        "resource_id": "com.android.settings:id/title",
        "class": "android.widget.TextView",
        "clickable": False,
        "scrollable": False,
        "bounds": "[0,0][1080,2400]",
        "center_x": 540,
        "center_y": 1200,
    }
]


def _result(
    payload: Any,
    *,
    is_error: bool = False,
    image: Optional[ImageContent] = None,
    raw_text: Optional[str] = None,
) -> ToolResult:
    text = raw_text if raw_text is not None else json.dumps(payload)
    blocks: List[Dict[str, Any]] = [{"type": "text", "text": text}]
    if image is not None:
        blocks.append({"type": "image", "data": image.data, "mimeType": image.mime_type})
    return ToolResult(
        tool_name="fake",
        text=text,
        blocks=tuple(blocks),
        is_error=is_error,
        elapsed_ms=0.0,
    )


class FakeClient:
    def __init__(self) -> None:
        self.calls: List[tuple[str, Dict[str, Any]]] = []
        self.tree_result = _result(
            {"nodes": NODES, "vision": {"included": True, "width": 540, "height": 1200}},
            image=ImageContent(data="aGVsbG8=", mime_type="image/jpeg"),
        )
        self.tap_result = _result({"status": None}, raw_text="Tapped (0, 0)")
        self.swipe_result = _result({"status": None}, raw_text="Swiped")
        self.type_result = _result({"status": None}, raw_text="Typed 5 chars")
        self.key_result = _result({"status": None}, raw_text="Sent keyevent")
        self.raises: Optional[Exception] = None

    def _record(self, name: str, kwargs: Mapping[str, Any]) -> None:
        self.calls.append((name, dict(kwargs)))
        if self.raises is not None:
            raise self.raises

    def get_ui_tree(self, **kwargs: Any) -> ToolResult:
        self._record("get_ui_tree", kwargs)
        return self.tree_result

    def tap_element(self, **kwargs: Any) -> ToolResult:
        self._record("tap_element", kwargs)
        return self.tap_result

    def swipe(self, x1: int, y1: int, x2: int, y2: int, **kwargs: Any) -> ToolResult:
        self._record("swipe", {"x1": x1, "y1": y1, "x2": x2, "y2": y2, **kwargs})
        return self.swipe_result

    def type_text(self, text: str, **kwargs: Any) -> ToolResult:
        self._record("type_text", {"text": text, **kwargs})
        return self.type_result

    def keyevent(self, keycode: str, **kwargs: Any) -> ToolResult:
        self._record("keyevent", {"keycode": keycode, **kwargs})
        return self.key_result


@pytest.fixture()
def client() -> FakeClient:
    return FakeClient()


@pytest.fixture()
def adapter(client: FakeClient) -> ComputerUseAdapter:
    return ComputerUseAdapter(client, default_width=1080, default_height=2400)


def test_screen_state_reads_tree_and_screenshot(adapter: ComputerUseAdapter) -> None:
    state = adapter.screen_state()
    assert state.has_image
    assert state.device_width == 1080
    assert state.device_height == 2400
    assert state.screenshot_width == 540
    assert state.screenshot_height == 1200
    assert "Settings" in state.text
    assert not state.secure


def test_tool_definition_matches_screenshot(adapter: ComputerUseAdapter) -> None:
    adapter.screen_state()
    definition = adapter.tool_definition()
    assert definition["type"] == "computer_20250124"
    assert definition["display_width_px"] == 540
    assert definition["display_height_px"] == 1200


def test_left_click_scales_screenshot_coordinates(
    adapter: ComputerUseAdapter, client: FakeClient
) -> None:
    adapter.screen_state()
    result = adapter.execute_action({"action": "left_click", "coordinate": [270, 600]})
    assert result.ok
    assert client.calls[-1] == ("tap_element", {"x": 540, "y": 1200})


def test_click_without_screenshot_uses_device_coordinates(
    client: FakeClient,
) -> None:
    client.tree_result = _result({"nodes": NODES, "vision": {"included": False}})
    adapter = ComputerUseAdapter(client)
    adapter.screen_state()
    adapter.execute_action({"action": "click", "coordinate": [100, 200]})
    assert client.calls[-1] == ("tap_element", {"x": 100, "y": 200})


def test_click_clamps_to_device_bounds(adapter: ComputerUseAdapter, client: FakeClient) -> None:
    adapter.screen_state()
    adapter.execute_action({"action": "left_click", "coordinate": [99999, 99999]})
    assert client.calls[-1] == ("tap_element", {"x": 1079, "y": 2399})


def test_click_rejects_negative_or_malformed_coordinates(
    adapter: ComputerUseAdapter, client: FakeClient
) -> None:
    adapter.screen_state()
    assert not adapter.execute_action({"action": "left_click", "coordinate": [-1, 0]}).ok
    assert not adapter.execute_action({"action": "left_click", "coordinate": [1]}).ok
    assert not adapter.execute_action({"action": "left_click", "coordinate": "1,2"}).ok
    assert [call[0] for call in client.calls] == ["get_ui_tree"]


def test_right_click_is_rejected(adapter: ComputerUseAdapter) -> None:
    adapter.screen_state()
    result = adapter.execute_action({"action": "right_click", "coordinate": [10, 10]})
    assert not result.ok
    assert "not supported" in result.detail


def test_double_click_taps_twice(adapter: ComputerUseAdapter, client: FakeClient) -> None:
    adapter.screen_state()
    adapter.execute_action({"action": "double_click", "coordinate": [10, 20]})
    taps = [call for call in client.calls if call[0] == "tap_element"]
    assert len(taps) == 2


def test_drag_uses_swipe(adapter: ComputerUseAdapter, client: FakeClient) -> None:
    adapter.screen_state()
    result = adapter.execute_action(
        {
            "action": "left_click_drag",
            "start_coordinate": [100, 200],
            "coordinate": [300, 400],
        }
    )
    assert result.ok
    assert client.calls[-1][0] == "swipe"
    assert client.calls[-1][1]["duration_ms"] == 600


def test_drag_requires_start_point(adapter: ComputerUseAdapter) -> None:
    adapter.screen_state()
    result = adapter.execute_action({"action": "left_click_drag", "coordinate": [300, 400]})
    assert not result.ok


def test_mouse_move_tracks_cursor(adapter: ComputerUseAdapter, client: FakeClient) -> None:
    adapter.screen_state()
    result = adapter.execute_action({"action": "mouse_move", "coordinate": [10, 20]})
    assert result.ok
    cursor = adapter.execute_action({"action": "cursor_position"})
    assert cursor.payload == {"x": 20, "y": 40}


def test_type_and_key_mapping(adapter: ComputerUseAdapter, client: FakeClient) -> None:
    adapter.screen_state()
    assert adapter.execute_action({"action": "type", "text": "hello"}).ok
    assert client.calls[-1] == ("type_text", {"text": "hello"})

    adapter.execute_action({"action": "key", "text": "Return"})
    assert client.calls[-1] == ("keyevent", {"keycode": "ENTER"})
    adapter.execute_action({"action": "key", "text": "BackSpace"})
    assert client.calls[-1] == ("keyevent", {"keycode": "DELETE"})
    adapter.execute_action({"action": "key", "text": "Tab"})
    assert client.calls[-1] == ("keyevent", {"keycode": "61"})


def test_key_combinations_are_rejected(adapter: ComputerUseAdapter, client: FakeClient) -> None:
    adapter.screen_state()
    result = adapter.execute_action({"action": "key", "text": "ctrl+c"})
    assert not result.ok
    assert all(call[0] != "keyevent" for call in client.calls)


def test_scroll_down_maps_to_upward_swipe(adapter: ComputerUseAdapter, client: FakeClient) -> None:
    adapter.screen_state()
    result = adapter.execute_action(
        {
            "action": "scroll",
            "coordinate": [270, 600],
            "scroll_direction": "down",
            "scroll_amount": 3,
        }
    )
    assert result.ok
    call = client.calls[-1][1]
    assert call["x1"] == call["x2"] == 540
    assert call["y1"] > call["y2"]


def test_scroll_amount_is_clamped(adapter: ComputerUseAdapter, client: FakeClient) -> None:
    adapter.screen_state()
    adapter.execute_action({"action": "scroll", "scroll_direction": "up", "scroll_amount": 999})
    assert client.calls[-1][0] == "swipe"


def test_wait_is_clamped_and_does_not_touch_device(
    adapter: ComputerUseAdapter, client: FakeClient
) -> None:
    result = adapter.execute_action({"action": "wait", "duration": 0.01})
    assert result.ok
    assert all(call[0] != "tap_element" for call in client.calls)


def test_text_only_observation_is_returned_in_full(client: FakeClient) -> None:
    client.tree_result = _result({"nodes": NODES, "vision": {"included": False}})
    adapter = ComputerUseAdapter(client)
    adapter.screen_state()
    result = adapter.execute_action({"action": "screenshot"})
    blocks = result.tool_result("t1")["content"]
    text = "\n".join(block["text"] for block in blocks if block["type"] == "text")
    assert "Settings" in text
    assert "@(540,1200)" in text
    assert all(block["type"] != "image" for block in blocks)


def test_screenshot_tool_result_contains_image(adapter: ComputerUseAdapter) -> None:
    adapter.screen_state()
    result = adapter.execute_action({"action": "screenshot"})
    tool_result = result.tool_result("toolu_1")
    assert tool_result["is_error"] is False
    assert any(block["type"] == "image" for block in tool_result["content"])


def test_secure_screen_blocks_input() -> None:
    client = FakeClient()
    client.tree_result = _result(
        {
            "nodes": NODES,
            "vision": {
                "included": False,
                "blocked_reason": "FLAG_SECURE",
                "message": "blocked",
            },
        }
    )
    adapter = ComputerUseAdapter(client)
    state = adapter.screen_state()
    assert state.secure
    assert state.screenshot is None
    result = adapter.execute_action({"action": "left_click", "coordinate": [10, 10]})
    assert result.status == "secure_screen_active"
    assert result.blocked
    assert all(call[0] != "tap_element" for call in client.calls)
    screenshot = adapter.execute_action({"action": "screenshot"})
    assert screenshot.ok
    assert screenshot.tool_result("t1")["content"][0]["type"] == "text"


def test_hazardous_action_is_blocked_without_retry(client: FakeClient) -> None:
    client.tap_result = _result(
        {
            "status": "requires_confirmation",
            "blocked_action": "Turn off mobile data",
            "hazard_reason": "connectivity change",
        }
    )
    adapter = ComputerUseAdapter(client)
    adapter.screen_state()
    result = adapter.execute_action({"action": "left_click", "coordinate": [10, 10]})
    assert result.blocked
    assert result.status == "requires_confirmation"
    assert not result.ok
    taps = [call for call in client.calls if call[0] == "tap_element"]
    assert len(taps) == 1


def test_needs_selection_is_a_normal_refinement(client: FakeClient) -> None:
    client.tap_result = _result(
        {"status": "needs_selection", "candidates": [{"text": "Wi-Fi"}, {"text": "Mobile data"}]}
    )
    adapter = ComputerUseAdapter(client)
    adapter.screen_state()
    result = adapter.execute_action({"action": "left_click", "coordinate": [10, 10]})
    assert not result.ok
    assert not result.blocked
    assert result.status == "needs_selection"
    assert isinstance(result.payload, dict)


def test_not_tapped_is_not_a_success(client: FakeClient) -> None:
    client.tap_result = _result({"status": "not_tapped", "reason": "not_clickable"})
    adapter = ComputerUseAdapter(client)
    adapter.screen_state()
    result = adapter.execute_action({"action": "left_click", "coordinate": [10, 10]})
    assert not result.ok
    assert not result.blocked


def test_unknown_action_and_tool_use_envelope(adapter: ComputerUseAdapter) -> None:
    assert not adapter.execute_action({"action": "teleport"}).ok
    envelope = adapter.execute_tool_use({"id": "x", "name": "other", "input": {}})
    assert envelope["is_error"] is True
    envelope = adapter.execute_tool_use({"id": "x", "name": "computer", "input": "bad"})
    assert envelope["is_error"] is True


def test_bounds_parser_and_compact_tree() -> None:
    assert parse_android_bounds("[10,20][30,40]") == (10, 20, 30, 40)
    assert parse_android_bounds("garbage") is None
    assert parse_android_bounds("[30,40][10,20]") is None
    text = compact_tree(NODES)
    assert "Settings" in text
    assert "@(540,1200)" in text
    truncated = compact_tree([dict(NODES[0], index=i) for i in range(10)], max_nodes=3)
    assert "7 more nodes" in truncated


def test_computer_toolset_definition_matches_current_api() -> None:
    assert computer_toolset_definition() == {"type": COMPUTER_TOOLSET_TYPE}
    configured = computer_toolset_definition(configs={"zoom": {"enabled": False}})
    assert configured["configs"] == {"zoom": {"enabled": False}}
    adapter = ComputerUseAdapter(FakeClient())
    assert adapter.toolset_definition()["type"] == COMPUTER_TOOLSET_TYPE


def test_toolset_member_tool_use_executes_by_name(adapter: ComputerUseAdapter) -> None:
    adapter.screen_state()
    result = adapter.execute_tool_use(
        {"id": "t1", "name": "left_click", "input": {"coordinate": [270, 600]}}
    )
    assert result["type"] == "tool_result"
    assert result["tool_use_id"] == "t1"
    assert result["is_error"] is False
    assert result["toolset_name"] == "computer"

    explicit = adapter.execute_tool_use(
        {
            "id": "t2",
            "name": "screenshot",
            "input": {},
            "toolset_name": "computer",
        }
    )
    assert explicit["toolset_name"] == "computer"


def test_triple_click_taps_three_times(adapter: ComputerUseAdapter, client: FakeClient) -> None:
    adapter.screen_state()
    adapter.execute_action({"action": "triple_click", "coordinate": [10, 20]})
    taps = [call for call in client.calls if call[0] == "tap_element"]
    assert len(taps) == 3


@pytest.mark.parametrize("member", ["hold_key", "left_mouse_down", "left_mouse_up", "zoom"])
def test_unsupported_toolset_members_are_explicit_errors(
    adapter: ComputerUseAdapter, member: str
) -> None:
    adapter.screen_state()
    result = adapter.execute_action({"action": member})
    assert not result.ok
    assert "no Android equivalent" in result.detail


def test_computer_tool_definition_validation() -> None:
    definition = computer_tool_definition(540, 1200)
    assert definition["name"] == "computer"
    with pytest.raises(ValueError):
        computer_tool_definition(0, 1200)


def test_adapter_configuration_validation(client: FakeClient) -> None:
    with pytest.raises(ValueError):
        ComputerUseAdapter(client, default_width=0)
    with pytest.raises(ValueError):
        ComputerUseAdapter(client, screenshot_width=100)
    with pytest.raises(ValueError):
        ComputerUseAdapter(client, screenshot_quality=90)


def test_action_result_elapsed_is_measured(adapter: ComputerUseAdapter) -> None:
    adapter.screen_state()
    result = adapter.execute_action({"action": "wait", "duration": 0.0})
    assert isinstance(result, ActionResult)
    assert result.elapsed_ms >= 0
