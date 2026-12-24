"""End-to-end relay test: NAT-side device + relay + ``droidpath-mcp --relay``."""

from __future__ import annotations

import asyncio
import contextlib
import json
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, Iterator, Optional

import pytest

from droidpath import DroidPathClient

from .conftest import REPO_ROOT
from .mock_daemon import MockAndroidDaemon

websockets = pytest.importorskip("websockets")
pytestmark = [pytest.mark.integration, pytest.mark.relay]

DEVICE_TOKEN = "device-token-0123456789"
CLIENT_TOKEN = "client-token-0123456789"

FAKE_SERVER = Path(__file__).parent / "fake_mcp_server.py"


def resolve_relay_binary() -> Optional[Path]:
    name = "droidpath-relay.exe" if sys.platform == "win32" else "droidpath-relay"
    for profile in ("debug", "release"):
        candidate = REPO_ROOT / "target" / profile / name
        if candidate.is_file():
            return candidate
    found = shutil.which("droidpath-relay")
    return Path(found) if found else None


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class DeviceBridge:
    """Asyncio device-side WebSocket -> local TCP pipe (mirrors the Kotlin bridge)."""

    def __init__(self, relay_url: str, device_id: str, token: str, local_port: int) -> None:
        self.relay_url = relay_url
        self.device_id = device_id
        self.token = token
        self.local_port = local_port
        self.task: Optional[asyncio.Task[None]] = None
        self.stop_event = asyncio.Event()

    async def start(self) -> None:
        self.task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self.stop_event.set()
        if self.task is not None:
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self.task
            self.task = None

    async def _run(self) -> None:
        query = f"role=device&device_id={self.device_id}&token={self.token}"
        url = f"{self.relay_url}/relay?{query}"
        async with websockets.connect(url, max_size=None) as ws:
            reader: Optional[asyncio.StreamReader] = None
            writer: Optional[asyncio.StreamWriter] = None
            send_lock = asyncio.Lock()
            pump: Optional[asyncio.Task[None]] = None

            async def close_session() -> None:
                nonlocal reader, writer, pump
                if pump is not None:
                    pump.cancel()
                    pump = None
                if writer is not None:
                    writer.close()
                    with contextlib.suppress(OSError):
                        await writer.wait_closed()
                reader = None
                writer = None

            async def local_to_ws(stream_reader: asyncio.StreamReader) -> None:
                try:
                    while True:
                        data = await stream_reader.read(16 * 1024)
                        if not data:
                            break
                        async with send_lock:
                            await ws.send(data)
                except (asyncio.CancelledError, OSError):
                    raise
                except Exception:
                    return

            async for raw in ws:
                if self.stop_event.is_set():
                    break
                if isinstance(raw, str):
                    try:
                        control = json.loads(raw)
                    except ValueError:
                        continue
                    action = control.get("action")
                    if action == "session_start":
                        await close_session()
                        reader, writer = await asyncio.open_connection("127.0.0.1", self.local_port)
                        pump = asyncio.create_task(local_to_ws(reader))
                    elif action == "session_end":
                        await close_session()
                elif writer is not None:
                    writer.write(raw)
                    await writer.drain()
            await close_session()


@pytest.fixture()
def relay_environment(
    daemon: MockAndroidDaemon,
    fake_adb: Dict[str, str],
    mcp_binary: Path,
    tmp_path: Path,
) -> Iterator[DroidPathClient]:
    relay_binary = resolve_relay_binary()
    if relay_binary is None:
        pytest.skip("droidpath-relay is not built; run `cargo build -p droidpath-relay`")
    relay_port = free_port()
    relay = subprocess.Popen(
        [
            str(relay_binary),
            "--bind",
            f"127.0.0.1:{relay_port}",
            "--device-token",
            DEVICE_TOKEN,
            "--client-token",
            CLIENT_TOKEN,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    # Wait for the listener to accept connections.
    deadline = time.time() + 5.0
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", relay_port), timeout=0.1):
                break
        except OSError:
            time.sleep(0.05)
    else:
        relay.terminate()
        pytest.fail("relay did not start")

    async def start_bridge() -> DeviceBridge:
        bridge = DeviceBridge(
            relay_url=f"ws://127.0.0.1:{relay_port}",
            device_id="mock-pixel",
            token=DEVICE_TOKEN,
            local_port=daemon.port,
        )
        await bridge.start()
        return bridge

    import threading

    loop = asyncio.new_event_loop()
    loop_thread = threading.Thread(target=loop.run_forever, daemon=True)
    loop_thread.start()
    bridge: Optional[DeviceBridge] = None
    try:
        bridge = asyncio.run_coroutine_threadsafe(start_bridge(), loop).result(timeout=5)
        client = DroidPathClient(
            binary=str(mcp_binary),
            relay_url=f"ws://127.0.0.1:{relay_port}",
            relay_token=CLIENT_TOKEN,
            relay_device_id="mock-pixel",
            graph_path=str(tmp_path / "relay_graph.json"),
            env=fake_adb,
            timeout=60.0,
            start_timeout=30.0,
        )
        try:
            yield client
        finally:
            client.close()
    finally:
        if bridge is not None:
            asyncio.run_coroutine_threadsafe(bridge.stop(), loop).result(timeout=5)
        loop.call_soon_threadsafe(loop.stop)
        loop_thread.join(timeout=2)
        loop.close()
        relay.terminate()
        try:
            relay.wait(timeout=3)
        except subprocess.TimeoutExpired:
            relay.kill()


def test_device_behind_nat_reads_ui_tree_through_relay(relay_environment: DroidPathClient) -> None:
    result = relay_environment.get_ui_tree().require_ok()
    nodes = result.nodes
    assert nodes
    assert any(node.get("text") == "Settings" for node in nodes)
    assert all("bounds" in node for node in nodes)


def test_type_text_returns_explicit_relay_limitation(relay_environment: DroidPathClient) -> None:
    result = relay_environment.type_text("hello relay")
    assert result.is_error
    # The mock phone never confirms the input and adb is disabled in relay mode, so the call must not be
    # repeated through adb. The caller is told the input may have happened (see `Unconfirmed`).
    assert "did not confirm the input" in result.text
    assert "android_type_text" in result.text


def test_unauthorized_connection_is_closed_with_4401() -> None:
    relay_binary = resolve_relay_binary()
    if relay_binary is None:
        pytest.skip("droidpath-relay is not built")

    async def check() -> None:
        relay_port = free_port()
        import subprocess

        process = subprocess.Popen(
            [
                str(relay_binary),
                "--bind",
                f"127.0.0.1:{relay_port}",
                "--device-token",
                DEVICE_TOKEN,
                "--client-token",
                CLIENT_TOKEN,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            base = f"ws://127.0.0.1:{relay_port}/relay"
            deadline = time.time() + 5
            while True:
                try:
                    async with websockets.connect(
                        base + "?role=client&device_id=x&token=wrong-token-01234567",
                        open_timeout=1,
                    ) as ws:
                        with pytest.raises(websockets.ConnectionClosedError) as excinfo:
                            await asyncio.wait_for(ws.recv(), timeout=3)
                        assert excinfo.value.rcvd is not None
                        assert excinfo.value.rcvd.code == 4401
                        return
                except (OSError, asyncio.TimeoutError, websockets.WebSocketException):
                    if time.time() > deadline:
                        raise
                    await asyncio.sleep(0.05)
        finally:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()

    asyncio.run(check())


def test_client_without_device_is_rejected_4404() -> None:
    relay_binary = resolve_relay_binary()
    if relay_binary is None:
        pytest.skip("droidpath-relay is not built")

    async def check() -> None:
        relay_port = free_port()
        import subprocess

        process = subprocess.Popen(
            [
                str(relay_binary),
                "--bind",
                f"127.0.0.1:{relay_port}",
                "--device-token",
                DEVICE_TOKEN,
                "--client-token",
                CLIENT_TOKEN,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            base = f"ws://127.0.0.1:{relay_port}/relay"
            deadline = time.time() + 5
            while True:
                try:
                    async with websockets.connect(
                        base + f"?role=client&device_id=absent&token={CLIENT_TOKEN}",
                        open_timeout=1,
                    ) as ws:
                        with pytest.raises(websockets.ConnectionClosedError) as excinfo:
                            await asyncio.wait_for(ws.recv(), timeout=3)
                        assert excinfo.value.rcvd is not None
                        assert excinfo.value.rcvd.code == 4404
                        return
                except (OSError, asyncio.TimeoutError, websockets.WebSocketException):
                    if time.time() > deadline:
                        raise
                    await asyncio.sleep(0.05)
        finally:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()

    asyncio.run(check())
