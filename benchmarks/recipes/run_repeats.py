#!/usr/bin/env python3
"""Replay the verified recipes many times on one emulator and check every result from outside. No model, no cost.

Before each run the script resets the state over adb and proves that the goal is NOT already met. After the run it
closes DroidPath and reads the result over adb. A run counts as a success only when the recipe reports success and
that second check agrees. Emulators only: device_guard.py refuses every other serial.

  python run_repeats.py --binary <droidpath-mcp>                 # 6 tasks x 20 runs, plus the variants
  python run_repeats.py --tasks wifi_off --repeats 3 --no-variants
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import re
import statistics
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "benchmarks" / "common"))
sys.path.insert(0, str(REPO / "packages" / "droidpath-sdk-python" / "src"))
from device_guard import DeviceGuard  # noqa: E402

from droidpath.recipes import Recipe, run_recipe  # noqa: E402

RECIPES = REPO / "recipes" / "verified"
CLOCK = "com.google.android.deskclock"
SETTINGS = "com.android.settings"
CONTACTS = "com.google.android.contacts"
PEOPLE = [("Ada", "Miller"), ("Boris", "Klein"), ("Carla", "Jensen"), ("Deniz", "Aydin"), ("Emil", "Novak")]


def wait_until(check, seconds=15.0):
    deadline = time.time() + seconds
    while True:
        if check():
            return True
        if time.time() > deadline:
            return False
        time.sleep(0.5)


class Task:
    package = SETTINGS

    def __init__(self, guard):
        self.sh = guard.shell

    def values(self, run):
        return {}

    def reset(self):
        raise NotImplementedError

    def reached(self, values):
        """The goal state, read over adb while DroidPath is not running."""
        raise NotImplementedError


class Wifi(Task):
    def reset(self):
        self.sh("svc wifi enable")

    def reached(self, values):
        return self.sh("settings get global wifi_on") == "0" and "disabled" in self.sh("cmd wifi status")


class Bluetooth(Task):
    def reset(self):
        self.sh("svc bluetooth enable")

    def reached(self, values):
        return self.sh("settings get global bluetooth_on") == "0"


class Brightness(Task):
    def reset(self):
        self.sh("settings put system screen_brightness_mode 0; settings put system screen_brightness 128")

    def reached(self, values):
        return self.sh("settings get system screen_brightness") in ("0", "1")


class Timer(Task):
    package = CLOCK

    def reset(self):
        self.sh(f"pm clear {CLOCK}")

    def reached(self, values):
        dump = self.sh("uiautomator dump /data/local/tmp/recipes.xml >/dev/null 2>&1; "
                       "cat /data/local/tmp/recipes.xml; rm -f /data/local/tmp/recipes.xml")
        return "00h 16m 35s" in dump


class Stopwatch(Task):
    package = CLOCK

    def reset(self):
        self.sh(f"pm clear {CLOCK}")

    def reached(self, values):
        # The clock keeps its state in its own preferences; 1 is "running".
        return bool(re.search(r'name="sw_state" value="1"', self.sh(
            f"su 0 cat /data/user_de/0/{CLOCK}/shared_prefs/{CLOCK}_preferences.xml 2>/dev/null")))


class Contact(Task):
    package = CONTACTS

    def values(self, run):
        first, last = PEOPLE[run % len(PEOPLE)]
        return {"first_name": first, "last_name": last, "phone": f"+1555010{run:04d}"}

    def reset(self):
        self.sh("content delete --uri content://com.android.contacts/raw_contacts")

    def reached(self, values):
        rows = self.sh("content query --uri content://com.android.contacts/data/phones "
                       "--projection display_name:data1").splitlines()
        for row in rows:
            match = re.search(r"display_name=(.*), data1=(.*)$", row)
            if match and match[1] == f"{values['first_name']} {values['last_name']}":
                return re.sub(r"\D", "", match[2]) == re.sub(r"\D", "", values["phone"])
        return False


TASKS = {"wifi_off": Wifi, "bluetooth_off": Bluetooth, "brightness_min": Brightness, "timer_16m35s": Timer,
         "stopwatch_start": Stopwatch, "contact_add": Contact}


def variants(guard):
    """name -> (task, set up, tear down, expected to pass). One change to the phone or the recipe each."""
    locale = f"cmd locale set-app-locales {SETTINGS} --locales"
    return {
        "larger_font": ("wifi_off", lambda: guard.shell("settings put system font_scale 1.3"),
                        lambda: guard.shell("settings put system font_scale 1.0"), True),
        "german_settings": ("wifi_off", lambda: guard.shell(f"{locale} de-DE"),
                            lambda: guard.shell(f"{locale} en-US"), False),
        "already_off": ("wifi_off", None, None, True),
        "wrong_check": ("wifi_off", None, None, False),
    }


def run_one(guard, args, name, run, variant=None):
    task, recipe = TASKS[name](guard), Recipe.load(RECIPES / f"{name}.json")
    values = task.values(run)
    record = {"task": name, "variant": variant, "run": run, "success": False, "recipe_success": None,
              "independent_check": None, "seconds": None, "start_seconds": None, "tool_calls": None,
              "model_tokens": 0, "cause": None, "infra": None}
    if variant == "wrong_check":  # a check that cannot hold must fail the run, although every step works
        recipe = replace(recipe, postconditions=(replace(recipe.postconditions[0], value="Wi-Fi=on"),))
    guard.shell(f"am force-stop {task.package}; input keyevent HOME")
    task.reset()
    if variant == "already_off":
        guard.shell("svc wifi disable")
        ready = wait_until(lambda: task.reached(values))
    else:
        ready = wait_until(lambda: not task.reached(values))
    if not ready:
        record["infra"] = "the reset did not take effect"
        return record
    time.sleep(1)
    started = time.perf_counter()
    try:
        client = guard.make_client(args.binary, args.daemon_jar)
        client.start()
    except Exception as exc:
        record["infra"] = f"client start: {exc!r}"[:400]
        return record
    ready_at = time.perf_counter()
    try:
        result = run_recipe(client, recipe, values, on_failure="home")
    finally:
        record["seconds"] = round(time.perf_counter() - ready_at, 2)
        client.close()
        guard.stop_daemon()
    record.update(start_seconds=round(ready_at - started, 2), recipe_success=result.success,
                  tool_calls=result.tool_calls, cause=result.stopped_reason, failed_step=result.failed_step,
                  hint=result.hint, cleanup=result.cleanup, slowest_call_seconds=result.slowest_call_seconds,
                  skipped=[entry["skipped"] for entry in result.audit if entry.get("skipped")])
    record["independent_check"] = wait_until(lambda: task.reached(values), 5)
    record["success"] = bool(result.success and record["independent_check"])
    if result.success and not record["independent_check"]:
        record["cause"] = "the recipe reported success, the check over adb disagrees"
    if not record["success"]:
        record["audit"] = list(result.audit)
    return record


def wilson(passed, total, z=1.96):
    if not total:
        return (0.0, 1.0)
    rate, scale = passed / total, 1 + z * z / total
    half = z * math.sqrt(rate * (1 - rate) / total + z * z / (4 * total * total)) / scale
    middle = (rate + z * z / (2 * total)) / scale
    return (max(0.0, middle - half), min(1.0, middle + half))


def p95(values):
    """Nearest rank: the smallest value that at least 95% of the runs do not exceed."""
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def summarize(records):
    """Time is taken over all runs, failed ones included. Infrastructure faults are counted, never hidden."""
    done = [r for r in records if not r["infra"]]
    passed = sum(r["success"] for r in done)
    low, high = wilson(passed, len(done))
    row = {"runs": len(done), "passed": passed, "wilson_low": round(low, 3), "wilson_high": round(high, 3),
           "infra_faults": len(records) - len(done), "model_tokens": sum(r["model_tokens"] for r in done),
           "false_success": sum(bool(r["recipe_success"] and not r["independent_check"]) for r in done)}
    if done:
        seconds, starts = [r["seconds"] for r in done], [r["start_seconds"] for r in done]
        row.update(median_seconds=round(statistics.median(seconds), 1), p95_seconds=round(p95(seconds), 1),
                   median_start_seconds=round(statistics.median(starts), 1),
                   median_tool_calls=statistics.median(r["tool_calls"] for r in done))
    return row


def table(report):
    lines = ["| Task | Passed | 95% interval | Median | p95 | Tool calls | Model tokens |",
             "|---|---|---|---|---|---|---|"]
    for name, row in report["summary"].items():
        lines.append(f"| {name} | {row['passed']} of {row['runs']} | {row['wilson_low']:.0%} to {row['wilson_high']:.0%} "
                     f"| {row['median_seconds']} s | {row['p95_seconds']} s | {row['median_tool_calls']:g} "
                     f"| {row['model_tokens']} |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tasks", default=",".join(TASKS))
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--variant_repeats", type=int, default=5)
    parser.add_argument("--no-variants", action="store_true")
    parser.add_argument("--serial", default="emulator-5554")
    parser.add_argument("--binary", default=str(REPO / "target" / "release" / "droidpath-mcp"))
    parser.add_argument("--daemon_jar", default=str(REPO / "android-daemon" / "build" / "dist" / "android-daemon.jar"))
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    names = args.tasks.split(",")
    if set(names) - set(TASKS):
        parser.error(f"unknown tasks {sorted(set(names) - set(TASKS))}")

    guard = DeviceGuard(args.serial)
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    report = {
        "kind": "recipe replay without a model", "started": datetime.datetime.now().isoformat("T", "seconds"),
        "droidpath_commit": commit.stdout.strip(), "device": guard.shell("getprop ro.build.fingerprint"),
        "droidpath_version": subprocess.run([args.binary, "--version"], capture_output=True, text=True).stdout.strip(),
        "repeats": args.repeats, "summary": {}, "variants": {}, "runs": [],
    }
    out = args.out or HERE / "runs" / f"repeats_{datetime.datetime.now():%Y%m%dT%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)

    def go(name, run, variant=None):
        try:
            record = run_one(guard, args, name, run, variant)
        except Exception as exc:  # kept as a fault with its cause, the other runs go on
            record = {"task": name, "variant": variant, "run": run, "success": False, "infra": repr(exc)[:400]}
        report["runs"].append(record)
        verdict = "INFRA" if record["infra"] else "PASS" if record["success"] else "FAIL"
        print(f"{verdict} {variant or name} #{run} {record.get('seconds')}s calls={record.get('tool_calls')} "
              f"{record['infra'] or record.get('cause') or ''}", flush=True)
        out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        return record

    try:
        # Round robin, so that a slow phase of the emulator hits every task and not only one.
        for run in range(args.repeats):
            for name in names:
                go(name, run)
        for name in names:
            report["summary"][name] = summarize([r for r in report["runs"] if r["task"] == name])
        report["summary"]["all"] = summarize(report["runs"])
        if not args.no_variants:
            for variant, (name, set_up, tear_down, expected) in variants(guard).items():
                if set_up:
                    set_up()
                    time.sleep(3)
                try:
                    records = [go(name, run, variant) for run in range(args.variant_repeats)]
                finally:
                    if tear_down:
                        tear_down()
                row = summarize(records)
                row["expected"] = "pass" if expected else "fail"
                row["causes"] = sorted({r["cause"] for r in records if r.get("cause")})
                report["variants"][variant] = row
    finally:
        out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        guard.stop_daemon()
        guard.close()
    print(table(report))
    for variant, row in report["variants"].items():
        print(f"{variant}: {row['passed']} of {row['runs']} passed, expected to {row['expected']} {row['causes']}")
    print(f"-> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
