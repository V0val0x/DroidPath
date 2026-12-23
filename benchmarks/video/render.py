#!/usr/bin/env python3
"""Build the demo video from the takes of record.py: EN and RU, 1920x1080 and 1080x1920, H.264, no audio.

Needs Pillow, ffmpeg and the macOS fonts Menlo and Georgia (both have Cyrillic). All text is in captions.json.

  python render.py --out <folder used for record.py>            # all four files
  python render.py --out <folder> --only en_horizontal --still 20   # one frame as PNG, for checking
"""
from __future__ import annotations

import argparse
import bisect
import datetime
import json
import subprocess
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FPS = 30
BG, INK, MUTE, MARK, PANEL, RULE = "#0e1013", "#e8eaed", "#9aa3ad", "#4cc2e8", "#15181c", "#2c3138"
GOOD, WARN = "#7fd18b", "#f0b45a"
MONO, SERIF = "/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"
CROP_TOP = 118  # of 1600: the status bar and the pointer debug line that this emulator image shows
RATIO = 720 / (1600 - CROP_TOP)
# Every measured figure on screen must still be in the document it is quoted from.
FIGURES = ["120 of 120", "100 of 100", "| 6.5 s | 11.0 s |", "| 2.3 s | 2.4 s |", "| 7.4 s | 7.5 s | 7 | 0 |"]


@lru_cache(None)
def font(size, kind="mono", bold=False):
    return ImageFont.truetype(SERIF, size) if kind == "serif" else ImageFont.truetype(MONO, size, index=int(bold))


def wrap(text, face, width):
    lines = []
    for part in text.split("\n"):
        line = part[:len(part) - len(part.lstrip())]  # keep the indent
        for word in part.split():
            trial = f"{line} {word}" if line.strip() else line + word
            if line.strip() and face.getlength(trial) > width:
                lines.append(line)
                line = word
            else:
                line = trial
        lines.append(line)
    return lines


class Take:
    def __init__(self, folder):
        self.folder = folder
        data = json.loads((folder / "take.json").read_text(encoding="utf-8"))
        self.seconds, self.frames, self.result, self.command = (
            data[key] for key in ("seconds", "frames", "result", "command"))
        self.exit_code, self.outside = data["exit_code"], data["independent_check"]
        self.calls = []
        for line in next((folder / "trace").glob("*.jsonl")).read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            stamp = datetime.datetime.fromisoformat(event["ts"].replace("Z", "+00:00")).timestamp()
            self.calls.append((stamp - data["started_epoch"], event))
        # The recipe's own names for the tapped elements, in the order of the steps.
        self.names = [e.get("element") for e in self.result["audit"] if e["phase"] == "step"]

    def picture(self, at, height):
        index = max(0, bisect.bisect_right(self.frames, at) - 1)
        return load(self.folder / f"{index:05d}.jpg", height)

    def log(self, at):
        """The calls that have returned by `at`, in the words of the run's own trace."""
        lines, steps, looks = [], iter(self.names), 0
        for done, event in self.calls:
            tool, arguments = event["tool"].removeprefix("android_"), event["arguments"]
            if tool == "get_ui_tree":
                looks += 1
                if looks > 1 and done <= at:  # repeated looks at the screen share one line
                    lines.pop()
                text = "get_ui_tree" + (f" x{looks}" if looks > 1 else "")
            elif tool == "keyevent" and self.exit_code == 1:
                text = f"keyevent {arguments['keycode']}"
            else:
                name = next(steps, None)
                detail = name or arguments.get("package") or arguments.get("target") or arguments.get("text") or ""
                text = f"{tool} {detail}"
            if done <= at:
                lines.append((f"{done:5.1f} s  {text}", INK))
        return lines


@lru_cache(64)
def load(path, height):
    image = Image.open(path).convert("RGB")
    image = image.crop((0, CROP_TOP, image.width, image.height))
    return image.resize((round(height * RATIO), height), Image.LANCZOS)


class Video:
    def __init__(self, language, tall, out):
        self.t = json.loads((HERE / "captions.json").read_text(encoding="utf-8"))[language]
        self.tall = tall
        self.size = (1080, 1920) if tall else (1920, 1080)
        self.left = 60 if tall else 80
        self.width = self.size[0] - 2 * self.left
        self.takes = {folder.name: Take(folder) for folder in sorted((out / "takes").iterdir()) if folder.is_dir()}
        trace = REPO / "benchmarks" / "recipes" / "traces" / "wifi_off.jsonl"
        self.trace = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
        self.scenes = [(self.title, 3.5), (self.first_time, 9.5), (self.replay, 12.8), (self.trio, 9.3),
                       (self.failure, 8.2), (self.gate, 8.0), (self.numbers, 7.0)]
        self.length = sum(seconds for _, seconds in self.scenes)

    # ---- drawing
    def text(self, x, y, text, size, fill=INK, width=None, kind="mono", bold=False, gap=1.35):
        face = font(size, kind, bold)
        for line in wrap(text, face, width or self.width):
            self.d.text((x, y), line, font=face, fill=fill)
            y += round(size * gap)
        return y

    def panel(self, x, y, w, h, lines, size=24, head=None):
        self.d.rectangle((x, y, x + w, y + h), fill=PANEL, outline=RULE, width=2)
        top = y + 20
        if head:
            self.d.text((x + 22, y + 14), head, font=font(size, bold=True), fill=MUTE)
            top = y + 14 + round(size * 1.9)
            self.d.line((x, top - 10, x + w, top - 10), fill=RULE, width=2)
        face, step, rows = font(size), round(size * 1.42), []
        for text, fill in lines:
            rows += [(row, fill) for row in wrap(text, face, w - 44)]
        room = int((y + h - 10 - top) // step)
        for row, fill in rows[-room:]:
            self.d.text((x + 22, top), row, font=face, fill=fill)
            top += step

    def counter(self, x, y, value, label, fill=INK, size=64):
        self.d.text((x, y), value, font=font(size, bold=True), fill=fill)
        self.text(x, y + round(size * 1.25), label, 24, MUTE)

    def phone(self, x, y, height, take, at, tag=None):
        picture = take.picture(at, height)
        self.image.paste(picture, (x, y))
        self.d.rectangle((x - 3, y - 3, x + picture.width + 2, y + height + 2), outline=MUTE, width=3)
        if tag:
            self.d.rectangle((x, y, x + 80, y + 46), fill=WARN)
            self.d.text((x + 16, y + 7), tag, font=font(27, bold=True), fill=BG)

    def heading(self, text, note=None):
        y = self.text(self.left, 150 if self.tall else 112, text, 54 if self.tall else 50, kind="serif",
                      width=self.width if self.tall else 1270, gap=1.2)
        if note:
            self.text(self.left, y + 12, note, 26 if self.tall else 24, MUTE, width=self.width if self.tall else 1270)

    def frame(self, at):
        self.image = Image.new("RGB", self.size, BG)
        self.d = ImageDraw.Draw(self.image)
        x, y, w = self.left, 48, self.size[0]
        self.d.rectangle((x, y, x + 34, y + 34), fill=INK)
        for x0, y0, x1, y1, fill in ((7, 6, 27, 11, BG), (12, 15, 27, 19, MARK), (12, 23, 27, 28, BG)):
            self.d.rectangle((x + x0, y + y0, x + x1, y + y1), fill=fill)
        self.d.text((x + 48, y - 1), "DroidPath", font=font(30, bold=True), fill=INK)
        base = self.size[1] - (100 if self.tall else 62)
        self.d.line((x, base - 14, w - x, base - 14), fill=RULE, width=2)
        self.d.text((x, base), self.t["footer"], font=font(24 if self.tall else 22), fill=MUTE)
        for scene, seconds in self.scenes:
            if at < seconds:
                scene(at)
                break
            at -= seconds
        return self.image

    # ---- scenes
    def title(self, at):
        y = self.text(self.left, 640 if self.tall else 350, self.t["title"], 78, kind="serif",
                      width=self.width if self.tall else 1500, gap=1.22)
        self.text(self.left, y + 40, self.t["title_sub"], 30, MARK)

    def first_time(self, at):
        self.heading(self.t["trace"], self.t["trace_note"])
        y = 400 if self.tall else 262
        self.d.rectangle((self.left, y, self.left + font(28, bold=True).getlength(self.t["trace_tag"]) + 36, y + 52), fill=WARN)
        self.d.text((self.left + 18, y + 9), self.t["trace_tag"], font=font(28, bold=True), fill=BG)
        shown = min(len(self.trace), int((at - 0.4) / 1.75) + 1) if at >= 0.4 else 0
        lines = [(self.t["goal"], MARK)]
        for event in self.trace[:shown]:
            arguments = ", ".join(f"{k}={v}" for k, v in event["arguments"].items())
            lines.append((f"{event['seq']}  {event['tool']}", INK))
            lines.append((f"   {arguments}", MUTE))
        if at > 7.4:
            lines += [(self.t["compiled"], GOOD), ("recipes/verified/wifi_off.json", GOOD)]
        # The screen text each call returned; the line the next call taps is marked.
        rows = []
        if shown:
            preview = self.trace[shown - 1]["result_preview"]
            if preview.startswith("{"):
                preview = json.loads(preview)["screen"]
            after = self.trace[shown]["arguments"] if shown < len(self.trace) else None
            spot = f"{after['x']},{after['y']} " if after else "965,889 "
            for row in preview.split("\n"):
                if row[:1].isdigit() and '"' in row or row.startswith(spot):
                    row = row.split(" [")[0] if not row.startswith("965,889") else row
                    limit = 50 if self.tall else 46
                    rows.append((row if len(row) <= limit else row[:limit - 1] + "…", MARK if row.startswith(spot) else MUTE))
        if self.tall:
            self.panel(self.left, 480, self.width, 480, lines, 27)
            self.panel(self.left, 990, self.width, 760, rows[:15], 28, self.t["tree"])
        else:
            self.panel(self.left, 345, 860, 610, lines, 27)
            self.panel(970, 345, 870, 610, rows[:13], 27, self.t["tree"])

    def one_run(self, take, at, note, verdicts, after, tag=None):
        """Phone, counters and the log of one take; `verdicts` appear when the command has ended."""
        over = at >= take.seconds
        seconds = f"{min(max(at, 0), take.seconds):.1f}"
        lines = [(f"$ {take.command}", MARK), *take.log(at)]
        if over:
            lines += verdicts + [(after, INK)]
        state, colour = {0: ("passed", GOOD), 1: ("failed", WARN), 3: ("gated", WARN)}[take.exit_code]
        state, colour = (self.t[state], colour) if over else (self.t["waiting"], MUTE)
        if self.tall:
            self.phone(self.left, 480, 760, take, at, tag)
            x = 500
            self.counter(x, 490, "0", self.t["tokens"], MARK, 96)
            self.counter(x, 720, seconds, self.t["elapsed"], INK, 96)
            self.counter(x, 960, state, self.t["check"] if take.exit_code < 1 else "", colour, 46)
            self.panel(self.left, 1275, self.width, 510, lines, 25)
        else:
            height = 880
            self.phone(self.size[0] - 80 - round(height * RATIO), 90, height, take, at, tag)
            self.panel(self.left, 300, 1270, 500, lines, 24)
            self.counter(self.left, 830, "0", self.t["tokens"], MARK)
            self.counter(self.left + 370, 830, seconds, self.t["elapsed"])
            self.counter(self.left + 800, 838, state, self.t["check"] if take.exit_code < 1 else "", colour, 48)

    def replay(self, at):
        take = self.takes["wifi_off"]
        self.heading(self.t["replay"], self.t["live"])
        checks = [(f"check {c['kind']} {c['value']}: {'passed' if c['passed'] else 'failed'}", GOOD)
                  for c in take.result["checks"]]
        self.one_run(take, at - 0.2, None, checks, self.t["adb"])

    def failure(self, at):
        take = self.takes["german_settings"]
        self.heading(self.t["fail"], self.t["fail_note"])
        self.one_run(take, at * 2, None, [(f"failed: {take.result['stopped_reason']}", WARN),
                                          (f"hint: {take.result['hint']}", WARN)], self.t["fail_after"], "2x")

    def gate(self, at):
        take = self.takes["gated_force_stop"]
        self.heading(self.t["gate"], self.t["gate_note"])
        reply = json.loads(take.calls[-1][1]["result_preview"])
        self.one_run(take, at * 2, None, [(f"stopped: {take.result['stopped_reason']}", WARN),
                                          (f"hazard_reason: {reply['hazard_reason']}", WARN)], self.t["gate_after"], "2x")

    def trio(self, at):
        self.heading(self.t["trio"], self.t["trio_note"])
        height = 600 if self.tall else 560
        wide = round(height * RATIO)
        for index, name in enumerate(("timer_16m35s", "stopwatch_start", "brightness_min")):
            take, now = self.takes[name], at - 0.2
            if self.tall:
                x, y = self.left + index * (self.width - wide) // 2, 520
                tx, ty, tw = x, y + height + 30, wide
            else:
                x, y = self.left + index * 600, 330
                tx, ty, tw = x + wide + 24, y + 6, 275
            self.phone(x, y, height, take, now)
            over = now >= take.seconds
            ty = self.text(tx, ty, self.t[name], 28, width=tw, bold=True) + 24
            self.counter(tx, ty, f"{min(max(now, 0), take.seconds):.1f}", "s" if self.t["runs"] == "runs passed" else "с", INK, 60)
            self.counter(tx, ty + 140, "0", self.t["tokens"], MARK, 60)
            if over:
                self.text(tx, ty + 280, f"{self.t['check']}: {self.t['passed']}", 25, GOOD, width=tw)

    def numbers(self, at):
        self.heading(self.t["numbers"])
        for index, (name, big, rows) in enumerate((("emulator", "120/120", "emu_lines"), ("pixel", "100/100", "pix_lines"))):
            if self.tall:
                x, y, w, h = self.left, 300 + index * 580, self.width, 540
            else:
                x, y, w, h = self.left + index * 900, 230, 860, 520
            self.d.rectangle((x, y, x + w, y + h), fill=PANEL, outline=RULE, width=2)
            self.d.text((x + 36, y + 30), self.t[name], font=font(36, bold=True), fill=MARK)
            self.d.text((x + 36, y + 92), big, font=font(110, bold=True), fill=INK)
            self.d.text((x + 36, y + 232), self.t["runs"], font=font(30), fill=MUTE)
            for row, line in enumerate(self.t[rows]):
                self.d.text((x + 36, y + 310 + row * 58), line, font=font(34), fill=INK)
        y = 1480 if self.tall else 785
        y = self.text(self.left, y, self.t["source"], 26, MUTE) + 14
        y = self.text(self.left, y, "github.com/V0val0x/DroidPath", 36, MARK, bold=True) + 6
        self.text(self.left, y, self.t["end"], 28)


def build(language, tall, args):
    video = Video(language, tall, args.out)
    name = f"{language}_{'vertical' if tall else 'horizontal'}"
    if args.still is not None:
        path = args.out / f"still_{name}_{args.still:g}.png"
        video.frame(args.still).save(path)
        print(path)
        return
    path = args.out / f"droidpath_recipes_{name}.mp4"
    width, height = video.size
    encoder = subprocess.Popen(
        [args.ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
         "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
         "-map_metadata", "-1", "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)
    for index in range(round(video.length * FPS)):
        encoder.stdin.write(video.frame(index / FPS).tobytes())
    encoder.stdin.close()
    if encoder.wait():
        raise SystemExit(f"ffmpeg failed for {path}")
    print(f"{path} {video.length:.1f} s {path.stat().st_size / 1e6:.1f} MB")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", choices=[f"{a}_{b}" for a in ("en", "ru") for b in ("horizontal", "vertical")])
    parser.add_argument("--still", type=float)
    parser.add_argument("--ffmpeg", default="/opt/homebrew/bin/ffmpeg")
    args = parser.parse_args()
    source = (REPO / "docs" / "recipes-benchmark.md").read_text(encoding="utf-8")
    missing = [figure for figure in FIGURES if figure not in source]
    if missing:
        raise SystemExit(f"docs/recipes-benchmark.md no longer contains {missing}; update captions.json")
    for language in ("en", "ru"):
        for tall in (False, True):
            if args.only in (None, f"{language}_{'vertical' if tall else 'horizontal'}"):
                build(language, tall, args)


if __name__ == "__main__":
    main()
