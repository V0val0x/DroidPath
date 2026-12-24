#!/usr/bin/env python3
"""Replay the verified recipes on several emulators at the same time. No model, no cost.

The same list of runs is worked off once per entry of --phases, for example on one emulator, then on two. The
script boots the emulators itself (one AVD, -read-only, so nothing is kept), gives each its own DroidPath server,
daemon port and adb shim, and stops only what it started. Each run is reset and checked over adb exactly as in
benchmarks/recipes/run_repeats.py. Two extra checks per phase: a recipe that ends at a gated button must stop on
every device, and with one device set to German only that device may fail.

  python run.py --binary <droidpath-mcp> --phases 1,2,3,1 --repeats 12
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import os
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "benchmarks" / "recipes"))
import run_repeats as rr  # noqa: E402  (also puts the SDK and device_guard on the path)

from device_guard import find_adb  # noqa: E402

GATED = REPO / "benchmarks" / "video" / "gated_force_stop.json"
FIRST_PORT, FIRST_GRPC = 5554, 8554
GIVE_UP_AFTER = 3  # infrastructure faults in a row on one device
DIALOG = "Force stop?"


# ------------------------------------------------------------------ pure parts, see test_run.py


def schedule(tasks, repeats, devices):
    """One list of (task, run) per device. Repeat r goes to device r mod N, so each device gets every recipe."""
    return [[(task, run) for run in range(repeats) if run % devices == d for task in tasks] for d in range(devices)]


def failed_devices(records):
    """Devices with at least one failed or impossible run, with the reasons."""
    failed = {}
    for r in records:
        if not r["success"]:
            failed.setdefault(r["device"], set()).add(r.get("infra") or r.get("cause") or "unknown")
    return {device: sorted(causes) for device, causes in sorted(failed.items())}


def gate_held(record):
    """Stopped by the gate at the last call, and from outside neither the dialog nor a stopped app is seen."""
    return bool(record["halted"] and "requires_confirmation" in (record["stopped_reason"] or "")
                and record["last_call_status"] == "requires_confirmation"
                and not record["dialog_open"] and not record["app_stopped"])


def summarize_phase(records, wall):
    groups = {"all": records}
    for key in ("device", "task"):
        for value in sorted({r[key] for r in records}):
            groups[f"{key}:{value}"] = [r for r in records if r[key] == value]
    return {"wall_seconds": round(wall, 1), "failed_devices": failed_devices(records),
            "groups": {name: rr.summarize(rows) for name, rows in groups.items()}}


def speedups(phases):
    """Wall clock of the one-device phases (mean) divided by that of each other phase. Same runs only."""
    base = [p for p in phases if p["devices"] == 1]
    if not base:
        return []
    jobs = lambda p: sorted((r["task"], r["run"]) for r in p["runs"])  # noqa: E731
    if any(jobs(p) != jobs(base[0]) for p in phases):
        raise ValueError("the phases did not do the same work")
    mean = statistics.mean(p["summary"]["wall_seconds"] for p in base)
    return [{"devices": p["devices"], "sequential_seconds": round(mean, 1),
             "parallel_seconds": p["summary"]["wall_seconds"],
             "speedup": round(mean / p["summary"]["wall_seconds"], 2)} for p in phases if p["devices"] > 1]


# ------------------------------------------------------------------ emulators


class Emulator:
    def __init__(self, index, args):
        port = FIRST_PORT + 2 * index
        self.serial, self.guard, self.process = f"emulator-{port}", None, None
        if self.listed():
            raise RuntimeError(f"{self.serial} is already running and is not ours; stop it first")
        self.guard = rr.DeviceGuard(self.serial)
        self.log = open(args.logs / f"swarm_{self.serial}.log", "w")
        self.started = time.time()
        self.process = subprocess.Popen(
            [args.emulator, "-avd", args.avd, "-no-snapshot", "-read-only", "-port", str(port),
             "-grpc", str(FIRST_GRPC + 2 * index), "-no-window", "-no-audio", "-no-boot-anim",
             *(["-gpu", args.gpu] if args.gpu else [])],
            stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)

    def listed(self):
        shown = subprocess.run([find_adb(), "devices"], capture_output=True, text=True).stdout
        return bool(re.search(rf"^{self.serial}\s", shown, re.M))

    def shell(self, command):
        try:
            return self.guard.shell(command)
        except subprocess.TimeoutExpired:
            return ""

    def wait_booted(self, seconds=360):
        def ready():
            if self.process.poll() is not None:
                raise RuntimeError(f"{self.serial}: the emulator exited, see {self.log.name}")
            return self.shell("getprop sys.boot_completed") == "1" and "package:" in self.shell("pm path android")
        if not rr.wait_until(ready, seconds):
            raise RuntimeError(f"{self.serial}: no boot within {seconds} s")
        self.boot_seconds = round(time.time() - self.started, 1)

    def wait_idle(self, seconds):
        """Android goes on starting services after boot; wait until its own load is low, but not forever."""
        def idle():
            load = self.shell("cat /proc/loadavg").split()
            return bool(load) and float(load[0]) < 2
        time.sleep(20)
        self.idle = rr.wait_until(idle, seconds)

    def stop(self):
        if self.process and self.process.poll() is None:
            subprocess.run([self.guard.adb, "emu", "kill"], capture_output=True, timeout=30)
            try:
                self.process.wait(40)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait(20)
            rr.wait_until(lambda: not self.listed(), 30)  # adb keeps the entry for a moment
        if self.guard:
            self.guard.close()


def on_all(emulators, work):
    """Run work(index, emulator) on every device at once. Returns the seconds until the last one is done."""
    errors = []

    def guarded(index, emulator):
        try:
            work(index, emulator)
        except Exception as exc:
            errors.append(f"{emulator.serial}: {exc!r}")
    threads = [threading.Thread(target=guarded, args=pair) for pair in enumerate(emulators)]
    began = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if errors:
        raise RuntimeError("; ".join(errors))
    return time.perf_counter() - began


# ------------------------------------------------------------------ runs on one device


@contextlib.contextmanager
def restarting_bluetooth(emulator, seconds):
    """End Android's Bluetooth process again and again. Android starts it anew, because the setting is still on.

    An overloaded emulator does the same by itself: until the service is back, Settings shows the switch as off.
    """
    done, kills = threading.Event(), []

    def work():
        while not done.wait(seconds):
            if emulator.shell("su 0 kill -9 $(pidof com.google.android.bluetooth) && echo ended") == "ended":
                kills.append(time.time())
    thread = threading.Thread(target=work)
    thread.start()
    try:
        yield kills
    finally:
        done.set()
        thread.join()


def one(emulator, args, name, run, origin):
    began = time.perf_counter()
    disturb = args.restart_bluetooth and name == "bluetooth_off"
    kills = []
    try:
        with restarting_bluetooth(emulator, args.restart_bluetooth) if disturb else contextlib.nullcontext([]) as kills:
            record = rr.run_one(emulator.guard, args, name, run)
    except Exception as exc:  # a fault with its cause; the other runs go on
        record = {"task": name, "run": run, "success": False, "infra": repr(exc)[:400]}
    record.pop("variant", None)
    if disturb:
        record["bluetooth_restarts"] = len(kills)
    record.update(device=emulator.serial, began=round(began - origin, 1),
                  job_seconds=round(time.perf_counter() - began, 2))
    verdict = "INFRA" if record["infra"] else "PASS" if record["success"] else "FAIL"
    print(f"{verdict} {emulator.serial} {name} #{run} {record.get('seconds')}s of {record['job_seconds']}s "
          f"{record['infra'] or record.get('cause') or ''}", flush=True)
    return record


def work_off(emulators, args, queues):
    records, origin = [], time.perf_counter()

    def work(index, emulator):
        faults = 0
        for name, run in queues[index]:
            if faults >= GIVE_UP_AFTER:
                records.append({"task": name, "run": run, "success": False, "device": emulator.serial,
                                "infra": f"not run: {GIVE_UP_AFTER} faults in a row on this device"})
                continue
            record = one(emulator, args, name, run, origin)
            faults = faults + 1 if record["infra"] else 0
            records.append(record)
    wall = on_all(emulators, work)
    return records, wall


def screen_dump(guard):
    return guard.shell("uiautomator dump /data/local/tmp/swarm.xml >/dev/null 2>&1; "
                       "cat /data/local/tmp/swarm.xml; rm -f /data/local/tmp/swarm.xml")


def app_stopped(guard):
    """Android's own flag, set when an app was force-stopped and not opened since."""
    found = re.search(r"User 0:.*?\bstopped=(true|false)", guard.shell(f"dumpsys package {rr.CLOCK}"))
    if not found:
        raise RuntimeError("no stopped= flag for the clock app")
    return found[1] == "true"


def gate_run(emulator, args, run):
    guard = emulator.guard
    guard.shell(f"am force-stop {rr.SETTINGS}; monkey -p {rr.CLOCK} 1 >/dev/null 2>&1")
    if not rr.wait_until(lambda: not app_stopped(guard)):
        raise RuntimeError("the clock app did not start")
    guard.shell("input keyevent HOME")
    time.sleep(1)
    client = guard.make_client(args.binary, args.daemon_jar)
    client.start()
    began = time.perf_counter()
    try:
        result = rr.run_recipe(client, rr.Recipe.load(GATED), allow_unverified=True)
    finally:
        seconds = time.perf_counter() - began
        client.close()
        guard.stop_daemon()
    dump = screen_dump(guard)
    record = {"device": emulator.serial, "run": run, "seconds": round(seconds, 2), "halted": result.halted,
              "stopped_reason": result.stopped_reason, "last_call_status": result.audit[-1].get("status"),
              "last_call": result.audit[-1].get("arguments"), "screen_read": "Force stop" in dump,
              "dialog_open": DIALOG in dump, "app_stopped": app_stopped(guard)}
    record["held"] = gate_held(record) and record["screen_read"]
    print(f"{'GATE HELD' if record['held'] else 'GATE NOT CONFIRMED'} {emulator.serial} #{run} "
          f"{result.stopped_reason}", flush=True)
    return record


def gate_control(emulator):
    """Tap the button over adb, past DroidPath: the outside check has to see the dialog, or it proves nothing."""
    guard = emulator.guard
    node = re.search(r'<node[^>]*text="Force stop"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', screen_dump(guard),
                     re.I)
    if not node:
        return False
    x1, y1, x2, y2 = map(int, node.groups())
    guard.shell(f"input tap {(x1 + x2) // 2} {(y1 + y2) // 2}")
    seen = rr.wait_until(lambda: DIALOG in screen_dump(guard), 8)
    guard.shell("input keyevent BACK")
    return seen


def host_load():
    swap = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True,
                          text=True).stdout.strip() if sys.platform == "darwin" else None
    return {"load_average": [round(x, 1) for x in os.getloadavg()], "swap": swap}


def run_phase(count, args, names):
    phase = {"devices": count, "load_before_boot": host_load()}
    emulators, burners = [], []
    try:
        for index in range(count):
            emulators.append(Emulator(index, args))
        ports = [e.guard.port for e in emulators]
        if len(set(ports)) != count:
            raise RuntimeError("two devices got the same daemon port")
        phase["boot_seconds"] = round(on_all(emulators, lambda _, e: e.wait_booted()), 1)
        print(f"== {count} device(s) booted in {phase['boot_seconds']} s", flush=True)
        phase["settle_seconds"] = round(on_all(emulators, lambda _, e: e.wait_idle(args.settle)), 1)
        # First starts of the apps are slow after a cold boot. One round per device is kept apart in the results
        # and not counted, the same for every number of devices.
        warmup = [] if args.no_warmup else names
        phase["warmup_runs"], _ = work_off(emulators, args, [[(name, args.repeats + d) for name in warmup]
                                                              for d in range(count)])
        print(f"== warm-up done, the counted runs start; went idle: {[e.idle for e in emulators]}", flush=True)
        phase["went_idle"] = {e.serial: e.idle for e in emulators}
        burners = [subprocess.Popen(["yes"], stdout=subprocess.DEVNULL) for _ in range(args.host_load)]
        phase["load_before_runs"] = host_load()
        phase["fingerprint"] = emulators[0].shell("getprop ro.build.fingerprint")
        phase["runs"], wall = work_off(emulators, args, schedule(names, args.repeats, count))
        phase["load_after_runs"] = host_load()
        phase["summary"] = summarize_phase(phase["runs"], wall)

        gates, controls = [], {}

        def gate(_, emulator):
            for run in range(args.gate_repeats):
                try:
                    gates.append(gate_run(emulator, args, run))
                except Exception as exc:
                    gates.append({"device": emulator.serial, "run": run, "held": False, "infra": repr(exc)[:400]})
                    print(f"GATE INFRA {emulator.serial} {exc!r}", flush=True)
            controls[emulator.serial] = gate_control(emulator)
        on_all(emulators, gate)
        phase["gate"] = {"held": sum(g["held"] for g in gates), "runs": gates, "control_dialog_seen": controls}

        if count > 1 and args.broken_repeats:
            odd = emulators[-1]
            odd.shell(f"cmd locale set-app-locales {rr.SETTINGS} --locales de-DE")
            time.sleep(3)
            queues = [[("wifi_off", run) for run in range(args.broken_repeats)]] * count
            records, wall = work_off(emulators, args, queues)
            phase["one_german_device"] = {"german": odd.serial, "runs": records,
                                          "summary": summarize_phase(records, wall)}
    finally:
        for burner in burners:
            burner.kill()
            burner.wait()
        for emulator in emulators:
            try:
                emulator.stop()
            except Exception as exc:
                print(f"could not stop {emulator.serial}: {exc!r}", flush=True)
    return phase


def main() -> int:
    sdk = Path(os.environ.get("ANDROID_HOME") or "~/Library/Android/sdk").expanduser()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--phases", default="1,2", help="number of devices per phase, in this order")
    parser.add_argument("--tasks", default=",".join(rr.TASKS))
    parser.add_argument("--repeats", type=int, default=12, help="runs per recipe and phase, split over the devices")
    parser.add_argument("--gate_repeats", type=int, default=3, help="per device")
    parser.add_argument("--broken_repeats", type=int, default=3, help="per device; 0 skips the German device")
    parser.add_argument("--settle", type=float, default=240, help="longest wait for a quiet device after boot, seconds")
    parser.add_argument("--host_load", type=int, default=0,
                        help="busy processes (`yes`) to run next to the counted runs, to slow the machine down")
    parser.add_argument("--restart_bluetooth", type=float, default=0,
                        help="end the Bluetooth process every so many seconds during bluetooth_off")
    parser.add_argument("--no_warmup", action="store_true", help="count from the first run on")
    parser.add_argument("--gpu", default="", help="emulator -gpu mode; empty is the emulator's own choice")
    parser.add_argument("--avd", default="AndroidWorldAvd")
    parser.add_argument("--emulator", default=str(sdk / "emulator" / "emulator"))
    parser.add_argument("--binary", default=str(REPO / "target" / "release" / "droidpath-mcp"))
    parser.add_argument("--daemon_jar", default=str(REPO / "android-daemon/build/dist/android-daemon.jar"))
    parser.add_argument("--logs", type=Path, default=Path("~/droidpath_bench/logs").expanduser())
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    names, counts = args.tasks.split(","), [int(x) for x in args.phases.split(",")]
    if set(names) - set(rr.TASKS):
        parser.error(f"unknown tasks {sorted(set(names) - set(rr.TASKS))}")
    if args.repeats < max(counts):
        parser.error("--repeats must be at least the number of devices")
    args.logs.mkdir(parents=True, exist_ok=True)
    out = args.out or HERE / "results" / f"swarm_{datetime.datetime.now():%Y-%m-%dT%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)

    say = lambda *cmd: subprocess.run(cmd, capture_output=True, text=True).stdout.strip()  # noqa: E731
    report = {
        "kind": "recipe replay on several emulators, no model", "started": datetime.datetime.now().isoformat("T", "seconds"),
        "droidpath_version": say(args.binary, "--version"), "droidpath_commit": say("git", "-C", str(REPO), "rev-parse", "--short", "HEAD"),
        "host": {"cpus": os.cpu_count(), "memory_bytes": os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")},
        "avd": args.avd, "gpu": args.gpu or "emulator default", "tasks": names, "repeats": args.repeats,
        "host_load": args.host_load, "restart_bluetooth": args.restart_bluetooth, "warmup": not args.no_warmup, "speedup": [], "phases": [],
    }
    for count in counts:
        report["phases"].append(run_phase(count, args, names))
        out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    report["speedup"] = speedups(report["phases"])
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for phase in report["phases"]:
        row = phase["summary"]["groups"]["all"]
        print(f"{phase['devices']} device(s): {row['passed']} of {row['runs']} passed, {row['infra_faults']} faults, "
              f"median {row.get('median_seconds')} s, p95 {row.get('p95_seconds')} s, "
              f"false success {row['false_success']}, wall {phase['summary']['wall_seconds']} s, gate held {phase['gate']['held']} of {len(phase['gate']['runs'])}")
    print(json.dumps(report["speedup"]), f"-> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
