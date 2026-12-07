"""Expose DroidPath as LangChain tools.

    pip install langchain-core langchain-anthropic
    python examples/langchain_tool.py

The tools are ordinary LangChain ``StructuredTool`` objects, so they can be
bound to any chat model that supports tool calling.
"""

from __future__ import annotations

from typing import List, Optional

from droidpath import DroidPathClient, ToolResult

try:
    from langchain_core.tools import StructuredTool
except ImportError as exc:  # pragma: no cover - optional dependency
    raise SystemExit("pip install langchain-core") from exc


def _render(result: ToolResult) -> str:
    if result.is_error:
        return f"ERROR: {result.text}"
    return result.text


def build_tools(client: DroidPathClient) -> List[StructuredTool]:
    """Build a small, safety-aware toolset around one DroidPath client."""

    def navigate(target: str, auto_explore: bool = True) -> str:
        """Navigate to a named Android screen or UI element using the A* graph."""
        return _render(client.navigate_to_node(target, auto_explore=auto_explore))

    def explore_and_click(target: str) -> str:
        """Find and tap a visible Android element, scrolling if necessary."""
        return _render(client.explore_and_click(target))

    def get_ui_tree() -> str:
        """Read the current Android accessibility tree as JSON."""
        return _render(client.get_ui_tree())

    def tap(text: Optional[str] = None, x: Optional[int] = None, y: Optional[int] = None) -> str:
        """Tap an element by text or by exact screen coordinates."""
        return _render(client.tap_element(text=text, x=x, y=y))

    def type_text(text: str, press_enter: bool = False) -> str:
        """Type text into the focused Android input field."""
        return _render(client.type_text(text, press_enter=press_enter))

    def keyevent(keycode: str) -> str:
        """Send an Android keyevent such as BACK, HOME, or ENTER."""
        return _render(client.keyevent(keycode))

    return [
        StructuredTool.from_function(func=navigate, name="android_navigate_to_node"),
        StructuredTool.from_function(func=explore_and_click, name="android_explore_and_click"),
        StructuredTool.from_function(func=get_ui_tree, name="android_get_ui_tree"),
        StructuredTool.from_function(func=tap, name="android_tap_element"),
        StructuredTool.from_function(func=type_text, name="android_type_text"),
        StructuredTool.from_function(func=keyevent, name="android_keyevent"),
    ]


def main() -> None:
    from langchain_anthropic import ChatAnthropic

    with DroidPathClient(deploy=True) as client:
        tools = build_tools(client)
        model = ChatAnthropic(model="claude-sonnet-5-5", temperature=0).bind_tools(tools)
        messages = [
            (
                "user",
                "Open Android Settings, enable Night Light, then report the current screen title.",
            )
        ]
        response = model.invoke(messages)
        print(response.content)
        for call in response.tool_calls:
            tool = next(item for item in tools if item.name == call["name"])
            print(call["name"], "->", tool.invoke(call["args"])[:400])


if __name__ == "__main__":
    main()
