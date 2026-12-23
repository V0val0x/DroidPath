#!/usr/bin/env python3
"""How much text does each Android-control tool return for the same screen, and what does it keep?

    compare.py capture --out DIR --binary BIN --jar JAR [--third-party DIR]   # needs the emulator
    compare.py report DIR --json results/DATE.json --markdown table.md        # offline, needs tiktoken

`capture` opens each screen once and reads it with every tool in turn, without leaving the screen, and takes a
raw `uiautomator dump` before the first and after the last tool. Only one process can own Android's
UiAutomation, so the previous tool's on-device helper is stopped before the next one reads.
Without --third-party it covers the raw dump and DroidPath only. See README.md for the third-party setup.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, NamedTuple, Optional

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SERIAL = "emulator-5554"

# ------------------------------------------------------------------ screens
# name: (shell commands, a text that is on the screen once it is open). "tap:X" taps the node labelled X.
MONKEY = "monkey --pct-syskeys 0 -p {} -c android.intent.category.LAUNCHER 1"
SCREENS: dict[str, tuple[list[str], str]] = {
    "settings_home": (["am start -S -a android.settings.SETTINGS"], "Network & internet"),
    "settings_wifi": (["am start -S -a android.settings.WIFI_SETTINGS"], "Network preferences"),
    "settings_display": (["am start -S -a android.settings.DISPLAY_SETTINGS"], "Brightness level"),
    "settings_all_apps": (["am start -S -a android.settings.MANAGE_ALL_APPLICATIONS_SETTINGS"], "Android Auto"),
    "app_info": (["am start -S -a android.settings.APPLICATION_DETAILS_SETTINGS -d package:org.tasks"], "App info"),
    "uninstall_dialog": (
        ["am start -S -a android.settings.APPLICATION_DETAILS_SETTINGS -d package:org.tasks", "tap:Uninstall"],
        "Cancel",
    ),
    "internet_panel": (["am start -a android.settings.panel.action.INTERNET_CONNECTIVITY"], "Done"),
    "contacts_list": (
        ["am force-stop com.google.android.contacts",
         "am start -a android.intent.action.VIEW -t vnd.android.cursor.dir/contact"], "Contacts"),
    "contact_new": (
        ["am force-stop com.google.android.contacts",
         "am start -a android.intent.action.INSERT -t vnd.android.cursor.dir/contact"], "Create contact"),
    "calendar_month": (
        ["am force-stop com.simplemobiletools.calendar.pro", MONKEY.format("com.simplemobiletools.calendar.pro")],
        "December"),
    "clock": (["am force-stop com.google.android.deskclock", MONKEY.format("com.google.android.deskclock")], "Alarm"),
    "files": (
        ["am force-stop com.google.android.documentsui", MONKEY.format("com.google.android.documentsui")],
        "Files in Downloads"),
    "dialer": (
        ["am force-stop com.google.android.dialer", "am start -a android.intent.action.DIAL"], "backspace"),
    "chrome_page": (
        ["am force-stop com.android.chrome",
         "am start -a android.intent.action.VIEW -d https://example.com com.android.chrome"], "Example Domain"),
}

# ------------------------------------------------------------------ third-party tools
# argv relative to the --third-party directory; `run.sh` there strips secrets, USB and the network.
AGENT_DEVICE = "agent-device/node_modules/.bin/agent-device"
AD_ARGS = {"platform": "android", "serial": SERIAL, "session": "cmp", "forceFull": True}
THIRD_PARTY: dict[str, dict[str, Any]] = {
    "android-mcp": {"mcp": ["android-mcp/bin/android-mcp"], "tool": "Snapshot", "args": {}},
    "mobile-mcp": {
        "mcp": ["mobile-mcp/node_modules/.bin/mcp-server-mobile"],
        "tool": "mobile_list_elements_on_screen", "args": {"device": "AndroidWorldAvd"},
    },
    "uiautomator2": {"cli": ["uiautomator2/bin/u2cli", "dump-hierarchy"]},
    "agent-device": {
        "mcp": [AGENT_DEVICE, "mcp"], "tool": "snapshot", "args": AD_ARGS,
        "meta": [AGENT_DEVICE, "snapshot", "--json", "--force-full"],
    },
    "agent-device-i": {
        "mcp": [AGENT_DEVICE, "mcp"], "tool": "snapshot", "args": {**AD_ARGS, "interactiveOnly": True},
        "meta": [AGENT_DEVICE, "snapshot", "-i", "--json", "--force-full"],
    },
    "mobilerun": {"cli": ["mobilerun/bin/mobilerun", "device", "screen", "ui", "-d", SERIAL]},
}
HELPERS = (
    "pkill -f '[c]om.mobilenext.mobilecli.DeviceServer'; pkill -f '[c]om.github.uiautomator2.Console'; "
    "pkill -f '[D]aemonMain'; am force-stop com.callstack.agentdevice.snapshothelper"
)


def mcp_call(argv: list[str], tool: str, arguments: dict[str, Any], cwd: str, timeout: float = 90) -> str:
    """One stdio MCP session, one tool call; returns the text a client would hand to the model."""
    proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    assert proc.stdin and proc.stdout
    import threading

    timer = threading.Timer(timeout, proc.kill)
    timer.start()

    def send(message: dict[str, Any]) -> None:
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        proc.stdin.flush()

    def receive(ident: int) -> dict[str, Any]:
        for line in proc.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if message.get("id") == ident:
                return message
        raise RuntimeError(f"{argv[1]} ended without answering")

    try:
        send({"id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "compare", "version": "1"}}})
        receive(1)
        send({"method": "notifications/initialized"})
        send({"id": 2, "method": "tools/call", "params": {"name": tool, "arguments": arguments}})
        answer = receive(2)
        result = answer.get("result")
        if not result or result.get("isError"):
            raise RuntimeError(json.dumps(answer)[:400])
        return "\n".join(part["text"] for part in result["content"] if part.get("type") == "text")
    finally:
        timer.cancel()
        proc.kill()


def capture(options: argparse.Namespace) -> None:
    sys.path[:0] = [str(REPO / "benchmarks/common"), str(REPO / "packages/droidpath-sdk-python/src")]
    from device_guard import DeviceGuard

    out = Path(options.out)
    root = options.third_party and str(Path(options.third_party).resolve())
    guard = DeviceGuard(SERIAL)

    def raw_dump() -> str:
        for _ in range(4):
            xml = guard.shell("rm -f /sdcard/cmp.xml; uiautomator dump /sdcard/cmp.xml >/dev/null; cat /sdcard/cmp.xml")
            if xml.startswith("<?xml"):
                return xml
            time.sleep(2)
        raise RuntimeError("uiautomator dump gave no XML")

    def release() -> None:
        guard.shell(HELPERS)
        time.sleep(1.5)

    def third_party(spec: dict[str, Any]) -> tuple[str, Optional[str]]:
        def run(argv: list[str]) -> str:
            done = subprocess.run([f"{root}/run.sh", *argv], cwd=root, capture_output=True, text=True, timeout=120)
            if done.returncode or not done.stdout.strip():
                raise RuntimeError((done.stderr or done.stdout)[-400:])
            return done.stdout

        text = run(spec["cli"]) if "cli" in spec else mcp_call(
            [f"{root}/run.sh", *spec["mcp"]], spec["tool"], spec["args"], root)
        meta = spec.get("meta") and run([*spec["meta"], "--session", "cmp", "--platform", "android", "--serial", SERIAL])
        return text, meta

    def droidpath(anchor: str) -> tuple[str, str]:
        client = guard.make_client(options.binary, options.jar)
        try:
            tree = client.get_ui_tree()
            # android_wait_for changes nothing, so its answer is the include_screen text of this very screen.
            screen = client.call_tool("android_wait_for", {"text": anchor, "include_screen": True})
            if tree.is_error or screen.is_error or '"screen"' not in screen.text:
                raise RuntimeError(f"droidpath: {screen.text[:300]}")
            return tree.text, screen.text
        finally:
            client.close()

    wanted = options.screens.split(",") if options.screens else list(SCREENS)
    failures = 0
    for name in wanted:
        steps, anchor = SCREENS[name]
        folder = out / name
        folder.mkdir(parents=True, exist_ok=True)
        release()
        guard.shell("input keyevent HOME")
        for step in steps:
            if step.startswith("tap:"):
                node = next(n for n in ET.fromstring(raw_dump()).iter("node") if n.get("text") == step[4:])
                x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds", "")))
                step = f"input tap {(x1 + x2) // 2} {(y1 + y2) // 2}"
            guard.shell(step)
            time.sleep(4)
        (folder / "raw.xml").write_text(raw_dump())
        for tool, spec in (THIRD_PARTY if root else {}).items():
            for attempt in range(3):  # a helper sometimes needs a second start after another one was stopped
                release()
                try:
                    text, meta = third_party(spec)
                except (RuntimeError, subprocess.TimeoutExpired) as error:
                    print(f"{name}: {tool}: attempt {attempt + 1}: {error}", file=sys.stderr)
                    continue
                (folder / f"{tool}.txt").write_text(text)
                if meta:
                    nodes = json.loads(meta)["data"]["nodes"]
                    rects = {n["ref"].lstrip("@"): n.get("rect") for n in nodes if n.get("ref")}
                    (folder / f"{tool}.meta.json").write_text(json.dumps(rects) + "\n")
                break
            else:
                failures += 1
        release()
        tree, screen = droidpath(anchor)
        (folder / "droidpath-tree.txt").write_text(tree)
        (folder / "droidpath-screen.txt").write_text(screen)
        release()
        after = raw_dump()
        if not same_screen((folder / "raw.xml").read_text(), after):
            (folder / "raw_after.xml").write_text(after)  # its presence marks a screen that changed meanwhile
        print(f"{name}: done", flush=True)
    guard.stop_daemon()
    guard.close()
    if failures:
        sys.exit(f"{failures} captures failed")


# ------------------------------------------------------------------ parsing
class Element(NamedTuple):
    labels: tuple[str, ...]
    box: Optional[tuple[int, int, int, int]]
    center: Optional[tuple[float, float]]


def boxed(labels: list[str], box: tuple[int, int, int, int]) -> Element:
    return Element(tuple(labels), box, ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2))


def numbers(text: str) -> tuple[int, ...]:
    return tuple(map(int, re.findall(r"-?\d+", text)))


def parse_raw(text: str, _: Optional[str] = None) -> list[Element]:
    return [boxed([n.get("text", ""), n.get("content-desc", "")], numbers(n.get("bounds", "")))  # type: ignore[arg-type]
            for n in ET.fromstring(text).iter("node")]


def parse_droidpath_tree(text: str, _: Optional[str]) -> list[Element]:
    data = json.loads(text)
    nodes = data["nodes"] if isinstance(data, dict) else data
    return [boxed([n["text"], n["content_desc"]], numbers(n["bounds"])) for n in nodes]  # type: ignore[arg-type]


STRING = r'"(?:[^"\\]|\\.)*"'


def parse_droidpath_screen(text: str, _: Optional[str]) -> list[Element]:
    elements = []
    # One element starts at each "x,y Class"; labels may hold line breaks.
    for part in re.split(r"\n(?=-?\d+,-?\d+ \w)", json.loads(text)["screen"])[1:]:
        x, y = numbers(part.split(" ", 1)[0])
        elements.append(Element((part,), None, (x, y)))
    return elements


def parse_mobile_mcp(text: str, _: Optional[str]) -> list[Element]:
    elements = []
    for line in text.splitlines()[1:]:
        labels = [json.loads(v) for v in re.findall(rf"\b(?:text|label|name|value)=({STRING})", line)]
        at = re.search(r" at=(-?\d+),(-?\d+) size=(\d+)x(\d+)", line)
        assert at, line
        x, y, w, h = map(int, at.groups())
        elements.append(boxed(labels, (x, y, x + w, y + h)))
    return elements


def parse_android_mcp(text: str, _: Optional[str]) -> list[Element]:
    head, *rows = text.splitlines()
    name, ident = head.index("Name"), head.index("ResourceId")
    elements = []
    for row in rows:
        at = re.search(r"\((-?\d+),(-?\d+)\)\s+(?:yes|no)$", row)
        assert at, row
        elements.append(Element((row[name:ident].strip(),), None, (int(at[1]), int(at[2]))))
    return elements


def parse_uiautomator2(text: str, _: Optional[str]) -> list[Element]:
    elements = []
    for part in re.split(r"\n(?= *(?:\w+\.)+[\w$.]+ )", text)[1:]:  # labels may hold line breaks
        box = re.findall(r"\[(-?\d+,-?\d+,-?\d+,-?\d+)\]", part)[-1]
        elements.append(boxed([part.rsplit("[" + box, 1)[0]], numbers(box)))  # type: ignore[arg-type]
    return elements


def parse_mobilerun(text: str, _: Optional[str]) -> list[Element]:
    elements = []
    for part in re.split(r"\n(?=\d+\. )", text)[1:]:
        box = re.findall(r"\((-?\d+,-?\d+,-?\d+,-?\d+)\)", part)[-1]
        elements.append(boxed([part.rsplit("- (", 1)[0]], numbers(box)))  # type: ignore[arg-type]
    return elements


def parse_agent_device(text: str, meta: Optional[str]) -> list[Element]:
    """The text has refs, not coordinates. The same snapshot as JSON says where each printed ref is."""
    rects = json.loads(meta or "")
    elements = []
    for part in re.split(r"\n(?= *@e\d+ )", text)[1:]:
        ref = re.match(r" *@(e\d+) ", part)
        assert ref
        rect = rects[ref[1]]
        box = rect and tuple(round(v) for v in (
            rect["x"], rect["y"], rect["x"] + rect["width"], rect["y"] + rect["height"]))
        elements.append(boxed([part], box) if box else Element((part,), None, None))  # type: ignore[arg-type]
    return elements


def mobilerun_model_text(text: str) -> str:
    """The CLI indents the model-facing text by two spaces and adds a state line for people; undo both."""
    body = text.rsplit("\n\nPhone state: ", 1)[0]
    return "\n".join(line[2:] for line in body.split("\n"))


class Tool(NamedTuple):
    title: str
    parse: Callable[[str, Optional[str]], list[Element]]
    file: str


TOOLS: dict[str, Tool] = {
    "raw": Tool("raw `uiautomator dump` XML", parse_raw, "raw.xml"),
    "droidpath-tree": Tool("DroidPath `android_get_ui_tree`", parse_droidpath_tree, "droidpath-tree.txt"),
    "droidpath-screen": Tool("DroidPath `include_screen`", parse_droidpath_screen, "droidpath-screen.txt"),
    "agent-device-i": Tool("agent-device `snapshot`, interactive only", parse_agent_device, "agent-device-i.txt"),
    "agent-device": Tool("agent-device `snapshot`", parse_agent_device, "agent-device.txt"),
    "android-mcp": Tool("Android-MCP `Snapshot`", parse_android_mcp, "android-mcp.txt"),
    "mobilerun": Tool("Mobilerun `device screen ui`", parse_mobilerun, "mobilerun.txt"),
    "mobile-mcp": Tool("mobile-mcp `mobile_list_elements_on_screen`", parse_mobile_mcp, "mobile-mcp.txt"),
    "uiautomator2": Tool("uiautomator2 `u2cli dump-hierarchy`", parse_uiautomator2, "uiautomator2.txt"),
}


# ------------------------------------------------------------------ scoring
def squash(text: str) -> str:
    return " ".join(text.split())


def reference(xml: str) -> tuple[set[str], list[tuple[int, int, int, int]]]:
    """Visible labels and boxes of the clickable, checkable, scrollable and editable nodes of the raw dump."""
    labels, boxes = set(), []
    for node in ET.fromstring(xml).iter("node"):
        box = numbers(node.get("bounds", ""))
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        found = {squash(v) for v in (node.get("text", ""), node.get("content-desc", "")) if v.strip()}
        labels |= {v for v in found if not re.fullmatch(r"\d+:\d\d", v)}  # a clock may tick between two reads
        flags = any(node.get(flag) == "true" for flag in ("clickable", "checkable", "scrollable"))
        if (flags or node.get("class", "").endswith("EditText")) and box not in boxes:
            boxes.append(box)
    return labels, boxes  # type: ignore[return-value]


def kept_boxes(elements: list[Element], boxes: list[tuple[int, int, int, int]]) -> set[tuple[int, int, int, int]]:
    """Reference boxes that some listed element lets an agent act on.

    Kept means: an element with the same box, or the same centre (3 px), or whose centre is a tap that lands in
    the box with no smaller interactive box taking it. The same rule for every tool.
    """
    kept = set()
    for element in elements:
        if not element.center:
            continue
        x, y = element.center
        for box in boxes:
            same_box = element.box and all(abs(a - b) <= 3 for a, b in zip(element.box, box))
            if same_box or (abs((box[0] + box[2]) / 2 - x) <= 3 and abs((box[1] + box[3]) / 2 - y) <= 3):
                kept.add(box)
        hit = [b for b in boxes if b[0] <= x < b[2] and b[1] <= y < b[3]]
        if hit:
            kept.add(min(hit, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])))
    return kept


def label_kept(label: str, blob: list[str]) -> bool:
    if len(label) > 3:
        return any(label in text for text in blob)
    # "1" would match almost anything, so a short label has to stand on its own.
    return any(re.search(rf"(?<!\w){re.escape(label)}(?!\w)", text) for text in blob)


def without_coordinates(text: str) -> str:
    return re.sub(r"^-?\d+,-?\d+ |\[-?\d+,-?\d+\]\[-?\d+,-?\d+\]$|^\s*@e\d+ |^\d+\. ", "", text)


def masked(labels: set[str]) -> set[str]:
    return {re.sub(r"\d+", "#", label) for label in labels}


def same_screen(before: str, after: str) -> bool:
    """Same labels, digits aside (the clock moves on), and the same interactive boxes."""
    (labels, boxes), (labels_after, boxes_after) = reference(before), reference(after)
    return masked(labels) == masked(labels_after) and set(boxes) == set(boxes_after)


def report(options: argparse.Namespace) -> None:
    import tiktoken

    encoders = {name: tiktoken.get_encoding(name) for name in ("o200k_base", "cl100k_base")}
    folder = Path(options.dir)
    results: dict[str, Any] = {"screens": {}, "average": {}}
    for name in (n for n in SCREENS if (folder / n).is_dir()):
        xml = (folder / name / "raw.xml").read_text()
        labels, boxes = reference(xml)
        row: dict[str, Any] = {
            "labels": len(labels), "interactive": len(boxes),
            "same_screen": not (folder / name / "raw_after.xml").exists(), "tools": {},
        }
        for key, tool in TOOLS.items():
            path = folder / name / tool.file
            if not path.exists():
                continue
            text = path.read_text()
            if key == "mobilerun":
                text = mobilerun_model_text(text)
            meta = path.with_name(path.stem + ".meta.json")
            elements = tool.parse(text, meta.read_text() if meta.exists() else None)
            blob = [squash(without_coordinates(label)) for element in elements for label in element.labels]
            blob += [value.replace('\\"', '"') for value in blob if '\\"' in value]
            lost = sorted(label for label in labels if not label_kept(label, blob))
            kept = kept_boxes(elements, boxes)
            tokens = {enc: len(e.encode(text, disallowed_special=())) for enc, e in encoders.items()}
            row["tools"][key] = {
                "bytes": len(text.encode()), "chars": len(text), "chars_div_4": round(len(text) / 4),
                **tokens, "elements": len(elements),
                "interactive_kept": len(kept), "interactive_recall": round(len(kept) / len(boxes), 3),
                "label_recall": round(1 - len(lost) / len(labels), 3),
                "tokens_per_kept_interactive": round(tokens["o200k_base"] / max(1, len(kept)), 1),
                "lost_labels": lost, "lost_interactive": [list(b) for b in boxes if b not in kept],
            }
        results["screens"][name] = row
    for key in TOOLS:
        rows = [s["tools"][key] for s in results["screens"].values() if key in s["tools"]]
        if not rows:
            continue
        fields = ("bytes", "chars", "chars_div_4", *encoders)
        average: dict[str, Any] = {field: round(statistics.mean(r[field] for r in rows)) for field in fields}
        total = sum(s["interactive"] for s in results["screens"].values() if key in s["tools"])
        kept_total = sum(r["interactive_kept"] for r in rows)
        average["screens"] = len(rows)
        average["interactive_recall"] = round(kept_total / total, 3)
        all_labels = sum(s["labels"] for s in results["screens"].values() if key in s["tools"])
        average["label_recall"] = round(1 - sum(len(r["lost_labels"]) for r in rows) / all_labels, 3)
        average["tokens_per_kept_interactive"] = round(sum(r["o200k_base"] for r in rows) / kept_total, 1)
        results["average"][key] = average
    Path(options.json).write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n")
    Path(options.markdown).write_text(markdown(results))
    print(markdown(results))


def markdown(results: dict[str, Any]) -> str:
    lines = [
        "| Output | Tokens (o200k) | Tokens (cl100k) | Chars / 4 | Bytes | Interactive kept | Labels kept "
        "| Tokens per kept interactive element |", "| --- | " + "---: | " * 6 + "---: |",
    ]
    for key, a in sorted(results["average"].items(), key=lambda kv: kv[1]["o200k_base"]):
        lines.append(
            f"| {TOOLS[key].title} | {a['o200k_base']} | {a['cl100k_base']} | {a['chars_div_4']} | {a['bytes']} | "
            f"{a['interactive_recall']:.0%} | {a['label_recall']:.0%} | {a['tokens_per_kept_interactive']} |")
    keys = [k for k in TOOLS if k in results["average"]]
    lines += ["", "Per screen: o200k tokens (interactive kept / labels kept, in percent).", "",
              "| Screen | " + " | ".join(keys) + " |", "| --- | " + "---: | " * (len(keys) - 1) + "---: |"]
    for name, row in results["screens"].items():
        cells = []
        for key in keys:
            t = row["tools"].get(key)
            cells.append(f"{t['o200k_base']} ({t['interactive_recall'] * 100:.0f}/{t['label_recall'] * 100:.0f})" if t else "failed")
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True)
    cap = commands.add_parser("capture")
    cap.add_argument("--out", required=True)
    cap.add_argument("--binary", required=True)
    cap.add_argument("--jar", default=str(REPO / "packages/droidpath-cli/assets/android-daemon.jar"))
    cap.add_argument("--third-party", help="directory made by setup_third_party.sh")
    cap.add_argument("--screens", help="comma-separated subset")
    cap.set_defaults(run=capture)
    rep = commands.add_parser("report")
    rep.add_argument("dir")
    rep.add_argument("--json", required=True)
    rep.add_argument("--markdown", required=True)
    rep.set_defaults(run=report)
    options = parser.parse_args()
    options.run(options)


if __name__ == "__main__":
    main()
