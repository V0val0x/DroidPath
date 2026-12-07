"""Offline contract test for the Anthropic computer-use example (no API key)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, cast

from droidpath import DroidPathClient, ToolResult

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"
sys.path.insert(0, str(EXAMPLES_DIR))

from anthropic_computer_use import run_agent  # type: ignore[import-not-found]  # noqa: E402


def _empty(name: str) -> ToolResult:
    return ToolResult(tool_name=name, text="", blocks=(), is_error=False, elapsed_ms=0.0)


class FakeDroid:
    def __init__(self) -> None:
        self.calls: List[str] = []

    def get_ui_tree(self, **kwargs: Any) -> ToolResult:
        self.calls.append("screenshot")
        return _empty("get_ui_tree")

    def tap_element(self, **kwargs: Any) -> ToolResult:
        return _empty("tap_element")

    def swipe(self, *args: Any, **kwargs: Any) -> ToolResult:
        return _empty("swipe")

    def type_text(self, *args: Any, **kwargs: Any) -> ToolResult:
        return _empty("type_text")

    def keyevent(self, *args: Any, **kwargs: Any) -> ToolResult:
        return _empty("keyevent")

    def close(self) -> None:
        pass


class FakeMessages:
    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []

    def create(self, **kwargs: Any) -> Dict[str, Any]:
        self.calls.append(kwargs)
        if len(self.calls) == 1:
            return {
                "stop_reason": "tool_use",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "1",
                        "name": "computer",
                        "input": {"action": "screenshot"},
                    }
                ],
            }
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": "done"}]}


class FakeAnthropic:
    def __init__(self) -> None:
        self.messages = FakeMessages()


def test_anthropic_computer_use_example_runs_unchanged() -> None:
    anthropic_client = FakeAnthropic()
    droid = FakeDroid()
    run_agent(
        "test",
        anthropic_client=anthropic_client,
        droid_client=cast(DroidPathClient, droid),
    )
    first = anthropic_client.messages.calls[0]
    assert first["model"]
    tool = first["tools"][0]
    assert tool["name"] == "computer"
    assert tool["type"] == "computer_20250124"
    assert first["betas"] == ["computer-use-2025-01-24"]
    second_messages = anthropic_client.messages.calls[1]["messages"]
    assert any(
        message["role"] == "user" and isinstance(message["content"], list)
        for message in second_messages
    )
