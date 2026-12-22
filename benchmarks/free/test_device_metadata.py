"""Mocked-adb tests for free_bench.device_metadata and default_run (no device, no LLM)."""
import os
import subprocess
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(__file__))

import free_bench  # noqa: E402

NONE = {"device_model": None, "android_version": None, "adb_version": None}


def fake(*a):
    if a == ("version",):
        return "Android Debug Bridge version 1.0.41\nVersion 35.0.2-12147458\nInstalled as /x/adb"
    if a[-1] == "ro.product.model":
        return "Pixel 10a"
    if a[-1] == "ro.build.version.release":
        return "16"
    return ""


def test_metadata_from_mocked_adb():
    assert free_bench.device_metadata(fake) == {
        "device_model": "Pixel 10a",
        "android_version": "16",
        "adb_version": "Android Debug Bridge version 1.0.41 Version 35.0.2-12147458",
    }


def test_missing_adb_does_not_crash():
    def boom(*a):
        raise FileNotFoundError("adb")

    assert free_bench.device_metadata(boom) == NONE


def test_empty_output_is_none():
    assert free_bench.device_metadata(lambda *a: "") == NONE


def test_timeout_and_called_process_error_are_none():
    def timeout(*a):
        raise subprocess.TimeoutExpired("adb", 15)

    def cpe(*a):
        raise subprocess.CalledProcessError(1, "adb")

    assert free_bench.device_metadata(timeout) == NONE
    assert free_bench.device_metadata(cpe) == NONE


def test_partial_failure_keeps_other_fields():
    def partial(*a):
        if a == ("version",):
            raise subprocess.TimeoutExpired("adb", 15)
        return fake(*a)

    got = free_bench.device_metadata(partial)
    assert got["device_model"] == "Pixel 10a"
    assert got["android_version"] == "16"
    assert got["adb_version"] is None


def test_default_run_mocked_subprocess(monkeypatch):
    calls = []

    def ok(cmd, **kw):
        calls.append((cmd, kw))
        return SimpleNamespace(returncode=0, stdout=" hello\n")

    monkeypatch.setattr(free_bench.subprocess, "run", ok)
    assert free_bench.default_run("version") == "hello"
    assert calls[0][0] == [free_bench.ADB, "version"]

    monkeypatch.setattr(free_bench.subprocess, "run",
                        lambda c, **k: SimpleNamespace(returncode=1, stdout="junk"))
    assert free_bench.default_run("version") is None

    monkeypatch.setattr(free_bench.subprocess, "run",
                        lambda c, **k: SimpleNamespace(returncode=0, stdout="  \n"))
    assert free_bench.default_run("version") is None
