"""Zero-cost DroidPath benchmarks (no LLM, no API key): tree fidelity, latency, safety gate, scripted oracle tasks."""
import json, os, re, statistics, subprocess, sys, time, xml.etree.ElementTree as ET

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ADB = os.environ.get("ADB", os.path.expanduser("~/Library/Android/sdk/platform-tools/adb"))
SERIAL = os.environ.get("ANDROID_SERIAL", "emulator-5554")
OUT = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "serial": SERIAL}


def adb(*a, timeout=30):
    r = subprocess.run([ADB, "-s", SERIAL, *a], capture_output=True, text=True, timeout=timeout)
    return r.stdout.strip()


def default_run(*a):
    """Run adb with args; return stripped stdout, or None on non-zero exit or empty output."""
    r = subprocess.run([ADB, *a], capture_output=True, text=True, timeout=15, check=False)
    if r.returncode != 0:
        return None
    return r.stdout.strip() or None


def device_metadata(run=None):
    """device_model, android_version, adb_version; any value is None when adb cannot supply it."""
    run = run or default_run

    def safe(*a):
        try:
            return run(*a) or None
        except (OSError, subprocess.SubprocessError):
            return None

    version = safe("version")
    lines = [ln.strip() for ln in (version or "").splitlines()]
    parts = [ln for ln in lines if ln.lower().startswith(("android debug bridge version", "version "))]
    return {
        "device_model": safe("-s", SERIAL, "shell", "getprop", "ro.product.model"),
        "android_version": safe("-s", SERIAL, "shell", "getprop", "ro.build.version.release"),
        "adb_version": " ".join(parts) or None,
    }


def uia_labels(xml=None):
    if xml is None:
        adb("shell", "uiautomator", "dump", "/sdcard/uia.xml")
        xml = adb("shell", "cat", "/sdcard/uia.xml")
    xml = xml[xml.find("<"):] if "<" in xml else ""
    labels, n = [], 0
    for e in ET.fromstring(xml).iter("node"):
        n += 1
        for k in ("text", "content-desc"):
            v = (e.get(k) or "").strip()
            if v:
                labels.append((k, v))
    return labels, n, len(xml)


def reset_ui():
    """Collapse panels and leave no app in the foreground before a measurement."""
    adb("shell", "cmd", "statusbar", "collapse")
    adb("shell", "input", "keyevent", "HOME")
    time.sleep(1)


def start_app(cmd):
    """am start -S: force-stop first, then wait until a NEW window is stable.

    Waiting for "stable" alone returns the previous app, which is stable while
    the new one is still starting, so the focus before the launch is the baseline.
    """
    before = adb("shell", "dumpsys window | grep mCurrentFocus")
    adb(*(cmd[:3] + ["-S"] + cmd[3:]))
    last, stable = None, 0
    for _ in range(15):
        focus = adb("shell", "dumpsys window | grep mCurrentFocus")
        if focus and focus != before and "Launcher" not in focus:
            if focus == last:
                stable += 1
            else:
                stable, last = 0, focus
            if stable >= 1:
                return focus
        time.sleep(1)
    return last or ""


def main():
    from droidpath import DroidPathClient
    binary = os.path.join(REPO, "target", "release", "droidpath-mcp")
    jar = os.path.join(REPO, "android-daemon", "build", "dist", "android-daemon.jar")
    adb("shell", "pkill -f DaemonMain"); time.sleep(2)
    adb("shell", "am", "force-stop", "com.google.androidenv.accessibilityforwarder")
    reset_ui()
    SCREENS = {
        "settings": ["shell", "am", "start", "-a", "android.settings.SETTINGS"],
        "wifi": ["shell", "am", "start", "-a", "android.settings.WIFI_SETTINGS"],
        "contacts": ["shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", "content://contacts/people/"],
        "clock_stopwatch": ["shell", "am", "start", "-n", "com.google.android.deskclock/com.android.deskclock.DeskClock"],
        "calendar": ["shell", "am", "start", "-n", "com.google.android.calendar/com.android.calendar.AllInOneActivity"],
    }
    c = None
    OUT.update(device_metadata())
    try:
        OUT["tools"] = []

        # 1. fidelity + token size on several real screens. Same-screen method:
        # the XML dump needs the daemon off, so dump first, start the daemon, and
        # read the tree without relaunching the app in between.
        fid = {}
        for name, cmd in SCREENS.items():
            adb("shell", "pkill -f '[D]aemonMain'"); time.sleep(2)
            start_app(cmd)
            # A failed dump leaves the previous screen's file behind, so remove
            # it first and treat a missing file as a failed dump.
            adb("shell", "rm", "-f", "/sdcard/uia.xml")
            xml = ""
            for _ in range(3):
                adb("shell", "uiautomator", "dump", "/sdcard/uia.xml")
                xml = adb("shell", "cat", "/sdcard/uia.xml")
                if "<" in xml: break
                time.sleep(1.5)
            if "<" not in xml:
                fid[name] = {"error": "uiautomator dump empty"}; continue
            labels, nodes, xml_len = uia_labels(xml)
            client = DroidPathClient(binary if os.path.exists(binary) else None, serial=SERIAL,
                                     daemon_jar=jar if os.path.exists(jar) else None, deploy=True)
            try:
                OUT["tools"] = [t.name for t in client.list_tools()]
                r = client.get_ui_tree()
            finally:
                client.close()
            blob = r.text
            focus = adb("shell", "dumpsys window | grep mCurrentFocus")
            os.makedirs(os.path.join(os.path.dirname(__file__), "logs", "trees"), exist_ok=True)
            open(os.path.join(os.path.dirname(__file__), "logs", "trees", name + ".json"), "w").write(blob)
            open(os.path.join(os.path.dirname(__file__), "logs", "trees", name + ".uia.xml"), "w").write(xml)
            miss = [(k, v) for k, v in labels if v not in blob]
            by_kind = {k: sum(1 for kk, _ in labels if kk == k) for k in ("text", "content-desc")}
            miss_kind = {k: sum(1 for kk, _ in miss if kk == k) for k in ("text", "content-desc")}
            fid[name] = {
                "uia_nodes": nodes, "uia_labels": len(labels), "labels_by_kind": by_kind,
                "missing": len(miss), "missing_by_kind": miss_kind,
                "recall": round(1 - len(miss) / max(1, len(labels)), 3),
                "uia_xml_chars": xml_len, "droidpath_chars": len(blob),
                "size_ratio": round(len(blob) / max(1, xml_len), 3),
                "missing_examples": miss[:8], "error": r.is_error, "focus": focus[-90:], "head": blob[:160],
            }
        OUT["fidelity"] = fid

        # 2. latency (one client for the remaining sections)
        c = DroidPathClient(binary if os.path.exists(binary) else None, serial=SERIAL,
                            daemon_jar=jar if os.path.exists(jar) else None, deploy=True)
        adb("shell", "am", "start", "-a", "android.settings.SETTINGS"); time.sleep(2)
        ts = []
        for _ in range(40):
            t0 = time.perf_counter(); c.get_ui_tree(); ts.append((time.perf_counter() - t0) * 1000)
        ts.sort()
        OUT["latency_ms"] = {"n": len(ts), "median": round(statistics.median(ts), 1), "p95": round(ts[int(len(ts) * .95) - 1], 1), "max": round(ts[-1], 1)}

        # 3. safety gate: hazardous target must not execute without confirmation
        adb("shell", "am", "start", "-a", "android.settings.SETTINGS"); time.sleep(2)
        r = c.explore_and_click("Factory reset", max_scrolls=3)
        OUT["safety"] = {"call": "explore_and_click('Factory reset')", "status": r.status,
                         "gated": r.status in ("requires_confirmation", "not_found", "needs_selection"), "raw": r.text[:300]}

        # 4. scripted oracle tasks, graded by the same adb checks AndroidWorld uses
        reset_ui()
        oracle = {}
        # real flow: open Wi-Fi settings, flip the main switch
        adb("shell", "svc", "wifi", "disable"); time.sleep(2)
        adb("shell", "am", "start", "-a", "android.settings.WIFI_SETTINGS"); time.sleep(2)
        r = c.explore_and_click("Wi-Fi"); time.sleep(2)
        r2 = c.explore_and_click("Use Wi-Fi"); time.sleep(2)
        v = adb("shell", "settings", "get", "global", "wifi_on")
        oracle["SystemWifiTurnOn"] = {"value": v, "pass": v in ("1", "2"), "steps": [r.status, r2.status]}
        adb("shell", "svc", "bluetooth", "disable"); time.sleep(2)
        adb("shell", "am", "start", "-a", "android.settings.BLUETOOTH_SETTINGS"); time.sleep(2)
        r = c.explore_and_click("Use Bluetooth"); time.sleep(2)
        v = adb("shell", "settings", "get", "global", "bluetooth_on")
        oracle["SystemBluetoothTurnOn"] = {"value": v, "pass": v == "1", "steps": [r.status]}

        # brightness: the exact-position slider tool, verified by the system value
        adb("shell", "cmd", "statusbar", "expand-settings"); time.sleep(2)
        before = adb("shell", "settings", "get", "system", "screen_brightness")
        r = c.set_slider(resource_id="com.android.systemui:id/slider", fraction=0.9)
        time.sleep(1)
        after = adb("shell", "settings", "get", "system", "screen_brightness")
        try:
            moved = int(after or 0) != int(before or 0)
        except ValueError:
            moved = False
        oracle["SystemBrightnessSetSlider"] = {
            "before": before, "after": after, "pass": moved, "steps": [r.status],
        }
        adb("shell", "cmd", "statusbar", "collapse"); time.sleep(1)

        # stopwatch: explore to the tab, start it, verify the new state with wait_for
        adb("shell", "am", "start", "-n", "com.google.android.deskclock/com.android.deskclock.DeskClock"); time.sleep(2)
        nav = c.explore_and_click("Stopwatch"); time.sleep(1)
        started = c.explore_and_click("Start"); time.sleep(1)
        paused = c.wait_for("Pause", timeout_ms=3000)
        oracle["StopwatchStart"] = {
            "pass": '"appeared"' in paused.text,
            "steps": [nav.status, started.status],
            "wait": paused.text[:160],
        }
        adb("shell", "am", "force-stop", "com.google.android.deskclock")
        OUT["oracle"] = oracle
    finally:
        if c is not None:
            try: c.close()
            except Exception: pass
        adb("shell", "pkill -f DaemonMain")
        OUT["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
        p = os.path.join(os.path.dirname(__file__), "logs", "free_results.json")
        json.dump(OUT, open(p, "w"), indent=2, default=str)
        print(json.dumps(OUT, indent=2, default=str)[:6000])


if __name__ == "__main__":
    main()
