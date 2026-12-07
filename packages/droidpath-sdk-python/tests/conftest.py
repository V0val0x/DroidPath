"""Shared fixtures for the DroidPath Python SDK test suite."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterator

import pytest

from droidpath import DroidPathClient

from .mock_daemon import MockAndroidDaemon
from .support import fake_adb_env, resolve_mcp_binary

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture()
def fake_adb(tmp_path: Path) -> Iterator[Dict[str, str]]:
    """Environment with a fake ``adb`` that reports exactly one mock device."""
    yield fake_adb_env(tmp_path)


@pytest.fixture(scope="session")
def mcp_binary() -> Path:
    binary = resolve_mcp_binary(REPO_ROOT)
    if binary is None:
        pytest.skip(
            "droidpath-mcp binary is not built; run `cargo build -p droidpath-mcp` "
            "or set DROIDPATH_MCP_BIN"
        )
    return binary


@pytest.fixture()
def daemon() -> Iterator[MockAndroidDaemon]:
    instance = MockAndroidDaemon().start()
    try:
        yield instance
    finally:
        instance.stop()


@pytest.fixture()
def secure_daemon() -> Iterator[MockAndroidDaemon]:
    instance = MockAndroidDaemon(secure_screen=True).start()
    try:
        yield instance
    finally:
        instance.stop()


@pytest.fixture()
def integration_client(
    daemon: MockAndroidDaemon,
    fake_adb: Dict[str, str],
    mcp_binary: Path,
    tmp_path: Path,
) -> Iterator[DroidPathClient]:
    client = DroidPathClient(
        binary=str(mcp_binary),
        daemon_port=daemon.port,
        graph_path=str(tmp_path / "shadow_graph.json"),
        env=fake_adb,
        timeout=60.0,
        start_timeout=30.0,
    )
    try:
        yield client
    finally:
        client.close()
