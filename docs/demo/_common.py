"""Shared helpers for the DroidPath demo scripts (stdlib + the DroidPath Python SDK only).

Every number printed in the final summary line is counted from the SDK calls the
script actually made. Tokens use the same approximation as the benchmarks
(scripts/benchmark_agentic.mjs, estimateTextTokens): ceil(UTF-8 bytes / 4).
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
from typing import Any, Callable, List, Optional, Sequence

PRICE_ENV = "DROIDPATH_USD_PER_MTOK"


class DemoStopped(Exception):
    """Raised when a tool asks for human confirmation or the screen is secure."""


def approx_tokens(text: str) -> int:
    """Same formula as the benchmarks: ceil(UTF-8 bytes / 4)."""
    return math.ceil(len(text.encode("utf-8")) / 4)


def usd_for(tokens: int) -> Optional[float]:
    """USD for ``tokens`` from the configurable env price, or None when unset/invalid."""
    raw = os.environ.get(PRICE_ENV)
    if not raw:
        return None
    try:
        price = float(raw)
    except ValueError:
        return None
    if price < 0:
        return None
    return tokens / 1_000_000 * price


def format_summary(calls: int, tokens: int, usd: Optional[float]) -> str:
    cost = f"${usd:.4f}" if usd is not None else f"$n/a (set {PRICE_ENV})"
    return f"{calls} tool calls, {tokens} approx tokens, {cost}"


class Meter:
    """Counts SDK calls and approximate tokens (request + response text) and prints timed steps."""

    def __init__(self) -> None:
        self.calls = 0
        self.tokens = 0
        self._t0 = time.perf_counter()

    def log(self, message: str) -> None:
        print(f"[{time.perf_counter() - self._t0:6.2f}s] {message}", flush=True)

    def call(self, label: str, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Run one SDK call, count it, print it, and stop on confirmation/secure-screen statuses."""
        result = fn(*args, **kwargs)
        self.calls += 1
        request = json.dumps({"args": list(args), "kwargs": kwargs}, default=str)
        self.tokens += approx_tokens(request) + approx_tokens(result.text)
        status = result.status or ("error" if result.is_error else "ok")
        self.log(f"{label} -> {status}")
        if status in ("requires_confirmation", "secure_screen_active"):
            data = result.data if isinstance(result.data, dict) else {}
            self.log(
                f"STOP: {status} blocked_action={data.get('blocked_action')!r} "
                f"hazard_reason={data.get('hazard_reason')!r}. Confirm on the device or in chat; "
                "this demo never passes confirmed=True."
            )
            raise DemoStopped(status)
        return result

    def summary(self) -> str:
        return format_summary(self.calls, self.tokens, usd_for(self.tokens))


def node_labels(nodes: Sequence[Any]) -> List[str]:
    labels: List[str] = []
    for node in nodes:
        if isinstance(node, dict):
            for key in ("text", "content_desc"):
                value = node.get(key)
                if isinstance(value, str) and value.strip():
                    labels.append(value.strip())
    return labels


def run_main(run: Callable[[Any], None]) -> int:
    """Open a real client (needs droidpath-mcp and a device) and run a demo."""
    from droidpath import DroidPathClient

    try:
        with DroidPathClient() as client:
            run(client)
    except DemoStopped:
        return 2
    return 0


if __name__ == "__main__":  # pragma: no cover
    print("Helper module; run maps_route.py, chrome_open_url.py or cursor_fix_loop.py",
          file=sys.stderr)
