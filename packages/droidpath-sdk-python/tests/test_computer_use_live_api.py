"""Opt-in end-to-end check against the real Anthropic API.

Skipped unless ``ANTHROPIC_API_KEY`` is set and the ``anthropic`` package is
installed, so the normal suite stays offline and free. Run it explicitly:

    ANTHROPIC_API_KEY=... pytest -q -m live_api tests/test_live_api.py

It drives ``computer_toolset_20260801`` through the real API and executes the
returned member tools against ``droidpath-mcp`` + a mock Android daemon.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping

import pytest

from droidpath import DroidPathClient, ToolResult
from droidpath_computer_use import ComputerUseAdapter

pytestmark = [pytest.mark.live_api, pytest.mark.integration]

anthropic = pytest.importorskip("anthropic")

SDK_TESTS = Path(__file__).resolve().parents[2] / "droidpath-sdk-python" / "tests"
REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SDK_TESTS))

from mock_daemon import MockAndroidDaemon  # type: ignore[import-not-found]  # noqa: E402
from support import fake_adb_env, resolve_mcp_binary  # type: ignore[import-not-found]  # noqa: E402


class TextOnlyClient:
    """Text-only observations: the mock daemon ships a stub JPEG."""

    def __init__(self, client: DroidPathClient) -> None:
        self._client = client

    def get_ui_tree(self, **kwargs: Any) -> ToolResult:
        kwargs["include_vision"] = False
        return self._client.get_ui_tree(**kwargs)

    def tap_element(self, **kwargs: Any) -> ToolResult:
        return self._client.tap_element(**kwargs)

    def swipe(self, *args: Any, **kwargs: Any) -> ToolResult:
        return self._client.swipe(*args, **kwargs)

    def type_text(self, *args: Any, **kwargs: Any) -> ToolResult:
        return self._client.type_text(*args, **kwargs)

    def keyevent(self, *args: Any, **kwargs: Any) -> ToolResult:
        return self._client.keyevent(*args, **kwargs)


@pytest.fixture()
def live_client(tmp_path: Path) -> Iterator[tuple[DroidPathClient, MockAndroidDaemon]]:
    binary = resolve_mcp_binary(REPO_ROOT)
    if binary is None:
        pytest.skip("build droidpath-mcp or set DROIDPATH_MCP_BIN")
    daemon = MockAndroidDaemon().start()
    client = DroidPathClient(
        binary=str(binary),
        daemon_port=daemon.port,
        graph_path=str(tmp_path / "graph.json"),
        env=fake_adb_env(tmp_path),
        timeout=60.0,
    )
    try:
        yield client, daemon
    finally:
        client.close()
        daemon.stop()


def test_real_api_accepts_the_toolset_and_executes_member_tools(
    live_client: tuple[DroidPathClient, MockAndroidDaemon],
) -> None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.skip("ANTHROPIC_API_KEY is not set")
    client, _daemon = live_client
    adapter = ComputerUseAdapter(TextOnlyClient(client))
    state = adapter.screen_state()
    assert state.nodes

    api = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    messages: List[Dict[str, Any]] = [
        {"role": "user", "content": "Open the Display settings screen on this Android device."}
    ]
    executed: List[str] = []
    for _ in range(5):
        response = api.beta.messages.create(
            model=os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
            max_tokens=512,
            tools=[adapter.toolset_definition()],
            messages=messages,
        )
        messages.append({"role": "assistant", "content": list(response.content)})
        tool_uses = [b for b in response.content if getattr(b, "type", "") == "tool_use"]
        if not tool_uses:
            break
        results: List[Dict[str, Any]] = []
        for block in tool_uses:
            assert isinstance(block.input, Mapping)
            envelope = adapter.execute_tool_use(
                {
                    "id": block.id,
                    "name": block.name,
                    "input": block.input,
                    "toolset_name": getattr(block, "toolset_name", None),
                }
            )
            assert envelope["type"] == "tool_result"
            assert envelope["toolset_name"] == "computer"
            executed.append(block.name)
            results.append(envelope)
        messages.append({"role": "user", "content": results})

    assert executed, "the model never called a computer tool member"
