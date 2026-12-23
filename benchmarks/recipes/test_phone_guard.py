"""The adb shim for a personal phone, tried against a fake adb. No device needed."""
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import phone_guard  # noqa: E402


@pytest.fixture
def guard(tmp_path, monkeypatch):
    fake = tmp_path / "adb"
    fake.write_text('#!/bin/sh\necho "$@"\n')
    os.chmod(fake, stat.S_IRWXU)
    monkeypatch.setattr(phone_guard, "find_adb", lambda: str(fake))
    guard = phone_guard.PhoneGuard("PHONE1")
    yield guard
    guard.close()


def run(guard, *args):
    return subprocess.run([guard.adb, *args], capture_output=True, text=True)


def test_ordinary_commands_go_to_the_pinned_phone(guard):
    assert run(guard, "shell", "input tap 1 2").stdout == "-s PHONE1 shell input tap 1 2\n"
    assert run(guard, "-s", "PHONE1", "shell", "dumpsys power").stdout == "-s PHONE1 shell dumpsys power\n"


@pytest.mark.parametrize("args", [
    ("-s", "PHONE2", "shell", "id"), ("push", "a", "b"), ("install", "a.apk"), ("kill-server",), ("reboot",),
    ("shell", "pkill -f '[c]om.shadowgraph.daemon.DaemonMain'"), ("shell", "am", "force-stop", "com.example"),
    ("shell", "pm clear com.example"), ("shell", "svc wifi disable"), ("shell", "settings put system x 1"),
    ("shell", "uiautomator dump"),
])
def test_commands_that_change_the_set_up_are_refused(guard, args):
    result = run(guard, *args)
    assert result.returncode == 97 and result.stdout == "" and len(guard.refused()) == 1


def test_forward_is_left_alone(guard):
    result = run(guard, "forward", "tcp:27189", "tcp:27189")
    assert result.returncode == 0 and result.stdout == "" and guard.refused() == []
