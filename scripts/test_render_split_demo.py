"""Tests for scripts/render_split_demo.py (no device, no network)."""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import render_split_demo as demo  # noqa: E402

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------


def test_layout_16_9_is_side_by_side():
    layout = demo.compute_layout("16:9", has_graph=False)
    assert (layout.width, layout.height) == (1920, 1080)
    assert layout.left == demo.Rect(0, 0, 960, 1080)
    assert layout.right == demo.Rect(960, 0, 960, 1080)
    assert layout.right.x == layout.left.x + layout.left.width
    assert layout.graph is None


def test_layout_16_9_graph_is_inset_in_right_panel():
    layout = demo.compute_layout("16:9", has_graph=True)
    graph = layout.graph
    assert graph is not None
    assert graph.x >= layout.right.x
    assert graph.y >= layout.right.y
    assert graph.x + graph.width <= layout.right.x + layout.right.width
    assert graph.y + graph.height <= layout.right.y + layout.right.height


def test_layout_9_16_stacks_and_puts_graph_under_right():
    layout = demo.compute_layout("9:16", has_graph=True)
    assert (layout.width, layout.height) == (1080, 1920)
    assert layout.left.y == 0
    assert layout.right.y == layout.left.y + layout.left.height
    assert layout.graph is not None
    assert layout.graph.y == layout.right.y + layout.right.height
    assert layout.graph.y + layout.graph.height == 1920


def test_layout_9_16_without_graph_fills_the_frame():
    layout = demo.compute_layout("9:16", has_graph=False)
    assert layout.left.height + layout.right.height == 1920
    assert layout.graph is None


def test_unknown_format_is_rejected():
    with pytest.raises(demo.RenderError):
        demo.compute_layout("4:3", has_graph=False)


# ---------------------------------------------------------------------------
# Events, counters and timers
# ---------------------------------------------------------------------------


def events_payload():
    return {
        "finish_s": 12.4,
        "calls": [
            {"t": 3.0, "cost_usd": 0.002},
            {"t": 1.2, "cost_usd": 0.004},
        ],
    }


def test_parse_events_sorts_calls():
    events = demo.parse_events_payload(events_payload())
    assert events.finish_s == 12.4
    assert [call.t for call in events.calls] == [1.2, 3.0]


def test_parse_events_rejects_bad_documents():
    for payload in (
        [],
        {},
        {"finish_s": -1},
        {"finish_s": True},
        {"finish_s": 1, "calls": "nope"},
        {"finish_s": 1, "calls": [{"t": 1}]},
        {"finish_s": 1, "calls": [{"t": -1, "cost_usd": 0}]},
    ):
        with pytest.raises(demo.RenderError):
            demo.parse_events_payload(payload)


def test_load_events_reports_json_errors(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(demo.RenderError):
        demo.load_events(str(bad))


def test_state_at_counts_calls_and_cost():
    events = demo.parse_events_payload(events_payload())
    assert demo.state_at(events, 0.0) == (0, 0.0)
    assert demo.state_at(events, 1.2) == (1, 0.004)
    assert demo.state_at(events, 2.9) == (1, 0.004)
    calls, cost = demo.state_at(events, 3.0)
    assert calls == 2
    assert cost == pytest.approx(0.006)


def test_timer_stops_at_finish_time():
    assert demo.format_timer_at(12.4, 5.0) == "5.0s"
    assert demo.format_timer_at(12.4, 12.39) == "12.3s"
    assert demo.format_timer_at(12.4, 20.0) == "12.4s"
    assert demo.timer_tenths(12.4, 20.0) == 124


def test_overlay_lines_only_show_counters_with_events():
    layout = demo.compute_layout("16:9", has_graph=False)
    plain = demo.make_side_plan(layout.left, 5.0, None)
    assert demo.overlay_lines(plain, 2.0) == ["2.0s"]
    events = demo.parse_events_payload(events_payload())
    with_events = demo.make_side_plan(layout.left, 5.0, events)
    assert demo.overlay_lines(with_events, 2.0) == [
        "2.0s",
        "Calls: 1",
        "Cost: $0.004",
    ]


def test_overlay_samples_cover_the_timeline():
    layout = demo.compute_layout("16:9", has_graph=False)
    side = demo.make_side_plan(layout.left, 0.35, None)
    samples = list(demo.overlay_samples(side, 0.35))
    assert len(samples) == 4
    assert samples[0][0] == 0.0
    assert samples[-1][1] == pytest.approx(0.35)


# ---------------------------------------------------------------------------
# Escaping and text expressions
# ---------------------------------------------------------------------------


def test_escape_filter_value():
    assert demo.escape_filter_value("a:b,c'd\\e") == "a\\:b\\,c\\'d\\\\e"
    assert demo.escape_filter_value("line 1\nline 2") == "line 1 line 2"


def test_escape_ass_text():
    assert demo.escape_ass_text("a{b}\\c") == "a\\{b\\}\\\\c"
    assert demo.escape_ass_text("one\ntwo") == "one two"


def test_timer_text_expression_clamps_at_finish():
    text = demo.timer_text_expr(12.4)
    assert "min(floor(t*10)\\,124)" in text
    assert text.endswith("s")


def test_calls_and_cost_expressions_use_events():
    events = demo.parse_events_payload(events_payload())
    calls = demo.calls_text_expr(events)
    assert "gte(t\\,1.2)+gte(t\\,3.0)" in calls
    cost = demo.cost_text_expr(events)
    assert "gte(t\\,1.2)*0.004" in cost
    assert "gte(t\\,3.0)*0.002" in cost
    assert cost.startswith("$")


def test_drawtext_overlays_include_timer_and_optional_counters():
    layout = demo.compute_layout("16:9", has_graph=True)
    events = demo.parse_events_payload(events_payload())
    left = demo.make_side_plan(layout.left, 5.0, None, "Screenshot loop")
    right = demo.make_side_plan(layout.right, 3.0, events, "DroidPath")
    filters = demo.drawtext_overlays(layout, left, right, modeled=True)
    joined = "\n".join(filters)
    assert joined.count("drawtext=") == len(filters)
    assert "Calls\\: " in joined
    assert "Cost\\: " in joined
    assert "modeled cost" in joined
    assert "Screenshot loop" in joined
    plain = demo.drawtext_overlays(layout, left, demo.make_side_plan(layout.right, 3.0, None), modeled=False)
    plain_joined = "\n".join(plain)
    assert "Calls" not in plain_joined
    assert "Cost" not in plain_joined
    assert "modeled cost" not in plain_joined


# ---------------------------------------------------------------------------
# ASS fallback and FFmpeg graph
# ---------------------------------------------------------------------------


def test_choose_text_renderer_prefers_drawtext():
    assert demo.choose_text_renderer({"drawtext", "ass"}) == "drawtext"
    assert demo.choose_text_renderer({"ass"}) == "ass"
    assert demo.choose_text_renderer({"subtitles"}) == "ass"


def test_choose_text_renderer_falls_back_to_bitmap():
    assert demo.choose_text_renderer({"scale", "overlay"}) == "bitmap"


# ---------------------------------------------------------------------------
# Bitmap font fallback
# ---------------------------------------------------------------------------


def test_bitmap_font_glyphs_are_well_formed():
    for char, rows in demo.FONT_5x7.items():
        lines = rows.split("/")
        assert len(lines) == 7, char
        assert all(len(line) == 5 for line in lines), char
        assert all(set(line) <= {"#", "."} for line in lines), char


def test_bitmap_font_covers_every_overlay_string():
    layout = demo.compute_layout("16:9", has_graph=False)
    events = demo.parse_events_payload(events_payload())
    plans = [
        demo.make_side_plan(
            layout.left, 12.4, events, "Screenshot loop $ ~ (x) - / 9:16"
        ),
        demo.make_side_plan(layout.right, 3.0, None, "DroidPath"),
    ]
    strings = ["modeled cost"]
    for plan in plans:
        for _, _, lines in demo.overlay_samples(plan, 12.4):
            strings.extend(lines)
        if plan.label:
            strings.append(plan.label)
    missing = sorted(
        {char for text in strings for char in text if char not in demo.FONT_5x7}
    )
    assert missing == []


def test_bitmap_glyph_pixels_are_drawn():
    bitmap = demo.Bitmap(
        demo.GLYPH_WIDTH * demo.FONT_SCALE,
        demo.GLYPH_HEIGHT * demo.FONT_SCALE,
    )
    demo.draw_text(bitmap, 0, 0, "H")
    scale = demo.FONT_SCALE
    assert bitmap.get_pixel(0, 0) == demo.TEXT_COLOR
    assert bitmap.get_pixel(scale, 0)[3] == 0
    assert bitmap.get_pixel(4 * scale, 0) == demo.TEXT_COLOR


def test_bitmap_unknown_character_draws_a_box():
    assert demo.glyph_rows("\u0416") == demo.BOX_GLYPH
    bitmap = demo.Bitmap(
        demo.GLYPH_WIDTH * demo.FONT_SCALE,
        demo.GLYPH_HEIGHT * demo.FONT_SCALE,
    )
    demo.draw_text(bitmap, 0, 0, "\u0416")
    assert bitmap.get_pixel(0, 0) == demo.TEXT_COLOR


def test_bitmap_overlays_write_png_strips(tmp_path):
    layout = demo.compute_layout("16:9", has_graph=False)
    events = demo.parse_events_payload(events_payload())
    left = demo.make_side_plan(layout.left, 1.0, None, "Left")
    right = demo.make_side_plan(layout.right, 1.0, events, "Right")
    overlays = demo.build_bitmap_overlays(
        str(tmp_path), layout, left, right, True, 1.0
    )
    # Two text sequences, two labels and the modeled caption.
    assert len(overlays) == 5
    frames = sorted(tmp_path.glob("left-text-*.png"))
    assert len(frames) == 10
    assert frames[0].read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_ass_document_has_timer_counters_and_caption():
    layout = demo.compute_layout("9:16", has_graph=True)
    events = demo.parse_events_payload(events_payload())
    left = demo.make_side_plan(layout.left, 2.0, None, "Screenshot loop")
    right = demo.make_side_plan(layout.right, 1.0, events, "DroidPath")
    document = demo.build_ass_document(layout, left, right, True, 2.0)
    assert "PlayResX: 1080" in document
    assert "PlayResY: 1920" in document
    assert "\\pos(" in document
    assert "Calls: 1" in document
    assert "Cost: $0.004" in document
    assert "modeled cost" in document
    assert "Screenshot loop" in document
    assert "2.0s" in document


def test_ass_filter_uses_available_filter():
    assert demo.ass_filter("/tmp/x.ass", {"ass"}).startswith("ass=filename=")
    assert demo.ass_filter("/tmp/x.ass", {"subtitles"}).startswith(
        "subtitles=filename="
    )


def test_base_graph_uses_layout_and_freezes_the_shorter_side():
    layout = demo.compute_layout("16:9", has_graph=True)
    graph, label = demo.build_base_graph(layout, 2.0, 1.0, 2.0, 2.0)
    assert label == "base"
    assert "hstack=inputs=2" in graph
    assert "tpad=stop_mode=clone:stop_duration=1.000" in graph
    assert "overlay=1576:876" in graph
    assert graph.startswith("[0:v]scale=960:1080") and ":ow-iw:(oh-ih)/2:" in graph
    assert "scale=960:1080" in graph
    assert "scale=320:180" in graph


def test_base_graph_stacks_for_vertical():
    layout = demo.compute_layout("9:16", has_graph=False)
    graph, label = demo.build_base_graph(layout, 2.0, 2.0, 2.0)
    assert label == "base"
    assert "vstack=inputs=2" in graph
    assert "hstack" not in graph
    assert "scale=1080:960" in graph


def test_vertical_graph_is_padded_to_full_frame():
    layout = demo.compute_layout("9:16", has_graph=True)
    graph, label = demo.build_base_graph(layout, 2.0, 2.0, 2.0, 2.0)
    assert label == "base"
    assert "pad=1080:1920:0:0" in graph
    assert "overlay=0:1600" in graph


def test_full_graph_appends_text_and_output_format():
    layout = demo.compute_layout("16:9", has_graph=False)
    graph = demo.build_full_graph(
        layout, 2.0, 2.0, 2.0, None, ["drawtext=text='hi'"]
    )
    assert "drawtext=text='hi'" in graph
    assert graph.endswith("format=yuv420p[out]")


def test_ffmpeg_command_is_an_argument_list_without_a_shell():
    command = demo.build_ffmpeg_command(
        "ffmpeg", "left.mp4", "right.mp4", "out.mp4", "graph", "graph.png", True, 2.0
    )
    assert isinstance(command, list)
    assert command[0] == "ffmpeg"
    assert "-filter_complex" in command
    assert "-loop" in command
    assert command.index("right.mp4") < command.index("-loop")
    assert command.index("-loop") < command.index("graph.png")
    assert command[-1] == "out.mp4"


# ---------------------------------------------------------------------------
# End-to-end: real ffmpeg, real ffprobe
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    if not (FFMPEG and FFPROBE):
        pytest.skip("ffmpeg or ffprobe is missing")
    folder = tmp_path_factory.mktemp("split-demo")
    left = folder / "left.mp4"
    right = folder / "right.mp4"
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15:duration=2",
            "-pix_fmt", "yuv420p", str(left),
        ],
        check=True,
    )
    subprocess.run(
        [
            FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=blue:size=320x240:rate=15:duration=1",
            "-pix_fmt", "yuv420p", str(right),
        ],
        check=True,
    )
    left_events = folder / "left.json"
    left_events.write_text(
        json.dumps(
            {
                "finish_s": 2.0,
                "calls": [
                    {"t": 0.5, "cost_usd": 0.002},
                    {"t": 1.5, "cost_usd": 0.002},
                ],
            }
        ),
        encoding="utf-8",
    )
    right_events = folder / "right.json"
    right_events.write_text(
        json.dumps(
            {"finish_s": 1.0, "calls": [{"t": 0.5, "cost_usd": 0.001}]}
        ),
        encoding="utf-8",
    )
    return left, right, left_events, right_events


def raw_frame(path, t, width, height):
    proc = subprocess.run(
        [
            FFMPEG, "-v", "error",
            "-ss", f"{t:.3f}",
            "-i", str(path),
            "-frames:v", "1",
            "-f", "rawvideo",
            "-pix_fmt", "rgb24",
            "-",
        ],
        check=True,
        capture_output=True,
    )
    assert len(proc.stdout) == width * height * 3
    return proc.stdout


def crop_rgb(frame, width, x, y, w, h):
    out = bytearray()
    for row in range(y, y + h):
        start = (row * width + x) * 3
        out.extend(frame[start : start + w * 3])
    return bytes(out)


@pytest.mark.skipif(
    not (FFMPEG and FFPROBE),
    reason="ffmpeg or ffprobe is missing",
)
@pytest.mark.parametrize(
    "fmt,expected_size",
    [("16:9", (1920, 1080)), ("9:16", (1080, 1920))],
)
def test_end_to_end_render(clips, tmp_path, fmt, expected_size):
    left, right, left_events, right_events = clips
    output = tmp_path / f"demo-{fmt.replace(':', 'x')}.mp4"
    code = demo.main(
        [
            "--left", str(left),
            "--right", str(right),
            "--out", str(output),
            "--format", fmt,
            "--left-events", str(left_events),
            "--right-events", str(right_events),
            "--left-label", "Screenshot loop",
            "--right-label", "DroidPath",
            "--modeled",
        ]
    )
    assert code == 0
    assert output.exists()
    probe = subprocess.run(
        [
            FFPROBE, "-v", "error",
            "-show_entries", "stream=width,height:format=duration",
            "-of", "json", str(output),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    data = json.loads(probe.stdout)
    stream = data["streams"][0]
    assert (stream["width"], stream["height"]) == expected_size
    assert float(data["format"]["duration"]) == pytest.approx(2.0, abs=0.25)

    width, height = expected_size
    early = raw_frame(output, 0.2, width, height)
    late = raw_frame(output, 1.8, width, height)
    # The timer region sits at the top-left overlay origin (24, 24) plus the
    # 10 px box padding; it must show a different value early and late.
    assert crop_rgb(early, width, 14, 14, 220, 48) != crop_rgb(
        late, width, 14, 14, 220, 48
    )
