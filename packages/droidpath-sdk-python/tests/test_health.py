"""Health probes and retry/restart behaviour, without real sleeping."""

from __future__ import annotations

from typing import Any, List, Optional, Tuple

import pytest

from droidpath import Health, ToolResult, check_health, ensure_healthy
from droidpath.errors import DroidPathError


def _result(text: str = "[]", *, is_error: bool = False, name: str = "tool") -> ToolResult:
    return ToolResult(
        tool_name=name,
        text=text,
        blocks=({"type": "text", "text": text},),
        is_error=is_error,
        elapsed_ms=0.0,
    )


class StubClient:
    """Minimal stand-in for DroidPathClient with a controllable process state."""

    def __init__(
        self,
        *,
        tree: Any = None,
        stats: Any = None,
        started: bool = True,
        start_error: Optional[Exception] = None,
    ) -> None:
        self.tree = tree if tree is not None else _result()
        self.stats = (
            stats
            if stats is not None
            else _result('{"daemon_state": "connected", "has_fresh_shadow_dom": true}')
        )
        self.started = started
        self.start_error = start_error
        self.close_calls = 0
        self.start_calls = 0
        self.probes: List[Tuple[str, Optional[float]]] = []

    def get_ui_tree(self, *, timeout: Optional[float] = None) -> ToolResult:
        self.probes.append(("tree", timeout))
        if isinstance(self.tree, Exception):
            raise self.tree
        return self.tree

    def graph_stats(self, *, timeout: Optional[float] = None) -> ToolResult:
        self.probes.append(("stats", timeout))
        if isinstance(self.stats, Exception):
            raise self.stats
        return self.stats

    def close(self) -> None:
        self.close_calls += 1
        self.started = False

    def start(self) -> None:
        self.start_calls += 1
        if self.start_error is not None:
            raise self.start_error
        self.started = True


def test_check_health_reports_a_live_screen() -> None:
    client = StubClient()
    assert check_health(client) == Health(ok=True, daemon_state="connected")
    assert client.probes == [("tree", 20.0), ("stats", 20.0)]


def test_check_health_rejects_a_stale_tree() -> None:
    client = StubClient(tree=_result('{"stale": true, "age_ms": 9000, "nodes": []}'))
    health = check_health(client)
    assert health.ok is False
    assert health.daemon_state == "connected"
    assert health.detail == "the screen tree is stale"


def test_check_health_reports_tool_errors_stream_down_and_exceptions() -> None:
    failing = StubClient(tree=_result("boom", is_error=True))
    assert check_health(failing).detail == "boom"

    cold = StubClient(stats=_result('{"daemon_state": "connected", "has_fresh_shadow_dom": false}'))
    health = check_health(cold)
    assert health.ok is False
    assert health.detail == "the daemon stream is down"
    assert health.daemon_state == "connected"

    broken = StubClient(tree=DroidPathError("device gone"))
    health = check_health(broken)
    assert health == Health(ok=False, detail="device gone")
    assert broken.probes == [("tree", 20.0)]

    unknown = StubClient(stats=_result("not json"))
    assert check_health(unknown).daemon_state == "unknown"


def test_ensure_healthy_restarts_an_exited_server() -> None:
    client = StubClient(started=False)
    sleeps: List[float] = []
    health = ensure_healthy(client, sleep=sleeps.append)
    assert health.ok is True
    assert (client.close_calls, client.start_calls) == (1, 1)
    assert sleeps == []


def test_ensure_healthy_reports_a_failed_restart() -> None:
    client = StubClient(started=False, start_error=DroidPathError("no binary"))
    health = ensure_healthy(client, attempts=1)
    assert health.ok is False
    assert health.detail == "server restart failed: no binary"


def test_ensure_healthy_doubles_the_backoff_and_respects_the_cap() -> None:
    client = StubClient(tree=DroidPathError("still gone"))
    sleeps: List[float] = []
    health = ensure_healthy(client, attempts=5, backoff=1.0, max_backoff=3.0, sleep=sleeps.append)
    assert health.ok is False
    assert sleeps == [1.0, 2.0, 3.0, 3.0]


def test_ensure_healthy_reports_attempts_exhausted_and_calls_on_retry() -> None:
    client = StubClient(tree=DroidPathError("still gone"))
    sleeps: List[float] = []
    retries: List[Tuple[int, Health]] = []
    health = ensure_healthy(
        client,
        attempts=2,
        sleep=sleeps.append,
        on_retry=lambda attempt, result: retries.append((attempt, result)),
    )
    assert health.ok is False
    assert sleeps == [1.0]
    assert [attempt for attempt, _ in retries] == [1]
    assert retries[0][1].detail == "still gone"


def test_ensure_healthy_requires_at_least_one_attempt() -> None:
    with pytest.raises(ValueError, match="attempts"):
        ensure_healthy(StubClient(), attempts=0)
