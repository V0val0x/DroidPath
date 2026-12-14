#!/usr/bin/env python3
"""Render a split demo: a slow screenshot-loop agent on the left, DroidPath on the right.

The left and right videos are laid out side by side (16:9) or stacked (9:16).
Each side gets a timer, and, when an events file is given, an LLM call counter
and a cost counter. Events files look like this::

    {"finish_s": 12.4, "calls": [{"t": 1.2, "cost_usd": 0.004}]}

Counters are read from those files only. With no events file a side shows just
its timer. The shorter side freezes on its last frame.

Examples::

    python3 scripts/render_split_demo.py \\
        --left slow_agent.mp4 --right droidpath.mp4 --out demo_16x9.mp4 \\
        --format 16:9 --left-events slow.json --right-events fast.json \\
        --left-label "Screenshot loop" --right-label "DroidPath" --modeled

    python3 scripts/render_split_demo.py \\
        --left slow_agent.mp4 --right droidpath.mp4 --graph graph.mp4 \\
        --out demo_9x16.mp4 --format 9:16

Requires ffmpeg and ffprobe on PATH. Text is drawn with the drawtext filter
when available, then the ass/subtitles filters, and finally a built-in bitmap
font rendered to transparent PNG strips and composited with the overlay filter
(which every build has). Python 3.9+, stdlib only.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from dataclasses import dataclass
from typing import List, Optional, Sequence, Set, Tuple

WIDE = "16:9"
TALL = "9:16"
BACKGROUND = "0x101014"
FPS = 30
STEP_S = 0.1


class RenderError(Exception):
    """A user-facing rendering error."""


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class Layout:
    fmt: str
    width: int
    height: int
    left: Rect
    right: Rect
    graph: Optional[Rect]


@dataclass(frozen=True)
class CallEvent:
    t: float
    cost_usd: float


@dataclass(frozen=True)
class SideEvents:
    finish_s: float
    calls: Tuple[CallEvent, ...]


@dataclass(frozen=True)
class SidePlan:
    rect: Rect
    duration: float
    finish_s: float
    events: Optional[SideEvents]
    label: str


@dataclass(frozen=True)
class OverlayInput:
    """A transparent PNG strip (or PNG sequence) overlaid at (x, y)."""

    path: str
    x: int
    y: int
    framerate: Optional[float] = None


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------


def compute_layout(fmt: str, has_graph: bool) -> Layout:
    """Return the panel rectangles for an output format."""
    if fmt == WIDE:
        left = Rect(0, 0, 960, 1080)
        right = Rect(960, 0, 960, 1080)
        graph = Rect(1576, 876, 320, 180) if has_graph else None
        return Layout(fmt, 1920, 1080, left, right, graph)
    if fmt == TALL:
        graph_height = 320 if has_graph else 0
        content_height = 1920 - graph_height
        top_height = content_height // 2
        bottom_height = content_height - top_height
        left = Rect(0, 0, 1080, top_height)
        right = Rect(0, top_height, 1080, bottom_height)
        graph = Rect(0, content_height, 1080, graph_height) if has_graph else None
        return Layout(fmt, 1080, 1920, left, right, graph)
    raise RenderError(f"unknown format {fmt!r}")


def panel(layout: Layout, side: str) -> Rect:
    if side == "left":
        return layout.left
    if side == "right":
        return layout.right
    raise RenderError(f"unknown side {side!r}")


def overlay_origin(layout: Layout, side: str) -> Tuple[int, int]:
    rect = panel(layout, side)
    return rect.x + 24, rect.y + 24


def label_origin(layout: Layout, side: str) -> Tuple[int, int]:
    rect = panel(layout, side)
    return rect.x + 24, rect.y + rect.height - 58


def modeled_origin(layout: Layout) -> Tuple[int, int]:
    """One line above the left label, so the caption never covers a label."""
    x, y = label_origin(layout, "left")
    return x, y - 52


# ---------------------------------------------------------------------------
# Events and counters
# ---------------------------------------------------------------------------


def _number(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RenderError(f"{what} must be a number")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise RenderError(f"{what} must be a finite number >= 0")
    return number


def parse_events_payload(payload: object, source: str = "events") -> SideEvents:
    """Validate one events document and return it sorted by call time."""
    if not isinstance(payload, dict):
        raise RenderError(f"{source}: expected a JSON object")
    if "finish_s" not in payload:
        raise RenderError(f"{source}: missing finish_s")
    finish_s = _number(payload["finish_s"], f"{source}: finish_s")
    raw_calls = payload.get("calls", [])
    if not isinstance(raw_calls, list):
        raise RenderError(f"{source}: calls must be a list")
    calls: List[CallEvent] = []
    for index, item in enumerate(raw_calls):
        if not isinstance(item, dict):
            raise RenderError(f"{source}: calls[{index}] must be an object")
        if "t" not in item or "cost_usd" not in item:
            raise RenderError(f"{source}: calls[{index}] needs t and cost_usd")
        t = _number(item["t"], f"{source}: calls[{index}].t")
        cost = _number(item["cost_usd"], f"{source}: calls[{index}].cost_usd")
        calls.append(CallEvent(t, cost))
    calls.sort(key=lambda call: call.t)
    return SideEvents(finish_s, tuple(calls))


def load_events(path: str) -> SideEvents:
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except OSError as exc:
        raise RenderError(f"cannot read events file {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise RenderError(f"events file {path} is not valid JSON: {exc}") from exc
    return parse_events_payload(payload, path)


def state_at(events: Optional[SideEvents], t: float) -> Tuple[int, float]:
    """Number of calls made and their cost at time t."""
    if events is None:
        return 0, 0.0
    count = 0
    cost = 0.0
    for call in events.calls:
        if call.t <= t + 1e-9:
            count += 1
            cost += call.cost_usd
    return count, cost


def timer_tenths(finish_s: float, t: float) -> int:
    """Timer value in tenths of a second, clamped at the finish time."""
    elapsed = int(math.floor(t * 10 + 1e-9))
    return min(elapsed, max(0, int(round(finish_s * 10))))


def format_timer_at(finish_s: float, t: float) -> str:
    tenths = timer_tenths(finish_s, t)
    return f"{tenths // 10}.{tenths % 10}s"


def format_cost(cost_usd: float) -> str:
    return f"${cost_usd:.3f}"


def overlay_lines(side: SidePlan, t: float) -> List[str]:
    """The text shown for one side at one moment."""
    lines = [format_timer_at(side.finish_s, t)]
    if side.events is not None:
        calls, cost = state_at(side.events, t)
        lines.append(f"Calls: {calls}")
        lines.append(f"Cost: {format_cost(cost)}")
    return lines


def overlay_samples(side: SidePlan, duration: float, step: float = STEP_S):
    """Yield (start, end, lines) for the whole timeline."""
    index = 0
    while index * step < duration - 1e-9:
        start = index * step
        end = min(start + step, duration)
        # The last slice shows the final value, so the timer visibly stops
        # at the finish time instead of one tick before it.
        display_t = duration if end >= duration - 1e-9 else start
        yield start, end, overlay_lines(side, display_t)
        index += 1


def make_side_plan(
    rect: Rect,
    duration: float,
    events: Optional[SideEvents],
    label: str = "",
) -> SidePlan:
    finish_s = events.finish_s if events is not None else duration
    return SidePlan(rect, duration, finish_s, events, label)


# ---------------------------------------------------------------------------
# Escaping
# ---------------------------------------------------------------------------

FILTER_SPECIAL = "\\':,[];"


def escape_filter_value(text: str) -> str:
    """Escape literal text for a filtergraph option value."""
    text = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    out: List[str] = []
    for char in text:
        if char in FILTER_SPECIAL:
            out.append("\\")
        out.append(char)
    return "".join(out)


def escape_ass_text(text: str) -> str:
    """Escape literal text for an ASS dialogue line."""
    text = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


# ---------------------------------------------------------------------------
# Drawtext overlay
# ---------------------------------------------------------------------------


def _escape_expression(expr: str) -> str:
    return expr.replace("\\", "\\\\").replace(":", "\\:").replace(",", "\\,")


def _eif(expr: str) -> str:
    """An ffmpeg expression printed as an integer by drawtext's eif expansion."""
    return "%{eif\\:" + _escape_expression(expr) + "\\:d}"


def timer_text_expr(finish_s: float) -> str:
    """Drawtext text for a timer that stops at finish_s."""
    tenths = max(0, int(round(finish_s * 10)))
    clamped = f"min(floor(t*10),{tenths})"
    return _eif(f"floor({clamped}/10)") + "." + _eif(f"mod({clamped},10)") + "s"


def calls_text_expr(events: SideEvents) -> str:
    if not events.calls:
        return _eif("0")
    terms = "+".join(f"gte(t,{call.t!r})" for call in events.calls)
    return _eif(terms)


def cost_text_expr(events: SideEvents) -> str:
    if not events.calls:
        total = "0"
    else:
        total = "(" + "+".join(
            f"gte(t,{call.t!r})*{call.cost_usd!r}" for call in events.calls
        ) + ")"
    return (
        "$"
        + _eif(f"floor({total})")
        + "."
        + _eif(f"floor(mod({total}*10,10))")
        + _eif(f"floor(mod({total}*100,10))")
        + _eif(f"floor(mod({total}*1000,10))")
    )


def drawtext_filter(
    text: str,
    x: object,
    y: object,
    fontsize: int = 34,
    expansion: Optional[str] = None,
) -> str:
    parts = [
        f"text='{text}'",
        f"x={x}",
        f"y={y}",
        "font=Sans",
        f"fontsize={fontsize}",
        "fontcolor=white",
        "box=1",
        "boxcolor=black@0.55",
        "boxborderw=10",
    ]
    if expansion is not None:
        parts.append(f"expansion={expansion}")
    return "drawtext=" + ":".join(parts)


def drawtext_overlays(
    layout: Layout,
    left: SidePlan,
    right: SidePlan,
    modeled: bool,
) -> List[str]:
    filters: List[str] = []
    for side, plan in (("left", left), ("right", right)):
        x, y = overlay_origin(layout, side)
        filters.append(drawtext_filter(timer_text_expr(plan.finish_s), x, y))
        if plan.events is not None:
            filters.append(
                drawtext_filter("Calls\\: " + calls_text_expr(plan.events), x, y + 52)
            )
            filters.append(
                drawtext_filter("Cost\\: " + cost_text_expr(plan.events), x, y + 104)
            )
        if plan.label:
            lx, ly = label_origin(layout, side)
            filters.append(
                drawtext_filter(
                    escape_filter_value(plan.label),
                    lx,
                    ly,
                    fontsize=30,
                    expansion="none",
                )
            )
    if modeled:
        mx, my = modeled_origin(layout)
        filters.append(
            drawtext_filter(
                "modeled cost",
                mx,
                my,
                fontsize=30,
                expansion="none",
            )
        )
    return filters


# ---------------------------------------------------------------------------
# ASS overlay fallback
# ---------------------------------------------------------------------------

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Overlay,Arial,36,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,0,7,0,0,0,1
Style: Label,Arial,30,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ass_timestamp(seconds: float) -> str:
    centis = int(round(max(0.0, seconds) * 100))
    hours, rest = divmod(centis, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def _ass_dialogue(
    start: float,
    end: float,
    style: str,
    text: str,
    pos: Optional[Tuple[int, int]] = None,
    align: Optional[int] = None,
    layer: int = 0,
) -> str:
    tags = ""
    if pos is not None:
        tags += f"\\pos({pos[0]},{pos[1]})"
    if align is not None:
        tags += f"\\an{align}"
    prefix = "{" + tags + "}" if tags else ""
    return (
        f"Dialogue: {layer},{ass_timestamp(start)},{ass_timestamp(end)},"
        f"{style},,0,0,0,,{prefix}{text}"
    )


def build_ass_document(
    layout: Layout,
    left: SidePlan,
    right: SidePlan,
    modeled: bool,
    duration: float,
) -> str:
    lines = [ASS_HEADER.format(width=layout.width, height=layout.height)]
    dialogues: List[Tuple[float, str]] = []
    for side, plan in (("left", left), ("right", right)):
        x, y = overlay_origin(layout, side)
        for start, end, text_lines in overlay_samples(plan, duration):
            text = "\\N".join(text_lines)
            dialogues.append(
                (start, _ass_dialogue(start, end, "Overlay", text, pos=(x, y)))
            )
        if plan.label:
            lx, ly = label_origin(layout, side)
            dialogues.append(
                (
                    0.0,
                    _ass_dialogue(
                        0.0,
                        duration,
                        "Label",
                        escape_ass_text(plan.label),
                        pos=(lx, ly),
                    ),
                )
            )
    if modeled:
        dialogues.append(
            (
                0.0,
                _ass_dialogue(
                    0.0,
                    duration,
                    "Label",
                    "modeled cost",
                    pos=modeled_origin(layout),
                    align=7,
                ),
            )
        )
    for _, line in sorted(dialogues, key=lambda item: (item[0], item[1])):
        lines.append(line)
    return "\n".join(lines) + "\n"


def ass_filter(path: str, filters: Set[str]) -> str:
    name = "ass" if "ass" in filters else "subtitles"
    return f"{name}=filename='{escape_filter_value(path)}'"


# ---------------------------------------------------------------------------
# Bitmap overlay fallback
# ---------------------------------------------------------------------------

# A 5x7 pixel font. Each glyph is seven rows of five cells, "#" is ink and "."
# is transparent. Unknown characters fall back to BOX_GLYPH instead of failing.
FONT_SCALE = 4
GLYPH_WIDTH = 5
GLYPH_HEIGHT = 7
GLYPH_GAP = 4
LINE_STEP = 52
BOX_PAD = 10

BOX_GLYPH = (
    "#####",
    "#...#",
    "#...#",
    "#...#",
    "#...#",
    "#...#",
    "#####",
)

FONT_5x7 = {
    " ": "...../...../...../...../...../...../.....",
    "0": ".###./#...#/#..##/#.#.#/##..#/#...#/.###.",
    "1": "..#../.##../..#../..#../..#../..#../.###.",
    "2": ".###./#...#/....#/...#./..#../.#.../#####",
    "3": "#####/...#./..#../...#./....#/#...#/.###.",
    "4": "...#./..##./.#.#./#..#./#####/...#./...#.",
    "5": "#####/#..../####./....#/....#/#...#/.###.",
    "6": "..##./.#.../#..../####./#...#/#...#/.###.",
    "7": "#####/....#/...#./..#../.#.../.#.../.#...",
    "8": ".###./#...#/#...#/.###./#...#/#...#/.###.",
    "9": ".###./#...#/#...#/.####/....#/...#./.##..",
    "A": ".###./#...#/#...#/#####/#...#/#...#/#...#",
    "B": "####./#...#/#...#/####./#...#/#...#/####.",
    "C": ".###./#...#/#..../#..../#..../#...#/.###.",
    "D": "###../#..#./#...#/#...#/#...#/#..#./###..",
    "E": "#####/#..../#..../####./#..../#..../#####",
    "F": "#####/#..../#..../####./#..../#..../#....",
    "G": ".###./#...#/#..../#.###/#...#/#...#/.###.",
    "H": "#...#/#...#/#...#/#####/#...#/#...#/#...#",
    "I": ".###./..#../..#../..#../..#../..#../.###.",
    "J": "..###/...#./...#./...#./...#./#..#./.##..",
    "K": "#...#/#..#./#.#../##.../#.#../#..#./#...#",
    "L": "#..../#..../#..../#..../#..../#..../#####",
    "M": "#...#/##.##/#.#.#/#.#.#/#...#/#...#/#...#",
    "N": "#...#/##..#/#.#.#/#..##/#...#/#...#/#...#",
    "O": ".###./#...#/#...#/#...#/#...#/#...#/.###.",
    "P": "####./#...#/#...#/####./#..../#..../#....",
    "Q": ".###./#...#/#...#/#...#/#.#.#/#..#./.##.#",
    "R": "####./#...#/#...#/####./#.#../#..#./#...#",
    "S": ".####/#..../#..../.###./....#/....#/####.",
    "T": "#####/..#../..#../..#../..#../..#../..#..",
    "U": "#...#/#...#/#...#/#...#/#...#/#...#/.###.",
    "V": "#...#/#...#/#...#/#...#/#...#/.#.#./..#..",
    "W": "#...#/#...#/#...#/#.#.#/#.#.#/##.##/#...#",
    "X": "#...#/#...#/.#.#./..#../.#.#./#...#/#...#",
    "Y": "#...#/#...#/.#.#./..#../..#../..#../..#..",
    "Z": "#####/....#/...#./..#../.#.../#..../#####",
    "a": "...../...../.###./....#/.####/#...#/.####",
    "b": "#..../#..../####./#...#/#...#/#...#/####.",
    "c": "...../...../.###./#..../#..../#...#/.###.",
    "d": "....#/....#/.####/#...#/#...#/#...#/.####",
    "e": "...../...../.###./#...#/#####/#..../.###.",
    "f": "..##./.#.../.#.../####./.#.../.#.../.#...",
    "g": "...../.####/#...#/#...#/.####/....#/.###.",
    "h": "#..../#..../####./#...#/#...#/#...#/#...#",
    "i": "..#../...../.##../..#../..#../..#../.###.",
    "j": "...#./...../..##./...#./...#./#..#./.##..",
    "k": "#..../#..../#..#./#.#../##.../#.#../#..#.",
    "l": ".##../..#../..#../..#../..#../..#../.###.",
    "m": "...../...../##.#./#.#.#/#.#.#/#...#/#...#",
    "n": "...../...../####./#...#/#...#/#...#/#...#",
    "o": "...../...../.###./#...#/#...#/#...#/.###.",
    "p": "...../...../####./#...#/#...#/####./#....",
    "q": "...../...../.####/#...#/#...#/.####/....#",
    "r": "...../...../#.##./##.../#..../#..../#....",
    "s": "...../...../.####/#..../.###./....#/####.",
    "t": ".#.../.#.../####./.#.../.#.../.#..#/..##.",
    "u": "...../...../#...#/#...#/#...#/#...#/.####",
    "v": "...../...../#...#/#...#/#...#/.#.#./..#..",
    "w": "...../...../#...#/#...#/#.#.#/#.#.#/.#.#.",
    "x": "...../...../#...#/.#.#./..#../.#.#./#...#",
    "y": "...../...../#...#/#...#/.####/....#/.###.",
    "z": "...../...../#####/...#./..#../.#.../#####",
    ".": "...../...../...../...../...../.##../.##..",
    ":": "...../.##../.##../...../.##../.##../.....",
    "$": "..#../.####/#.#../.###./..#.#/####./..#..",
    "/": "....#/...#./...#./..#../.#.../.#.../#....",
    "-": "...../...../...../#####/...../...../.....",
    "(": "...#./..#../.#.../.#.../.#.../..#../...#.",
    ")": ".#.../..#../...#./...#./...#./..#../.#...",
    "~": "...../...../.##.#/#.##./...../...../.....",
    "+": "...../..#../..#../#####/..#../..#../.....",
    ",": "...../...../...../...../...../.##../.#...",
    "%": "##..#/##.#./...#./..#../.#.../.#.##/#..##",
    "_": "...../...../...../...../...../...../#####",
}

TEXT_COLOR = (255, 255, 255, 255)
BOX_COLOR = (8, 8, 12, 140)


def glyph_rows(char: str) -> Tuple[str, ...]:
    """The seven rows for one character; unknown characters become a box."""
    rows = FONT_5x7.get(char)
    if rows is None:
        return BOX_GLYPH
    return tuple(rows.split("/"))


def text_width(text: str, scale: int = FONT_SCALE) -> int:
    if not text:
        return 0
    return len(text) * (GLYPH_WIDTH * scale + GLYPH_GAP) - GLYPH_GAP


def text_height(scale: int = FONT_SCALE) -> int:
    return GLYPH_HEIGHT * scale


class Bitmap:
    """A tiny RGBA canvas, only ever as large as one overlay strip."""

    def __init__(self, width: int, height: int) -> None:
        if width <= 0 or height <= 0:
            raise RenderError("bitmap overlay has an empty size")
        self.width = width
        self.height = height
        self.pixels = bytearray(width * height * 4)

    def get_pixel(self, x: int, y: int) -> Tuple[int, int, int, int]:
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise RenderError(f"pixel {x},{y} is outside the bitmap")
        offset = (y * self.width + x) * 4
        return tuple(self.pixels[offset : offset + 4])  # type: ignore[return-value]

    def fill_rect(
        self, x: int, y: int, width: int, height: int, color: Tuple[int, ...]
    ) -> None:
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.width, x + width), min(self.height, y + height)
        if x0 >= x1 or y0 >= y1:
            return
        chunk = bytes(color) * (x1 - x0)
        for row in range(y0, y1):
            offset = (row * self.width + x0) * 4
            self.pixels[offset : offset + len(chunk)] = chunk

    def to_png(self) -> bytes:
        stride = self.width * 4
        raw = bytearray()
        for row in range(self.height):
            raw.append(0)  # filter type 0 (None)
            raw.extend(self.pixels[row * stride : (row + 1) * stride])

        def chunk(kind: bytes, data: bytes) -> bytes:
            return (
                struct.pack(">I", len(data))
                + kind
                + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
            )

        header = struct.pack(">IIBBBBB", self.width, self.height, 8, 6, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b"")
        )


def draw_text(
    bitmap: Bitmap,
    x: int,
    y: int,
    text: str,
    scale: int = FONT_SCALE,
    color: Tuple[int, ...] = TEXT_COLOR,
) -> None:
    cursor = x
    advance = GLYPH_WIDTH * scale + GLYPH_GAP
    for char in text:
        for row_index, row in enumerate(glyph_rows(char)):
            for col_index, cell in enumerate(row):
                if cell == "#":
                    bitmap.fill_rect(
                        cursor + col_index * scale,
                        y + row_index * scale,
                        scale,
                        scale,
                        color,
                    )
        cursor += advance


def draw_overlay_line(bitmap: Bitmap, x: int, y: int, text: str) -> None:
    """Draw one line as white text on a semi-transparent dark box."""
    bitmap.fill_rect(
        x,
        y,
        text_width(text) + 2 * BOX_PAD,
        text_height() + 2 * BOX_PAD,
        BOX_COLOR,
    )
    draw_text(bitmap, x + BOX_PAD, y + BOX_PAD, text)


def _write_text_frame(
    path: str, width: int, height: int, lines: Sequence[str]
) -> None:
    bitmap = Bitmap(width, height)
    for index, line in enumerate(lines):
        draw_overlay_line(bitmap, 0, index * LINE_STEP, line)
    with open(path, "wb") as handle:
        handle.write(bitmap.to_png())


def build_bitmap_overlays(
    directory: str,
    layout: Layout,
    left: SidePlan,
    right: SidePlan,
    modeled: bool,
    duration: float,
) -> List[OverlayInput]:
    """Write small PNG strips (and sequences) for the whole timeline."""
    overlays: List[OverlayInput] = []
    for side, plan in (("left", left), ("right", right)):
        x, y = overlay_origin(layout, side)
        samples = list(overlay_samples(plan, duration))
        widest = max(
            (text_width(line) for _, _, lines in samples for line in lines),
            default=0,
        )
        tallest = max((len(lines) for _, _, lines in samples), default=1)
        strip_width = widest + 2 * BOX_PAD
        strip_height = (
            (tallest - 1) * LINE_STEP + text_height() + 2 * BOX_PAD
        )
        pattern = os.path.join(directory, f"{side}-text-%06d.png")
        for index, (_, _, lines) in enumerate(samples):
            _write_text_frame(pattern % index, strip_width, strip_height, lines)
        overlays.append(
            OverlayInput(
                pattern,
                x - BOX_PAD,
                y - BOX_PAD,
                framerate=1.0 / STEP_S,
            )
        )
        if plan.label:
            lx, ly = label_origin(layout, side)
            label_path = os.path.join(directory, f"{side}-label.png")
            _write_text_frame(
                label_path,
                text_width(plan.label) + 2 * BOX_PAD,
                text_height() + 2 * BOX_PAD,
                [plan.label],
            )
            overlays.append(OverlayInput(label_path, lx - BOX_PAD, ly - BOX_PAD))
    if modeled:
        text = "modeled cost"
        mx, my = modeled_origin(layout)
        modeled_path = os.path.join(directory, "modeled.png")
        _write_text_frame(
            modeled_path,
            text_width(text) + 2 * BOX_PAD,
            text_height() + 2 * BOX_PAD,
            [text],
        )
        overlays.append(
            OverlayInput(modeled_path, mx - BOX_PAD, my - BOX_PAD)
        )
    return overlays


# ---------------------------------------------------------------------------
# FFmpeg graph
# ---------------------------------------------------------------------------


def _fit_chain(rect: Rect) -> str:
    return (
        f"scale={rect.width}:{rect.height}:force_original_aspect_ratio=decrease,"
        # Phone footage goes right, so the counters on the left stay off the screen.
        f"pad={rect.width}:{rect.height}:ow-iw:(oh-ih)/2:color={BACKGROUND},"
        "setsar=1"
    )


def _video_chain(
    index: int,
    rect: Rect,
    duration: float,
    target: float,
    label: str,
) -> str:
    parts = [_fit_chain(rect), f"fps={FPS}", "format=yuv420p"]
    extra = target - duration
    if extra > 1e-6:
        parts.append(f"tpad=stop_mode=clone:stop_duration={extra:.3f}")
    parts += [f"trim=duration={target:.3f}", "setpts=PTS-STARTPTS"]
    return f"[{index}:v]" + ",".join(parts) + f"[{label}]"


def build_base_graph(
    layout: Layout,
    left_duration: float,
    right_duration: float,
    target: float,
    graph_duration: Optional[float] = None,
) -> Tuple[str, str]:
    """Build the layout part of the graph and return (graph, output label)."""
    chains = [
        _video_chain(0, layout.left, left_duration, target, "v0"),
        _video_chain(1, layout.right, right_duration, target, "v1"),
    ]
    stack_label = "base"
    if layout.graph is not None:
        duration = target if graph_duration is None else graph_duration
        chains.append(_video_chain(2, layout.graph, duration, target, "g"))
        stack_label = "stack"
    if layout.fmt == WIDE:
        chains.append(f"[v0][v1]hstack=inputs=2:shortest=1[{stack_label}]")
    else:
        chains.append(f"[v0][v1]vstack=inputs=2:shortest=1[{stack_label}]")
    output = stack_label
    if layout.graph is not None:
        graph = layout.graph
        chains.append(
            f"[{stack_label}]pad={layout.width}:{layout.height}:0:0:"
            f"color={BACKGROUND}[padded]"
        )
        chains.append(f"[padded][g]overlay={graph.x}:{graph.y}[base]")
        output = "base"
    return ";\n".join(chains), output


def build_full_graph(
    layout: Layout,
    left_duration: float,
    right_duration: float,
    target: float,
    graph_duration: Optional[float],
    text_filters: Sequence[str],
    overlay_inputs: Sequence[OverlayInput] = (),
) -> str:
    graph, label = build_base_graph(
        layout, left_duration, right_duration, target, graph_duration
    )
    segments = [graph]
    input_index = 3 if layout.graph is not None else 2
    for index, item in enumerate(overlay_inputs):
        out = f"txt{index}"
        segments.append(
            f"[{label}][{input_index + index}:v]"
            f"overlay={item.x}:{item.y}:format=auto[{out}]"
        )
        label = out
    chain = ",".join(list(text_filters) + ["format=yuv420p"])
    segments.append(f"[{label}]{chain}[out]")
    return ";\n".join(segments)


def build_ffmpeg_command(
    ffmpeg: str,
    left_path: str,
    right_path: str,
    out_path: str,
    graph: str,
    graph_path: Optional[str] = None,
    graph_is_image: bool = False,
    target: float = 0.0,
    overlay_inputs: Sequence[OverlayInput] = (),
) -> List[str]:
    command = [ffmpeg, "-hide_banner", "-y", "-i", left_path, "-i", right_path]
    if graph_path is not None:
        if graph_is_image:
            command += ["-loop", "1", "-t", f"{target:.3f}"]
        command += ["-i", graph_path]
    for item in overlay_inputs:
        if item.framerate is None:
            command += ["-loop", "1", "-t", f"{target:.3f}"]
        else:
            command += [
                "-framerate",
                f"{item.framerate:g}",
                "-start_number",
                "0",
            ]
        command += ["-i", item.path]
    command += [
        "-filter_complex",
        graph,
        "-map",
        "[out]",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        out_path,
    ]
    return command


# ---------------------------------------------------------------------------
# Probes and subprocess calls
# ---------------------------------------------------------------------------


def run_command(command: Sequence[str], what: str) -> str:
    proc = subprocess.run(
        list(command),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-15:])
        raise RenderError(f"{what} exited with code {proc.returncode}:\n{tail}")
    return proc.stdout


def list_filters(ffmpeg: str = "ffmpeg") -> Set[str]:
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-filters"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RenderError(f"could not list ffmpeg filters:\n{proc.stderr.strip()}")
    names: Set[str] = set()
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) < 2 or not parts[0]:
            continue
        if not set(parts[0]) <= set("TSAVN.|"):
            continue
        name = parts[1]
        if name.replace("_", "").isalnum():
            names.add(name)
    return names


def choose_text_renderer(filters: Set[str]) -> str:
    if "drawtext" in filters:
        return "drawtext"
    if "ass" in filters or "subtitles" in filters:
        return "ass"
    # The bitmap fallback only needs the overlay filter, which every build has.
    return "bitmap"


def probe_duration(ffprobe: str, path: str) -> Optional[float]:
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            path,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RenderError(f"ffprobe could not read {path}:\n{proc.stderr.strip()}")
    try:
        duration = float(proc.stdout.strip())
    except ValueError:
        return None
    if not math.isfinite(duration) or duration <= 0:
        return None
    return duration


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Render a split demo: screenshot-loop agent vs DroidPath.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--left", required=True, metavar="VIDEO", help="left input video")
    parser.add_argument("--right", required=True, metavar="VIDEO", help="right input video")
    parser.add_argument("--out", required=True, metavar="FILE", help="output video")
    parser.add_argument("--format", required=True, choices=(WIDE, TALL), dest="format")
    parser.add_argument("--left-events", metavar="JSON", help="left events file")
    parser.add_argument("--right-events", metavar="JSON", help="right events file")
    parser.add_argument("--graph", metavar="VIDEO_OR_IMAGE", help="A* graph visual")
    parser.add_argument("--left-label", default="", metavar="TEXT")
    parser.add_argument("--right-label", default="", metavar="TEXT")
    parser.add_argument(
        "--modeled",
        action="store_true",
        help="caption the cost counters as modeled",
    )
    return parser


def render(args: argparse.Namespace) -> str:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg:
        raise RenderError("ffmpeg not found on PATH")
    if not ffprobe:
        raise RenderError("ffprobe not found on PATH")
    for path in (args.left, args.right):
        if not os.path.isfile(path):
            raise RenderError(f"input video not found: {path}")
    if args.graph and not os.path.isfile(args.graph):
        raise RenderError(f"graph input not found: {args.graph}")

    filters = list_filters(ffmpeg)
    renderer = choose_text_renderer(filters)

    left_duration = probe_duration(ffprobe, args.left)
    right_duration = probe_duration(ffprobe, args.right)
    if left_duration is None or right_duration is None:
        raise RenderError("could not read the duration of the left or right video")

    left_events = load_events(args.left_events) if args.left_events else None
    right_events = load_events(args.right_events) if args.right_events else None
    layout = compute_layout(args.format, bool(args.graph))
    left = make_side_plan(layout.left, left_duration, left_events, args.left_label)
    right = make_side_plan(layout.right, right_duration, right_events, args.right_label)
    target = max(left_duration, right_duration, left.finish_s, right.finish_s)

    graph_duration: Optional[float] = None
    graph_is_image = False
    if args.graph:
        graph_duration = probe_duration(ffprobe, args.graph)
        if graph_duration is None:
            graph_is_image = True
            graph_duration = target

    ass_path: Optional[str] = None
    bitmap_dir: Optional[str] = None
    overlay_inputs: List[OverlayInput] = []
    try:
        if renderer == "ass":
            document = build_ass_document(layout, left, right, args.modeled, target)
            handle, ass_path = tempfile.mkstemp(
                prefix="droidpath-split-", suffix=".ass"
            )
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(document)
            text_filters = [ass_filter(ass_path, filters)]
        elif renderer == "bitmap":
            bitmap_dir = tempfile.mkdtemp(prefix="droidpath-split-bitmap-")
            overlay_inputs = build_bitmap_overlays(
                bitmap_dir, layout, left, right, args.modeled, target
            )
            text_filters = []
        else:
            text_filters = drawtext_overlays(layout, left, right, args.modeled)

        graph = build_full_graph(
            layout,
            left_duration,
            right_duration,
            target,
            graph_duration,
            text_filters,
            overlay_inputs,
        )
        out_dir = os.path.dirname(os.path.abspath(args.out))
        os.makedirs(out_dir, exist_ok=True)
        command = build_ffmpeg_command(
            ffmpeg,
            args.left,
            args.right,
            args.out,
            graph,
            args.graph,
            graph_is_image,
            target,
            overlay_inputs,
        )
        run_command(command, "ffmpeg")
    finally:
        if ass_path and os.path.exists(ass_path):
            os.unlink(ass_path)
        if bitmap_dir:
            shutil.rmtree(bitmap_dir, ignore_errors=True)
    return args.out


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        output = render(args)
    except RenderError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
