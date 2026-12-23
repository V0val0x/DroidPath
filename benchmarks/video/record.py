#!/usr/bin/env python3
"""Record the footage for the demo video: real recipe runs on one emulator, no model, no cost.

Each take resets the state over adb, starts `python -m droidpath run-recipe ...` and saves the emulator screen
through the emulator's own gRPC port while the command runs. A take holds numbered JPEG frames and take.json with
the frame times, the command, its exit code, its output and the wall-clock time. Emulators only: device_guard.py
refuses every other serial.

  python record.py --binary <droidpath-mcp> --daemon_jar <android-daemon.jar> --out <folder outside git>
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "benchmarks" / "common"))
sys.path.insert(0, str(REPO / "benchmarks" / "recipes"))
import run_repeats  # noqa: E402
from device_guard import DeviceGuard  # noqa: E402

LOCALE = f"cmd locale set-app-locales {run_repeats.SETTINGS} --locales"
VERIFIED = "recipes/verified/"
# take -> (recipe file, task whose reset and outside check are used, expected exit code)
TAKES = {
    "wifi_off": (VERIFIED + "wifi_off.json", "wifi_off", 0),
    "timer_16m35s": (VERIFIED + "timer_16m35s.json", "timer_16m35s", 0),
    "stopwatch_start": (VERIFIED + "stopwatch_start.json", "stopwatch_start", 0),
    "brightness_min": (VERIFIED + "brightness_min.json", "brightness_min", 0),
    "german_settings": (VERIFIED + "wifi_off.json", "wifi_off", 1),
    "gated_force_stop": ("benchmarks/video/gated_force_stop.json", None, 3),
}


class Camera(threading.Thread):
    """Saves the emulator screen as fast as it answers, up to `fps`."""

    def __init__(self, folder: Path, port: int, fps: float) -> None:
        super().__init__(daemon=True)
        self.folder, self.port, self.fps = folder, port, fps
        self.times: list[float] = []
        self.done = threading.Event()

    def run(self) -> None:
        import grpc
        from android_env.proto import emulator_controller_pb2 as pb
        from android_env.proto import emulator_controller_pb2_grpc as rpc
        from PIL import Image

        options = [("grpc.max_receive_message_length", 64 << 20)]
        with grpc.insecure_channel(f"127.0.0.1:{self.port}", options=options) as channel:
            stub = rpc.EmulatorControllerStub(channel)
            wanted = pb.ImageFormat(format=pb.ImageFormat.RGB888, width=720, height=1600)
            while not self.done.is_set():
                began = time.time()
                shot = stub.getScreenshot(wanted, timeout=10)
                size = (shot.format.width, shot.format.height)
                image = Image.frombytes("RGB", size, shot.image)
                image.save(self.folder / f"{len(self.times):05d}.jpg", quality=93)
                self.times.append(began)
                self.done.wait(max(0.0, 1 / self.fps - (time.time() - began)))


def record(guard: DeviceGuard, args: argparse.Namespace, name: str) -> bool:
    recipe, task_name, expected = TAKES[name]
    folder = args.out / "takes" / name
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    task = run_repeats.TASKS[task_name](guard) if task_name else None
    package = task.package if task else run_repeats.SETTINGS
    guard.shell(f"am force-stop {package}; input keyevent HOME")
    if task:
        task.reset()
        if not run_repeats.wait_until(lambda: not task.reached({})):
            raise RuntimeError(f"{name}: the reset did not take effect")
    if name == "german_settings":
        guard.shell(f"{LOCALE} de-DE")
    time.sleep(3)

    home = Path(guard.workdir) / f"home_{name}"  # keeps the user's own navigation graph out of the run
    home.mkdir()
    trace = folder / "trace"
    trace.mkdir()
    env = {**os.environ, **guard.env, "HOME": str(home), "PYTHONPATH": str(REPO / "packages/droidpath-sdk-python/src"),
           "DROIDPATH_MCP_BIN": args.binary, "DROIDPATH_DAEMON_JAR": args.daemon_jar, "DROIDPATH_TRACE_DIR": str(trace)}
    shown = ["python", "-m", "droidpath", "run-recipe", recipe, "--serial", args.serial]
    if expected == 1:
        shown += ["--on-failure", "home"]
    if expected == 3:
        shown += ["--allow-unverified"]
    command = [sys.executable, *shown[1:], "--deploy", "--daemon-port", str(guard.port), "--json"]
    camera = Camera(folder, args.grpc_port, args.fps)
    camera.start()
    time.sleep(1.5)
    began = time.time()
    done = subprocess.run(command, cwd=REPO, env=env, capture_output=True, text=True, timeout=180)
    ended = time.time()
    time.sleep(2.5)
    camera.done.set()
    camera.join()
    guard.stop_daemon()
    outside = run_repeats.wait_until(lambda: task.reached({}), 5) if task else None
    if name == "german_settings":
        guard.shell(f"{LOCALE} en-US")
    result = json.loads(done.stdout) if done.stdout.strip().startswith("{") else None
    take = {"take": name, "recorded": time.strftime("%Y-%m-%d"), "command": " ".join(shown), "exit_code": done.returncode,
            "seconds": round(ended - began, 2), "independent_check": outside, "model_tokens": 0, "started_epoch": round(began, 3),
            "device": guard.shell("getprop ro.build.fingerprint"), "start": 1.5,
            "frames": [round(t - began, 3) for t in camera.times], "result": result, "stderr": done.stderr[-600:]}
    (folder / "take.json").write_text(json.dumps(take, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    fps = len(camera.times) / (camera.times[-1] - camera.times[0])
    good = done.returncode == expected and (outside is None or outside == (expected == 0))
    print(f"{'OK' if good else 'UNEXPECTED'} {name}: exit {done.returncode}, {take['seconds']} s, outside check {outside}, "
          f"{len(camera.times)} frames at {fps:.1f} fps, {(result or {}).get('stopped_reason') or done.stderr[-200:]}")
    return good


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--binary", required=True)
    parser.add_argument("--daemon_jar", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--serial", default="emulator-5554")
    parser.add_argument("--grpc_port", type=int, default=8554)
    parser.add_argument("--fps", type=float, default=15)
    parser.add_argument("--takes", default=",".join(TAKES))
    args = parser.parse_args()
    guard = DeviceGuard(args.serial)
    try:
        return 0 if all([record(guard, args, name) for name in args.takes.split(",")]) else 1
    finally:
        guard.stop_daemon()
        guard.close()


if __name__ == "__main__":
    raise SystemExit(main())
