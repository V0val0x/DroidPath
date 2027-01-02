"""Protocol and result-parsing tests that do not require the Rust binary."""

from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Iterator

import pytest

from droidpath import (
    DroidPathClient,
    DroidPathConnectionError,
    DroidPathError,
    DroidPathProtocolError,
    DroidPathRpcError,
    DroidPathTimeout,
    DroidPathToolError,
    StoredSetting,
)

FAKE_SERVER = Path(__file__).parent / "fake_mcp_server.py"
EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture()
def fake_client() -> Iterator[DroidPathClient]:
    client = DroidPathClient(
        args=[sys.executable, str(FAKE_SERVER)],
        timeout=5.0,
        start_timeout=5.0,
    )
    try:
        yield client
    finally:
        client.close()


def test_initialize_metadata(fake_client: DroidPathClient) -> None:
    assert fake_client.started
    assert fake_client.server_info is not None
    assert fake_client.server_info.name == "fake-mcp"
    assert fake_client.server_info.version == "9.9.9"
    assert fake_client.server_info.protocol_version == "2025-03-26"


def test_list_tools_returns_all_sixteen(fake_client: DroidPathClient) -> None:
    tools = fake_client.list_tools()
    assert len(tools) == 18
    assert {tool.name for tool in tools} == {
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
        "android_batch_actions",
        "android_run_skill",
    }
    assert all(tool.input_schema["type"] == "object" for tool in tools)


def test_navigate_to_node_by_target_hash(fake_client: DroidPathClient) -> None:
    result = fake_client.navigate_to_node(target_hash="0x1234", max_steps=1)
    payload = result.data
    assert isinstance(payload, dict)
    assert payload["echo"]["target_hash"] == "0x1234"
    assert "target" not in payload["echo"]


def test_typed_wrappers_forward_arguments(fake_client: DroidPathClient) -> None:
    result = fake_client.navigate_to_node("Display > Night Light", auto_explore=True)
    payload = result.data
    assert isinstance(payload, dict)
    assert payload["echo"]["target"] == "Display > Night Light"
    assert payload["echo"]["auto_explore"] is True

    result = fake_client.tap_element(x=10, y=20)
    assert isinstance(result.data, dict)
    assert result.data["echo"] == {"x": 10, "y": 20}


def test_list_devices_returns_device_rows(fake_client: DroidPathClient) -> None:
    result = fake_client.list_devices()
    assert result.tool_name == "android_list_devices"


def test_tool_error_is_returned_not_raised(fake_client: DroidPathClient) -> None:
    result = fake_client.call_tool("test_error")
    assert result.is_error is True
    with pytest.raises(DroidPathToolError):
        result.require_ok()


def test_image_block_decoding(fake_client: DroidPathClient, tmp_path: Path) -> None:
    result = fake_client.call_tool("test_image")
    image = result.image
    assert image is not None
    assert image.mime_type == "image/jpeg"
    assert image.raw_bytes == b"hello"
    assert image.size_bytes == 5
    target = image.save(tmp_path / "nested" / "frame.jpg")
    assert target.read_bytes() == b"hello"
    assert image.data_uri().startswith("data:image/jpeg;base64,")


def test_plain_text_and_malformed_json(fake_client: DroidPathClient) -> None:
    plain = fake_client.call_tool("test_plain")
    assert plain.data == "Tapped (10, 20)"
    assert plain.status is None

    malformed = fake_client.call_tool("test_malformed_payload")
    assert malformed.data == "{not json"


def test_list_payload_nodes(fake_client: DroidPathClient) -> None:
    result = fake_client.call_tool("test_list")
    assert result.nodes == [{"text": "a"}, {"text": "b"}]


def test_timeout_then_client_recovers(fake_client: DroidPathClient) -> None:
    with pytest.raises(DroidPathTimeout):
        fake_client.call_tool("test_slow", {"delay": 1.0}, timeout=0.15)
    # The late response must be discarded, and the client must remain usable.
    stats = fake_client.graph_stats()
    assert isinstance(stats.data, dict)
    assert stats.data["vertex_count"] == 42


def test_rpc_error_surfaces_code_and_data(fake_client: DroidPathClient) -> None:
    with pytest.raises(DroidPathRpcError) as excinfo:
        fake_client.call_tool("test_rpc_error")
    assert excinfo.value.code == -32000
    assert excinfo.value.message == "intentional"
    assert excinfo.value.data == {"x": 1}


def test_bad_envelope_is_protocol_error(fake_client: DroidPathClient) -> None:
    with pytest.raises(DroidPathProtocolError):
        fake_client.call_tool("test_bad_envelope")


def test_missing_content_is_protocol_error(fake_client: DroidPathClient) -> None:
    with pytest.raises(DroidPathProtocolError):
        fake_client.call_tool("test_no_content")


def test_out_of_order_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_OUT_OF_ORDER", "1")
    client = DroidPathClient(
        args=[sys.executable, str(FAKE_SERVER)],
        timeout=5.0,
        env={"FAKE_OUT_OF_ORDER": "1"},
    )
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            slow = pool.submit(client.call_tool, "test_slow", {"delay": 0.4})
            fast = pool.submit(client.call_tool, "test_slow", {"delay": 0.01})
            assert fast.result(timeout=5).text == "slow ok"
            assert slow.result(timeout=5).text == "slow ok"
    finally:
        client.close()


def test_process_crash_fails_pending_request() -> None:
    client = DroidPathClient(
        args=[sys.executable, str(FAKE_SERVER)],
        timeout=5.0,
    )
    try:
        with pytest.raises(DroidPathConnectionError):
            client.call_tool("test_crash")
        assert not client.started
    finally:
        client.close()


def test_malformed_boot_line_is_logged_but_tolerated() -> None:
    client = DroidPathClient(
        args=[sys.executable, str(FAKE_SERVER)],
        timeout=5.0,
        env={"FAKE_MALFORMED_BOOT": "1"},
    )
    try:
        assert any("malformed" in warning for warning in client.protocol_warnings)
        assert client.server_info is not None
    finally:
        client.close()


def test_initialize_method_not_found_is_tolerated() -> None:
    client = DroidPathClient(
        args=[sys.executable, str(FAKE_SERVER)],
        timeout=5.0,
        env={"FAKE_INITIALIZE_NOT_FOUND": "1"},
    )
    try:
        assert client.server_info is None
        assert len(client.list_tools()) == 18
    finally:
        client.close()


def test_double_start_and_double_close(fake_client: DroidPathClient) -> None:
    first = fake_client._proc
    fake_client.start()
    assert fake_client._proc is first
    fake_client.close()
    assert not fake_client.started
    fake_client.close()
    with pytest.raises(DroidPathConnectionError):
        fake_client.graph_stats()


def test_deploy_builds_and_runs_daemon_deploy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    executable = tmp_path / ("droidpath-mcp.exe" if sys.platform == "win32" else "droidpath-mcp")
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    calls: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    client = DroidPathClient(
        binary=str(executable),
        auto_start=False,
        daemon_port=27189,
    )
    result = client.deploy(serial="mock1234", timeout=3.0)
    assert result == {"ok": True}
    assert calls
    command = calls[0]
    assert command[:2] == [str(executable), "deploy"]
    assert "--serial" in command and "mock1234" in command
    assert "--daemon-port" in command and "27189" in command


def test_missing_binary_is_configuration_error() -> None:
    client = DroidPathClient(binary="/definitely/not/here/droidpath-mcp", auto_start=False)
    with pytest.raises(DroidPathError):
        client.start()


def test_stderr_tail_is_captured() -> None:
    script = Path(__file__).parent / "fake_mcp_server.py"
    client = DroidPathClient(args=[sys.executable, str(script)], timeout=5.0)
    try:
        # The fake server does not write to stderr; the accessor must still be safe.
        assert client.stderr_tail == []
    finally:
        client.close()


def test_unknown_tool_error_payload_shape(fake_client: DroidPathClient) -> None:
    result = fake_client.call_tool("unknown_tool", {"a": 1})
    assert isinstance(result.data, dict)
    assert result.data["name"] == "unknown_tool"


def test_long_press_sends_arguments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    log = tmp_path / "rpc.log"
    monkeypatch.setenv("FAKE_RPC_LOG", str(log))
    client = DroidPathClient(args=[sys.executable, str(FAKE_SERVER)], timeout=5.0)
    try:
        client.long_press("Wi-Fi")
        client.long_press(x=10, y=20, duration_ms=900, confirmed=True)
        with pytest.raises(ValueError):
            client.long_press(duration_ms=600)
        with pytest.raises(ValueError):
            client.long_press("Wi-Fi", duration_ms=100)
    finally:
        client.close()
    calls = [
        json.loads(line)["params"]
        for line in log.read_text(encoding="utf-8").splitlines()
        if json.loads(line).get("method") == "tools/call"
    ]
    assert [c["name"] for c in calls] == ["android_long_press"] * 2
    assert calls[0]["arguments"] == {"label": "Wi-Fi", "duration_ms": 600}
    assert calls[1]["arguments"] == {
        "x": 10,
        "y": 20,
        "duration_ms": 900,
        "confirmed": True,
    }


def test_open_url_sends_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    log = tmp_path / "rpc.log"
    monkeypatch.setenv("FAKE_RPC_LOG", str(log))
    client = DroidPathClient(args=[sys.executable, str(FAKE_SERVER)], timeout=5.0)
    try:
        client.open_url("https://example.com/a?b=1")
        client.open_url("https://pay.example.com/checkout", device_serial="emu-1", confirmed=True)
        with pytest.raises(ValueError):
            client.open_url("")
    finally:
        client.close()
    calls = [
        json.loads(line)["params"]
        for line in log.read_text(encoding="utf-8").splitlines()
        if json.loads(line).get("method") == "tools/call"
    ]
    assert [c["name"] for c in calls] == ["android_open_url"] * 2
    assert calls[0]["arguments"] == {"url": "https://example.com/a?b=1"}
    assert calls[1]["arguments"] == {
        "url": "https://pay.example.com/checkout",
        "confirmed": True,
        "device_serial": "emu-1",
    }


def test_screen_info_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    log = tmp_path / "rpc.log"
    monkeypatch.setenv("FAKE_RPC_LOG", str(log))
    client = DroidPathClient(args=[sys.executable, str(FAKE_SERVER)], timeout=5.0)
    try:
        client.screen_info()
        client.screen_info(device_serial="emu-1")
    finally:
        client.close()
    calls = [
        json.loads(line)["params"]
        for line in log.read_text(encoding="utf-8").splitlines()
        if json.loads(line).get("method") == "tools/call"
    ]
    assert [c["name"] for c in calls] == ["android_get_screen_info"] * 2
    assert calls[0]["arguments"] == {}
    assert calls[1]["arguments"] == {"device_serial": "emu-1"}


def test_get_setting_is_typed(fake_client: DroidPathClient) -> None:
    bluetooth = fake_client.get_setting("bluetooth_on", device_serial="emu-1")
    assert bluetooth == StoredSetting("bluetooth_on", "0", False, "emu-1")
    brightness = fake_client.get_setting("screen_brightness")
    assert brightness.value == "102" and brightness.on is None
    with pytest.raises(DroidPathToolError, match="must be one of"):
        fake_client.get_setting("android_id")
    with pytest.raises(ValueError):
        fake_client.get_setting("")


def test_basic_example_wait_for_label_cycle(fake_client: DroidPathClient) -> None:
    sys.path.insert(0, str(EXAMPLES_DIR))
    try:
        from basic import wait_for_label_cycle  # type: ignore[import-not-found]
    finally:
        sys.path.remove(str(EXAMPLES_DIR))

    result = wait_for_label_cycle(fake_client, "Night Light")
    assert result.tool_name == "android_wait_for"
    assert isinstance(result.data, dict)
    assert result.data["echo"] == {
        "text": "Night Light",
        "state": "disappeared",
        "timeout_ms": 3000,
    }
