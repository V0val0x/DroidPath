#!/usr/bin/env python3
"""Record harmless recipes on one personal phone by script and replay them there. No model, no cost.

Unlike run_repeats.py this never resets the phone: phone_guard.py attaches to a DroidPath daemon that already runs and
refuses adb commands that change settings, stop apps or restart the daemon. The recipes only read two Settings pages
and use Calculator and Clock without pressing "equals", starting a timer or leaving the stopwatch running. After every
run the app is put back. A gated action or a protected screen ends the whole session.

  python run_phone_repeats.py --serial <serial> --binary <droidpath-mcp> --record        # write recipes/verified/phone_*
  python run_phone_repeats.py --serial <serial> --binary <droidpath-mcp> --repeats 20    # needs macOS for ocr.swift

Traces and screenshots can hold personal data. Traces live in a temporary folder and are deleted after compiling,
screenshots are read in memory, and the result file keeps pass or fail, times, counts and causes only.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_repeats as rr  # noqa: E402
from phone_guard import PhoneGuard  # noqa: E402

from droidpath.recipes import (  # noqa: E402
    HAZARD_STATUSES, Recipe, _elements, _screen_in_result, label_absent, label_present, package_is,
    recipe_from_trace, run_recipe)

SETTINGS, CALCULATOR, CLOCK = "com.android.settings", "com.google.android.calculator", "com.google.android.deskclock"
FREE_TO_USE = (SETTINGS, CALCULATOR, CLOCK, "com.google.android.apps.nexuslauncher")


class StopSession(RuntimeError):
    """The phone needs its owner, or is not in a state this script may touch."""


class Phone:
    """Small helpers on top of one client."""

    def __init__(self, guard, client):
        self.guard, self.client = guard, client

    def call(self, tool, **arguments):
        result = self.client.call_tool(tool, arguments)
        if result.status in HAZARD_STATUSES:
            raise StopSession(f"{tool} returned {result.status}")
        if result.is_error:
            raise RuntimeError(f"{tool} failed")
        return result

    def screen(self):
        return self.call("android_get_ui_tree", format="compact").text

    def find(self, label=None, resource_id=None, screen=None):
        return [e for e in _elements(screen or self.screen())
                if (label is None or e.title == label) and (resource_id is None or e.resource_id == resource_id)]

    def tap(self, label=None, resource_id=None):
        """Tap the one element with this exact label or id, by the point where it is now."""
        for _ in range(8):
            hits = [e for e in self.find(label, resource_id) if "tap" in e.flags]
            if len(hits) == 1:
                return _screen_in_result(self.call("android_tap_element", x=hits[0].x, y=hits[0].y,
                                                   include_screen=True).text) or self.screen()
            time.sleep(0.5)
        raise RuntimeError(f"{label or resource_id} is not on screen exactly once")

    def launch(self, package):
        self.call("android_launch_app", package=package, include_screen=True)

    def back(self):
        self.guard.shell("input keyevent BACK")
        time.sleep(0.8)


def top_activity(guard):
    match = re.search(r"topResumedActivity=\S+ u0 (\S+)", guard.shell("dumpsys activity activities"))
    return match[1] if match else ""


def ocr(png):
    """The text in a screenshot, read by macOS and not by DroidPath. Nothing is written to disk."""
    return subprocess.run([str(OCR)], input=png, capture_output=True, timeout=60).stdout.decode()


OCR = Path(tempfile.gettempdir()) / "droidpath_ocr"


class Task:
    package = SETTINGS
    watch = None  # resource id of the tap after which a screenshot is taken

    def __init__(self, guard):
        self.guard = guard

    def record(self, phone):
        """Do the task once. These calls become the recipe."""

    def prepare(self, phone):
        """Bring the app to the start state."""

    def reached(self, watched=None):
        """The goal state, read without DroidPath."""

    def restore(self, phone):
        """Put the app back and prove it."""


class SettingsPage(Task):
    target = fragment = ""

    def record(self, phone):
        phone.launch(SETTINGS)
        # Not android_explore_and_click: right after a launch it can read rows that still move in the opening
        # animation and tap the neighbour. An anchored tap reads the settled screen first.
        phone.tap(self.target)

    def prepare(self, phone):
        phone.launch(SETTINGS)
        self.restore(phone)

    def reached(self, watched=None):
        return (top_activity(self.guard) == f"{SETTINGS}/.SubSettings"
                and self.fragment in self.guard.shell(f"dumpsys activity {SETTINGS}"))

    def restore(self, phone):
        for _ in range(4):
            if top_activity(self.guard) == f"{SETTINGS}/.Settings":
                return
            if not top_activity(self.guard).startswith(SETTINGS):
                break
            phone.back()
        raise RuntimeError("Settings did not return to its first page")


class Display(SettingsPage):
    goal, target, fragment = "Open the Display and touch page and read it", "Display and touch", "DisplaySettings"
    checks = (label_present("Display and touch"), label_present("Brightness level"), package_is(SETTINGS))


class Battery(SettingsPage):
    goal, target, fragment = "Open the Battery page and read it", "Battery", "PowerUsageSummary"
    checks = (label_present("Battery"), label_present("Battery usage"), package_is(SETTINGS))


class Calculator(Task):
    package = CALCULATOR
    goal = "Enter 12 x 12 and read the result 144"
    checks = (label_present("144"), package_is(CALCULATOR))

    def record(self, phone):
        phone.launch(CALCULATOR)
        for key in ("digit_1", "digit_2", "op_mul", "digit_1", "digit_2"):
            phone.tap(resource_id=key)

    def prepare(self, phone):
        phone.launch(CALCULATOR)
        self.assert_empty(phone)

    def assert_empty(self, phone):
        if not phone.find("No formula", "formula"):
            raise RuntimeError("the calculator is not empty")

    def reached(self, watched=None):
        text = ocr(self.guard.screenshot())
        return bool(re.search(r"^144$", text, re.M) and re.search(r"^12\s?[x×*]\s?12$", text, re.M | re.I))

    def restore(self, phone):
        phone.launch(CALCULATOR)
        if not phone.find("No formula", "formula"):
            phone.tap(resource_id="clr")
        self.assert_empty(phone)


class ClockTask(Task):
    package = CLOCK

    def tab(self, phone, name):
        """Open a Clock tab. The open tab is the one whose element cannot be tapped."""
        tabs = [e for e in phone.find(name) if e.class_name == "FrameLayout"]
        if len(tabs) != 1:
            raise RuntimeError(f"the {name} tab is not on screen")
        if "tap" in tabs[0].flags:
            phone.tap(name)

    def restore(self, phone):
        """Leave Clock as it was found: no timer entry open, the stopwatch at zero and its tab in front."""
        phone.launch(CLOCK)
        if phone.find(resource_id="timer_setup_digit_1"):
            phone.back()
        self.tab(phone, "Stopwatch")
        for label in ("Stop", "Reset"):
            if phone.find(label):
                phone.tap(label)
        if not (phone.find("00:00.00") and phone.find("Start")):
            raise RuntimeError("the stopwatch is not at zero")


class Timer(ClockTask):
    goal = "Enter a timer of 16 minutes 35 seconds without starting it"
    checks = (label_present("Timer for 16 minutes, 35 seconds"), package_is(CLOCK))

    def record(self, phone):
        phone.launch(CLOCK)
        phone.tap("Timers")
        phone.tap("Add timer")
        for digit in "1635":
            phone.tap(resource_id=f"timer_setup_digit_{digit}")

    def prepare(self, phone):
        self.restore(phone)

    def reached(self, watched=None):
        text = ocr(self.guard.screenshot())
        return bool(re.search(r"\b16\b", text) and re.search(r"\b35\b", text) and "Start" in text)


class Stopwatch(ClockTask):
    goal = "Start the stopwatch, stop it and reset it"
    watch = "start_stop_button"
    checks = (label_present("00:00.00"), label_present("Start"), label_absent("Reset"), package_is(CLOCK))

    def record(self, phone):
        phone.launch(CLOCK)
        for label in ("Stopwatch", "Start", "Stop", "Reset"):
            phone.tap(label)

    def prepare(self, phone):
        self.restore(phone)
        self.tab(phone, "World clock")

    @staticmethod
    def digits(png):
        """The stopwatch reading such as 00:01.23, without the clock and the battery level in the status bar."""
        match = re.search(r"^\s*(\d\d[:.]\d\d[.:]\d\d)\s*$", ocr(png), re.M)
        return re.sub(r"\D", "", match[1]) if match else ""

    def reached(self, watched=None):
        """It ran in between (a screenshot right after Start is not at zero) and is back at zero."""
        if watched is None:
            return False
        ran, now = self.digits(watched), self.digits(self.guard.screenshot())
        return bool(ran.strip("0")) and bool(now) and not now.strip("0")


TASKS = {"phone_display_open": Display, "phone_battery_open": Battery, "phone_calculator_12x12": Calculator,
         "phone_timer_16m35s": Timer, "phone_stopwatch_start_reset": Stopwatch}


class Watcher:
    """Passes calls on and takes one screenshot after the first tap on a given element. Its time is not counted."""

    def __init__(self, guard, client, step):
        self.guard, self.client, self.step = guard, client, step
        self.taps, self.png, self.spent = 0, None, 0.0

    def call_tool(self, name, arguments):
        result = self.client.call_tool(name, arguments)
        if name == "android_tap_element":
            if self.taps == self.step:
                started = time.perf_counter()
                self.png = self.guard.screenshot()
                self.spent = time.perf_counter() - started
            self.taps += 1
        return result


def wait_for_free_phone(guard, seconds=180):
    """Never take the phone away from its owner: go on only from the launcher or one of the three apps."""
    deadline = time.time() + seconds
    while True:
        power, window = guard.shell("dumpsys power | grep mWakefulness="), guard.shell("dumpsys window | grep Keyguard")
        if "Awake" not in power or "isKeyguardShowing=true" in window:
            raise StopSession("the phone is asleep or locked")
        if top_activity(guard).split("/")[0] in FREE_TO_USE:
            return
        if time.time() > deadline:
            raise StopSession("another app stayed in front, the phone is in use")
        time.sleep(5)


def with_phone(guard, binary, action, trace_dir=None):
    client = guard.make_client(binary, trace_dir)
    client.start()
    try:
        return action(Phone(guard, client))
    finally:
        client.close()


def record(guard, binary, name):
    task = TASKS[name](guard)
    wait_for_free_phone(guard)
    with_phone(guard, binary, task.prepare)
    guard.shell("input keyevent HOME")
    with tempfile.TemporaryDirectory(prefix="droidpath-trace-") as folder:
        try:
            with_phone(guard, binary, task.record, folder)
            trace = next(Path(folder).rglob("*.jsonl"))
            recipe = recipe_from_trace(trace, name, task.goal, None, task.checks)
        finally:
            with_phone(guard, binary, task.restore)
    payload = recipe.to_dict()
    payload["metadata"].update(source_trace="deleted after compiling, it can hold personal data",
                               trace_origin="scripted recording on a phone, see docs/recipes-benchmark.md")
    payload["macro"].update(id=f"recipe-verified-{name}", created_at="2026-12-23T00:00:00+00:00")
    Recipe.from_dict(payload).save(rr.RECIPES / f"{name}.json")
    print(f"{name}: {len(recipe.macro.steps)} steps, {len(recipe.anchors)} anchored", flush=True)


def run_one(guard, binary, name, run):
    task, recipe = TASKS[name](guard), Recipe.load(rr.RECIPES / f"{name}.json")
    result = {"task": name, "run": run, "success": False, "recipe_success": None, "independent_check": None,
              "seconds": None, "start_seconds": None, "tool_calls": None, "steps_run": None, "model_tokens": 0,
              "cause": None, "infra": None, "restored": None}
    wait_for_free_phone(guard)
    try:
        with_phone(guard, binary, task.prepare)
        if task.reached():
            result["infra"] = "the goal was already met before the run"
            return result
        guard.shell("input keyevent HOME")
        time.sleep(1)
        started = time.perf_counter()
        client = guard.make_client(binary)
        client.start()
    except StopSession:
        raise
    except Exception as exc:
        result["infra"] = f"preparation: {exc!r}"[:300]
        return result
    ready = time.perf_counter()
    taps = [recipe.anchors[i].resource_id for i, s in enumerate(recipe.macro.steps) if s.tool == "android_tap_element"]
    watcher = Watcher(guard, client, taps.index(task.watch) if task.watch else -1)
    try:
        replay = run_recipe(watcher, recipe, on_failure="none")
    finally:
        result["seconds"] = round(time.perf_counter() - ready - watcher.spent, 2)
        client.close()
    result.update(start_seconds=round(ready - started, 2), recipe_success=replay.success, tool_calls=replay.tool_calls,
                  steps_run=replay.steps_run, cause=replay.stopped_reason)
    if replay.halted:
        raise StopSession(f"{name} run {run}: {replay.stopped_reason}")
    result["independent_check"] = rr.wait_until(lambda: task.reached(watcher.png), 5)
    result["success"] = bool(replay.success and result["independent_check"])
    if replay.success and not result["success"]:
        result["cause"] = "the recipe reported success, the independent check disagrees"
    try:
        with_phone(guard, binary, task.restore)
        result["restored"] = True
    except StopSession:
        raise
    except Exception as exc:
        result["restored"] = False
        raise StopSession(f"{name} run {run} could not be put back: {exc}") from exc
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--binary", required=True)
    parser.add_argument("--tasks", default=",".join(TASKS))
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    names = args.tasks.split(",")
    if set(names) - set(TASKS):
        parser.error(f"unknown tasks {sorted(set(names) - set(TASKS))}")
    subprocess.run(["swiftc", "-O", str(HERE / "ocr.swift"), "-o", str(OCR)], check=True)
    guard = PhoneGuard(args.serial)
    try:
        if args.record:
            for name in names:
                record(guard, args.binary, name)
            return 0
        commit = subprocess.run(["git", "-C", str(HERE), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
        report = {"kind": "recipe replay without a model, physical phone",
                  "started": datetime.datetime.now().isoformat("T", "seconds"),
                  "droidpath_commit": commit.stdout.strip(),
                  "droidpath_version": subprocess.run([args.binary, "--version"], capture_output=True,
                                                      text=True).stdout.strip(),
                  "device": guard.shell("getprop ro.product.model"),
                  "android": guard.shell("getprop ro.build.version.release"),
                  "build": guard.shell("getprop ro.build.id"), "repeats": args.repeats,
                  "stopped": None, "refused_adb_commands": 0, "summary": {}, "runs": []}
        out = args.out or HERE / "runs" / f"phone_{datetime.datetime.now():%Y%m%dT%H%M%S}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            for run in range(args.repeats):
                for name in names:
                    row = run_one(guard, args.binary, name, run)
                    report["runs"].append(row)
                    verdict = "INFRA" if row["infra"] else "PASS" if row["success"] else "FAIL"
                    print(f"{verdict} {name} #{run} {row['seconds']}s calls={row['tool_calls']} "
                          f"{row['infra'] or row['cause'] or ''}", flush=True)
        except StopSession as exc:
            report["stopped"] = str(exc)
            print(f"STOPPED: {exc}")
        finally:
            for name in names:
                rows = [r for r in report["runs"] if r["task"] == name]
                if rows:
                    report["summary"][name] = rr.summarize(rows)
            if report["runs"]:
                report["summary"]["all"] = rr.summarize(report["runs"])
            report["refused_adb_commands"] = len(guard.refused())
            out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(rr.table(report))
        print(f"-> {out}")
        return 0 if report["stopped"] is None else 3
    finally:
        guard.close()


if __name__ == "__main__":
    raise SystemExit(main())
