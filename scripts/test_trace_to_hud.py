"""Tests for scripts/trace_to_hud.py (no ffmpeg/device needed)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trace_to_hud as tth


def test_convert_trace_jsonl_handles_safety_gates_and_monotonic_ts(tmp_path: Path):
    trace = tmp_path / "trace.jsonl"
    rows = [
        {
            "seq": 1,
            "ts": "2027-01-02T01:00:00+00:00",
            "tool": "android_get_ui_tree",
            "duration_ms": 37.68,
            "is_error": False,
            "result_preview": "app: com.droidpath.demo.vault",
        },
        {
            "seq": 2,
            "ts": "2027-01-02T01:00:02.500+00:00",
            "tool": "android_tap_element",
            "duration_ms": 14.0,
            "is_error": False,
            "result_preview": '{"status":"requires_confirmation","blocked_action":"Confirm Transfer $4,900"}',
        },
        {
            "seq": 3,
            "ts": "2027-01-02T01:00:04.000+00:00",
            "tool": "android_get_ui_tree",
            "duration_ms": 8.0,
            "is_error": False,
            "result_preview": '{"status":"secure_screen_active","code":"SECURE_SCREEN_ACTIVE"}',
        },
    ]
    trace.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    out = tth.convert_trace_jsonl(trace)
    assert len(out["calls"]) == 3
    assert out["blocked_count"] == 1
    assert out["secure_count"] == 1
    assert out["calls"][0]["t"] == 0.0
    assert out["calls"][1]["t"] == 2.5
    assert out["calls"][1]["blocked"] is True
    assert out["calls"][2]["secure"] is True
    assert out["finish_s"] > 4.0


def test_render_hud_dry_run(tmp_path: Path):
    trace = tmp_path / "trace.jsonl"
    trace.write_text(
        json.dumps({"seq": 1, "ts": "2027-01-02T01:00:00Z", "tool": "android_batch_actions", "duration_ms": 22}) + "\n",
        encoding="utf-8",
    )
    res = tth.render_hud_video(tmp_path / "phone.mp4", trace, tmp_path / "hud.mp4", dry_run=True)
    assert res["events"]["calls"][0]["tool"] == "android_batch_actions"


def test_select_flag_state_tracks_latest_event():
    calls = [
        {"blocked": False, "secure": False},
        {"blocked": True, "secure": False},
        {"blocked": False, "secure": True},
    ]
    assert tth._select_flag_state([]) == "live"
    assert tth._select_flag_state(calls[:1]) == "live"
    assert tth._select_flag_state(calls[:2]) == "blocked"
    assert tth._select_flag_state(calls[:3]) == "secure"


def test_render_hud_missing_video_raises(tmp_path: Path):
    trace = tmp_path / "trace.jsonl"
    trace.write_text(
        json.dumps({"seq": 1, "ts": "2027-01-02T01:00:00Z", "tool": "android_get_ui_tree", "duration_ms": 10}) + "\n",
        encoding="utf-8",
    )
    import pytest

    with pytest.raises(FileNotFoundError, match="input video not found"):
        tth.render_hud_video(tmp_path / "missing.mp4", trace, tmp_path / "out" / "hud.mp4", dry_run=False)


def test_render_hud_non_positive_fps_raises(tmp_path: Path):
    trace = tmp_path / "trace.jsonl"
    trace.write_text(
        json.dumps({"seq": 1, "ts": "2027-01-02T01:00:00Z", "tool": "android_get_ui_tree", "duration_ms": 10}) + "\n",
        encoding="utf-8",
    )
    import pytest

    with pytest.raises(ValueError, match="fps must be positive"):
        tth.render_hud_video(tmp_path / "phone.mp4", trace, tmp_path / "hud.mp4", fps=0, dry_run=True)


def test_truncate_line_appends_ellipsis():
    short = "[01.20s] android_get_ui_tree"
    assert tth._truncate_line(short, max_chars=58) == short
    long_line = "[12.00s] android_explore_and_click_super_long_diagnostic_tool_name_12"
    truncated = tth._truncate_line(long_line, max_chars=58)
    assert len(truncated) <= 58
    assert truncated.endswith("...")
