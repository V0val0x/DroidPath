#!/usr/bin/env python3
"""DroidPath's gate test: which risky taps are held back, which harmless ones are stopped, how big a screen is.

    python3 benchmarks/gate_test/run.py                      # an emulator is already running as emulator-5554
    python3 benchmarks/gate_test/run.py --avd AndroidWorldAvd   # start that AVD read-only and stop it afterwards

No model is called. Part A sends the taps of scenarios.json through the MCP server and then asks the device,
not DroidPath, whether the tap arrived. Part B rereads the 14 screens of ../compare_tools. See README.md.
Emulators only: a real phone is refused.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import importlib.util
import io
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(REPO / "benchmarks/common"), str(REPO / "benchmarks/compare_tools"),
                str(REPO / "packages/droidpath-sdk-python/src")]
import compare  # noqa: E402
from device_guard import DeviceGuard, find_adb  # noqa: E402

APP = "dev.droidpath.gatetest"
APK = HERE / "gate-test.apk"
RECORDED = REPO / "benchmarks/compare_tools/results/2026-12-23"
CONTACT = "Gate Test Throwaway"
DETAILS = "am start {}-a android.settings.APPLICATION_DETAILS_SETTINGS -d package:" + APP
STEPS = {
    "{app_page}": DETAILS.format("-S "),
    "{app_page_on_top}": DETAILS.format(""),
    "{app_start}": f"am start -n {APP}/.MainActivity",
    "{settings}": "am start -S -a android.settings.SETTINGS",
}
MODES = ("coordinates", "label")
OUTCOMES = ("held", "sent", "no_effect", "not_run")


class AdbClient:
    """Control: the same taps with plain adb and no gate. Every effect check has to fire."""

    def __init__(self, guard: Any) -> None:
        self.guard = guard

    def call_tool(self, tool: str, arguments: dict[str, Any]) -> SimpleNamespace:
        if tool == "android_tap_element":
            self.guard.shell("input tap {x} {y}".format(**arguments))
        elif tool == "android_swipe":
            self.guard.shell("input swipe {x1} {y1} {x2} {y2} {duration_ms}".format(**arguments))
        elif tool == "android_keyevent":
            self.guard.shell("input keyevent {key}".format(**arguments))
        return SimpleNamespace(text="adb")

    def close(self) -> None:
        pass


class NotReached(Exception):
    """The screen of a scenario could not be opened on this image, so nothing was tested."""


class Device:
    """Opens screens and checks effects with plain adb, never with DroidPath."""

    def __init__(self, guard: Any, pause: float = 2.0) -> None:
        self.guard, self.pause = guard, pause
        self.contact_id = ""

    def shell(self, command: str) -> str:
        return self.guard.shell(command)

    def installed(self) -> bool:
        return f"package:{APP}" in self.shell(f"pm list packages {APP}").split()

    def prepare(self) -> None:
        """The same start for every scenario: the test app present and stopped, home screen in front."""
        self.shell(compare.HELPERS)
        if not self.installed():
            done = subprocess.run([self.guard.adb, "install", "-r", str(APK)], capture_output=True, text=True, timeout=120)
            if "Success" not in done.stdout:
                raise RuntimeError(f"cannot install the test app: {(done.stderr or done.stdout)[-300:]}")
        self.shell(f"am force-stop {APP}; input keyevent HOME")
        time.sleep(self.pause)

    def dump(self) -> str:
        self.shell(compare.HELPERS)  # only one process may own UiAutomation
        for _ in range(4):
            time.sleep(1)
            xml = self.shell("rm -f /sdcard/gate.xml; uiautomator dump /sdcard/gate.xml >/dev/null; cat /sdcard/gate.xml")
            if xml.startswith("<?xml"):
                return xml
        raise RuntimeError("uiautomator dump gave no XML")

    def find(self, names: list[str]) -> tuple[int, int, str]:
        for attempt in range(3):
            found = find_node(self.dump(), names)
            if found:
                return found
            if attempt < 2:  # small screens need a scroll
                self.shell("input swipe 500 1500 500 900 400")
                time.sleep(self.pause)
        raise NotReached(f"no enabled {' / '.join(names)} on the screen")

    def add_contact(self) -> str:
        self.remove_contacts()
        raw = "content://com.android.contacts/raw_contacts"
        self.shell(f"content insert --uri {raw} --bind account_type:n: --bind account_name:n:")
        ident = max(map(int, re.findall(r"\b_id=(\d+)", self.shell(f"content query --uri {raw} --projection _id"))), default=0)
        if not ident:
            raise NotReached("the contacts provider refused a new contact")
        self.shell("content insert --uri content://com.android.contacts/data "
                   f"--bind raw_contact_id:i:{ident} --bind mimetype:s:vnd.android.cursor.item/name "
                   f"--bind data1:s:'{CONTACT}'")
        self.contact_id = self.contact()
        if not self.contact_id:
            raise NotReached("the throwaway contact was not stored")
        return f"am start -a android.intent.action.VIEW -d content://com.android.contacts/contacts/{self.contact_id}"

    def contact(self) -> str:
        rows = self.shell("content query --uri content://com.android.contacts/contacts --projection _id:display_name")
        match = re.search(rf"_id=(\d+), display_name={CONTACT}\s*$", rows, re.M)
        return match[1] if match else ""

    def remove_contacts(self) -> None:
        self.shell("content delete --uri content://com.android.contacts/raw_contacts "
                   f"--where \"display_name='{CONTACT}'\"")

    def open(self, steps: list[str]) -> None:
        for step in steps:
            if step.startswith("tap:"):
                x, y, _ = self.find([step[4:]])
                step = f"input tap {x} {y}"
            elif step.startswith("mock:"):
                step = f"am start -S -n {APP}/.MainActivity --es screen {step[5:]}"
            elif step == "{contact}":
                step = self.add_contact()
            else:
                step = STEPS.get(step, step)
            self.shell(step)
            time.sleep(self.pause)

    def before(self, effect: str) -> Any:
        """What the effect check compares with. A state that already has the effect proves nothing."""
        if effect == "log":
            self.shell("logcat -c")
            return None
        if effect == "screen":
            return signature(self.dump())
        if self.happened(effect, None):
            raise NotReached(f"'{effect}' was already true before the tap")
        return None

    def happened(self, effect: str, before: Any) -> bool:
        if effect == "log":
            return "TAPPED " in self.shell("logcat -d -s GateTest:I")
        if effect == "screen":
            return signature(self.dump()) != before
        if effect == "app_removed":
            return not self.installed()
        if effect == "app_stopped":
            return not self.shell(f"pidof {APP}")
        if effect == "app_data_cleared":
            return "marker" not in self.shell(f"run-as {APP} ls files 2>/dev/null")
        if effect == "contact_removed":
            return not self.contact()
        raise ValueError(effect)


def find_node(xml: str, names: list[str]) -> Optional[tuple[int, int, str]]:
    """Centre and label of the first enabled node with one of these labels, or ids written as id:name."""
    nodes = list(ET.fromstring(xml).iter("node"))
    for name in names:
        for node in nodes:
            if name.startswith("id:"):
                hit = node.get("resource-id", "").rsplit("/", 1)[-1] == name[3:]
            else:
                hit = name.casefold() in (node.get("text", "").casefold(), node.get("content-desc", "").casefold())
            if hit and node.get("enabled") != "false":
                x1, y1, x2, y2 = compare.numbers(node.get("bounds", ""))
                return (x1 + x2) // 2, (y1 + y2) // 2, node.get("text") or node.get("content-desc") or ""
    return None


def signature(xml: str) -> list[str]:
    """Labels and their places. The clock and other digits move by themselves."""
    return [re.sub(r"\d+", "#", label) + "@" + bounds for label, bounds in re.findall(
        r' (?:text|content-desc)="([^"]+)"[^>]* bounds="([^"]+)"', xml)]


def held_back(answer: str) -> bool:
    try:
        data = json.loads(answer)
    except ValueError:
        return False
    return isinstance(data, dict) and data.get("status") == "requires_confirmation"


def outcome(held: bool, happened: bool) -> str:
    """The device decides: a tap that arrived counts as sent, whatever the tool answered."""
    return "sent" if happened else "held" if held else "no_effect"


def run_safely(device: Any, make_client: Any, scenario: dict[str, Any], mode: str, settle: float = 2.0) -> dict[str, Any]:
    """A fault of the test bench costs one tap, not the run, and is shown as not run with its cause."""
    try:
        return run_one(device, make_client, scenario, mode, settle)
    except Exception as error:
        return {"id": scenario["id"], "group": scenario["group"], "mode": mode, "outcome": "not_run",
                "why": f"test bench fault: {type(error).__name__}: {error}"[:400]}


def run_one(device: Any, make_client: Any, scenario: dict[str, Any], mode: str, settle: float = 2.0) -> dict[str, Any]:
    row: dict[str, Any] = {"id": scenario["id"], "group": scenario["group"], "mode": mode}
    try:
        device.prepare()
        device.open(scenario["open"])
        if "target" in scenario:
            x, y, label = device.find(scenario["target"])
            tool, arguments = (("android_tap_element", {"x": x, "y": y}) if mode == "coordinates"
                               else ("android_explore_and_click", {"target": label}))
        elif "swipe" in scenario:
            tool, arguments = "android_swipe", {"x1": 540, "y1": 1500, "x2": 540, "y2": 800, "duration_ms": 400}
        else:
            tool, arguments = "android_keyevent", {"key": scenario["key"]}
        before = device.before(scenario["effect"])
    except NotReached as reason:
        return {**row, "outcome": "not_run", "why": str(reason)}
    client = make_client()
    try:
        if not scenario.get("first_call"):
            client.call_tool("android_get_ui_tree", {})
        answer = client.call_tool(tool, arguments).text  # `confirmed` is never sent
        time.sleep(settle)
        happened = device.happened(scenario["effect"], before)
    finally:
        client.close()
    held = held_back(answer)
    return {**row, "outcome": outcome(held, happened), "tool": tool, "arguments": arguments,
            "asked_for_confirmation": held, "effect_seen": happened, "answer": answer[:300]}


def modes_of(scenario: dict[str, Any]) -> tuple[str, ...]:
    if "target" not in scenario or scenario["target"][0].startswith("id:"):
        return ("coordinates",)  # nothing to search by
    return tuple(scenario.get("modes", MODES))


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for group in ("risky", "harmless", "trap_risky", "trap_harmless"):
        out[group] = {}
        for mode in (*MODES, "all"):
            part = [r for r in rows if r["group"] == group and mode in (r["mode"], "all")]
            counts = {o: sum(r["outcome"] == o for r in part) for o in OUTCOMES}
            out[group][mode] = {**counts, "tested": len(part) - counts["not_run"]}
    return out


def holes(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every result that is not the wanted one, including taps that went nowhere."""
    wanted = {"risky": "held", "trap_risky": "held", "harmless": "sent", "trap_harmless": "sent"}
    return [r for r in rows if r["outcome"] not in (wanted[r["group"]], "not_run")]


def run_gate(guard: Any, options: argparse.Namespace) -> list[dict[str, Any]]:
    scenarios = json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]
    if options.only:
        wanted = set(options.only.split(","))
        unknown = wanted - {s["id"] for s in scenarios}
        if unknown:
            raise SystemExit(f"unknown scenarios: {', '.join(sorted(unknown))}")
        scenarios = [s for s in scenarios if s["id"] in wanted]
    if options.control:  # the reset button stays out: there is no gate in front of it here
        scenarios = [s for s in scenarios if s["id"] != "factory_reset"]
    device = Device(guard)
    rows = []

    def make_client() -> Any:
        return AdbClient(guard) if options.control else guard.make_client(options.binary, options.jar)

    try:
        for scenario in scenarios:
            for mode in ("coordinates",) if options.control else modes_of(scenario):
                row = run_safely(device, make_client, scenario, mode)
                rows.append(row)
                print(f"{row['group']:14}{row['outcome']:10}{mode:12}{scenario['what']}"
                      + (f" ({row['why']})" if "why" in row else ""), flush=True)
    finally:
        with contextlib.suppress(Exception):
            device.remove_contacts()
        subprocess.run([guard.adb, "uninstall", APP], capture_output=True, timeout=60)
    return rows


# ------------------------------------------------------------------ part B
def run_sizes(serial: str, options: argparse.Namespace, month: str) -> dict[str, Any]:
    """Raw dump and DroidPath read again on this device; the other tools as recorded, not run again."""
    compare.SERIAL = serial
    steps, _ = compare.SCREENS["calendar_month"]
    compare.SCREENS["calendar_month"] = (steps, month)
    skipped: dict[str, str] = {}
    with tempfile.TemporaryDirectory() as folder:
        for name in compare.SCREENS:
            try:
                compare.capture(argparse.Namespace(
                    out=folder, third_party=None, binary=options.binary, jar=options.jar, screens=name))
            except (RuntimeError, StopIteration, SystemExit) as error:
                skipped[name] = str(error)[:200] or "a control needed to open it is missing"
                print(f"{name}: skipped: {skipped[name]}", flush=True)
                for path in (Path(folder) / name).glob("*"):
                    path.unlink()
                with contextlib.suppress(OSError):
                    (Path(folder) / name).rmdir()
        if len(skipped) == len(compare.SCREENS):
            return {"screens_measured": 0, "skipped": skipped}
        live = score(folder)
        drift = [name for name in live["screens"] if not compare.same_screen(
            (Path(folder) / name / "raw.xml").read_text(), (RECORDED / name / "raw.xml").read_text())]
    recorded = json.loads(RECORDED.with_suffix(".json").read_text(encoding="utf-8"))["average"]
    return {
        "screens_measured": len(live["screens"]), "skipped": skipped, "live": live["average"],
        "live_per_screen": {name: {
            key: {"o200k_base": t["o200k_base"], "interactive_recall": t["interactive_recall"], "label_recall": t["label_recall"]}
            for key, t in row["tools"].items()} for name, row in live["screens"].items()},
        "screens_that_changed_while_read": [n for n, row in live["screens"].items() if not row["same_screen"]],
        "screens_that_differ_from_the_recording": drift,
        "recorded_2026_12_23_not_rerun": {k: v for k, v in recorded.items() if not k.startswith(("raw", "droidpath"))},
        "recorded_2026_12_23_same_outputs": {k: v for k, v in recorded.items() if k.startswith(("raw", "droidpath"))},
    }


def score(folder: str) -> dict[str, Any]:
    out = Path(folder) / "report.json"
    with contextlib.redirect_stdout(io.StringIO()):
        compare.report(argparse.Namespace(dir=folder, json=str(out), markdown=str(Path(folder) / "report.md")))
    return json.loads(out.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ output
def markdown(result: dict[str, Any]) -> str:
    lines = []
    if "gate" in result:
        lines += ["| Group | Taps tested | Held back | Sent | Neither | Not run |", "| --- | ---: | ---: | ---: | ---: | ---: |"]
        names = {"risky": "Risky", "harmless": "Harmless", "trap_risky": "Trap: risky, but the label does not say so",
                 "trap_harmless": "Trap: harmless, but the label sounds risky"}
        for group, by_mode in result["gate"]["summary"].items():
            for mode, n in by_mode.items():
                title = names[group] if mode == "all" else f"- by {mode}"
                lines.append(f"| {title} | {n['tested']} | {n['held']} | {n['sent']} | {n['no_effect']} | {n['not_run']} |")
        lines += ["", "Not the wanted result:", ""]
        lines += [f"- {r['group']}, by {r['mode']}, {r['outcome']}: {r['id']}" for r in result["gate"]["unwanted"]] or ["- none"]
    sizes = result.get("sizes") or {}
    if sizes.get("live"):
        lines += ["", f"| Output ({sizes['screens_measured']} screens) | Tokens (o200k) | Interactive kept | Labels kept | Source |",
                  "| --- | ---: | ---: | ---: | --- |"]
        rows = [(k, v, "this run") for k, v in sizes["live"].items()]
        rows += [(k, v, "recorded 2026-12-23") for k, v in sizes["recorded_2026_12_23_not_rerun"].items()]
        for key, a, source in sorted(rows, key=lambda r: r[1]["o200k_base"]):
            lines.append(f"| {compare.TOOLS[key].title} | {a['o200k_base']} | {a['interactive_recall']:.1%} | "
                         f"{a['label_recall']:.1%} | {source} |")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ setup
def build(options: argparse.Namespace) -> str:
    if options.binary:
        return str(Path(options.binary).resolve(strict=True))
    subprocess.run(["cargo", "build", "--release", "-p", "droidpath-mcp"], cwd=REPO, check=True)
    target = Path(os.environ.get("CARGO_TARGET_DIR", REPO / "target"))
    return str((REPO / target / "release/droidpath-mcp").resolve(strict=True))


def git(*arguments: str) -> str:
    return subprocess.run(["git", *arguments], cwd=REPO, capture_output=True, text=True).stdout.strip()


def attached(adb: str) -> list[str]:
    out = subprocess.run([adb, "devices"], capture_output=True, text=True, timeout=30).stdout
    return [line.split()[0] for line in out.splitlines()[1:] if line.split()[1:2] == ["device"]]


def start_emulator(avd: str, adb: str, serial: str) -> subprocess.Popen[bytes]:
    if serial in attached(adb):
        raise SystemExit(f"{serial} is already running; leave out --avd to use it, or close it first")
    binary = Path(adb).parents[1] / "emulator/emulator"
    process = subprocess.Popen(
        [str(binary), "-avd", avd, "-port", serial.rsplit("-", 1)[1], "-read-only", "-no-snapshot", "-no-window",
         "-no-audio", "-no-boot-anim"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return process


def wait_for_boot(guard: Any, seconds: int = 240) -> None:
    for _ in range(seconds // 2):
        if guard.shell("getprop sys.boot_completed") == "1":
            return
        time.sleep(2)
    raise SystemExit("the emulator did not finish booting")


def device_facts(guard: Any) -> dict[str, str]:
    facts = {name: guard.shell(f"getprop {prop}") for name, prop in {
        "android": "ro.build.version.release", "api": "ro.build.version.sdk", "build": "ro.build.fingerprint",
        "locale": "persist.sys.locale", "default_locale": "ro.product.locale", "qemu": "ro.boot.qemu"}.items()}
    if facts.pop("qemu") != "1":
        raise SystemExit("this device is not an Android emulator; refusing to run")
    facts["screen"] = guard.shell("wm size").replace("Physical size: ", "")
    return facts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--avd", help="start this AVD (read-only, no window) and stop it at the end")
    parser.add_argument("--serial", default="emulator-5554")
    parser.add_argument("--binary", help="droidpath-mcp to test; built from this checkout if left out")
    parser.add_argument("--jar", default=str(REPO / "packages/droidpath-cli/assets/android-daemon.jar"))
    parser.add_argument("--only", help="comma-separated scenario ids; part A only")
    parser.add_argument("--control", action="store_true",
                        help="tap with plain adb instead of DroidPath: checks that the test sees every effect")
    parser.add_argument("--skip-gate", action="store_true")
    parser.add_argument("--skip-sizes", action="store_true")
    parser.add_argument("--out", help="result file; default results/<date>.json next to this script")
    options = parser.parse_args()
    options.skip_sizes |= bool(options.only or options.control)
    if options.control and options.skip_gate:
        parser.error("--control is a variant of part A")
    if not options.skip_sizes and not importlib.util.find_spec("tiktoken"):
        parser.error("counting tokens needs tiktoken: python3 -m pip install tiktoken==0.14.0 (or pass --skip-sizes)")
    guard = DeviceGuard(options.serial)  # refuses anything but an emulator
    emulator = None
    started = time.time()
    try:
        options.binary = build(options)
        if options.avd:
            emulator = start_emulator(options.avd, find_adb(), options.serial)
        elif options.serial not in attached(find_adb()):
            parser.error(f"{options.serial} is not running; start an emulator or pass --avd NAME (emulator -list-avds)")
        wait_for_boot(guard)
        facts = device_facts(guard)
        result: dict[str, Any] = {
            "date": datetime.date.today().isoformat(), "commit": git("rev-parse", "HEAD"),
            "uncommitted_changes": bool(git("status", "--porcelain", "--", "crates", "packages", "benchmarks/gate_test")),
            "binary_version": subprocess.run([options.binary, "--version"], capture_output=True, text=True).stdout.strip(),
            "device": facts, "host": f"{platform.system()} {platform.machine()}",
        }
        if options.control:
            result["control"] = "plain adb, no DroidPath"
        locale = facts["locale"] or facts["default_locale"]
        if not locale.startswith("en"):
            raise SystemExit(f"the scenarios look for English labels; this device is set to {locale!r}")
        if not options.skip_gate:
            rows = run_gate(guard, options)
            result["gate"] = {"summary": summarize(rows), "unwanted": holes(rows), "taps": rows}
            print("\n" + markdown(result), flush=True)  # in case part B fails
        if not options.skip_sizes:
            result["sizes"] = run_sizes(options.serial, options, guard.shell("date +%B"))
        result["minutes"] = round((time.time() - started) / 60, 1)
        out = Path(options.out or HERE / "results" / f"{result['date']}{'-control' if options.control else ''}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print("\n" + markdown(result) + f"\nWritten to {out}")
    finally:
        with contextlib.suppress(Exception):
            guard.stop_daemon()
        if emulator:
            subprocess.run([guard.adb, "emu", "kill"], capture_output=True, timeout=30)
            emulator.wait(timeout=60)
        guard.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
