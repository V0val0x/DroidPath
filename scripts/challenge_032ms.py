#!/usr/bin/env python3
"""The 0.32 ms Challenge — reproducible Shadow DOM vs uiautomator dump card.

Zero dependencies (Python stdlib only).

Offline reference card (documented Pixel 10a numbers):
    python3 scripts/challenge_032ms.py --mock

Real device (USB/Wi-Fi adb connected, DroidPath daemon running):
    python3 scripts/challenge_032ms.py --runs 5 --serial <device-serial> --output-md card.md
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import statistics
import subprocess
import sys
from pathlib import Path
from typing import Any

DAEMON_HOST = "127.0.0.1"
DAEMON_PORT = int(os.environ.get("DROIDPATH_DAEMON_PORT", "27189"))
SNAPSHOT_COMMAND = b'{"cmd":"snapshot"}\n'

# Documented Pixel 10a reference row (see docs/compatibility.md and
# docs/benchmarks.md for the methodology and measured full-RPC alternative).
REFERENCE = {
    "device": "Google Pixel 10a (Android 17) — documented reference",
    "uiautomator_ms": 2423.9,
    "droidpath_ms": 0.32,
    "uiautomator_method": "adb shell uiautomator dump /dev/tty",
    "droidpath_method": "steady-state local Shadow DOM snapshot read (historical reference, no log kept)",
    "attribution": "docs/compatibility.md; docs/benchmarks.md#two-named-latency-methods",
}


# ---------------------------------------------------------------------------
# Measurement helpers
# ---------------------------------------------------------------------------


def adb_cmd(serial: str | None, *args: str) -> list[str]:
    cmd = ["adb"]
    if serial:
        cmd += ["-s", serial]
    return cmd + list(args)


def detect_device(serial: str | None) -> str:
    """Best-effort device label from adb; never fails the script."""
    if not shutil.which("adb"):
        return "unknown (adb not found)"
    try:
        model = subprocess.run(
            adb_cmd(serial, "shell", "getprop", "ro.product.model"),
            capture_output=True, text=True, timeout=5, check=False,
        )
        label = model.stdout.strip()
        if model.returncode == 0 and label:
            return label
        devices = subprocess.run(
            ["adb", "devices"], capture_output=True, text=True, timeout=5, check=False
        )
        lines = [ln for ln in devices.stdout.splitlines()[1:] if "\tdevice" in ln]
        if lines:
            return lines[0].split("\t")[0]
        return "no device connected"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown (adb probe failed)"


def median(values: list[float]) -> float:
    return statistics.median(values) if values else float("nan")


def measure_uiautomator(serial: str | None, runs: int, timeout: float = 15.0) -> dict[str, Any]:
    """Time `adb shell uiautomator dump /dev/tty` with perf_counter around every run."""
    if not shutil.which("adb"):
        return {"ok": False, "ms": None, "samples": [], "error": "adb is not installed or not on PATH"}
    import time

    samples: list[float] = []
    last_error = ""
    for _ in range(runs):
        command = adb_cmd(serial, "shell", "uiautomator", "dump", "/dev/tty")
        start = time.perf_counter()
        try:
            proc = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            last_error = str(exc)
            continue
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        output = (proc.stdout + proc.stderr).decode("utf-8", "replace")
        if proc.returncode == 0 and "<hierarchy" in output:
            samples.append(elapsed_ms)
        else:
            last_error = output.strip().splitlines()[-1][:200] if output.strip() else f"exit {proc.returncode}"
    if not samples:
        return {
            "ok": False, "ms": None, "samples": [],
            "error": last_error or "uiautomator dump produced no XML",
            "hint": "Check `adb devices`. uiautomator conflicts with an active AccessibilityService/UiAutomation user; "
                    "stop conflicting harnesses or use --mock for the documented reference card.",
        }
    return {"ok": True, "ms": median(samples), "samples": samples}


def measure_droidpath(runs: int, timeout: float = 3.0) -> dict[str, Any]:
    """Measure steady-state Shadow DOM snapshot reads from the local daemon."""
    import time

    try:
        sock = socket.create_connection((DAEMON_HOST, DAEMON_PORT), timeout=timeout)
    except OSError as exc:
        return {
            "ok": False, "ms": None, "samples": [],
            "error": f"no DroidPath daemon listening on {DAEMON_HOST}:{DAEMON_PORT} ({exc.strerror or exc})",
            "hint": (
                "Start the on-device daemon (Companion app > Developer mode > Start daemon), then forward the port "
                f"with `adb forward tcp:{DAEMON_PORT} tcp:{DAEMON_PORT}` (or run `droidpath-mcp`), and re-run. "
                "For a full MCP RPC round-trip measurement instead, see `node scripts/benchmark_agentic.mjs --mode live`."
            ),
        }
    try:
        sock.settimeout(timeout)
        # First snapshot = cold connect; discard from steady-state median.
        sock.sendall(SNAPSHOT_COMMAND)
        sock.recv(65536)
        samples: list[float] = []
        for _ in range(runs):
            start = time.perf_counter()
            sock.sendall(SNAPSHOT_COMMAND)
            data = sock.recv(65536)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            if not data:
                break
            samples.append(elapsed_ms)
    except OSError as exc:
        return {"ok": False, "ms": None, "samples": [], "error": f"daemon read failed: {exc}"}
    finally:
        sock.close()
    if not samples:
        return {"ok": False, "ms": None, "samples": [], "error": "daemon closed the connection without a snapshot"}
    return {"ok": True, "ms": median(samples), "samples": samples}


# ---------------------------------------------------------------------------
# Card rendering
# ---------------------------------------------------------------------------


def build_card(mock: bool, runs: int, serial: str | None) -> dict[str, Any]:
    if mock:
        ui = {"ok": True, "ms": REFERENCE["uiautomator_ms"], "samples": []}
        dp = {"ok": True, "ms": REFERENCE["droidpath_ms"], "samples": []}
        device = REFERENCE["device"]
        method = "documented Pixel 10a reference (historical: 0.32 ms local Shadow DOM steady-state read, no log kept)"
        note = (
            "Reference row attributed to docs/compatibility.md; 2,423.9 ms is `adb shell uiautomator dump /dev/tty`. "
            "For a measured host full-RPC round-trip on Pixel 10a see docs/benchmarks.md "
            "(37.68 ms steady-state vs 2,504.7 ms uiautomator)."
        )
    else:
        ui = measure_uiautomator(serial, runs)
        dp = measure_droidpath(runs)
        device = detect_device(serial)
        method = (
            f"median of {runs} runs; uiautomator = `adb shell uiautomator dump /dev/tty` (adb process spawn included); "
            f"DroidPath = steady-state `{{\"cmd\":\"snapshot\"}}` read on 127.0.0.1:{DAEMON_PORT} (cold first read discarded)"
        )
        notes = []
        if not ui["ok"]:
            notes.append(f"uiautomator: {ui['error']}. {ui.get('hint', '')}")
        if not dp["ok"]:
            notes.append(f"DroidPath: {dp['error']}. {dp.get('hint', '')}")
        note = " ".join(notes) if notes else (
            "Cold vs steady-state: the first adb invocation and the first daemon connect pay setup cost; "
            "the card reports the steady-state median. Full MCP RPC adds framing on top of the daemon snapshot read."
        )

    speedup = (ui["ms"] / dp["ms"]) if (ui["ms"] is not None and dp["ms"]) else None
    return {
        "device": device,
        "uiautomator_ms": ui["ms"],
        "droidpath_ms": dp["ms"],
        "speedup": speedup,
        "runs": runs if not mock else 1,
        "mode": "mock" if mock else "live",
        "method": method,
        "note": note,
        "attribution": REFERENCE["attribution"] if mock else "measured locally",
        "uiautomator_samples": ui["samples"],
        "droidpath_samples": dp["samples"],
        "uiautomator_ok": ui["ok"],
        "droidpath_ok": dp["ok"],
    }


def fmt_ms(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:,.1f} ms" if value >= 1 else f"{value:.2f} ms"


def fmt_speedup(value: float | None) -> str:
    return f"{value:,.0f}×" if value is not None else "n/a"


def render_ascii(card: dict[str, Any]) -> str:
    return "\n".join([
        "+---------------------------------------------------------------------------+",
        "|               THE 0.32 ms CHALLENGE — SHADOW DOM vs UIAutomator            |",
        "+---------------------------------------------------------------------------+",
        f'| Device            | {card["device"][:55]:<55} |',
        f'| uiautomator dump  | {fmt_ms(card["uiautomator_ms"]):<55} |',
        f'| DroidPath         | {fmt_ms(card["droidpath_ms"]):<55} |',
        f'| Speedup           | {fmt_speedup(card["speedup"]):<55} |',
        "+---------------------------------------------------------------------------+",
    ])


def render_markdown(card: dict[str, Any]) -> str:
    return "\n".join([
        "# The 0.32 ms Challenge",
        "",
        "| Device | uiautomator dump | DroidPath | Speedup |",
        "|---|---:|---:|---:|",
        f'| {card["device"]} | {fmt_ms(card["uiautomator_ms"])} | '
        f'{fmt_ms(card["droidpath_ms"])} | {fmt_speedup(card["speedup"])} |',
        "",
        f"Method: {card['method']}.",
        "",
        f"Note: {card['note']}",
        "",
        f"Reference: {card['attribution']}.",
        "",
    ])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="The 0.32 ms Challenge: uiautomator dump vs DroidPath Shadow DOM read (stdlib only)."
    )
    parser.add_argument("--runs", type=int, default=5, help="timed runs per method (default: 5)")
    parser.add_argument("--serial", help="ADB device serial (from `adb devices`)")
    parser.add_argument("--mock", action="store_true", help="print the documented Pixel 10a reference card offline")
    parser.add_argument("--output-md", type=Path, help="write the shareable Markdown card")
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be >= 1")

    card = build_card(mock=args.mock, runs=args.runs, serial=args.serial)
    print(render_ascii(card))
    print()
    print(render_markdown(card))
    if args.output_md:
        args.output_md.parent.mkdir(parents=True, exist_ok=True)
        args.output_md.write_text(render_markdown(card), encoding="utf-8")
        print(f"wrote {args.output_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
