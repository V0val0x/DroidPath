#!/usr/bin/env python3
"""Dry run of the real run_eval.py pipeline with a scripted FAKE model instead of anthropic.Anthropic.

Everything except the model is real: AndroidWorld suite and checkers, DroidPathAgent, ToolLoop, DeviceGuard,
release_for_grading, the --max_usd guard, the three-failures stop, traces, meta.json, the checkpointer and
summarize.py. No API key is read and nothing is billed.

THIS IS NOT AN AGENT SCORE. The fake model is a handful of scripts written by us, selected by the goal text.
A pass shows that the tools, the UI text and the grading path work; it says nothing about how a model does.
meta.json of such a run carries "dry_run": true.

  python dry_run.py --scenario mixed             # 2 scripted passes, 3 scripts that fail on purpose
  python dry_run.py --scenario budget            # tiny --max_usd: the run must stop before the last episode
  python dry_run.py --scenario outage            # the "API" always fails: the run must stop after 3 episodes
  python dry_run.py --scenario mixed --tasks SystemWifiTurnOn --out runs/my_dry_run

Needs the emulator setup of README.md. The checks at the end make the exit code non-zero when the pipeline
did not behave as the scenario promises.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import types
from typing import Any, Callable, Iterator, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "common"))

MODEL = "claude-sonnet-5-5"  # must have a price in tool_loop.PRICES, otherwise --max_usd cannot work
FAKE_INPUT_TOKENS, FAKE_OUTPUT_TOKENS = 20_000, 500  # per model turn: 20k*$2/M + 0.5k*$10/M = $0.045

# -- reading the compact screen text: `x,y Class "label" #id [flags]` --------------------------------------
LINE = re.compile(r'^(?P<x>-?\d+),(?P<y>-?\d+) (?P<cls>\S+)(?: "(?P<label>[^"]*)")?(?: #(?P<id>\S+))?(?: \[(?P<flags>[^\]]*)\])?')


def parse(screen: str) -> list[dict]:
    rows = []
    for text in screen.replace("\u2011", "-").splitlines():
        match = LINE.match(text.strip())
        if match:
            row = match.groupdict()
            row["x"], row["y"] = int(row["x"]), int(row["y"])
            row["label"] = row["label"] or ""
            row["flags"] = (row["flags"] or "").split(",")
            rows.append(row)
    return rows


def find(screen: str, label: str = "", *, cls: str = "", rid: str = "", exact: bool = True) -> Optional[dict]:
    for row in parse(screen):
        text = row["label"].split(" | ")
        if label and not (label in text if exact else any(label.lower() in t.lower() for t in text)):
            continue
        if cls and cls not in row["cls"]:
            continue
        if rid and not (row["id"] or "").endswith(rid):
            continue
        return row
    return None


# -- the scripts: a generator yields tool calls and receives the screen text of each result --------------
Script = Iterator[tuple[str, dict]]


def tap(row: Optional[dict], what: str) -> tuple[str, dict]:
    if row is None:
        raise LookupError(f"not on screen: {what}")
    return "android_tap_element", {"x": row["x"], "y": row["y"]}


def tap_label(screen: str, label: str) -> Script:
    """Tap `label`. A transient overlay can hide the app for a moment: read the screen again (3 times at most)."""
    for _ in range(3):
        if find(screen, label):
            break
        screen = yield "android_wait_for", {"text": label, "timeout_ms": 5000}
    return (yield tap(find(screen, label), label))


def back_to(screen: str, label: str, package: str) -> Script:
    """Get `label` on screen. The launch result may lack the screen, and an app reopens on the screen it was
    left on: read again, press Back inside the app, relaunch from the launcher. At most 6 attempts."""
    for attempt in range(6):
        if find(screen, label):
            break
        if not screen.lstrip().startswith("app: ") and attempt < 3:  # no compact screen yet: wait for the label
            screen = yield "android_wait_for", {"text": label, "timeout_ms": 8000}
        elif "app: com.google.android.apps.nexuslauncher" in screen:
            screen = yield "android_launch_app", {"package": package}
        else:
            yield "android_keyevent", {"keycode": "BACK"}
            screen = yield "android_get_ui_tree", {}
    return screen


def switch_script(path: list[str], label: str, want_on: bool) -> Callable[[], Script]:
    def run() -> Script:
        screen = yield "android_launch_app", {"package": "com.android.settings"}
        screen = yield from back_to(screen, path[0], "com.android.settings")
        for step in path:
            screen = yield from tap_label(screen, step)
        rows = parse(screen)
        row = next((r for r in rows if label in r["label"].split(" | ")), None)
        switches = [r for r in rows if "Switch" in r["cls"]]
        if row is None or not switches:
            raise LookupError(f"no switch for {label}")
        node = min(switches, key=lambda r: abs(r["y"] - row["y"]))
        if ("on" in node["flags"]) != want_on:
            yield "android_tap_element", {"x": node["x"], "y": node["y"]}
    return run


def wifi(on: bool) -> Callable[[], Script]:
    return switch_script(["Network & internet", "Internet"], "Wi-Fi", on)


def bluetooth(on: bool) -> Callable[[], Script]:
    return switch_script(["Connected devices", "Connection preferences", "Bluetooth"], "Use Bluetooth", on)


def add_contact() -> Script:
    name, number = GOAL_PARAMS["name"], GOAL_PARAMS["number"]
    first, last = name.split(" ", 1)
    screen = yield "android_launch_app", {"package": "com.google.android.contacts"}
    screen = yield from back_to(screen, "Create contact", "com.google.android.contacts")
    for label in ("Skip", "Cancel", "No thanks"):  # first-run screens, only if they are there
        if find(screen, label):
            screen = yield from tap_label(screen, label)
    screen = yield from tap_label(screen, "Create contact")
    for hint, value in (("First name", first), ("Last name", last), ("Phone", number)):
        screen = yield from tap_label(screen, hint)
        screen = yield "android_type_text", {"text": value}
    yield from tap_label(screen, "Save")


def declares_done_without_acting() -> Script:
    yield from ()


def wrong_switch_then_done() -> Script:
    """Opens the right screen and then taps the wrong row, so the checker must say no."""
    screen = yield "android_launch_app", {"package": "com.android.settings"}
    screen = yield from back_to(screen, "Battery", "com.android.settings")
    yield from tap_label(screen, "Battery")


# Goal text of the AndroidWorld template -> script. Goals that match nothing get an infeasible verdict.
GOAL_PARAMS: dict[str, str] = {}
SCRIPTS: list[tuple[str, str, Callable[[], Script], str]] = [
    # regex on the goal, label, script factory, what the pipeline must show
    (r"^Turn wifi on\.$", "wifi_on", wifi(True), "pass"),
    (r"^Turn bluetooth off\.$", "bluetooth_off", bluetooth(False), "pass"),
    (r"^Create a new contact for (?P<name>.+)\. Their number is (?P<number>[\d+\- ()]+)\.$", "contact_add", add_contact, "pass"),
    (r"^Turn wifi off\.$", "wifi_off_without_acting", declares_done_without_acting, "fail"),
    (r"^Turn bluetooth on\.$", "bluetooth_on_wrong_tap", wrong_switch_then_done, "fail"),
]
TASKS = ["SystemWifiTurnOn", "SystemBluetoothTurnOff", "ContactsAddContact", "SystemWifiTurnOff", "SystemBluetoothTurnOn"]


def script_for(goal: str) -> Optional[tuple[str, Callable[[], Script], str]]:
    for pattern, label, factory, verdict in SCRIPTS:
        match = re.match(pattern, goal)
        if match:
            GOAL_PARAMS.clear()
            GOAL_PARAMS.update(match.groupdict())
            return label, factory, verdict
    return None


# -- the fake anthropic client ---------------------------------------------------------------------------
def last_screen(messages: list[dict]) -> str:
    """Text of the newest tool result, or of the first user message (which carries the first screen)."""
    content = messages[-1]["content"]
    for block in reversed(content if isinstance(content, list) else []):
        if block.get("type") == "tool_result":
            inner = block.get("content")
            text = inner if isinstance(inner, str) else "".join(b.get("text", "") for b in inner or [])
            try:  # actions answer with JSON whose "screen" is the settled screen
                return json.loads(text).get("screen") or text
            except (ValueError, AttributeError):
                return text
    return "\n".join(b.get("text", "") for b in content if isinstance(b, dict))


class FakeAnthropic:
    """Looks like anthropic.Anthropic() for ToolLoop: `.messages.create(**request)` returns a response.

    `scenario` "outage" makes every request raise, as a dead API would."""

    def __init__(self, scenario: str = "mixed") -> None:
        self.scenario, self.messages = scenario, self
        self.requests = 0
        self.log: list[str] = []
        self._goal: Optional[str] = None
        self._script: Optional[Script] = None

    def create(self, *, messages: list[dict], **_: Any) -> Any:
        self.requests += 1
        if self.scenario == "outage":
            raise ConnectionError("fake API outage")
        goal = re.match(r"Goal: (.*?)(?:\n\n|$)", messages[0]["content"][0]["text"], re.S).group(1)
        if len(messages) == 1:  # first request of an episode: start the script for this goal
            self._goal = goal
            found = script_for(goal)
            self.log.append(f"{goal} -> {found[0] if found else 'no script'}")
            self._script = found[1]() if found else None
            self._started = False
        call = self._next(last_screen(messages))
        return types.SimpleNamespace(
            content=[types.SimpleNamespace(type="tool_use", id=f"toolu_{self.requests}", name=call[0], input=call[1])],
            stop_reason="tool_use",
            usage=types.SimpleNamespace(input_tokens=FAKE_INPUT_TOKENS, output_tokens=FAKE_OUTPUT_TOKENS,
                                        cache_read_input_tokens=0, cache_creation_input_tokens=0))

    def _next(self, screen: str) -> tuple[str, dict]:
        if self._script is None:
            return "task_complete", {"status": "infeasible"}
        try:
            if not self._started:
                self._started = True
                return next(self._script)
            return self._script.send(screen)
        except StopIteration:
            return "task_complete", {"status": "complete"}
        except LookupError as exc:  # a script that cannot find its target gives up, like a model would
            self.log.append(f"script gave up: {exc}")
            return "task_complete", {"status": "infeasible"}


# -- scenarios and checks --------------------------------------------------------------------------------
def load(run_dir: str) -> list[dict]:
    from android_world import checkpointer as checkpointer_lib

    return checkpointer_lib.IncrementalCheckpointer(run_dir).load()


def check(scenario: str, run_dir: str, rc: Any, tasks: list[str]) -> list[str]:
    """Returns the list of broken promises; empty means the pipeline behaved."""
    problems: list[str] = []
    episodes = load(run_dir) if os.path.isdir(run_dir) else []
    traces = sorted(os.listdir(os.path.join(run_dir, "traces"))) if os.path.isdir(os.path.join(run_dir, "traces")) else []
    meta_path = os.path.join(run_dir, "meta.json")
    meta = json.load(open(meta_path, encoding="utf-8")) if os.path.exists(meta_path) else {}
    if not meta.get("dry_run"):
        problems.append("meta.json is missing dry_run: true")
    if scenario == "mixed":
        want = dict(zip(TASKS, (s[3] for s in SCRIPTS)))
        got = {e["task_template"]: bool(e.get("is_successful") in (1.0, True)) for e in episodes}
        for name in tasks:
            if name not in got:
                problems.append(f"{name}: no episode recorded")
            elif got[name] != (want[name] == "pass"):
                problems.append(f"{name}: expected {want[name]}, grading said {got[name]}")
        if len(traces) != len(tasks):
            problems.append(f"{len(traces)} traces for {len(tasks)} episodes")
        if rc not in (0, None):
            problems.append(f"exit code {rc}")
    elif scenario == "budget":
        if "budget reached" not in str(rc):
            problems.append(f"the run was not stopped by the budget guard (exit: {rc!r})")
        if not 0 < len(episodes) < len(tasks):
            problems.append(f"{len(episodes)} episodes recorded for {len(tasks)} tasks")
    elif scenario == "outage":
        if "three episodes in a row" not in str(rc):
            problems.append(f"the run was not stopped by the three-failures guard (exit: {rc!r})")
    return problems


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scenario", choices=["mixed", "budget", "outage"], default="mixed")
    parser.add_argument("--tasks", default=",".join(TASKS))
    parser.add_argument("--out", default=None, help="run directory; default runs/dry_<scenario>")
    parser.add_argument("--max_usd", type=float, default=None, help="default: 5 (0.1 in the budget scenario)")
    args, rest = parser.parse_known_args(argv)
    tasks = args.tasks.split(",")
    out = args.out or os.path.join(HERE, "runs", f"dry_{args.scenario}")
    if os.path.exists(out) and os.listdir(out):
        parser.error(f"{out} is not empty; pick another --out")
    max_usd = args.max_usd if args.max_usd is not None else 0.1 if args.scenario == "budget" else 5.0
    fake = FakeAnthropic(args.scenario)
    sys.path.insert(0, HERE)
    import run_eval

    run_argv = ["--agent", "droidpath", "--model", MODEL, "--tasks", ",".join(tasks), "--checkpoint_dir", out,
                "--max_usd", str(max_usd), *rest]
    rc: Any
    try:
        rc = run_eval.main(run_argv, client_factory=lambda: fake,
                           meta_extra={"dry_run": True, "dry_run_scenario": args.scenario,
                                       "note": "scripted fake model, not an agent score"})
    except SystemExit as stop:
        rc = stop.code
    print(f"run_eval exit: {rc!r}; fake model requests: {fake.requests}")
    for line in fake.log:
        print("  fake:", line)
    problems = check(args.scenario, out, rc, tasks)
    for problem in problems:
        print("DRY RUN CHECK FAILED:", problem)
    if not problems:
        print("DRY RUN CHECK ok: the pipeline behaved as the scenario promises (this is not an agent score)")
    print(f"Summarise with: python summarize.py {out}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
