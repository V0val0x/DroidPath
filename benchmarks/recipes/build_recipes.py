#!/usr/bin/env python3
"""Compile the recipes in recipes/verified from the tool-call traces in benchmarks/recipes/traces.

The traces are real: a model produced them in the paid pilot run described in docs/benchmark-estimate.md, and
AndroidWorld graded each of these episodes as passed. This script calls no model.

  python build_recipes.py                          # traces/*.jsonl -> recipes/verified/*.json
  python build_recipes.py --extract <run>/traces   # first copy the tool calls out of the pilot's episode files
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "packages" / "droidpath-sdk-python" / "src"))
from droidpath.recipes import Recipe, recipe_from_trace, text_contains  # noqa: E402

TRACES = HERE / "traces"
OUT = REPO / "recipes" / "verified"

# episode: file in the pilot run. drop: a slip and its repair, taken out by hand. checks: added by hand because
# the derived ones would not notice a wrong value. setting: the stored setting that has to be off, next to the switch.
SOURCES = {
    "wifi_off": {"episode": 49, "goal": "Turn Wi-Fi off", "setting": "wifi_on"},
    "bluetooth_off": {"episode": 37, "goal": "Turn Bluetooth off", "setting": "bluetooth_on"},
    "brightness_min": {"episode": 46, "goal": "Set the brightness to the minimum",
                       "checks": [text_contains("Brightness level | 0%")]},
    "timer_16m35s": {"episode": 10, "goal": "Enter a timer of 16 minutes 35 seconds without starting it",
                     "checks": [text_contains("00h 16m 35s")]},
    "stopwatch_start": {"episode": 7, "goal": "Start the stopwatch"},
    # The model tapped where the phone field had been before the keyboard opened, hit a key instead, typed the
    # number into the last name and then repaired it. The three calls are 7 (tap), 8 (type) and 9 (repair).
    "contact_add": {"episode": 14, "goal": "Create a contact with a first name, a last name and a phone number",
                    "parameters": {"first_name": "Mariam", "last_name": "Chen", "phone": "+18332445674"},
                    "drop": [7, 8, 9]},
}


def extract(episode: Path) -> list[dict]:
    """The tool calls of one harness episode, in the record format of `droidpath-mcp --trace`."""
    calls, results = [], {}
    for message in json.loads(episode.read_text(encoding="utf-8"))["messages"]:
        for block in message["content"] if isinstance(message["content"], list) else []:
            if block["type"] == "tool_use" and block["name"].startswith("android_"):
                calls.append(block)
            elif block["type"] == "tool_result":
                content = block["content"]
                if not isinstance(content, str):
                    content = "".join(part.get("text", "") for part in content)
                results[block["tool_use_id"]] = (content, bool(block.get("is_error")))
    events = []
    for seq, call in enumerate(calls, start=1):
        # A call without an answer did not run, so it is no evidence for anything.
        text, is_error = results.get(call["id"], ("no result recorded", True))
        events.append({"seq": seq, "tool": call["name"], "arguments": call["input"], "is_error": is_error,
                       "result_preview": text})
    return events


def build(name: str) -> Recipe:
    source = SOURCES[name]
    recipe = recipe_from_trace(TRACES / f"{name}.jsonl", name, source["goal"], source.get("parameters"),
                               source.get("checks", ()), derive=True, drop=source.get("drop", ()))
    recipe.metadata["trace_origin"] = "model run, see docs/recipes-benchmark.md"
    # A fixed id and date keep the output identical from run to run.
    payload = recipe.to_dict()
    if "setting" in source:
        payload["postconditions"][0]["setting"] = {"key": source["setting"], "expected": "off"}
    payload["macro"].update(id=f"recipe-verified-{name}", created_at="2026-12-23T00:00:00+00:00")
    return Recipe.from_dict(payload)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--extract", type=Path, help="traces directory of the pilot run")
    args = parser.parse_args()
    if args.extract:
        TRACES.mkdir(exist_ok=True)
        for name, source in SOURCES.items():
            events = extract(args.extract / f"episode_{source['episode']:03d}.json")
            lines = "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events)
            (TRACES / f"{name}.jsonl").write_text(lines, encoding="utf-8")
    for name in SOURCES:
        recipe = build(name)
        recipe.save(OUT / f"{name}.json")
        print(f"{name}: {len(recipe.macro.steps)} steps, {len(recipe.anchors)} anchored")
        for check in recipe.postconditions:
            print(f"  {check.kind}: {check.value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
