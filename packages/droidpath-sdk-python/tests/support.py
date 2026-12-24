"""Reusable test doubles shared by SDK and adapter test suites."""

from __future__ import annotations

import shutil
import stat
import sys
from pathlib import Path

FAKE_ADB_SOURCE = r'''#!/usr/bin/env python3
"""Minimal adb double used by the DroidPath SDK integration tests."""
import os
import sys

args = sys.argv[1:]
log_path = os.environ.get("FAKE_ADB_LOG")
if log_path:
    with open(log_path, "a", encoding="utf-8") as handle:
        handle.write(" ".join(args) + "\n")

def value_after(flag):
    try:
        return args[args.index(flag) + 1]
    except (ValueError, IndexError):
        return ""

serial = value_after("-s")
rest = args[args.index("-s") + 2:] if "-s" in args else args

if not rest:
    print("Android Debug Bridge version 1.0.41")
    raise SystemExit(0)

if rest[0] == "devices":
    print("List of devices attached")
    print("mock1234\tdevice product:mock model:Mock_Device device:mock transport_id:1")
    raise SystemExit(0)

if rest[0] == "forward":
    spec = rest[-1] if rest else ""
    print(spec.replace("tcp:", ""))
    raise SystemExit(0)

if rest[0] == "exec-out" and "screencap" in rest:
    raise SystemExit(1)

if rest[0] == "shell":
    shell = rest[1:]
    if shell[:1] == ["getprop"]:
        prop = shell[1] if len(shell) > 1 else ""
        values = {
            "ro.build.version.sdk": "34",
            "ro.product.model": "Mock_Device",
            "sys.boot_completed": "1",
            "ro.product.manufacturer": "Mock",
        }
        print(values.get(prop, ""))
        raise SystemExit(0)
    if shell[:2] == ["settings", "get"]:
        print({"bluetooth_on": "0", "wifi_on": "1"}.get(shell[3], "null"))
        raise SystemExit(0)
    if shell[:1] == ["pidof"]:
        print("4242")
        raise SystemExit(0)
    if shell[:2] == ["uiautomator", "dump"]:
        print("UI hierchary dumped to: /sdcard/window_dump.xml")
        raise SystemExit(0)
    if shell[:1] == ["cat"] and shell[-1:] == ["/sdcard/window_dump.xml"]:
        print('<hierarchy rotation="0"><node text="Settings" package="com.android.settings" '
              'class="android.widget.FrameLayout" bounds="[0,0][1000,2000]" clickable="false" '
              'enabled="true" /> </hierarchy>')
        raise SystemExit(0)
    raise SystemExit(0)

raise SystemExit(0)
'''


def write_fake_adb(tmp_path: Path) -> Path:
    """Write an executable ``adb`` double into *tmp_path* and return its path."""
    script = tmp_path / "fake_adb.py"
    script.write_text(FAKE_ADB_SOURCE, encoding="utf-8")
    if sys.platform == "win32":
        wrapper = tmp_path / "adb.cmd"
        # -S skips the site import and -E the PYTHON* variables: the server gives adb calls a few
        # seconds, and a plain interpreter start on a busy hosted Windows runner can exceed that.
        wrapper.write_text(f'@"{sys.executable}" -S -E "{script}" %*\r\n', encoding="utf-8")
        return wrapper
    executable = tmp_path / "adb"
    shutil.copyfile(script, executable)
    executable.chmod(executable.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return executable


def fake_adb_env(tmp_path: Path) -> dict[str, str]:
    """Environment overrides pointing DroidPath at the fake adb."""
    executable = write_fake_adb(tmp_path)
    return {
        "DROIDPATH_ADB_PATH": str(executable),
        "FAKE_ADB_LOG": str(tmp_path / "adb.log"),
    }


def resolve_mcp_binary(repo_root: Path) -> Path | None:
    """Locate a built ``droidpath-mcp`` binary for integration tests."""
    import os

    explicit = os.environ.get("DROIDPATH_MCP_BIN")
    if explicit and Path(explicit).is_file():
        return Path(explicit)
    name = "droidpath-mcp.exe" if sys.platform == "win32" else "droidpath-mcp"
    for profile in ("debug", "release"):
        candidate = repo_root / "target" / profile / name
        if candidate.is_file():
            return candidate
    return None
