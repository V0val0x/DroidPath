"""Minimal DroidPath tool wrapper for LangChain, LangGraph, or custom agent loops.

This example exposes four DroidPathClient methods as tools:
- navigate_to_node
- explore_and_click
- get_ui_tree
- get_setting (read-only stored Android setting check, v2.7+)

It uses the DroidPath Python SDK (MCP stdio), preserves safety-gate payloads
(``requires_confirmation`` and ``secure_screen_active``), and does not capture
screenshots.
"""

from __future__ import annotations

from typing import Any

from droidpath import DroidPathClient


def _format_tool_result(result: Any) -> dict[str, Any]:
    """Normalize a DroidPath ToolResult while preserving safety-gate fields."""
    status = result.status or ("error" if getattr(result, "is_error", False) else "ok")
    payload: dict[str, Any] = {
        "status": status,
        "data": result.data,
        "text": result.text,
    }
    if status == "requires_confirmation":
        payload["requires_human_approval"] = True
        if isinstance(result.data, dict):
            payload["blocked_action"] = result.data.get("blocked_action")
            payload["hazard_reason"] = result.data.get("hazard_reason")
    elif status == "secure_screen_active":
        payload["privacy_pause"] = True
    return payload


def make_droidpath_tools(client: DroidPathClient) -> list[dict[str, Any]]:
    """Return plain tool definitions for a custom agent loop."""

    def navigate_to_node(target: str, auto_explore: bool = True) -> dict[str, Any]:
        """Navigate to a UI node by label. Uses the persistent graph and can auto-explore."""
        if not target or not target.strip():
            raise ValueError("target must be a non-empty string")
        result = client.navigate_to_node(target, auto_explore=auto_explore)
        return _format_tool_result(result)

    def explore_and_click(target: str) -> dict[str, Any]:
        """Find and tap a target on the current screen using the live Shadow DOM."""
        if not target or not target.strip():
            raise ValueError("target must be a non-empty string")
        result = client.explore_and_click(target)
        return _format_tool_result(result)

    def get_ui_tree() -> dict[str, Any]:
        """Read the current UI tree from the local Shadow DOM cache."""
        result = client.get_ui_tree()
        out = _format_tool_result(result)
        out["nodes"] = result.nodes
        return out

    def get_setting(key: str) -> dict[str, Any]:
        """Read one stored Android setting (wifi_on, bluetooth_on, airplane_mode_on, screen_brightness)."""
        if not key or not key.strip():
            raise ValueError("key must be a non-empty string")
        setting = client.get_setting(key)
        return {
            "status": "ok",
            "key": setting.key,
            "value": setting.value,
            "on": setting.on,
            "device": setting.device,
        }

    return [
        {
            "name": "android_navigate_to_node",
            "description": "Navigate to an Android UI node by label. Set auto_explore=True for unknown routes.",
            "func": navigate_to_node,
        },
        {
            "name": "android_explore_and_click",
            "description": "Find and tap a UI element on the current Android screen.",
            "func": explore_and_click,
        },
        {
            "name": "android_get_ui_tree",
            "description": "Return the current Android UI tree (Shadow DOM).",
            "func": get_ui_tree,
        },
        {
            "name": "android_get_setting",
            "description": "Read a stored Android setting (wifi_on, bluetooth_on, airplane_mode_on, or screen_brightness).",
            "func": get_setting,
        },
    ]


def make_langchain_tools(client: DroidPathClient):
    """Return LangChain StructuredTool objects. Requires langchain-core."""
    from langchain_core.tools import StructuredTool

    plain = {tool["name"]: tool for tool in make_droidpath_tools(client)}
    return [
        StructuredTool.from_function(
            name="android_navigate_to_node",
            description=plain["android_navigate_to_node"]["description"],
            func=plain["android_navigate_to_node"]["func"],
        ),
        StructuredTool.from_function(
            name="android_explore_and_click",
            description=plain["android_explore_and_click"]["description"],
            func=plain["android_explore_and_click"]["func"],
        ),
        StructuredTool.from_function(
            name="android_get_ui_tree",
            description=plain["android_get_ui_tree"]["description"],
            func=plain["android_get_ui_tree"]["func"],
        ),
        StructuredTool.from_function(
            name="android_get_setting",
            description=plain["android_get_setting"]["description"],
            func=plain["android_get_setting"]["func"],
        ),
    ]


if __name__ == "__main__":
    # Example usage: requires droidpath-mcp on PATH and a connected Android device.
    with DroidPathClient() as client:
        tools = make_droidpath_tools(client)
        print([tool["name"] for tool in tools])

        # Direct call example (no LLM):
        # result = tools[0]["func"](target="Battery", auto_explore=True)
        # print(result)

        # LangGraph/LangChain example:
        # from langgraph.prebuilt import create_react_agent
        # from langchain_openai import ChatOpenAI
        # llm = ChatOpenAI(model="gpt-4o-mini")
        # agent = create_react_agent(llm, make_langchain_tools(client))
        # out = agent.invoke({"messages": [("user", "Open Settings and navigate to Battery.")]})
        # print(out)
