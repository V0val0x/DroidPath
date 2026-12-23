"""Dedicated tests for launch_app, wait_for and set_slider.

The first block checks client-side validation and the exact wire arguments.
The second block runs the real ``droidpath-mcp`` binary against the mock daemon.
"""

from __future__ import annotations

import json
import math
import time
from typing import Any, Dict, List, Mapping, Optional, Tuple

import pytest

from droidpath import DroidPathClient, ToolResult

from .mock_daemon import MockAndroidDaemon


class Recorder(DroidPathClient):
    def __init__(self) -> None:
        super().__init__(auto_start=False)
        self.calls: List[Tuple[str, Dict[str, Any]]] = []

    def call_tool(
        self,
        name: str,
        arguments: Optional[Mapping[str, Any]] = None,
        *,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        self.calls.append((name, dict(arguments or {})))
        return ToolResult(tool_name=name, text="{}", blocks=(), is_error=False, elapsed_ms=0.0)


# ------------------------------------------------------------- client validation


@pytest.mark.parametrize("package", ["", None, 7])
def test_launch_app_rejects_a_missing_or_non_text_package(package: Any) -> None:
    recorder = Recorder()
    with pytest.raises((ValueError, TypeError), match="package"):
        recorder.launch_app(package)
    assert recorder.calls == []


def test_launch_app_forwards_the_serial() -> None:
    recorder = Recorder()
    recorder.launch_app("com.android.settings", device_serial="emulator-5554")
    assert recorder.calls[-1][1]["device_serial"] == "emulator-5554"
    assert "first_page" not in recorder.calls[-1][1]
    recorder.launch_app("com.android.settings", first_page=True)
    assert recorder.calls[-1][1]["first_page"] is True


@pytest.mark.parametrize("timeout_ms", [-1, 0, 99, 15_001])
def test_wait_for_rejects_timeouts_outside_the_range(timeout_ms: int) -> None:
    recorder = Recorder()
    with pytest.raises(ValueError, match="timeout_ms"):
        recorder.wait_for("Wi-Fi", timeout_ms=timeout_ms)
    assert recorder.calls == []


@pytest.mark.parametrize("timeout_ms", [100, 15_000])
def test_wait_for_accepts_the_range_limits(timeout_ms: int) -> None:
    recorder = Recorder()
    recorder.wait_for("Wi-Fi", timeout_ms=timeout_ms)
    assert recorder.calls[-1][1]["timeout_ms"] == timeout_ms


@pytest.mark.parametrize("timeout_ms", [1.5, "3000", True])
def test_wait_for_rejects_a_non_integer_timeout(timeout_ms: Any) -> None:
    recorder = Recorder()
    with pytest.raises(TypeError, match="timeout_ms"):
        recorder.wait_for("Wi-Fi", timeout_ms=timeout_ms)
    assert recorder.calls == []


@pytest.mark.parametrize("fraction", [-0.001, 1.001, math.nan, math.inf, -math.inf])
def test_set_slider_rejects_a_fraction_outside_zero_to_one(fraction: float) -> None:
    recorder = Recorder()
    with pytest.raises(ValueError, match="fraction"):
        recorder.set_slider(fraction=fraction, text="Brightness")
    assert recorder.calls == []


def test_set_slider_keeps_the_exact_fraction_and_drops_unset_selectors() -> None:
    recorder = Recorder()
    recorder.set_slider(fraction=0.333, content_desc="Volume", device_serial="s1")
    assert recorder.calls[-1] == (
        "android_set_slider",
        {"fraction": 0.333, "content_desc": "Volume", "device_serial": "s1"},
    )


# -------------------------------------------------- real binary + mock daemon


def _screen_with_slider(daemon: MockAndroidDaemon) -> None:
    daemon.reset("Display")


@pytest.mark.integration
def test_wait_for_appears_on_the_live_screen(
    integration_client: DroidPathClient, daemon: MockAndroidDaemon
) -> None:
    _screen_with_slider(daemon)
    result = integration_client.wait_for("Night Light", timeout_ms=3000)
    result.require_ok()
    assert json.loads(result.text)["status"] == "appeared"


@pytest.mark.integration
def test_wait_for_times_out_with_a_structured_status(
    integration_client: DroidPathClient, daemon: MockAndroidDaemon
) -> None:
    _screen_with_slider(daemon)
    started = time.monotonic()
    result = integration_client.wait_for("No such label", timeout_ms=300)
    result.require_ok()
    payload = json.loads(result.text)
    assert payload["status"] == "timeout"
    assert payload["matched"] is False
    assert time.monotonic() - started < 10


@pytest.mark.integration
def test_wait_for_disappeared_is_immediate_for_an_absent_label(
    integration_client: DroidPathClient, daemon: MockAndroidDaemon
) -> None:
    _screen_with_slider(daemon)
    result = integration_client.wait_for("No such label", state="disappeared", timeout_ms=1000)
    result.require_ok()
    assert json.loads(result.text)["status"] == "disappeared"


@pytest.mark.integration
def test_set_slider_sends_a_swipe_at_the_computed_position(
    integration_client: DroidPathClient, daemon: MockAndroidDaemon
) -> None:
    _screen_with_slider(daemon)
    # "Brightness level" spans x 40..1000 on the Display screen.
    result = integration_client.set_slider(fraction=0.5, text="Brightness level")
    result.require_ok()
    payload = json.loads(result.text)
    assert payload["status"] == "slider_set"
    assert payload["x"] == 520
    swipes = [c for c in daemon.commands if c.get("cmd") == "swipe"]
    assert len(swipes) == 1
    assert swipes[0]["x2"] == 521
    assert swipes[0]["y1"] == swipes[0]["y2"]


@pytest.mark.integration
def test_set_slider_for_an_unknown_slider_is_a_tool_error_without_input(
    integration_client: DroidPathClient, daemon: MockAndroidDaemon
) -> None:
    _screen_with_slider(daemon)
    result = integration_client.set_slider(fraction=0.5, text="No such slider")
    assert result.is_error
    assert "not found" in result.text
    assert not [c for c in daemon.commands if c.get("cmd") == "swipe"]


@pytest.mark.integration
def test_set_slider_stops_at_the_hazard_gate_until_confirmed(
    integration_client: DroidPathClient, daemon: MockAndroidDaemon
) -> None:
    daemon.screens = {
        **daemon.screens,
        "Pay": [
            {**daemon.screens["Display"][1], "text": "Slide to pay", "index": 0},
        ],
    }
    daemon.reset("Pay")
    blocked = integration_client.set_slider(fraction=1.0, text="Slide to pay")
    assert json.loads(blocked.text)["status"] == "requires_confirmation"
    assert not [c for c in daemon.commands if c.get("cmd") == "swipe"]

    done = integration_client.set_slider(fraction=1.0, text="Slide to pay", confirmed=True)
    done.require_ok()
    assert len([c for c in daemon.commands if c.get("cmd") == "swipe"]) == 1


@pytest.mark.integration
def test_launch_app_blank_package_is_rejected_by_the_server(
    integration_client: DroidPathClient,
) -> None:
    result = integration_client.call_tool("android_launch_app", {"package": "   "})
    assert result.is_error
    assert "Missing 'package'" in result.text


@pytest.mark.integration
def test_launch_app_hazard_gate_blocks_before_adb(
    integration_client: DroidPathClient,
) -> None:
    blocked = integration_client.launch_app("com.pay.app")
    assert json.loads(blocked.text)["status"] == "requires_confirmation"
