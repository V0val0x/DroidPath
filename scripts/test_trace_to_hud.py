"""Tests for scripts/trace_to_hud.py (no ffmpeg/device needed)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trace_to_hud as tth  # noqa: E402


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
