"""v2.6 client surface: opt-in timing/vision flags and the new tool wrappers."""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Tuple

import pytest

from droidpath import DroidPathClient, ToolResult


class Recorder(DroidPathClient):
    """Records ``call_tool`` arguments instead of spawning ``droidpath-mcp``."""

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
        return ToolResult(
            tool_name=name,
            text="{}",
            blocks=(),
            is_error=False,
            elapsed_ms=0.0,
        )


def sent(recorder: Recorder) -> Dict[str, Any]:
    return recorder.calls[-1][1]


def test_timing_and_vision_flags_are_opt_in() -> None:
    recorder = Recorder()

    recorder.tap_element(text="OK")
    args = sent(recorder)
    assert "natural_timing" not in args
    assert "timing_seed" not in args
    assert "auto_vision_fallback" not in args

    recorder.tap_element(text="OK", natural_timing=True)
    args = sent(recorder)
    assert args["natural_timing"] is True
    assert "timing_seed" not in args

    recorder.tap_element(text="OK", natural_timing=True, timing_seed=7)
    args = sent(recorder)
    assert args["natural_timing"] is True
    assert args["timing_seed"] == 7

    recorder.tap_element(text="OK", auto_vision_fallback=True)
    args = sent(recorder)
    assert args["auto_vision_fallback"] is True
    assert "natural_timing" not in args

    recorder.get_ui_tree()
    args = sent(recorder)
    assert "auto_vision_fallback" not in args
    assert args["include_vision"] is False
    recorder.get_ui_tree(auto_vision_fallback=True)
    assert sent(recorder)["auto_vision_fallback"] is True

    recorder.explore_and_click("Battery")
    assert "auto_vision_fallback" not in sent(recorder)
    recorder.explore_and_click("Battery", auto_vision_fallback=True)
    assert sent(recorder)["auto_vision_fallback"] is True

    recorder.swipe(10, 20, 10, 200, natural_timing=True)
    assert sent(recorder)["natural_timing"] is True
    recorder.type_text("hi", natural_timing=True)
    assert sent(recorder)["natural_timing"] is True


def test_timing_seed_without_natural_timing_is_rejected() -> None:
    recorder = Recorder()
    with pytest.raises(ValueError, match="timing_seed"):
        recorder.tap_element(text="OK", timing_seed=1)
    with pytest.raises(ValueError, match="timing_seed"):
        recorder.swipe(0, 0, 10, 10, timing_seed=1)
    with pytest.raises(ValueError, match="timing_seed"):
        recorder.type_text("hi", timing_seed=1)


def test_timing_and_vision_values_are_type_checked() -> None:
    recorder = Recorder()
    with pytest.raises(TypeError, match="natural_timing"):
        recorder.tap_element(text="OK", natural_timing="yes")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="timing_seed"):
        recorder.tap_element(text="OK", natural_timing=True, timing_seed=True)
    with pytest.raises(ValueError, match="timing_seed"):
        recorder.tap_element(text="OK", natural_timing=True, timing_seed=-1)
    with pytest.raises(TypeError, match="auto_vision_fallback"):
        recorder.tap_element(text="OK", auto_vision_fallback=1)  # type: ignore[arg-type]


def test_launch_app_arguments_and_validation() -> None:
    recorder = Recorder()
    recorder.launch_app("com.android.settings")
    assert sent(recorder) == {"package": "com.android.settings", "confirmed": False}
    recorder.launch_app("com.android.settings", confirmed=True)
    assert sent(recorder)["confirmed"] is True
    with pytest.raises(ValueError, match="package"):
        recorder.launch_app("")
    with pytest.raises(TypeError, match="confirmed"):
        recorder.launch_app("com.android.settings", confirmed="yes")  # type: ignore[arg-type]


def test_wait_for_arguments_and_validation() -> None:
    recorder = Recorder()
    recorder.wait_for("Wi-Fi")
    assert sent(recorder) == {"text": "Wi-Fi", "state": "appeared", "timeout_ms": 3000}
    recorder.wait_for(content_desc="Close", state="disappeared", timeout_ms=100)
    assert sent(recorder) == {
        "content_desc": "Close",
        "state": "disappeared",
        "timeout_ms": 100,
    }
    with pytest.raises(ValueError, match="text or content_desc"):
        recorder.wait_for()
    with pytest.raises(ValueError, match="timeout_ms"):
        recorder.wait_for("Wi-Fi", timeout_ms=99)
    with pytest.raises(ValueError, match="timeout_ms"):
        recorder.wait_for("Wi-Fi", timeout_ms=15_001)


def test_set_slider_arguments_and_validation() -> None:
    recorder = Recorder()
    recorder.set_slider(fraction=0.25, text="Brightness")
    assert sent(recorder) == {"fraction": 0.25, "text": "Brightness"}
    recorder.set_slider(fraction=1.0, resource_id="android:id/seekbar")
    assert sent(recorder) == {"fraction": 1.0, "resource_id": "android:id/seekbar"}
    recorder.set_slider(fraction=0.0, content_desc="Volume")
    assert sent(recorder) == {"fraction": 0.0, "content_desc": "Volume"}

    for fraction in (1.5, -0.1):
        with pytest.raises(ValueError, match="fraction"):
            recorder.set_slider(fraction=fraction, text="Brightness")
    with pytest.raises(ValueError, match="text, resource_id or content_desc"):
        recorder.set_slider(fraction=0.5)


def test_confirmed_is_sent_only_when_set() -> None:
    recorder = Recorder()
    recorder.tap_element(text="Pay")
    assert sent(recorder) == {"text": "Pay"}
    recorder.tap_element(text="Pay", confirmed=True)
    assert sent(recorder) == {"text": "Pay", "confirmed": True}
    recorder.set_slider(fraction=1.0, text="Slide to pay", confirmed=True)
    assert sent(recorder)["confirmed"] is True
    recorder.swipe(10, 20, 10, 200)
    assert "confirmed" not in sent(recorder)
    recorder.swipe(10, 20, 10, 200, confirmed=True)
    assert sent(recorder)["confirmed"] is True
    recorder.type_text("hi")
    assert "confirmed" not in sent(recorder)
    recorder.type_text("hi", press_enter=True, confirmed=True)
    assert sent(recorder)["confirmed"] is True
    recorder.keyevent("ENTER")
    assert "confirmed" not in sent(recorder)
    recorder.keyevent("ENTER", confirmed=True)
    assert sent(recorder)["confirmed"] is True
    with pytest.raises(TypeError, match="confirmed"):
        recorder.tap_element(text="Pay", confirmed="yes")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="confirmed"):
        recorder.swipe(0, 0, 10, 10, confirmed="yes")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="confirmed"):
        recorder.type_text("hi", confirmed=1)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="confirmed"):
        recorder.keyevent("ENTER", confirmed=1)  # type: ignore[arg-type]
