"""Browser CDP bridge tests with a fake adb, HTTP endpoint, and WebSocket server."""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import shutil
import socket
import socketserver
import stat
import struct
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from droidpath.browser import (
    BrowserError,
    BrowserSession,
    BrowserTab,
    parse_tabs,
    pick_tab,
)

SAMPLE_TABS = [
    {
        "id": "1",
        "title": "Example Domain",
        "url": "https://example.com/",
        "type": "page",
        "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/1",
    },
    {
        "id": "2",
        "title": "Service worker",
        "url": "chrome-extension://abc/sw.js",
        "type": "service_worker",
        "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/2",
    },
    {
        "id": "3",
        "title": "No socket",
        "url": "https://example.org/",
        "type": "page",
    },
]


def write_fake_adb(tmp_path: Path) -> Path:
    source = (
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "with open(os.environ['FAKE_ADB_LOG'], 'a', encoding='utf-8') as log:\n"
        "    log.write(' '.join(sys.argv[1:]) + '\\n')\n"
        "if 'forward' in sys.argv and 'tcp:0' in sys.argv:\n"
        "    print('12345')\n"
        "sys.exit(0)\n"
    )
    script = tmp_path / "fake_adb.py"
    script.write_text(source, encoding="utf-8")
    if sys.platform == "win32":
        wrapper = tmp_path / "adb.cmd"
        wrapper.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
        return wrapper
    executable = tmp_path / "adb"
    shutil.copyfile(script, executable)
    executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
    return executable


def test_parse_tabs_filters_non_pages_and_missing_sockets() -> None:
    tabs = parse_tabs(SAMPLE_TABS)
    assert [tab.id for tab in tabs] == ["1"]
    assert tabs[0].title == "Example Domain"
    assert tabs[0].is_page
    with pytest.raises(BrowserError):
        parse_tabs({"not": "a list"})


def test_pick_tab_filters_and_raises() -> None:
    tabs = [
        BrowserTab("1", "First", "https://one.example/", "ws://x/1"),
        BrowserTab("2", "Second", "https://two.example/", "ws://x/2"),
    ]
    assert pick_tab(tabs).id == "1"
    assert pick_tab(tabs, url_prefix="https://two").id == "2"
    assert pick_tab(tabs, title_contains="first").id == "1"
    with pytest.raises(BrowserError):
        pick_tab(tabs, url_prefix="https://three")


def test_forward_is_created_and_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    adb = write_fake_adb(tmp_path)
    log = tmp_path / "adb.log"
    monkeypatch.setenv("FAKE_ADB_LOG", str(log))
    with BrowserSession(adb=str(adb), serial="serial123") as session:
        assert session.port == 12345
    lines = log.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ("-s serial123 forward tcp:0 localabstract:chrome_devtools_remote")
    assert lines[1] == "-s serial123 forward --remove tcp:12345"
    assert session.port is None


class _JsonHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path != "/json":
            self.send_error(404)
            return
        body = json.dumps(SAMPLE_TABS).encode("utf-8")
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        return


def test_tabs_reads_chrome_json_endpoint() -> None:
    server = socketserver.TCPServer(("127.0.0.1", 0), _JsonHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    session = BrowserSession()
    session._port = int(server.server_address[1])
    try:
        tabs = session.tabs()
        assert [tab.id for tab in tabs] == ["1"]
    finally:
        server.shutdown()
        server.server_close()


def _read_exact(conn: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = conn.recv(size - len(data))
        if not chunk:
            raise EOFError("closed")
        data += chunk
    return data


def _read_client_frame(conn: socket.socket) -> tuple[int, bytes]:
    first = _read_exact(conn, 2)
    opcode = first[0] & 0x0F
    masked = bool(first[1] & 0x80)
    length = first[1] & 0x7F
    if length == 126:
        length = struct.unpack(">H", _read_exact(conn, 2))[0]
    elif length == 127:
        length = struct.unpack(">Q", _read_exact(conn, 8))[0]
    mask = _read_exact(conn, 4) if masked else b""
    payload = _read_exact(conn, length)
    if masked:
        payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return opcode, payload


def _write_server_frame(conn: socket.socket, opcode: int, payload: bytes) -> None:
    header = bytearray([0x80 | opcode])
    length = len(payload)
    if length < 126:
        header.append(length)
    elif length <= 0xFFFF:
        header.append(126)
        header.extend(struct.pack(">H", length))
    else:
        header.append(127)
        header.extend(struct.pack(">Q", length))
    conn.sendall(bytes(header) + payload)


class _FakeDevTools:
    def __init__(self) -> None:
        self.methods: List[str] = []
        self._listener = socket.socket()
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(1)
        self.port = int(self._listener.getsockname()[1])
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._error: Optional[BaseException] = None

    def start(self) -> _FakeDevTools:
        self._thread.start()
        return self

    def join(self) -> None:
        self._listener.close()
        self._thread.join(timeout=5)
        if self._error is not None:
            raise self._error

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self._listener.accept()
            except OSError:
                return
            self._handle(conn)

    def _handle(self, conn: socket.socket) -> None:
        with conn:
            request = b""
            while b"\r\n\r\n" not in request:
                request += conn.recv(4096)
            key = ""
            for line in request.decode("latin-1").split("\r\n"):
                if line.lower().startswith("sec-websocket-key:"):
                    key = line.split(":", 1)[1].strip()
            accept = base64.b64encode(
                hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
            ).decode()
            conn.sendall(
                (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode()
            )
            while True:
                try:
                    opcode, payload = _read_client_frame(conn)
                except EOFError:
                    return
                if opcode == 0x8:
                    return
                if opcode != 0x1:
                    continue
                message = json.loads(payload)
                method = message.get("method", "")
                self.methods.append(method)
                if method == "Runtime.evaluate":
                    result: Dict[str, Any] = {
                        "result": {"type": "string", "value": "hello from page"}
                    }
                elif method == "Accessibility.getFullAXTree":
                    result = {"nodes": [{"role": {"value": "RootWebArea"}}]}
                else:
                    result = {}
                _write_server_frame(
                    conn,
                    0x1,
                    json.dumps({"id": message.get("id"), "result": result}).encode(),
                )


def test_evaluate_and_accessibility_tree_restore_domain() -> None:
    server = _FakeDevTools().start()
    tab = BrowserTab("1", "Example", "https://example.com/", f"ws://127.0.0.1:{server.port}/x")
    session = BrowserSession()
    try:
        assert session.evaluate(tab, "document.title") == "hello from page"
        nodes = session.accessibility_tree(tab)
        assert nodes == [{"role": {"value": "RootWebArea"}}]
    finally:
        server.join()
    assert server.methods == [
        "Runtime.evaluate",
        "Accessibility.enable",
        "Accessibility.getFullAXTree",
        "Accessibility.disable",
    ]


def test_websocket_connect_closes_socket_on_failed_handshake(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from droidpath.browser import _WebSocket

    class FakeSock:
        closed = False

        def sendall(self, data: bytes) -> None:
            raise OSError("boom")

        def close(self) -> None:
            self.closed = True

    fake = FakeSock()
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: fake)
    with pytest.raises(OSError):
        _WebSocket.connect("ws://127.0.0.1:1/devtools/page/x")
    assert fake.closed
