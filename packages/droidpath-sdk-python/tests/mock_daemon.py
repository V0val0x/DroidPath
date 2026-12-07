"""Threaded NDJSON mock of the on-device ``android-daemon`` for integration tests."""

from __future__ import annotations

import contextlib
import json
import socket
import socketserver
import threading
import time
from typing import Any, Dict, List, Optional, Set

PACKAGE = "com.android.settings"


def _node(
    index: int,
    text: str,
    *,
    clickable: bool = True,
    scrollable: bool = False,
    resource_id: str = "",
    bounds: Optional[str] = None,
    class_name: str = "android.widget.TextView",
) -> Dict[str, Any]:
    left, top, right, bottom = 40, 120 + index * 150, 1000, 250 + index * 150
    if bounds is None:
        bounds = f"[{left},{top}][{right},{bottom}]"
    return {
        "index": index,
        "text": text,
        "resource_id": resource_id or f"{PACKAGE}:id/row_{index}",
        "content_desc": "",
        "class": class_name,
        "clickable": clickable,
        "scrollable": scrollable,
        "bounds": bounds,
        "center_x": (left + right) // 2,
        "center_y": (top + bottom) // 2,
        "node_id": index + 1,
        "parent_id": None,
        "window_id": 1,
        "child_index": index,
        "depth": 1,
        "package_name": PACKAGE,
        "editable": False,
        "focused": False,
        "checked": False,
        "enabled": True,
        "visible": True,
    }


def _screen(title: str, items: List[str]) -> List[Dict[str, Any]]:
    nodes = [_node(0, title, clickable=False)]
    for offset, item in enumerate(items, start=1):
        nodes.append(_node(offset, item))
    nodes.append(
        _node(
            len(items) + 1,
            "",
            scrollable=True,
            class_name="androidx.recyclerview.widget.RecyclerView",
        )
    )
    return nodes


SCREENS: Dict[str, List[Dict[str, Any]]] = {
    "Settings": _screen(
        "Settings",
        ["Network & internet", "Display", "Battery", "Apps", "About phone"],
    ),
    "Display": _screen(
        "Display",
        ["Dark theme", "Night Light", "Brightness level", "Screen timeout"],
    ),
    "Night Light": _screen("Night Light", ["Schedule", "Turn on now"]),
    "Network & internet": _screen(
        "Network & internet",
        ["Internet", "Wi-Fi", "Mobile network", "Airplane mode"],
    ),
    "Internet": _screen("Internet", ["Wi-Fi", "Mobile data", "Network preferences"]),
    "Wi-Fi": _screen("Wi-Fi", ["Wi-Fi preferences", "Saved networks"]),
    "Battery": _screen("Battery", ["Battery Saver", "Battery usage", "Charging"]),
    "Battery Saver": _screen("Battery Saver", ["Use Battery Saver", "Schedule"]),
    "Apps": _screen("Apps", ["See all apps", "Default apps", "Notifications"]),
    "Notifications": _screen("Notifications", ["App notifications", "Notification history"]),
    "About phone": _screen("About phone", ["Device name", "Android version", "Build number"]),
}


class _Handler(socketserver.BaseRequestHandler):
    daemon: MockAndroidDaemon

    def handle(self) -> None:
        self.daemon = self.server.daemon  # type: ignore[attr-defined]
        self.daemon.clients.add(self.request)
        try:
            self._send(
                {
                    "type": "hello",
                    "protocol_version": 1,
                    "format": "ndjson/1",
                    "sdk_int": 34,
                    "device_model": "MockAndroid",
                    "pid": 4242,
                    "capabilities": ["input", "hybrid_vision"],
                    "daemon_version": "2.4.0",
                }
            )
            self._send_snapshot("initial")
            buffer = b""
            while True:
                chunk = self.request.recv(65536)
                if not chunk:
                    return
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        command = json.loads(line)
                    except ValueError:
                        continue
                    self._handle_command(command)
        finally:
            self.daemon.clients.discard(self.request)

    def _send(self, payload: Dict[str, Any]) -> None:
        with contextlib.suppress(OSError):
            self.request.sendall(json.dumps(payload).encode("utf-8") + b"\n")

    def _send_snapshot(self, reason: str) -> None:
        self._send(self.daemon.snapshot_payload(reason))

    def _handle_command(self, command: Dict[str, Any]) -> None:
        cmd = command.get("cmd")
        self.daemon.commands.append(command)
        if cmd == "ping":
            self._send({"type": "pong", "ts_ms": int(time.time() * 1000)})
            return
        if cmd == "snapshot":
            self._send_snapshot("requested")
            return
        if cmd in {"tap", "swipe", "keyevent"}:
            if cmd == "tap":
                self.daemon.handle_tap(int(command.get("x", -1)), int(command.get("y", -1)))
            self._send(
                {
                    "type": "input_result",
                    "id": command.get("id", 0),
                    "cmd": cmd,
                    "ok": True,
                    "elapsed_ms": 3,
                    "ts_ms": int(time.time() * 1000),
                }
            )
            self._send_snapshot("window_event")
            return
        if cmd == "capture_vision":
            if self.daemon.secure_screen:
                self._send(
                    {
                        "type": "vision_frame",
                        "id": command.get("id", 0),
                        "ok": False,
                        "blocked_reason": "FLAG_SECURE",
                        "mime_type": "image/jpeg",
                        "width": 0,
                        "height": 0,
                        "quality": 0,
                        "byte_length": 0,
                        "elapsed_ms": 1,
                    }
                )
            else:
                self._send(
                    {
                        "type": "vision_frame",
                        "id": command.get("id", 0),
                        "ok": True,
                        "data_base64": "aGVsbG8=",
                        "mime_type": "image/jpeg",
                        "width": 540,
                        "height": 1200,
                        "quality": 50,
                        "byte_length": 5,
                        "elapsed_ms": 4,
                    }
                )
            return
        if cmd == "shutdown":
            self.daemon.stop()
            return


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    daemon: MockAndroidDaemon


class MockAndroidDaemon:
    """Loopback NDJSON daemon that emulates Settings navigation."""

    def __init__(self, *, secure_screen: bool = False, start_screen: str = "Settings") -> None:
        self.screens = SCREENS
        self.current_screen = start_screen if start_screen in SCREENS else "Settings"
        self.package = PACKAGE
        self.secure_screen = secure_screen
        self.lock = threading.RLock()
        self.clients: Set[socket.socket] = set()
        self.commands: List[Dict[str, Any]] = []
        self._seq = 1
        self._server = _Server(("127.0.0.1", 0), _Handler)
        self._server.daemon = self
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    def next_seq(self) -> int:
        with self.lock:
            value = self._seq
            self._seq += 1
            return value

    def snapshot_payload(self, reason: str) -> Dict[str, Any]:
        """Build a snapshot message for the current screen."""
        with self.lock:
            nodes = self.screens[self.current_screen]
            return {
                "type": "snapshot",
                "seq": self.next_seq(),
                "ts_ms": int(time.time() * 1000),
                "reason": reason,
                "package": self.package,
                "window_id": 1,
                "secure_screen": self.secure_screen,
                "node_count": len(nodes),
                "nodes": nodes,
            }

    def handle_tap(self, x: int, y: int) -> None:
        with self.lock:
            for node in self.screens[self.current_screen]:
                if not node["clickable"]:
                    continue
                bounds = node["bounds"]
                left, top, right, bottom = (
                    int(bounds[1 : bounds.index("]")].split(",")[0]),
                    int(bounds[1 : bounds.index("]")].split(",")[1]),
                    int(bounds[bounds.index("]") + 2 : -1].split(",")[0]),
                    int(bounds[bounds.index("]") + 2 : -1].split(",")[1]),
                )
                if left <= x <= right and top <= y <= bottom:
                    text = node["text"] or node.get("content_desc", "")
                    if text in self.screens:
                        self.current_screen = text
                    return

    def reset(self, screen: str = "Settings") -> None:
        """Move the fake device to *screen* and push a fresh snapshot to clients."""
        with self.lock:
            self.current_screen = screen if screen in self.screens else "Settings"
            self.commands.clear()
            payload = self.snapshot_payload("reset")
            clients = list(self.clients)
        encoded = json.dumps(payload).encode("utf-8") + b"\n"
        for client in clients:
            with contextlib.suppress(OSError):
                client.sendall(encoded)

    def start(self) -> MockAndroidDaemon:
        self._thread.start()
        return self

    def stop(self) -> None:
        with contextlib.suppress(Exception):
            self._server.shutdown()
        self._server.server_close()
        for client in list(self.clients):
            with contextlib.suppress(OSError):
                client.close()

    def __enter__(self) -> MockAndroidDaemon:
        return self.start()

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.stop()
