"""Chrome DevTools Protocol bridge for web content on Android.

DroidPath's accessibility tree sees Chrome's native UI but treats a WebView as
one opaque node. This module reaches the page itself through Chrome's existing
``chrome_devtools_remote`` socket:

    with BrowserSession() as browser:
        tab = browser.tabs()[0]
        print(browser.page_text(tab))
        browser.click(tab, "a")

The only host-side state is a temporary ``adb forward`` created on entry and
removed on exit. Nothing in Chrome is reconfigured; an accessibility tree read
enables the CDP domain for one connection and disables it again before closing.
Requires a local ``adb`` (not available in relay-only mode) and Chrome with USB
debugging enabled.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import socket
import struct
import subprocess
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from .errors import DroidPathConnectionError, DroidPathError

CHROME_DEVTOOLS_SOCKET = "chrome_devtools_remote"
_DEFAULT_TIMEOUT = 10.0
_WEBSOCKET_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_OPCODE_TEXT = 0x1
_OPCODE_BINARY = 0x2
_OPCODE_CLOSE = 0x8
_OPCODE_PING = 0x9
_OPCODE_PONG = 0xA


class BrowserError(DroidPathError):
    """Chrome DevTools Protocol or adb failure."""


@dataclass(frozen=True)
class BrowserTab:
    """One inspectable Chrome tab."""

    id: str
    title: str
    url: str
    websocket_url: str

    @property
    def is_page(self) -> bool:
        return self.url.startswith(("http://", "https://", "file://", "chrome://"))


def parse_tabs(payload: Any) -> List[BrowserTab]:
    """Convert Chrome's ``/json`` payload into typed tabs."""
    if not isinstance(payload, list):
        raise BrowserError("Chrome /json returned a non-list payload")
    tabs: List[BrowserTab] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        if item.get("type") not in (None, "page"):
            continue
        ws_url = item.get("webSocketDebuggerUrl")
        if not isinstance(ws_url, str) or not ws_url:
            continue
        tabs.append(
            BrowserTab(
                id=str(item.get("id", "")),
                title=str(item.get("title", "")),
                url=str(item.get("url", "")),
                websocket_url=ws_url,
            )
        )
    return tabs


def pick_tab(
    tabs: Sequence[BrowserTab],
    *,
    url_prefix: Optional[str] = None,
    title_contains: Optional[str] = None,
) -> BrowserTab:
    """Pick the first tab matching the filters, or the first page tab."""
    for tab in tabs:
        if url_prefix and not tab.url.startswith(url_prefix):
            continue
        if title_contains and title_contains.lower() not in tab.title.lower():
            continue
        return tab
    raise BrowserError("no matching Chrome tab found")


class _WebSocket:
    """Minimal RFC 6455 client (text frames only) with no third-party deps."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock
        self._buffer = b""

    @classmethod
    def connect(cls, url: str, timeout: float = _DEFAULT_TIMEOUT) -> _WebSocket:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "ws":
            raise BrowserError(f"only ws:// DevTools URLs are supported, got {url!r}")
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        )
        try:
            sock.sendall(request.encode("ascii"))
            headers = cls._read_headers(sock)
            status = headers.split("\r\n", 1)[0]
            if " 101 " not in status:
                raise BrowserError(f"DevTools websocket upgrade failed: {status}")
            expected = base64.b64encode(
                hashlib.sha1((key + _WEBSOCKET_GUID).encode("ascii")).digest()
            ).decode("ascii")
            accept = ""
            for line in headers.split("\r\n")[1:]:
                if line.lower().startswith("sec-websocket-accept:"):
                    accept = line.split(":", 1)[1].strip()
            if accept != expected:
                raise BrowserError("DevTools websocket accept key mismatch")
        except BaseException:
            sock.close()
            raise
        return cls(sock)

    @staticmethod
    def _read_headers(sock: socket.socket) -> str:
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = sock.recv(4096)
            if not chunk:
                raise BrowserError("DevTools closed during websocket upgrade")
            data += chunk
            if len(data) > 64 * 1024:
                raise BrowserError("DevTools websocket headers too large")
        return data.split(b"\r\n\r\n", 1)[0].decode("latin-1")

    def send_text(self, text: str) -> None:
        self._send_frame(_OPCODE_TEXT, text.encode("utf-8"))

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        mask = os.urandom(4)
        header = bytearray()
        header.append(0x80 | opcode)
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length <= 0xFFFF:
            header.append(0x80 | 126)
            header.extend(struct.pack(">H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack(">Q", length))
        header.extend(mask)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def recv_text(self) -> str:
        while True:
            opcode, payload = self._read_frame()
            if opcode == _OPCODE_TEXT:
                return payload.decode("utf-8")
            if opcode == _OPCODE_BINARY:
                return payload.decode("utf-8", "replace")
            if opcode == _OPCODE_PING:
                self._send_frame(_OPCODE_PONG, payload)
                continue
            if opcode == _OPCODE_CLOSE:
                raise BrowserError("DevTools closed the websocket")

    def _read_frame(self) -> tuple[int, bytes]:
        first = self._read_exact(2)
        opcode = first[0] & 0x0F
        masked = bool(first[1] & 0x80)
        length = first[1] & 0x7F
        if length == 126:
            length = struct.unpack(">H", self._read_exact(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", self._read_exact(8))[0]
        mask = self._read_exact(4) if masked else b""
        payload = self._read_exact(length)
        if masked:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        return opcode, payload

    def _read_exact(self, size: int) -> bytes:
        while len(self._buffer) < size:
            chunk = self._sock.recv(max(4096, size - len(self._buffer)))
            if not chunk:
                raise BrowserError("DevTools websocket closed unexpectedly")
            self._buffer += chunk
        result, self._buffer = self._buffer[:size], self._buffer[size:]
        return result

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._send_frame(_OPCODE_CLOSE, struct.pack(">H", 1000))
        with contextlib.suppress(OSError):
            self._sock.close()


class BrowserSession:
    """Temporary CDP bridge to Chrome on one Android device.

    Parameters
    ----------
    serial:
        ADB serial; defaults to the only connected device.
    adb:
        ADB executable; defaults to ``DROIDPATH_ADB_PATH`` or ``adb`` on PATH.
    """

    def __init__(
        self,
        *,
        serial: Optional[str] = None,
        adb: Optional[str] = None,
        timeout: float = _DEFAULT_TIMEOUT,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self._serial = serial
        self._adb = adb
        self._timeout = timeout
        self._port: Optional[int] = None
        self._entered = False

    @property
    def port(self) -> Optional[int]:
        return self._port

    def __enter__(self) -> BrowserSession:
        adb = self._resolve_adb()
        command = [adb]
        if self._serial:
            command.extend(["-s", self._serial])
        command.extend(["forward", "tcp:0", f"localabstract:{CHROME_DEVTOOLS_SOCKET}"])
        completed = subprocess.run(command, capture_output=True, text=True, timeout=self._timeout)
        if completed.returncode != 0:
            raise DroidPathConnectionError(
                f"adb forward failed: {(completed.stderr or completed.stdout).strip()}"
            )
        raw = completed.stdout.strip().splitlines()
        try:
            self._port = int(raw[-1].strip())
        except (IndexError, ValueError) as error:
            raise DroidPathConnectionError(
                f"adb forward did not report a port: {completed.stdout!r}"
            ) from error
        self._entered = True
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self._port is not None:
            adb = self._resolve_adb()
            command = [adb]
            if self._serial:
                command.extend(["-s", self._serial])
            command.extend(["forward", "--remove", f"tcp:{self._port}"])
            try:
                subprocess.run(command, capture_output=True, text=True, timeout=self._timeout)
            finally:
                self._port = None
        self._entered = False

    def _resolve_adb(self) -> str:
        if self._adb:
            return self._adb
        env = os.environ.get("DROIDPATH_ADB_PATH")
        if env:
            return env
        return "adb"

    def _request_json(self, path: str) -> Any:
        if self._port is None:
            raise BrowserError("BrowserSession is not started; use it as a context manager")
        url = f"http://127.0.0.1:{self._port}{path}"
        try:
            with urllib.request.urlopen(url, timeout=self._timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except OSError as error:
            raise BrowserConnectionError(
                f"Chrome DevTools is not reachable at {url}: {error}"
            ) from error

    def tabs(self) -> List[BrowserTab]:
        """All inspectable Chrome tabs."""
        return parse_tabs(self._request_json("/json"))

    def _call(
        self,
        tab: BrowserTab,
        commands: Sequence[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        ws = _WebSocket.connect(tab.websocket_url, timeout=self._timeout)
        replies: List[Dict[str, Any]] = []
        try:
            for index, command in enumerate(commands, start=1):
                payload = {"id": index, **command}
                ws.send_text(json.dumps(payload))
                while True:
                    message = json.loads(ws.recv_text())
                    if message.get("id") != index:
                        continue
                    if "error" in message:
                        error = message["error"]
                        raise BrowserError(
                            f"CDP {command.get('method')} failed: {error.get('message', error)}"
                        )
                    replies.append(message.get("result", {}))
                    break
        finally:
            ws.close()
        return replies

    def evaluate(self, tab: BrowserTab, expression: str) -> Any:
        """Evaluate JavaScript in *tab* and return its JSON value."""
        replies = self._call(
            tab,
            [
                {
                    "method": "Runtime.evaluate",
                    "params": {
                        "expression": expression,
                        "returnByValue": True,
                        "awaitPromise": True,
                    },
                }
            ],
        )
        result = replies[0].get("result", {})
        if replies[0].get("exceptionDetails"):
            details = replies[0]["exceptionDetails"]
            raise BrowserError(f"JavaScript failed: {details.get('text', details)}")
        return result.get("value")

    def page_text(self, tab: Optional[BrowserTab] = None) -> str:
        """Visible page text of *tab* (defaults to the first page tab)."""
        target = tab or pick_tab(self.tabs())
        value = self.evaluate(target, "document.body ? document.body.innerText : ''")
        return value if isinstance(value, str) else ""

    def element_rect(self, tab: BrowserTab, selector: str) -> Optional[Dict[str, float]]:
        """CSS-pixel rect of the first element matching *selector*, if any."""
        expression = (
            "(() => { const el = document.querySelector("
            + json.dumps(selector)
            + "); if (!el) return null; const r = el.getBoundingClientRect();"
            " return {x: r.x, y: r.y, width: r.width, height: r.height}; })()"
        )
        value = self.evaluate(tab, expression)
        return value if isinstance(value, dict) else None

    def click(self, tab: BrowserTab, selector: str) -> bool:
        """Scroll to and click the first element matching *selector*."""
        expression = (
            "(() => { const el = document.querySelector("
            + json.dumps(selector)
            + "); if (!el) return false; el.scrollIntoView({block: 'center'});"
            " el.click(); return true; })()"
        )
        return self.evaluate(tab, expression) is True

    def accessibility_tree(self, tab: Optional[BrowserTab] = None) -> List[Dict[str, Any]]:
        """Full CDP accessibility tree for *tab*.

        The ``Accessibility`` domain is enabled for one websocket connection and
        disabled in the same connection, so Chrome's state is left unchanged.
        """
        target = tab or pick_tab(self.tabs())
        replies = self._call(
            target,
            [
                {"method": "Accessibility.enable"},
                {"method": "Accessibility.getFullAXTree"},
                {"method": "Accessibility.disable"},
            ],
        )
        nodes = replies[1].get("nodes", [])
        return nodes if isinstance(nodes, list) else []


class BrowserConnectionError(BrowserError, DroidPathConnectionError):
    """Chrome DevTools is not reachable."""
