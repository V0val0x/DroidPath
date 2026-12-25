"""Minimal DroidPath tool wrapper for LangChain, LangGraph, or custom agent loops.

This example exposes three DroidPathClient methods as tools:
- navigate_to_node
- explore_and_click
- get_ui_tree

It uses the DroidPath Python SDK (MCP stdio) and does not capture screenshots.
"""

from __future__ import annotations

from typing import Any

from droidpath import DroidPathClient


def make_droidpath_tools(client: DroidPathClient) -> list[dict[str, Any]]:
    """Return plain tool definitions for a custom agent loop."""

    def navigate_to_node(target: str, auto_explore: bool = True) -> dict[str, Any]:
        """Navigate to a UI node by label. Uses the persistent graph and can auto-explore."""
        result = client.navigate_to_node(target, auto_explore=auto_explore)
        return {"status": result.status, "data": result.data, "text": result.text}

    def explore_and_click(target: str) -> dict[str, Any]:
        """Find and tap a target on the current screen using the live Shadow DOM."""
        result = client.explore_and_click(target)
        return {"status": result.status, "data": result.data, "text": result.text}

    def get_ui_tree() -> dict[str, Any]:
        """Read the current UI tree from the local Shadow DOM cache."""
        result = client.get_ui_tree()
        return {"status": result.status, "nodes": result.nodes, "text": result.text}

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
    ]


def make_langchain_tools(client: DroidPathClient):
    """Return LangChain StructuredTool objects. Requires langchain-core."""
    from langchain_core.tools import StructuredTool

    plain = {tool["name"]: tool for tool in make_droidpath_tools(client)}
    return [
        StructuredTool.from_function(
            name="android_navigate_to_node",
            description=plain["android_navigate_to_node"]["description"],
            func=lambda target, auto_explore=True: plain["android_navigate_to_node"]["func"](
                target=target, auto_explore=auto_explore
            ),
        ),
        StructuredTool.from_function(
            name="android_explore_and_click",
            description=plain["android_explore_and_click"]["description"],
            func=lambda target: plain["android_explore_and_click"]["func"](target=target),
        ),
        StructuredTool.from_function(
            name="android_get_ui_tree",
            description=plain["android_get_ui_tree"]["description"],
            func=lambda: plain["android_get_ui_tree"]["func"](),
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
