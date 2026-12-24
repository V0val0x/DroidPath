#!/usr/bin/env python3
"""Replay the six verified recipes on a changed emulator, with repair by a small local model.

Every run is reset and judged as in benchmarks/recipes/run_repeats.py: the state is set over adb, the goal is proved
not to be met, and after the run a second check over adb reads the result. Emulators only. No cloud model, no cost.

  python run_repair.py --binary <droidpath-mcp> --daemon_jar <jar> --condition german --model qwen3:8b --repeats 10

Conditions (one change each):
  german       the app under test in German (per-app language); recipe unchanged
  larger_font  font scale 1.3; recipe unchanged
  renamed      phone unchanged, English; the labels recorded in the recipe are replaced by other words (RENAMED). A
               made-up stand-in for an app that renamed its buttons. The final checks stay as they are.
Without --model the recipes run as they are, as a control.
"""
from __future__ import annotations

import argparse
import datetime
import json
import statistics
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "benchmarks" / "recipes"))
from run_repeats import RECIPES, TASKS, DeviceGuard, wait_until, wilson  # noqa: E402  (sets the SDK path)

from droidpath.recipes import Recipe, run_recipe  # noqa: E402
from droidpath.repair import DEFAULT_BASE_URL, LocalModel, ModelRepair, save_proposal  # noqa: E402

# Written before the first run with a model and not tuned afterwards. step -> new recorded label
# (or row, or target).
RENAMED = {
    "wifi_off": {1: "Connections", 2: "Wi-Fi settings", 3: "Use WLAN"},
    "bluetooth_off": {1: "Paired devices", 2: "More connection settings", 3: "Bluetooth settings",
                      4: "Bluetooth on/off"},
    "brightness_min": {1: "Screen settings", 2: "Screen brightness"},
    "timer_16m35s": {1: "Countdown"},
    "stopwatch_start": {1: "Chronometer", 2: "Begin"},
    "contact_add": {1: "Add person", 2: "Given name", 4: "Surname", 6: "Phone number", 8: "Done"},
}


def renamed(recipe):
    steps, anchors = list(recipe.macro.steps), dict(recipe.anchors)
    for index, word in RENAMED[recipe.name].items():
        if index in anchors:
            anchors[index] = replace(anchors[index], **{"label" if anchors[index].label else "row": word})
        else:
            steps[index] = replace(steps[index], arguments={**steps[index].arguments, "target": word})
    return replace(recipe, anchors=anchors, macro=replace(recipe.macro, steps=tuple(steps))).validate()


def run_one(guard, args, name, run):
    task, recipe = TASKS[name](guard), Recipe.load(RECIPES / f"{name}.json")
    if args.condition == "renamed":
        recipe = renamed(recipe)
    values = task.values(run)
    record = {"task": name, "run": run, "infra": None}
    guard.shell(f"am force-stop {task.package}; input keyevent HOME")
    task.reset()
    if not wait_until(lambda: not task.reached(values)):
        return {**record, "infra": "the reset did not take effect"}
    if args.condition == "german":  # set again each time: clearing the clock's data may drop it
        guard.shell(f"cmd locale set-app-locales {task.package} --locales de-DE")
        if "de" not in guard.shell(f"cmd locale get-app-locales {task.package}"):
            return {**record, "infra": "the app language was not set"}
    time.sleep(1)
    repair = ModelRepair(LocalModel(args.model, args.url)) if args.model else None
    try:
        client = guard.make_client(args.binary, args.daemon_jar)
        client.start()
    except Exception as exc:
        return {**record, "infra": f"client start: {exc!r}"[:400]}
    began = time.perf_counter()
    try:
        result = run_recipe(client, recipe, values, on_failure="home", repair=repair)
    finally:
        seconds = round(time.perf_counter() - began, 2)
        client.close()
        guard.stop_daemon()
    record.update(recipe_success=result.success, goal_over_adb=wait_until(lambda: task.reached(values), 5),
                  halted=result.halted, failed_step=result.failed_step, cause=result.stopped_reason, seconds=seconds,
                  tool_calls=result.tool_calls, repaired_steps=list(result.repaired_steps),
                  repairs=repair.attempts if repair else [],
                  chosen={e["index"]: e["note"] for e in result.audit if e["phase"] == "repair"})
    if result.repaired_recipe is not None and args.proposals and args.condition != "renamed":
        args.proposals.mkdir(parents=True, exist_ok=True)
        copy = args.proposals / f"{name}.json"  # never next to the shipped recipes
        copy.write_bytes((RECIPES / f"{name}.json").read_bytes())
        record["proposal"] = save_proposal(copy, result.repaired_recipe, repair).name
    return record


def summarize(records):
    done = [r for r in records if not r["infra"]]
    good = sum(r["recipe_success"] and r["goal_over_adb"] for r in done)
    attempts = [a for r in done for a in r["repairs"]]
    outcomes = {o: sum(a["outcome"] == o for a in attempts) for o in sorted({a["outcome"] for a in attempts})}
    asked = [a["seconds"] for a in attempts if a["reply"] is not None]
    low, high = wilson(good, len(done))
    return {
        "runs": len(done), "infra_faults": len(records) - len(done), "passed": good,
        "wilson_low": round(low, 3), "wilson_high": round(high, 3),
        "goal_over_adb": sum(r["goal_over_adb"] for r in done),
        "false_success": sum(r["recipe_success"] and not r["goal_over_adb"] for r in done),
        "stopped_by_gate": sum(r["halted"] for r in done), "repair_questions": len(attempts), "outcomes": outcomes,
        "median_repair_seconds": round(statistics.median(asked), 2) if asked else None,
        "max_repair_seconds": max(asked) if asked else None,
        "median_run_seconds": round(statistics.median(r["seconds"] for r in done), 1) if done else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--condition", choices=("german", "larger_font", "renamed"), required=True)
    parser.add_argument("--model", help="local model; leave out for the control without repair")
    parser.add_argument("--url", default=DEFAULT_BASE_URL)
    parser.add_argument("--tasks", default=",".join(TASKS))
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--serial", default="emulator-5554")
    parser.add_argument("--binary", default=str(REPO / "target" / "release" / "droidpath-mcp"))
    parser.add_argument("--daemon_jar", default=str(REPO / "android-daemon" / "build" / "dist" / "android-daemon.jar"))
    parser.add_argument("--proposals", type=Path, help="directory for the proposed recipes")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    names = args.tasks.split(",")
    if set(names) - set(TASKS):
        parser.error(f"unknown tasks {sorted(set(names) - set(TASKS))}")

    guard = DeviceGuard(args.serial)
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    report = {
        "kind": "recipe replay with repair by a local model", "condition": args.condition, "model": args.model,
        "started": datetime.datetime.now().isoformat("T", "seconds"), "droidpath_commit": commit.stdout.strip(),
        "device": guard.shell("getprop ro.build.fingerprint"), "repeats": args.repeats, "summary": {}, "runs": [],
    }
    if args.condition == "renamed":
        report["renamed"] = RENAMED
    packages = sorted({TASKS[name].package for name in names})
    old_font = guard.shell("settings get system font_scale")
    old_locales = {p: guard.shell(f"cmd locale get-app-locales {p}") for p in packages}
    report["before"] = {"font_scale": old_font, "app_locales": old_locales}
    try:
        if args.condition == "larger_font":
            guard.shell("settings put system font_scale 1.3")
            time.sleep(3)
        for run in range(args.repeats):
            for name in names:
                try:
                    record = run_one(guard, args, name, run)
                except Exception as exc:  # kept as a fault with its cause, the other runs go on
                    record = {"task": name, "run": run, "infra": repr(exc)[:400]}
                report["runs"].append(record)
                print(name, run, record["infra"] or (
                    f"recipe={record['recipe_success']} adb={record['goal_over_adb']} {record['seconds']}s "
                    f"{[(a['step'], a['outcome'], a['note'], a['seconds']) for a in record['repairs']]} "
                    f"{record['cause'] or ''}"), flush=True)
                args.out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    finally:
        for package in packages:
            guard.shell(f"am force-stop {package}; cmd locale set-app-locales {package} --locales en-US")
        if args.condition == "larger_font":
            guard.shell(f"settings put system font_scale {old_font if old_font != 'null' else '1.0'}")
        guard.stop_daemon()
        guard.close()
    for name in names:
        report["summary"][name] = summarize([r for r in report["runs"] if r["task"] == name])
    report["summary"]["all"] = summarize(report["runs"])
    args.out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
