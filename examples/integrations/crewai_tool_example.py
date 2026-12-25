"""DroidPath tool adapter for CrewAI agents.

Provides:
- ``CrewAIDroidPathToolset``: framework-agnostic toolset returning JSON strings
  (the format CrewAI tools expect), with input validation and explicit
  ``requires_confirmation`` / ``secure_screen_active`` stop messages.
- ``make_crewai_tools(client)``: wraps the toolset in ``crewai.tools.tool``
  objects when ``crewai`` is installed.
"""

from __future__ import annotations

import json
from typing import Any

from droidpath import DroidPathClient


class CrewAIDroidPathToolset:
    """Thin JSON-string adapter around ``DroidPathClient`` for CrewAI tools."""

    def __init__(self, client: DroidPathClient) -> None:
        self.client = client

    @staticmethod
    def _serialize(result: Any) -> str:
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
            payload["instruction"] = (
                "STOP IMMEDIATELY. Ask the human for explicit confirmation before retrying."
            )
        elif status == "secure_screen_active":
            payload["privacy_pause"] = True
            payload["instruction"] = (
                "STOP IMMEDIATELY. A secure or biometric screen is active; ask the human to unlock."
            )
        return json.dumps(payload, ensure_ascii=False)

    def navigate_to_node(self, target: str, auto_explore: bool = True) -> str:
        """Navigate to an Android screen or element via the persistent A* graph."""
        if not target or not target.strip():
            raise ValueError("target must be a non-empty string")
        return self._serialize(
            self.client.navigate_to_node(target, auto_explore=auto_explore)
        )

    def explore_and_click(self, target: str) -> str:
        """Find and tap an element on the current Android screen via Shadow DOM."""
        if not target or not target.strip():
            raise ValueError("target must be a non-empty string")
        return self._serialize(self.client.explore_and_click(target))

    def get_ui_tree(self) -> str:
        """Read the current Android accessibility tree (no screenshots)."""
        result = self.client.get_ui_tree()
        status = result.status or ("error" if getattr(result, "is_error", False) else "ok")
        payload = {
            "status": status,
            "nodes": result.nodes,
            "text": result.text,
        }
        if status == "secure_screen_active":
            payload["privacy_pause"] = True
            payload["instruction"] = (
                "STOP IMMEDIATELY. A secure or biometric screen is active; ask the human to unlock."
            )
        return json.dumps(payload, ensure_ascii=False)

    def get_setting(self, key: str) -> str:
        """Read one stored Android setting (wifi_on, bluetooth_on, airplane_mode_on, screen_brightness)."""
        if not key or not key.strip():
            raise ValueError("key must be a non-empty string")
        setting = self.client.get_setting(key)
        return json.dumps(
            {
                "status": "ok",
                "key": setting.key,
                "value": setting.value,
                "on": setting.on,
                "device": setting.device,
            },
            ensure_ascii=False,
        )


def make_crewai_tools(client: DroidPathClient):
    """Return CrewAI ``BaseTool`` instances. Requires ``crewai``."""
    from crewai.tools import tool

    toolset = CrewAIDroidPathToolset(client)

    @tool("android_navigate_to_node")
    def android_navigate_to_node(target: str, auto_explore: bool = True) -> str:
        """Navigate to an Android UI node by label using the persistent A* graph."""
        return toolset.navigate_to_node(target=target, auto_explore=auto_explore)

    @tool("android_explore_and_click")
    def android_explore_and_click(target: str) -> str:
        """Find and tap an element on the current Android screen using Shadow DOM."""
        return toolset.explore_and_click(target=target)

    @tool("android_get_ui_tree")
    def android_get_ui_tree() -> str:
        """Return the current Android accessibility tree (Shadow DOM, no screenshots)."""
        return toolset.get_ui_tree()

    @tool("android_get_setting")
    def android_get_setting(key: str) -> str:
        """Read a stored Android setting (wifi_on, bluetooth_on, airplane_mode_on, screen_brightness)."""
        return toolset.get_setting(key=key)

    return [
        android_navigate_to_node,
        android_explore_and_click,
        android_get_ui_tree,
        android_get_setting,
    ]


if __name__ == "__main__":
    with DroidPathClient() as dp:
        ts = CrewAIDroidPathToolset(dp)
        print(ts.get_ui_tree())
