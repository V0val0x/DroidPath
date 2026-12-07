"""The committed LangChain example exposes working StructuredTools unchanged."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, List, cast

import pytest

from droidpath import DroidPathClient, ToolResult

pytest.importorskip("langchain_core")

EXAMPLES_DIR = Path(__file__).resolve().parents[1] / "examples"
sys.path.insert(0, str(EXAMPLES_DIR))

from langchain_tool import build_tools  # type: ignore[import-not-found]  # noqa: E402


def _result(name: str, text: str) -> ToolResult:
    return ToolResult(
        tool_name=name,
        text=text,
        blocks=({"type": "text", "text": text},),
        is_error=False,
        elapsed_ms=0.0,
    )


class FakeDroid:
    def navigate_to_node(self, target: str, **kwargs: Any) -> ToolResult:
        return _result("navigate", target)

    def explore_and_click(self, target: str) -> ToolResult:
        return _result("explore", target)

    def get_ui_tree(self) -> ToolResult:
        return _result("tree", "[]")

    def tap_element(self, **kwargs: Any) -> ToolResult:
        return _result("tap", "tapped")

    def type_text(self, text: str, **kwargs: Any) -> ToolResult:
        return _result("type", text)

    def keyevent(self, keycode: str) -> ToolResult:
        return _result("key", keycode)


def test_langchain_example_builds_and_invokes_tools() -> None:
    tools: List[Any] = build_tools(cast(DroidPathClient, FakeDroid()))
    names = {tool.name for tool in tools}
    assert names == {
        "android_navigate_to_node",
        "android_explore_and_click",
        "android_get_ui_tree",
        "android_tap_element",
        "android_type_text",
        "android_keyevent",
    }
    navigate = next(tool for tool in tools if tool.name == "android_navigate_to_node")
    assert navigate.invoke({"target": "Display", "auto_explore": True}) == "Display"
