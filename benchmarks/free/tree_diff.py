#!/usr/bin/env python3
"""Compare the DroidPath compact tree with a uiautomator dump on the same screen.

The daemon owns UiAutomation, so uiautomator can only dump while the daemon is
stopped. This script therefore: stops the daemon, opens the screen, dumps XML,
starts the daemon, reads android_get_ui_tree, and diffs the labels. Run it with
a Python that has the droidpath SDK installed:

    python tree_diff.py --serial emulator-5554 --intent android.settings.WIFI_SETTINGS
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET


def adb(serial: str, *args: str, timeout: int = 60) -> str:
    return subprocess.run(
        [os.environ.get("ADB", os.path.expanduser("~/Library/Android/sdk/platform-tools/adb")), "-s", serial, *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    ).stdout


def dump_labels(serial: str) -> list[tuple[str, str]]:
    adb(serial, "shell", "uiautomator", "dump", "/sdcard/tree_diff.xml")
    xml = adb(serial, "shell", "cat", "/sdcard/tree_diff.xml")
    xml = xml[xml.find("<"):] if "<" in xml else ""
    labels: list[tuple[str, str]] = []
    for node in ET.fromstring(xml).iter("node"):
        for attr in ("text", "content-desc"):
            value = (node.get(attr) or "").strip()
            if value:
                labels.append((attr, value))
    return labels


def compact_labels(serial: str, binary: str | None, jar: str | None) -> list[dict]:
    from droidpath import DroidPathClient

    client = DroidPathClient(binary, serial=serial, daemon_jar=jar, deploy=True)
    try:
        result = client.get_ui_tree()
        data = json.loads(result.text)
        return data["nodes"] if isinstance(data, dict) else data
    finally:
        client.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--intent", required=True, help="Intent action or component, passed to am start")
    parser.add_argument("--binary", default=None, help="droidpath-mcp binary (default: SDK lookup)")
    parser.add_argument("--jar", default=None, help="android-daemon.jar (default: SDK lookup)")
    args = parser.parse_args()

    adb(args.serial, "shell", "pkill", "-f", "[c]om.shadowgraph.daemon.DaemonMain")
    time.sleep(1)
    start = ["am", "start", "-n", args.intent] if "/" in args.intent else ["am", "start", "-a", args.intent]
    adb(args.serial, "shell", *start)
    time.sleep(3)
    expected = dump_labels(args.serial)

    nodes = compact_labels(args.serial, args.binary, args.jar)
    blob = "\n".join((n.get("text") or "") + (n.get("content_desc") or "") for n in nodes)
    missing = [(kind, value) for kind, value in expected if value not in blob]

    print(json.dumps({
        "serial": args.serial,
        "intent": args.intent,
        "uia_labels": len(expected),
        "compact_nodes": len(nodes),
        "missing": len(missing),
        "recall": round(1 - len(missing) / max(1, len(expected)), 3),
        "missing_examples": missing[:8],
        "checked": sum(1 for n in nodes if n.get("checked")),
        "disabled": sum(1 for n in nodes if n.get("enabled") is False),
    }, indent=2))
    adb(args.serial, "shell", "pkill", "-f", "[c]om.shadowgraph.daemon.DaemonMain")
    return 0


if __name__ == "__main__":
    sys.exit(main())
