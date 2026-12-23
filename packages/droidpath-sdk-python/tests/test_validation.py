"""Client-side validation and configuration edge cases (no subprocess)."""

from __future__ import annotations

import pytest

from droidpath import DroidPathClient


@pytest.fixture()
def client() -> DroidPathClient:
    return DroidPathClient(auto_start=False)


def test_navigate_requires_target(client: DroidPathClient) -> None:
    with pytest.raises(ValueError):
        client.navigate_to_node(None)


@pytest.mark.parametrize("max_steps", [0, 31, -1])
def test_navigate_rejects_out_of_range_steps(client: DroidPathClient, max_steps: int) -> None:
    with pytest.raises(ValueError):
        client.navigate_to_node("Display", max_steps=max_steps)


def test_navigate_rejects_bool_as_int(client: DroidPathClient) -> None:
    with pytest.raises(TypeError):
        client.navigate_to_node("Display", max_steps=True)


def test_navigate_rejects_small_step_timeout(client: DroidPathClient) -> None:
    with pytest.raises(ValueError):
        client.navigate_to_node("Display", step_timeout_ms=100)


def test_explore_rejects_empty_target(client: DroidPathClient) -> None:
    with pytest.raises(ValueError):
        client.explore_and_click("")


def test_explore_rejects_too_many_scrolls(client: DroidPathClient) -> None:
    with pytest.raises(ValueError):
        client.explore_and_click("Display", max_scrolls=11)


def test_ui_tree_rejects_invalid_vision_bounds(client: DroidPathClient) -> None:
    with pytest.raises(ValueError):
        client.get_ui_tree(vision_max_width=100)
    with pytest.raises(ValueError):
        client.get_ui_tree(vision_quality=86)


def test_tap_requires_both_coordinates(client: DroidPathClient) -> None:
    with pytest.raises(ValueError):
        client.tap_element(x=10)
    with pytest.raises(ValueError):
        client.tap_element(y=10)


def test_tap_requires_coordinates_or_selector(client: DroidPathClient) -> None:
    with pytest.raises(ValueError):
        client.tap_element()
    with pytest.raises(ValueError):
        client.tap_element(text="")


def test_tap_rejects_negative_coordinates(client: DroidPathClient) -> None:
    with pytest.raises(ValueError):
        client.tap_element(x=-1, y=10)


def test_swipe_validation(client: DroidPathClient) -> None:
    with pytest.raises(ValueError):
        client.swipe(-1, 0, 10, 10)
    with pytest.raises(ValueError):
        client.swipe(0, 0, 10, 10, duration_ms=10)
    with pytest.raises(ValueError):
        client.swipe(0, 0, 10, 10, duration_ms=5001)


def test_type_text_validation(client: DroidPathClient) -> None:
    with pytest.raises(ValueError):
        client.type_text("", append=True)
    with pytest.raises(TypeError):
        client.type_text("hello", press_enter=1)  # type: ignore[arg-type]


def test_keyevent_validation(client: DroidPathClient) -> None:
    with pytest.raises(ValueError):
        client.keyevent("")
    with pytest.raises(TypeError):
        client.keyevent(3)  # type: ignore[arg-type]


def test_constructor_timeout_validation() -> None:
    with pytest.raises(ValueError):
        DroidPathClient(auto_start=False, timeout=0)
    with pytest.raises(ValueError):
        DroidPathClient(auto_start=False, start_timeout=0)


def test_daemon_port_validation() -> None:
    with pytest.raises(ValueError):
        DroidPathClient(auto_start=False, daemon_port=70000)
    with pytest.raises(TypeError):
        DroidPathClient(auto_start=False, daemon_port=True)


def test_relay_configuration_validation() -> None:
    with pytest.raises(ValueError):
        DroidPathClient(auto_start=False, relay_url="http://relay")
    with pytest.raises(ValueError):
        DroidPathClient(auto_start=False, relay_url="wss://relay", relay_device_id="d1")
    with pytest.raises(ValueError):
        DroidPathClient(
            auto_start=False,
            relay_url="wss://relay",
            relay_token="t",
            relay_device_id="",
        )


def test_call_tool_validates_name(client: DroidPathClient) -> None:
    with pytest.raises(ValueError):
        client.call_tool("")
    with pytest.raises(TypeError):
        client.call_tool(5)  # type: ignore[arg-type]
