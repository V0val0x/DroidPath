#!/usr/bin/env python3
"""Check and repair the app state AndroidWorld restores before every episode. No model, no cost.

AndroidWorld's `--perform_emulator_setup` opens each app once (VLC creates its database only then), clicks through
its first-run screens and saves a snapshot of its data. A setup step that fails is only logged, and a missing
snapshot is only a warning at run time: the episode then starts from whatever the last one left behind, or cannot
start at all. This script runs the same AndroidWorld setup for apps that are already installed, tries again when a
slow first start breaks it, and says which apps are ready.

  python prepare_apps.py --check               # which apps have a snapshot; changes nothing
  python prepare_apps.py --apps vlc            # set up one app; CLEARS that app's data on the emulator
  python prepare_apps.py                       # every installed app without a snapshot, except osmand (it downloads maps)
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Any, Iterable

os.environ.setdefault("GRPC_ENABLE_FORK_SUPPORT", "false")  # adb children crash now and then on macOS otherwise
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "common"))

SNAPSHOTS = "/data/data/android_world/snapshots"  # device_constants.SNAPSHOT_DATA
DOWNLOADS = frozenset({"osmand"})  # setup fetches map data from AndroidWorld's bucket: only when named in --apps
NO_STATE = frozenset({"", "clipper"})  # AndroidWorld restores nothing for these


def unprepared(guard: Any, packages: dict[str, str]) -> list[str]:
    """App names without a snapshot (an empty one is fine: some apps keep no data). `packages`: app name to package."""
    ready = set(guard.shell(f"ls {SNAPSHOTS} 2>/dev/null").split())
    return sorted(app for app, package in packages.items() if package not in ready)


def packages_of(app_names: Iterable[str]) -> dict[str, str]:
    from android_world.env import adb_utils

    found = {}
    for app in set(app_names) - NO_STATE:
        activity = adb_utils.get_adb_activity(app)
        if activity:
            found[app] = adb_utils.extract_package_name(activity)
    return found


def suite_apps(suite: dict) -> set[str]:
    return {app for instances in suite.values() for task in instances for app in getattr(task, "app_names", ())}


def prepare(app: Any, env: Any, guard: Any, attempts: int = 3, as_is: bool = False) -> str:
    """AndroidWorld's own setup for one app, then the snapshot. Returns the last error, empty when it worked."""
    from android_world.utils import app_snapshot

    if as_is:
        app_snapshot.save_snapshot(app.app_name, env.controller)
        return ""
    error = ""
    for attempt in range(attempts):
        try:
            if attempt:  # the feed AndroidWorld reads the screen from can go silent without an error
                env.controller.refresh_env()
            # Clearing an app's data keeps "all files access". The setup script expects the first-run page asking for it.
            guard.shell(f"cmd appops reset {app.package_name()}; input keyevent HOME")
            app.setup(env)
            app_snapshot.save_snapshot(app.app_name, env.controller)
            return ""
        except Exception as exc:  # a cold app start is slower than AndroidWorld's fixed waits; try again
            error = f"{type(exc).__name__}: {exc}".splitlines()[0][:300]
    return error


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apps", help="comma separated AndroidWorld app names; default: every app without a snapshot")
    parser.add_argument("--check", action="store_true", help="only report")
    parser.add_argument("--as_is", action="store_true",
                        help="with --apps: only save the app's present state, for an app that you set up and checked by hand")
    parser.add_argument("--console_port", type=int, default=5554)
    args = parser.parse_args(argv)
    if args.as_is and not args.apps:
        parser.error("--as_is needs --apps")

    from android_world.env import env_launcher
    from android_world.env.setup_device import setup
    from device_guard import DeviceGuard

    known = {app.app_name: app for app in setup._APPS}
    wanted = args.apps.split(",") if args.apps else sorted(known)
    if set(wanted) - set(known):
        parser.error(f"unknown apps {sorted(set(wanted) - set(known))}; known: {', '.join(sorted(known))}")
    packages = packages_of(wanted)
    guard = DeviceGuard(f"emulator-{args.console_port}")
    env = env_launcher.load_and_setup_env(console_port=args.console_port, emulator_setup=False, adb_path=guard.adb)
    try:
        missing = unprepared(guard, packages)
        if args.check:
            print("without a snapshot:", ", ".join(missing) or "none")
            return 1 if missing else 0
        installed = {line.removeprefix("package:") for line in guard.shell("pm list packages").split()}
        failed = 0
        for name in args.apps.split(",") if args.apps else missing:
            if name not in packages:
                continue
            if name in DOWNLOADS and not args.apps:
                print(f"skipped {name}: its setup downloads data; name it in --apps to allow that")
                continue
            if packages[name] not in installed:
                error = "not installed; run_eval.py --perform_emulator_setup downloads and installs it"
            else:
                error = prepare(known[name], env, guard, as_is=args.as_is)
            failed += bool(error)
            print(f"{'FAILED' if error else 'ready '} {name} {error}", flush=True)
        return 1 if failed else 0
    finally:
        env.close()
        guard.close()


if __name__ == "__main__":
    raise SystemExit(main())
