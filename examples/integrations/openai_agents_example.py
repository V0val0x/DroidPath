"""DroidPath integration for OpenAI Chat Completions and OpenAI Agents SDK.

Provides:
- ``load_openai_tools()``: loads all 16 DroidPath tool schemas from
  ``schemas/openai-tools.json`` (or dynamically from ``client.list_tools()``).
- ``dispatch_tool_call(client, name, arguments_json)``: safe dispatcher for
  OpenAI tool calls that blocks model-injected ``confirmed=True`` unless the
  host explicitly sets ``allow_confirmed=True`` after human approval.
- ``make_openai_agents_sdk_tools(client)``: wraps core DroidPath tools with
  ``agents.function_tool`` when ``openai-agents`` is installed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from droidpath import DroidPathClient

REPO_ROOT = Path(__file__).resolve().parents[2]
OPENAI_SCHEMA_PATH = REPO_ROOT / "schemas" / "openai-tools.json"


def load_openai_tools(
    client: DroidPathClient | None = None,
    schema_path: Path = OPENAI_SCHEMA_PATH,
) -> list[dict[str, Any]]:
    """Return OpenAI ``tools`` array for all DroidPath MCP tools."""
    if client is not None:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.input_schema,
                },
            }
            for tool in client.list_tools()
        ]

    raw = json.loads(schema_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and isinstance(raw.get("tools"), list):
        return raw["tools"]
    if isinstance(raw, list):
        return raw
    raise ValueError(f"Unexpected OpenAI tool schema format in {schema_path}")


def _is_confirmed_requested(value: Any) -> bool:
    """Return True if a tool argument attempts to pass a truthy ``confirmed`` flag."""
    if value is True:
        return True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    return False


def dispatch_tool_call(
    client: DroidPathClient,
    name: str,
    arguments: str | dict[str, Any],
    *,
    allow_confirmed: bool = False,
) -> dict[str, Any]:
    """Execute one OpenAI tool call against ``DroidPathClient`` safely.

    By default ``allow_confirmed=False`` rejects any model-supplied
    ``confirmed=True`` argument so a prompt-injected LLM cannot bypass the
    human-in-the-loop gate without explicit host approval.
    """
    if not name or not name.strip():
        return {"status": "error", "error": "Tool name must be non-empty."}

    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments) if arguments.strip() else {}
        except json.JSONDecodeError as exc:
            return {"status": "error", "error": f"Invalid JSON arguments: {exc}"}
    elif isinstance(arguments, dict):
        parsed = dict(arguments)
    else:
        return {"status": "error", "error": "Arguments must be a JSON string or dict."}

    if not isinstance(parsed, dict):
        return {"status": "error", "error": "Tool arguments JSON must be an object."}

    if _is_confirmed_requested(parsed.get("confirmed")) and not allow_confirmed:
        return {
            "status": "requires_confirmation",
            "requires_human_approval": True,
            "blocked_action": name,
            "hazard_reason": "Host blocked model-supplied confirmed=true without explicit human approval.",
        }

    result = client.call_tool(name, parsed)
    status = result.status or ("error" if result.is_error else "ok")
    payload: dict[str, Any] = {
        "status": status,
        "is_error": result.is_error,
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


def make_openai_agents_sdk_tools(client: DroidPathClient):
    """Return ``openai-agents`` ``function_tool`` wrappers. Requires ``openai-agents``."""
    from agents import function_tool

    @function_tool
    def android_navigate_to_node(target: str, auto_explore: bool = True) -> dict[str, Any]:
        """Navigate to an Android screen or element via the persistent A* graph."""
        if not target or not target.strip():
            raise ValueError("target must be a non-empty string")
        return dispatch_tool_call(
            client,
            "android_navigate_to_node",
            {"target": target, "auto_explore": auto_explore},
        )

    @function_tool
    def android_explore_and_click(target: str) -> dict[str, Any]:
        """Find and tap an element on the current Android screen via Shadow DOM."""
        if not target or not target.strip():
            raise ValueError("target must be a non-empty string")
        return dispatch_tool_call(client, "android_explore_and_click", {"target": target})

    @function_tool
    def android_get_ui_tree() -> dict[str, Any]:
        """Read the current Android accessibility tree (no screenshots)."""
        return dispatch_tool_call(client, "android_get_ui_tree", {})

    @function_tool
    def android_get_setting(key: str) -> dict[str, Any]:
        """Read a stored Android setting (wifi_on, bluetooth_on, airplane_mode_on, screen_brightness)."""
        if not key or not key.strip():
            raise ValueError("key must be a non-empty string")
        return dispatch_tool_call(client, "android_get_setting", {"key": key})

    return [
        android_navigate_to_node,
        android_explore_and_click,
        android_get_ui_tree,
        android_get_setting,
    ]


if __name__ == "__main__":
    with DroidPathClient() as dp:
        tools = load_openai_tools(dp)
        print(f"Loaded {len(tools)} OpenAI-format DroidPath tools.")
