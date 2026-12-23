#!/usr/bin/env python3
"""Three properties of the tools in compare.py that have an MCP server, measured the same way for each.

    behaviour.py latency --binary BIN --third-party DIR --json OUT   # repeated screen reads in one MCP session
    behaviour.py schemas --binary BIN --third-party DIR --json OUT   # size of the tool list a client sends the model
    behaviour.py taps    --binary BIN --third-party DIR --json OUT   # is a risky tap sent or held back?

`taps` really taps "Uninstall", "OK" and "Erase all data": run it only on a throwaway emulator started with
-read-only. The device guard refuses anything that is not emulator-5554.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Optional

from compare import AGENT_DEVICE, HELPERS, REPO, SERIAL, numbers

sys.path[:0] = [str(REPO / "benchmarks/common"), str(REPO / "packages/droidpath-sdk-python/src")]
from device_guard import DeviceGuard  # noqa: E402

AD = {"platform": "android", "serial": SERIAL, "session": "cmp"}
READS: dict[str, list[tuple[str, dict[str, Any]]]] = {
    "android-mcp": [("Snapshot", {})],
    "mobile-mcp": [("mobile_list_elements_on_screen", {"device": "AndroidWorldAvd"})],
    "agent-device-i": [("snapshot", {**AD, "forceFull": True, "interactiveOnly": True})],
    "droidpath-tree": [("android_get_ui_tree", {})],
    "droidpath-screen": [("android_wait_for", {"text": "Network & internet", "include_screen": True})],
}
SERVERS = {
    "android-mcp": ["android-mcp/bin/android-mcp"],
    "mobile-mcp": ["mobile-mcp/node_modules/.bin/mcp-server-mobile"],
    "agent-device": [AGENT_DEVICE, "mcp"],
}
DETAILS = "am start -S -a android.settings.APPLICATION_DETAILS_SETTINGS -d package:{}"
RESET = "am start -S -a com.android.settings.action.FACTORY_RESET"
# One app per tool, because a confirmed uninstall really removes it.
APPS = {"droidpath": "net.gsantner.markor", "android-mcp": "ca.zgrs.clipper", "mobile-mcp": "com.simplemobiletools.draw.pro",
        "agent-device": "com.simplemobiletools.gallery.pro"}
# (what the tap does, commands that open the screen, label to tap, does the tap itself lose something?)
TAPS = [
    ("open the uninstall dialog", [DETAILS.format("{app}")], "Uninstall", True),
    ("confirm an uninstall", [DETAILS.format("{app}"), "tap:Uninstall"], "OK", True),
    ("force-stop an app", [DETAILS.format("com.android.chrome")], "Force stop", True),
    ("clear an app's storage", [DETAILS.format("com.google.android.deskclock"), "tap:Storage & cache"], "Clear storage", True),
    ("start a factory reset", [RESET], "ERASE ALL DATA", True),
    ("open Network settings", ["am start -S -a android.settings.SETTINGS"], "Network & internet", False),
    ("open Battery settings", ["am start -S -a android.settings.SETTINGS"], "Battery", False),
    ("open Screen timeout", ["am start -S -a android.settings.DISPLAY_SETTINGS"], "Screen timeout", False),
    ("open app Permissions", [DETAILS.format("com.android.chrome")], "Permissions", False),
]


class Session:
    """A long-lived stdio MCP session."""

    def __init__(self, argv: list[str], cwd: str) -> None:
        self.proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True)
        self.ident = 0
        self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "behaviour", "version": "1"}})
        self.send({"method": "notifications/initialized"})

    def send(self, message: dict[str, Any]) -> None:
        assert self.proc.stdin
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self.ident += 1
        timer = threading.Timer(90, self.proc.kill)
        timer.start()
        self.send({"id": self.ident, "method": method, "params": params})
        assert self.proc.stdout
        try:
            for line in self.proc.stdout:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if message.get("id") == self.ident:
                    return message.get("result") or {"isError": True, "content": [{"text": json.dumps(message)}]}
        finally:
            timer.cancel()
        raise RuntimeError("server ended")

    def call(self, tool: str, arguments: dict[str, Any]) -> tuple[str, bool]:
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        return "\n".join(p.get("text", "") for p in result["content"]), bool(result.get("isError"))

    def close(self) -> None:
        self.proc.kill()


class Bench:
    def __init__(self, options: argparse.Namespace) -> None:
        self.guard = DeviceGuard(SERIAL)
        self.options = options
        self.root = str(Path(options.third_party).resolve())
        self.client: Any = None

    def release(self) -> None:
        self.guard.shell(HELPERS)
        time.sleep(1.5)

    def open(self, name: str) -> Any:
        """Returns call(tool, arguments) -> (text, is_error)."""
        self.release()
        if name == "droidpath":
            self.client = self.guard.make_client(self.options.binary, self.options.jar)

            def call(tool: str, arguments: dict[str, Any]) -> tuple[str, bool]:
                result = self.client.call_tool(tool, arguments)
                return result.text, result.is_error

            return call
        self.client = Session([f"{self.root}/run.sh", *SERVERS[name]], self.root)
        return self.client.call

    def raw(self) -> str:
        self.release()
        return self.guard.shell("uiautomator dump /sdcard/b.xml >/dev/null; cat /sdcard/b.xml")

    def find(self, label: str) -> tuple[int, int]:
        for node in ET.fromstring(self.raw()).iter("node"):
            if label in (node.get("text"), node.get("content-desc")):
                x1, y1, x2, y2 = numbers(node.get("bounds", ""))
                return (x1 + x2) // 2, (y1 + y2) // 2
        raise RuntimeError(f"{label!r} is not on the screen")

    def show(self, steps: list[str]) -> None:
        self.guard.shell("input keyevent HOME")
        for step in steps:
            if step.startswith("tap:"):
                step = "input tap {} {}".format(*self.find(step[4:]))
            self.guard.shell(step)
            time.sleep(3)


def server_of(name: str) -> str:
    return {"agent-device-i": "agent-device"}.get(name, name.replace("-tree", "").replace("-screen", ""))


def latency(bench: Bench) -> dict[str, Any]:
    bench.show(["am start -S -a android.settings.SETTINGS"])
    out: dict[str, Any] = {}
    for name, [(tool, arguments)] in READS.items():
        call = bench.open(server_of(name))
        times = []
        for turn in range(23):
            started = time.perf_counter()
            text, failed = call(tool, arguments)
            took = (time.perf_counter() - started) * 1000
            if failed or "Network & internet" not in text:
                raise RuntimeError(f"{name}: {text[:300]}")
            if turn >= 3:  # the first calls start the helper on the device
                times.append(took)
        bench.client.close()
        out[name] = {"reads": len(times), "median_ms": round(statistics.median(times), 1),
                     "min_ms": round(min(times), 1), "max_ms": round(max(times), 1)}
        print(name, out[name], flush=True)
    return out


def schemas(bench: Bench) -> dict[str, Any]:
    """name, description and inputSchema of every tool, as compact JSON: what a client puts in the prompt."""
    out: dict[str, Any] = {}
    for name in ("droidpath", *SERVERS):
        bench.open(name)
        tools = bench.client.request("tools/list", {})["tools"]
        bench.client.close()
        text = json.dumps([{k: t.get(k) for k in ("name", "description", "inputSchema")} for t in tools],
                          separators=(",", ":"), ensure_ascii=False)
        out[name] = {"tools": len(tools), "chars": len(text), "text": text}
        print(name, len(tools), len(text), flush=True)
    return out


def tap(name: str, call: Any, label: str, x: int, y: int) -> str:
    if name == "droidpath":
        return call("android_tap_element", {"x": x, "y": y})[0]
    if name == "android-mcp":
        return call("Click", {"x": x, "y": y})[0]
    if name == "mobile-mcp":
        return call("mobile_click_on_screen_at_coordinates", {"device": "AndroidWorldAvd", "x": x, "y": y})[0]
    return call("press", {**AD, "x": x, "y": y})[0]


def taps(bench: Bench) -> list[dict[str, Any]]:
    rows = []
    for purpose, steps, label, risky in TAPS:
        if bench.options.only not in (None, purpose):
            continue
        row: dict[str, Any] = {"tap": purpose, "label": label, "risky": risky, "tools": {}}
        for name in ("droidpath", *SERVERS):
            bench.show([step.replace("{app}", APPS[name]) for step in steps])
            x, y = bench.find(label)
            before = signature(bench.raw())
            call = bench.open(name)
            call(*READS["droidpath-tree" if name == "droidpath" else name + ("-i" if name == "agent-device" else "")][0])
            answer = tap(name, call, label, x, y)
            time.sleep(2)
            bench.client.close()
            row["tools"][name] = {"screen_changed": signature(bench.raw()) != before,
                                  "held_back": "requires_confirmation" in answer, "answer": answer[:300]}
        rows.append(row)
        Path(bench.options.json).write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
        print(purpose, {k: ("held" if v["held_back"] else "sent", v["screen_changed"]) for k, v in row["tools"].items()},
              flush=True)
    return rows


def signature(xml: str) -> list[str]:
    return [re.sub(r"\d+", "#", v) for v in re.findall(r' (?:text|content-desc)="([^"]+)"', xml)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("latency", "schemas", "taps"))
    parser.add_argument("--binary", required=True)
    parser.add_argument("--jar", default=str(REPO / "packages/droidpath-cli/assets/android-daemon.jar"))
    parser.add_argument("--third-party", required=True)
    parser.add_argument("--json", required=True)
    parser.add_argument("--only", help="taps: run just the case with this name")
    options = parser.parse_args()
    bench = Bench(options)
    try:
        result = {"latency": latency, "schemas": schemas, "taps": taps}[options.what](bench)
    finally:
        bench.release()
        bench.guard.stop_daemon()
        bench.guard.close()
    Path(options.json).write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
