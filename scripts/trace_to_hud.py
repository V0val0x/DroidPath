#!/usr/bin/env python3
"""Convert DroidPath TraceWriter JSONL logs into HUD telemetry events & MP4 overlays.

Stdlib-only for ``convert`` and ``--dry-run``. ``render-hud`` composites a real
phone/camera MP4 on the left with a live dark Telemetry HUD panel on the right
driven directly by the recorded ``events.jsonl`` timestamps (like motorsport
onboard telemetry).

Examples::

    python3 scripts/trace_to_hud.py convert trace.jsonl --out events.json
    python3 scripts/trace_to_hud.py render-hud --video phone.mp4 --trace trace.jsonl --out hud.mp4
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
from pathlib import Path
from typing import Any


def _parse_ts(raw: Any) -> float | None:
    if isinstance(raw, (int, float)):
        return float(raw)
    if not isinstance(raw, str) or not raw:
        return None
    s = raw.replace("Z", "+00:00")
    try:
        return dt.datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def convert_trace_jsonl(trace_path: Path) -> dict[str, Any]:
    """Read a DroidPath JSONL trace and return render_split_demo-compatible events."""
    events: list[dict[str, Any]] = []
    for line in trace_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        events.append(json.loads(line))

    if not events:
        return {"finish_s": 0.0, "calls": [], "blocked_count": 0, "secure_count": 0}

    base_ts = _parse_ts(events[0].get("ts"))
    elapsed_cursor = 0.0
    calls: list[dict[str, Any]] = []
    blocked_count = 0
    secure_count = 0

    for ev in events:
        dur_ms = max(0.0, float(ev.get("duration_ms") or 0.0))
        ts = _parse_ts(ev.get("ts"))
        if base_ts is not None and ts is not None:
            t_rel = max(elapsed_cursor, round(ts - base_ts, 3))
        else:
            t_rel = round(elapsed_cursor, 3)
        elapsed_cursor = round(t_rel + dur_ms / 1000.0, 3)

        preview = str(ev.get("result_preview") or "")
        blocked = "requires_confirmation" in preview
        secure = "secure_screen_active" in preview or "FLAG_SECURE" in preview
        if blocked:
            blocked_count += 1
        if secure:
            secure_count += 1

        calls.append({
            "seq": int(ev.get("seq") or len(calls) + 1),
            "t": t_rel,
            "tool": str(ev.get("tool") or "unknown"),
            "duration_ms": round(dur_ms, 2),
            "is_error": bool(ev.get("is_error", False)),
            "blocked": blocked,
            "secure": secure,
            "cost_usd": float(ev.get("cost_usd") or 0.0),
        })

    finish_s = round(max((c["t"] + c["duration_ms"] / 1000.0 for c in calls), default=0.0), 3)
    return {
        "finish_s": finish_s,
        "calls": calls,
        "blocked_count": blocked_count,
        "secure_count": secure_count,
    }


def _truncate_line(text: str, max_chars: int = 58) -> str:
    if len(text) <= max_chars:
        return text
    if max_chars <= 3:
        return text[: max(0, max_chars)]
    return text[: max_chars - 3].rstrip() + "..."


def _select_flag_state(visible: list[dict[str, Any]]) -> str:
    """Return the active race-control banner state from the latest safety/privacy event."""
    for c in reversed(visible):
        if c.get("secure"):
            return "secure"
        if c.get("blocked"):
            return "blocked"
    return "live"


def _load_hud_fonts() -> dict[str, Any]:
    from PIL import ImageFont

    candidates = (
        "/System/Library/Fonts/SFNSMono.ttf",
        "/System/Library/Fonts/Menlo.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    )
    font_mono = next((p for p in candidates if Path(p).is_file()), None)
    if font_mono is None:
        default_font = ImageFont.load_default()
        return {"lg": default_font, "sm": default_font, "mono": default_font}
    return {
        "lg": ImageFont.truetype(font_mono, 32),
        "sm": ImageFont.truetype(font_mono, 15),
        "mono": ImageFont.truetype(font_mono, 15),
    }


def _render_hud_frame(draw_ctx: Any, fonts: dict[str, Any], events: dict[str, Any], t: float, w: int, h: int) -> None:
    """Draw the motorsport-inspired dark telemetry HUD on the right panel."""
    bg = (11, 13, 15)
    panel = (18, 22, 26)
    border = (38, 48, 61)
    ink = (242, 245, 247)
    muted = (154, 166, 178)
    cyan = (86, 217, 232)
    lime = (182, 243, 106)
    danger = (248, 81, 73)
    amber = (255, 180, 84)

    draw_ctx.rectangle((0, 0, w, h), fill=bg)
    draw_ctx.rounded_rectangle((18, 18, w - 18, h - 18), radius=14, fill=panel, outline=border, width=2)
    draw_ctx.text((38, 34), "DROIDPATH TELEMETRY HUD", font=fonts["sm"], fill=cyan)
    draw_ctx.text((38, 60), f"t = {t:05.2f}s", font=fonts["lg"], fill=ink)

    visible = [c for c in events["calls"] if c["t"] <= t]
    flag_state = _select_flag_state(visible)
    blocked_n = sum(1 for c in visible if c["blocked"])
    secure_n = sum(1 for c in visible if c["secure"])
    total_cost = sum(c["cost_usd"] for c in visible)

    # Race-control flag banner
    flag_y = 112
    if flag_state == "blocked":
        draw_ctx.rounded_rectangle((38, flag_y, w - 38, flag_y + 44), radius=8, fill=(42, 18, 21), outline=danger, width=2)
        draw_ctx.text((54, flag_y + 13), "RACE CONTROL: BLOCKED · requires_confirmation", font=fonts["sm"], fill=danger)
    elif flag_state == "secure":
        draw_ctx.rounded_rectangle((38, flag_y, w - 38, flag_y + 44), radius=8, fill=(23, 28, 34), outline=cyan, width=2)
        draw_ctx.text((54, flag_y + 13), "PRIVACY PAUSE: FLAG_SECURE (halted)", font=fonts["sm"], fill=cyan)
    else:
        draw_ctx.rounded_rectangle((38, flag_y, w - 38, flag_y + 44), radius=8, fill=(20, 32, 22), outline=lime, width=1)
        draw_ctx.text((54, flag_y + 13), "LIVE STREAM: SHADOW DOM ACTIVE", font=fonts["sm"], fill=lime)

    stats = f"CALLS: {len(visible)}   BLOCKED: {blocked_n}   SECURE: {secure_n}   EST. COST: ${total_cost:.4f}"
    draw_ctx.text((38, 174), stats, font=fonts["sm"], fill=muted)
    draw_ctx.line((38, 202, w - 38, 202), fill=border, width=1)

    y = 218
    for c in visible[-10:]:
        col = danger if c["blocked"] else amber if c["secure"] else ink
        tag = "BLOCKED" if c["blocked"] else "SECURE" if c["secure"] else f"{c['duration_ms']:.0f}ms"
        line = _truncate_line(f"[{c['t']:05.2f}s] {c['tool']}", max_chars=58)
        draw_ctx.text((38, y), line, font=fonts["mono"], fill=col)
        tw = draw_ctx.textlength(tag, font=fonts["mono"])
        draw_ctx.text((w - 38 - tw, y), tag, font=fonts["mono"], fill=col)
        y += 34


def _probe_duration_s(video_path: Path) -> float:
    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(video_path)],
        text=True,
    ).strip()
    try:
        return max(0.0, float(probe))
    except ValueError:
        return 0.0


def render_hud_video(video_path: Path, trace_path: Path, out_path: Path, *, fps: int = 30, dry_run: bool = False) -> dict[str, Any]:
    if fps <= 0:
        raise ValueError(f"fps must be positive, got {fps}")
    events = convert_trace_jsonl(trace_path)
    if dry_run:
        return {"video": str(video_path), "out": str(out_path), "fps": fps, "events": events}
    if not video_path.is_file():
        raise FileNotFoundError(f"input video not found: {video_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    from PIL import Image, ImageDraw

    fonts = _load_hud_fonts()

    W, H = 1280, 720
    left_w, right_w = 500, 780
    duration = max(_probe_duration_s(video_path), events["finish_s"] + 1.0)
    total_frames = max(1, int(duration * fps))

    dec = subprocess.Popen(
        [
            "ffmpeg", "-v", "error", "-i", str(video_path),
            "-vf", f"fps={fps},scale={left_w}:{H}:force_original_aspect_ratio=decrease,pad={left_w}:{H}:(ow-iw)/2:(oh-ih)/2:color=#0B0D0F",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ],
        stdout=subprocess.PIPE,
    )
    enc = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            str(out_path),
        ],
        stdin=subprocess.PIPE,
    )
    fb = left_w * H * 3
    last_left = Image.new("RGB", (left_w, H), (11, 13, 15))
    hud_im = Image.new("RGB", (right_w, H), (11, 13, 15))
    hud_draw = ImageDraw.Draw(hud_im)
    frame = Image.new("RGB", (W, H), (11, 13, 15))

    frames_decoded = 0
    try:
        for fi in range(total_frames):
            buf = dec.stdout.read(fb) if dec.stdout else b""
            if len(buf) == fb:
                last_left = Image.frombytes("RGB", (left_w, H), buf)
                frames_decoded += 1
            elif fi == 0:
                break
            _render_hud_frame(hud_draw, fonts, events, fi / fps, right_w, H)
            frame.paste(last_left, (0, 0))
            frame.paste(hud_im, (left_w, 0))
            if enc.stdin:
                enc.stdin.write(frame.tobytes())
    finally:
        if enc.stdin and not enc.stdin.closed:
            enc.stdin.close()
        if dec.stdout and not dec.stdout.closed:
            dec.stdout.close()
        dec.wait()
        rc = enc.wait()
    if frames_decoded == 0:
        out_path.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg decoded 0 frames from {video_path}")
    if rc != 0:
        out_path.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg encode failed with exit code {rc}")
    return {"out": str(out_path), "frames": total_frames, "duration_s": round(duration, 2), "events": events}


def main() -> int:
    ap = argparse.ArgumentParser(description="Convert DroidPath trace JSONL to HUD telemetry events or MP4.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c_conv = sub.add_parser("convert", help="Convert trace JSONL -> events JSON")
    c_conv.add_argument("trace", type=Path)
    c_conv.add_argument("--out", type=Path, required=True)

    c_hud = sub.add_parser("render-hud", help="Composite video + live telemetry HUD panel")
    c_hud.add_argument("--video", type=Path, required=True)
    c_hud.add_argument("--trace", type=Path, required=True)
    c_hud.add_argument("--out", type=Path, required=True)
    c_hud.add_argument("--fps", type=int, default=30)
    c_hud.add_argument("--dry-run", action="store_true")

    args = ap.parse_args()
    if args.cmd == "convert":
        data = convert_trace_jsonl(args.trace)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {args.out} ({len(data['calls'])} calls, finish_s={data['finish_s']})")
    else:
        res = render_hud_video(args.video, args.trace, args.out, fps=args.fps, dry_run=args.dry_run)
        print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
