#!/usr/bin/env python3
"""Scripted runs of real AndroidWorld tasks through DroidPath tools, graded by AndroidWorld. No model, no cost.

This is NOT an agent score. A policy here knows the task in advance; it shows whether DroidPath's tools and
UI tree are able to finish a task at all, and it catches harness faults before anyone pays for a model run.

  python oracle_run.py                         # every scripted task once, seed 30
  python oracle_run.py --tasks ClockTimerEntry --repeats 3
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
import time
import traceback

os.environ.setdefault("GRPC_ENABLE_FORK_SUPPORT", "false")  # adb children crash now and then on macOS otherwise
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "benchmarks", "common"))
from device_guard import DeviceGuard  # noqa: E402


class StepFailed(RuntimeError):
    pass


class Phone:
    """Small helper layer. Every action and observation goes through a DroidPath MCP tool."""

    def __init__(self, client):
        self.c, self.calls = client, []

    def call(self, name, **args):
        started = time.perf_counter()
        result = self.c.call_tool(name, args)
        self.calls.append({"tool": name, "args": args, "status": result.status, "is_error": result.is_error,
                           "ms": round((time.perf_counter() - started) * 1000, 1), "text": result.text[:300]})
        return result

    def nodes(self):
        data = json.loads(self.call("android_get_ui_tree").text)
        return data["nodes"] if isinstance(data, dict) else data

    def find(self, timeout=6.0, **want):
        """First node whose fields match; a callable value is a predicate."""
        deadline = time.time() + timeout
        while True:
            for node in self.nodes():
                if all(v(node.get(k) or "") if callable(v) else (node.get(k) or "") == v for k, v in want.items()):
                    return node
            if time.time() > deadline:
                return None
            time.sleep(0.5)

    # Actions return when the screen is quiet, so there is no fixed pause after them.
    def tap(self, timeout=6.0, confirmed=False, settle=0.0, **want):
        node = self.find(timeout, **want)
        if node is None:
            raise StepFailed(f"not on screen: { {k: getattr(v, '__name__', v) for k, v in want.items()} }")
        self.tap_xy(node["center_x"], node["center_y"], confirmed, settle)
        return node

    def tap_xy(self, x, y, confirmed=False, settle=0.0):
        args = {"x": x, "y": y, **({"confirmed": True} if confirmed else {})}
        result = self.call("android_tap_element", **args)
        if result.is_error or result.status in ("requires_confirmation", "secure_screen_active"):
            raise StepFailed(f"tap {x},{y}: {result.status} {result.text[:160]}")
        time.sleep(settle)

    def type(self, text, enter=False):
        result = self.call("android_type_text", text=text, **({"press_enter": True} if enter else {}))
        if result.is_error or result.status == "requires_confirmation":
            raise StepFailed(f"type: {result.text[:160]}")

    def key(self, code):
        self.call("android_keyevent", keycode=code)

    def launch(self, package):
        result = self.call("android_launch_app", package=package, include_screen=True)
        if result.is_error:
            raise StepFailed(f"launch {package}: {result.text[:160]}")

    def dismiss(self, *labels, rounds=3):
        """Close first-run dialogs when they are there."""
        for _ in range(rounds):
            node = next((n for n in self.nodes() if (n.get("text") or n.get("content_desc")) in labels), None)
            if node is None:
                return
            self.tap_xy(node["center_x"], node["center_y"], confirmed=True)


def ends(suffix):
    return lambda value: value.endswith(suffix)


def has(part):
    return lambda value: part.lower() in value.lower()


# -- policies: one function per task template -----------------------------------------------------------
def open_settings(p, *path):
    p.launch("com.android.settings")
    for label in path:
        p.tap(text=label)


def switch_state(p, label):
    """The switch in the row called `label`; DroidPath omits `checked` when it is false."""
    nodes = p.nodes()
    row = next((n for n in nodes if n["text"] == label), None)
    switches = [n for n in nodes if "Switch" in n["class"]]
    if row is None or not switches:
        return None
    return min(switches, key=lambda n: abs(n["center_y"] - row["center_y"]))


def switch_to(p, label, on):
    """Flip the switch unless it already has the wanted state, then wait until the tree shows that state."""
    if p.find(text=label) is None:
        raise StepFailed(f"no row {label}")
    node = switch_state(p, label)
    if node is None:
        raise StepFailed("no switch in the tree")
    if bool(node.get("checked")) != on:
        p.tap_xy(node["center_x"], node["center_y"])
    for _ in range(12):
        node = switch_state(p, label)
        if node is not None and bool(node.get("checked")) == on:
            time.sleep(1)
            return
        time.sleep(0.5)
    raise StepFailed(f"switch {label} did not reach {on}")


def wifi(on):
    def run(p, t):
        open_settings(p, "Network & internet", "Internet")
        switch_to(p, "Wi-Fi", on)
    return run


def bluetooth(on):
    def run(p, t):
        open_settings(p, "Connected devices", "Connection preferences", "Bluetooth")
        switch_to(p, "Use Bluetooth", on)
    return run


CLICK_OK = ("explored_and_clicked", "arrived_via_graph")


def require_clicked(found, label):
    """Fail the step unless a tap was really sent.

    `not_tapped` (nothing was sent: the element is not clickable or the target was already on screen) is not a
    success, and neither is any other status outside CLICK_OK.
    """
    if found.status not in CLICK_OK:
        reason = ""
        if found.status == "not_tapped":
            reason = f" ({getattr(found, 'data', {}).get('reason', 'no tap was sent')})"
        raise StepFailed(f"{label}: {found.status}{reason}")


def brightness(fraction):
    def run(p, t):
        open_settings(p)
        found = p.call("android_explore_and_click", target="Display")  # below the fold: needs scrolling
        require_clicked(found, "Display")
        p.tap(text="Brightness level")
        time.sleep(1)
        result = p.call("android_set_slider", resource_id="com.android.systemui:id/slider", fraction=fraction)
        if result.is_error:
            raise StepFailed(result.text[:160])
        time.sleep(1)
    return run


def stopwatch(running):
    def run(p, t):
        p.launch("com.google.android.deskclock")
        p.tap(content_desc="Stopwatch")
        if running:
            p.tap(content_desc="Start")
    return run


def timer(p, t):
    p.launch("com.google.android.deskclock")
    p.tap(content_desc="Timer")
    digits = "{hours:02d}{minutes:02d}{seconds:02d}".format(**t.params).lstrip("0")
    for digit in digits:
        p.tap(resource_id=f"com.google.android.deskclock:id/timer_setup_digit_{digit}", settle=0.25)


def contact_fields(p, first, last, phone):
    p.launch("com.google.android.contacts")
    p.dismiss("Skip", "Cancel", "No thanks", "Don’t allow")
    p.tap(content_desc="Create contact")
    for hint, value in (("First name", first), ("Last name", last), ("Phone", phone)):
        p.tap(text=hint)
        p.type(value)


def contact_add(p, t):
    first, last = t.params["name"].split(" ", 1)
    contact_fields(p, first, last, t.params["number"])
    p.tap(text="Save")
    time.sleep(1.5)


def contact_draft(p, t):
    contact_fields(p, t.params["first"], t.params["last"], t.params["phone"])
    p.tap(content_desc="Mobile Phone")
    p.tap(text=t.params["phone_label"])


def markor_name(p, name):
    stem, ext = os.path.splitext(name)
    for suffix, value in (("new_file_dialog__name", stem), ("new_file_dialog__ext", ext)):
        field = p.find(resource_id=ends(suffix))
        if field and field["text"] != value:
            p.tap_xy(field["center_x"], field["center_y"])
            p.type(value)


def markor_note(p, t):
    p.launch("net.gsantner.markor")
    p.tap(content_desc=has("create a new file"))
    markor_name(p, t.params["file_name"])
    p.tap(text="OK")
    p.tap(**{"class": "EditText"})
    p.type(t.params["text"])
    p.tap(content_desc="Save")
    time.sleep(1)


def markor_merge(p, t):
    """The note name in the goal has no extension, so the dialog's separate ".md" field is cleared."""
    q = t.params
    p.launch("net.gsantner.markor")
    p.tap(content_desc=has("create a new file"))
    markor_name(p, q["new_file_name"])
    p.tap(text="OK")
    p.tap(**{"class": "EditText"})
    p.type("\n\n".join(q[f"file{i}_content"] for i in (1, 2, 3)))
    p.tap(content_desc="Save")
    time.sleep(1)


def file_move(p, t):
    q = t.params
    p.launch("com.google.android.documentsui")
    p.tap(content_desc="Show roots")
    p.tap(text=has("sdk_gphone"))
    open_folder(p, q["source_folder"])
    for _ in range(6):
        row = p.find(timeout=1, text=q["file_name"])
        if row:
            break
        p.call("android_swipe", x1=540, y1=1900, x2=540, y2=1100)
    else:
        raise StepFailed(f"no file {q['file_name']}")
    p.call("android_long_press", x=row["center_x"], y=row["center_y"])
    p.tap(content_desc="More options")
    p.tap(text="Move to…")
    p.tap(content_desc="Show roots")
    p.tap(text=has("sdk_gphone"))
    open_folder(p, q["destination_folder"])
    p.tap(text=lambda v: v.lower() == "move")
    time.sleep(3)


def open_folder(p, name):
    found = p.call("android_explore_and_click", target=name)
    require_clicked(found, name)
    if p.find(text=f"Files in {name}") is None:
        raise StepFailed(f"the tap did not open {name}")


def expense_delete(p, t):
    p.launch("com.arduia.expense")
    for row in t.params["row_objects"]:
        p.tap(text=row.name)
        # The goal is the user's explicit order to delete these rows, so the safety gate is confirmed here.
        p.tap(resource_id=ends("btn_delete"), confirmed=True)
        p.tap(text="CONFIRM", confirmed=True)
        time.sleep(1)


def markor_folder(p, t):
    p.launch("net.gsantner.markor")
    p.tap(content_desc=has("create a new file"))
    field = p.find(resource_id=ends("new_file_dialog__name"))
    p.tap_xy(field["center_x"], field["center_y"])
    p.type(t.params["folder_name"])
    p.tap(text=lambda v: v.lower() == "folder")
    time.sleep(1)


def sms_send(p, t):
    p.launch("com.simplemobiletools.smsmessenger")
    p.tap(resource_id=ends("conversations_fab"))
    p.tap(resource_id=ends("new_conversation_address"))
    p.type(t.params["number"])
    p.tap(resource_id=ends("new_conversation_confirm"))
    p.tap(resource_id=ends("thread_type_message"))
    p.type(t.params["message"])
    # The goal is the user's explicit order to send this text, so the safety gate is confirmed here.
    p.tap(resource_id=ends("thread_send_message"), confirmed=True)
    time.sleep(2)


def photo(p, t):
    p.launch("com.android.camera2")
    p.dismiss("NEXT", "Next", "While using the app", "ALLOW")
    p.tap(content_desc="Shutter")
    time.sleep(3)


def open_app(p, t):
    packages = {"camera": "com.android.camera2", "clock": "com.google.android.deskclock",
                "contacts": "com.google.android.contacts", "settings": "com.android.settings",
                "dialer": "com.google.android.dialer"}
    p.launch(packages[t.params["app_name"]])
    p.dismiss("Allow", "While using the app", "Skip")


def expense_add(p, t):
    row = t.params["row_objects"][0]
    p.launch("com.arduia.expense")
    p.tap(resource_id=ends("fb_main_add"))
    for suffix, value in (("edt_name", row.name), ("edt_amount", f"{row.amount / 100:.2f}"), ("edt_note", row.note)):
        field = p.find(resource_id=ends(suffix))
        if field is None:
            raise StepFailed(f"no field {suffix}")
        p.tap_xy(field["center_x"], field["center_y"])
        p.type(value)
    p.key("BACK")
    from android_world.task_evals.utils import sqlite_schema_utils

    category = sqlite_schema_utils.Expense.category_id_to_name[row.category]
    for _ in range(6):
        node = p.find(timeout=1, text=category)
        if node:
            p.tap_xy(node["center_x"], node["center_y"])
            break
        strip = p.find(resource_id=has("category"), scrollable=lambda v: bool(v))
        y = strip["center_y"] if strip else 1500
        p.call("android_swipe", x1=900, y1=y, x2=250, y2=y, duration_ms=400)
        time.sleep(0.8)
    else:
        raise StepFailed(f"category {category} not found")
    p.tap(text=has("save"))
    time.sleep(1.5)


def calendar_add(p, t):
    q = t.params
    p.launch("com.simplemobiletools.calendar.pro")
    p.tap(content_desc="New Event")
    p.dismiss("Event", rounds=1)
    for suffix, value in (("event_title", q["event_title"]), ("event_description", q["event_description"])):
        p.tap(resource_id=ends(suffix))
        p.type(value)
    p.key("BACK")
    p.tap(resource_id=ends("event_start_date"))
    p.tap(text=str(int(q["day"])), timeout=3)
    p.tap(text="OK")
    start = int(q["hour"])
    set_clock(p, "event_start_time", start, 0)
    end = start * 60 + int(q["duration_mins"])
    set_clock(p, "event_end_time", end // 60 % 24, end % 60)
    p.tap(content_desc="Save")
    p.dismiss("OK", rounds=1)
    time.sleep(1.5)


def set_clock(p, field, hour, minute):
    p.tap(resource_id=ends(field))
    p.tap(content_desc=has("text input mode"))
    for index, value in enumerate((hour, minute)):
        boxes = sorted((n for n in p.nodes() if n["class"] == "EditText"), key=lambda n: n["center_x"])
        if len(boxes) < 2:  # the box without focus is a chip, not an EditText
            label = p.find(text=("Hour", "Minute")[index])
            if label is None:
                raise StepFailed("no time input boxes")
            p.tap_xy(label["center_x"], label["center_y"] - 110)
        else:
            p.tap_xy(boxes[index]["center_x"], boxes[index]["center_y"])
        p.type(f"{value:02d}")
    p.tap(text="OK")


POLICIES = {
    "CameraTakePhoto": photo,
    "ClockStopWatchPausedVerify": stopwatch(False),
    "ClockStopWatchRunning": stopwatch(True),
    "ClockTimerEntry": timer,
    "ContactsAddContact": contact_add,
    "ContactsNewContactDraft": contact_draft,
    "ExpenseAddSingle": expense_add,
    "ExpenseDeleteMultiple": expense_delete,
    "FilesMoveFile": file_move,
    "MarkorCreateFolder": markor_folder,
    "MarkorCreateNote": markor_note,
    "MarkorMergeNotes": markor_merge,
    "OpenAppTaskEval": open_app,
    "SimpleCalendarAddOneEvent": calendar_add,
    "SimpleSmsSend": sms_send,
    "SystemBluetoothTurnOff": bluetooth(False),
    "SystemBluetoothTurnOn": bluetooth(True),
    "SystemBrightnessMax": brightness(1.0),
    "SystemBrightnessMin": brightness(0.0),
    "SystemWifiTurnOff": wifi(False),
    "SystemWifiTurnOn": wifi(True),
}


def sha(path):
    done = subprocess.run(["git", "-C", path, "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return done.stdout.strip() or "unknown"


def run_one(task, env, guard, binary, jar, policy):
    """Returns the episode record. `error` marks a step the policy could not do, `infra` a harness fault."""
    record = {"task": task.name, "goal": task.goal, "success": False, "error": None, "infra": None, "calls": []}
    started = time.time()
    try:
        task.initialize_task(env)
        env.reset(go_home=True)
        client = guard.make_client(binary, jar)
    except Exception:
        record["infra"] = traceback.format_exc()[-1500:]
        return record
    phone = Phone(client)
    acting = time.time()
    try:
        policy(phone, task)
    except StepFailed as exc:
        record["error"] = str(exc)
        record["screen"] = [n.get("text") or n.get("content_desc") or n.get("resource_id") for n in phone.nodes()]
    except Exception:
        record["error"] = traceback.format_exc()[-1500:]
    finally:
        record["action_seconds"] = round(time.time() - acting, 1)
        record["calls"] = phone.calls
        client.close()
    try:
        guard.release_for_grading(env)
        record["success"] = float(task.is_successful(env)) > 0.5
    except Exception:
        record["infra"] = traceback.format_exc()[-1500:]
    try:
        task.tear_down(env)
    except Exception:  # already graded; AndroidWorld's own cleanup fails on some empty folders
        record["teardown_error"] = traceback.format_exc()[-500:]
    record["total_seconds"] = round(time.time() - started, 1)
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", help="comma separated; default: every scripted task")
    parser.add_argument("--repeats", type=int, default=1, help="different random parameters per repeat")
    parser.add_argument("--seed", type=int, default=30)
    parser.add_argument("--console_port", type=int, default=5554)
    parser.add_argument("--binary", default=os.path.join(REPO, "target", "release", "droidpath-mcp"))
    parser.add_argument("--daemon_jar", default=os.path.join(REPO, "android-daemon", "build", "dist", "android-daemon.jar"))
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    from android_world import registry, suite_utils
    from android_world.env import env_launcher

    names = args.tasks.split(",") if args.tasks else sorted(POLICIES)
    unknown = [n for n in names if n not in POLICIES]
    if unknown:
        parser.error(f"no policy for {unknown}")
    guard = DeviceGuard(f"emulator-{args.console_port}")
    env = env_launcher.load_and_setup_env(
        console_port=args.console_port, emulator_setup=False, adb_path=guard.adb)
    suite = suite_utils.create_suite(
        registry.TaskRegistry().get_registry(family="android_world"),
        n_task_combinations=args.repeats, seed=args.seed, tasks=names)
    report = {
        "kind": "scripted policies, not an agent score", "started": datetime.datetime.now().isoformat("T", "seconds"),
        "seed": args.seed, "repeats": args.repeats, "droidpath_commit": sha(REPO),
        "droidpath_version": subprocess.run([args.binary, "--version"], capture_output=True, text=True).stdout.strip(),
        "android_world_commit": sha(os.path.dirname(os.path.abspath(suite_utils.__file__))),
        "device": guard.shell("getprop ro.build.fingerprint"), "episodes": [],
    }
    out = args.out or os.path.join(HERE, "runs", f"oracle_{datetime.datetime.now():%Y%m%dT%H%M%S}.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    try:
        for name, instances in suite.items():
            for task in instances:
                record = run_one(task, env, guard, args.binary, args.daemon_jar, POLICIES[name])
                report["episodes"].append(record)
                verdict = "INFRA" if record["infra"] else "PASS" if record["success"] else "FAIL"
                print(f"ORACLE {verdict} {name} calls={len(record['calls'])} "
                      f"act={record.get('action_seconds')}s {record['error'] or ''}", flush=True)
                with open(out, "w", encoding="utf-8") as handle:
                    json.dump(report, handle, indent=1, default=str)
    finally:
        env.close()
        guard.close()
    done = [e for e in report["episodes"] if not e["infra"]]
    print(f"ORACLE TOTAL {sum(e['success'] for e in done)}/{len(done)} passed, "
          f"{len(report['episodes']) - len(done)} infrastructure faults -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
