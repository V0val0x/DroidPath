"""Mocked-adb tests for free_bench.device_metadata (no device, no LLM)."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import free_bench  # noqa: E402


def test_metadata_from_mocked_adb():
    def fake(*a):
        if a == ("version",):
            return "Android Debug Bridge version 1.0.41\nVersion 35.0.2\nInstalled as /x/adb"
        if a[-1] == "ro.product.model":
            return "Pixel 10a"
        if a[-1] == "ro.build.version.release":
            return "16"
        return ""

    assert free_bench.device_metadata(fake) == {
        "device_model": "Pixel 10a",
        "android_version": "16",
        "adb_version": "Android Debug Bridge version 1.0.41",
    }


def test_missing_adb_does_not_crash():
    def boom(*a):
        raise FileNotFoundError("adb")

    assert free_bench.device_metadata(boom) == {
        "device_model": None, "android_version": None, "adb_version": None,
    }
