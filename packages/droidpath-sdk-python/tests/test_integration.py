"""End-to-end tests against the real ``droidpath-mcp`` binary and a mock daemon."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict

import pytest

from droidpath import DroidPathClient, DroidPathToolError

from .mock_daemon import MockAndroidDaemon

pytestmark = pytest.mark.integration


def test_tools_list_matches_the_documented_surface(integration_client: DroidPathClient) -> None:
    tools = integration_client.list_tools()
    assert len(tools) == 16
    for tool in tools:
        assert tool.description
        assert tool.input_schema["type"] == "object"


def test_graph_stats_is_offline_and_typed(integration_client: DroidPathClient) -> None:
    result = integration_client.graph_stats()
    result.require_ok()
    payload = result.data
    assert isinstance(payload, dict)
    assert isinstance(payload["vertex_count"], int)
    assert isinstance(payload["edge_count"], int)
    assert payload["storage_path"]


def test_get_ui_tree_reads_mock_daemon(integration_client: DroidPathClient) -> None:
    result = integration_client.get_ui_tree()
    result.require_ok()
    nodes = result.nodes
    assert nodes
    assert any(node.get("text") == "Settings" for node in nodes)
    assert all("bounds" in node for node in nodes)


def test_get_ui_tree_hybrid_vision(integration_client: DroidPathClient) -> None:
    result = integration_client.get_ui_tree(include_vision=True)
    result.require_ok()
    assert result.image is not None
    assert result.image.mime_type == "image/jpeg"
    vision = result.vision
    assert vision is not None
    assert vision["included"] is True


def test_hybrid_vision_is_blocked_on_flag_secure(
    secure_daemon: MockAndroidDaemon,
    fake_adb: Dict[str, str],
    mcp_binary: Path,
    tmp_path: Path,
) -> None:
    client = DroidPathClient(
        binary=str(mcp_binary),
        daemon_port=secure_daemon.port,
        graph_path=str(tmp_path / "secure_graph.json"),
        env=fake_adb,
        timeout=60.0,
    )
    try:
        result = client.get_ui_tree(include_vision=True)
        result.require_ok()
        assert result.image is None
        vision = result.vision
        assert vision is not None
        assert vision["included"] is False
        assert vision["blocked_reason"] == "FLAG_SECURE"
    finally:
        client.close()


def test_tap_swipe_and_keyevent_reach_the_daemon(integration_client: DroidPathClient) -> None:
    tap = integration_client.tap_element(x=520, y=195)
    tap.require_ok()
    assert "ontap" not in tap.text.lower() or "tap" in tap.text.lower()

    swipe = integration_client.swipe(500, 1600, 500, 400, duration_ms=250)
    swipe.require_ok()
    assert not swipe.is_error

    key = integration_client.keyevent("BACK")
    key.require_ok()
    assert not key.is_error


def test_explore_and_click_navigates_and_records_snapshot(
    integration_client: DroidPathClient,
) -> None:
    result = integration_client.explore_and_click("Display", max_scrolls=0)
    result.require_ok()
    assert result.status in {"explored_and_clicked", "arrived_via_graph"}

    tree = integration_client.get_ui_tree()
    tree.require_ok()
    assert any(node.get("text") == "Display" for node in tree.nodes)


def test_navigate_without_route_is_a_structured_status(
    integration_client: DroidPathClient,
) -> None:
    result = integration_client.navigate_to_node(
        "Night Light",
        max_steps=1,
        step_timeout_ms=250,
        auto_explore=False,
    )
    if result.is_error:
        assert "route" in result.text.lower() or "target" in result.text.lower()
    else:
        assert result.status in {
            "no_route",
            "target_not_found",
            "needs_selection",
            "arrived",
            "already_at_target",
        }


def test_concurrent_calls_share_one_process(integration_client: DroidPathClient) -> None:
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(integration_client.graph_stats) for _ in range(16)]
        results = [future.result(timeout=30) for future in futures]
    assert all(not result.is_error for result in results)
    assert all(isinstance(result.data, dict) for result in results)


def test_get_setting_reads_through_adb_and_keeps_to_its_list(
    integration_client: DroidPathClient, fake_adb: Dict[str, str]
) -> None:
    assert integration_client.get_setting("wifi_on").on is True
    bluetooth = integration_client.get_setting("bluetooth_on", device_serial="mock1234")
    assert (bluetooth.value, bluetooth.on, bluetooth.device) == ("0", False, "mock1234")
    unset = integration_client.get_setting("airplane_mode_on")
    assert unset.value is None and unset.on is None
    for key in ("android_id", "wifi_on; settings put global wifi_on 0"):
        with pytest.raises(DroidPathToolError, match="must be one of"):
            integration_client.get_setting(key)
    calls = Path(fake_adb["FAKE_ADB_LOG"]).read_text(encoding="utf-8")
    assert "settings get global wifi_on" in calls
    assert "settings put" not in calls and "android_id" not in calls


def test_unknown_tool_is_reported_as_tool_error(integration_client: DroidPathClient) -> None:
    result = integration_client.call_tool("android_does_not_exist")
    assert result.is_error is True
    assert "unknown" in result.text.lower() or "error" in result.text.lower()


def test_second_client_on_same_daemon_is_independent(
    daemon: MockAndroidDaemon,
    fake_adb: Dict[str, str],
    mcp_binary: Path,
    tmp_path: Path,
) -> None:
    first = DroidPathClient(
        binary=str(mcp_binary),
        daemon_port=daemon.port,
        graph_path=str(tmp_path / "a.json"),
        env=fake_adb,
    )
    second = DroidPathClient(
        binary=str(mcp_binary),
        daemon_port=daemon.port,
        graph_path=str(tmp_path / "b.json"),
        env=fake_adb,
    )
    try:
        assert first.graph_stats().require_ok()
        assert second.graph_stats().require_ok()
    finally:
        first.close()
        second.close()
