"""Liveness checks for long unattended runs.

The server already restarts a dead on-device daemon when a tool needs it. What
it cannot fix is its own process dying, or a phone that is away for longer than
one call. :func:`ensure_healthy` covers both: call it between jobs.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from .errors import DroidPathError


@dataclass(frozen=True)
class Health:
    """What a probe saw. ``ok`` means a live screen can be read right now."""

    ok: bool
    daemon_state: str = "unknown"
    detail: str = ""


def check_health(client: Any, *, timeout: float = 20.0) -> Health:
    """Read the live screen once. Never raises for a device or server problem.

    A cached tree does not count as healthy. Reading the tree also makes the
    server reconnect to, or redeploy, a daemon that has died.
    """
    try:
        tree = client.get_ui_tree(timeout=timeout)
        stats = client.graph_stats(timeout=timeout)
    except DroidPathError as error:
        return Health(ok=False, detail=str(error))
    data = stats.data if isinstance(stats.data, dict) else {}
    state = str(data.get("daemon_state", "unknown"))
    if tree.is_error:
        return Health(ok=False, daemon_state=state, detail=tree.text)
    if isinstance(tree.data, dict) and tree.data.get("stale"):
        return Health(ok=False, daemon_state=state, detail="the screen tree is stale")
    if not data.get("has_fresh_shadow_dom", False):
        return Health(ok=False, daemon_state=state, detail="the daemon stream is down")
    return Health(ok=True, daemon_state=state)


def ensure_healthy(
    client: Any,
    *,
    attempts: int = 5,
    backoff: float = 1.0,
    max_backoff: float = 60.0,
    on_retry: Optional[Callable[[int, Health], None]] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Health:
    """Probe until healthy, restarting the server process if it has exited.

    Waits ``backoff`` seconds after the first failure and doubles the pause each
    time. Returns the last result; the caller decides what an unhealthy device
    means for its queue.
    """
    if attempts < 1:
        raise ValueError("attempts must be >= 1")
    pause = backoff
    for attempt in range(1, attempts + 1):
        health = _probe(client)
        if health.ok or attempt == attempts:
            return health
        if on_retry is not None:
            on_retry(attempt, health)
        sleep(min(pause, max_backoff))
        pause *= 2
    raise AssertionError("unreachable")


def _probe(client: Any) -> Health:
    if not client.started:
        try:
            client.close()
            client.start()
        except DroidPathError as error:
            return Health(ok=False, detail=f"server restart failed: {error}")
    return check_health(client)
