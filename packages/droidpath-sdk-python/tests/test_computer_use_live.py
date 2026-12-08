"""End-to-end adapter test against the real MCP binary and mock Android daemon."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Iterator

import pytest

from droidpath import DroidPathClient
from droidpath_computer_use import ComputerUseAdapter

SDK_TESTS = Path(__file__).resolve().parents[2] / "droidpath-sdk-python" / "tests"
REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SDK_TESTS))

from mock_daemon import MockAndroidDaemon  # type: ignore[import-not-found]  # noqa: E402
from support import fake_adb_env, resolve_mcp_binary  # type: ignore[import-not-found]  # noqa: E402


@pytest.fixture()
def live_adapter(tmp_path: Path) -> Iterator[tuple[ComputerUseAdapter, MockAndroidDaemon]]:
    binary = resolve_mcp_binary(REPO_ROOT)
    if binary is None:
        pytest.skip("build droidpath-mcp or set DROIDPATH_MCP_BIN")
    daemon = MockAndroidDaemon().start()
    client = DroidPathClient(
        binary=str(binary),
        daemon_port=daemon.port,
        graph_path=str(tmp_path / "graph.json"),
        env=fake_adb_env(tmp_path),
        timeout=60.0,
    )
    try:
        yield ComputerUseAdapter(client), daemon
    finally:
        client.close()
        daemon.stop()


def test_live_observation_contains_tree_and_image(
    live_adapter: tuple[ComputerUseAdapter, MockAndroidDaemon],
) -> None:
    adapter, _ = live_adapter
    state = adapter.screen_state()
    assert state.has_image
    assert any(node.get("text") == "Settings" for node in state.nodes)
    assert "Settings" in state.text
    assert not state.secure


def test_live_click_navigates_settings(
    live_adapter: tuple[ComputerUseAdapter, MockAndroidDaemon],
) -> None:
    adapter, daemon = live_adapter
    state = adapter.screen_state()
    display = next(node for node in state.nodes if node.get("text") == "Display")
    # Convert device coordinates into the downscaled screenshot coordinate space.
    x = round(display["center_x"] * state.screenshot_width / state.device_width)
    y = round(display["center_y"] * state.screenshot_height / state.device_height)
    result = adapter.execute_action({"action": "left_click", "coordinate": [x, y]})
    assert result.ok, result.detail
    refreshed = adapter.screen_state()
    assert any(node.get("text") == "Display" for node in refreshed.nodes)
    assert daemon.current_screen == "Display"


def test_live_secure_screen_blocks_input(tmp_path: Path) -> None:
    binary = resolve_mcp_binary(REPO_ROOT)
    if binary is None:
        pytest.skip("build droidpath-mcp or set DROIDPATH_MCP_BIN")
    daemon = MockAndroidDaemon(secure_screen=True).start()
    client = DroidPathClient(
        binary=str(binary),
        daemon_port=daemon.port,
        graph_path=str(tmp_path / "secure.json"),
        env=fake_adb_env(tmp_path),
        timeout=60.0,
    )
    try:
        adapter = ComputerUseAdapter(client)
        state = adapter.screen_state()
        assert state.secure
        assert state.screenshot is None
        result = adapter.execute_action({"action": "left_click", "coordinate": [10, 10]})
        assert result.status == "secure_screen_active"
        assert result.blocked
    finally:
        client.close()
        daemon.stop()
