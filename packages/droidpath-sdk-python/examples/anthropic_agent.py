"""Minimal Anthropic tool-use loop backed by DroidPath.

    pip install anthropic
    ANTHROPIC_API_KEY=... python examples/anthropic_agent.py

The loop stops on DroidPath's human-in-the-loop statuses instead of blindly
retrying, which is the behaviour required by the DroidPath safety contract.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List

from droidpath import DroidPathClient

try:
    import anthropic
except ImportError as exc:  # pragma: no cover - optional dependency
    raise SystemExit("pip install anthropic") from exc

BLOCKED_STATUSES = {"requires_confirmation", "secure_screen_active"}


def anthropic_tools(client: DroidPathClient) -> List[Dict[str, Any]]:
    """Convert MCP tool definitions into Anthropic tool declarations."""
    return [
        {
            "name": tool.name,
            "description": tool.description,
            "input_schema": tool.input_schema,
        }
        for tool in client.list_tools()
    ]


def run_agent(goal: str, *, max_turns: int = 12) -> None:
    model = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    with DroidPathClient(deploy=True) as client:
        tools = anthropic_tools(client)
        messages: List[Dict[str, Any]] = [{"role": "user", "content": goal}]

        for _ in range(max_turns):
            response = model.messages.create(
                model="claude-sonnet-5-5",
                max_tokens=1024,
                tools=tools,
                messages=messages,
            )
            messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason != "tool_use":
                for block in response.content:
                    if block.type == "text":
                        print(block.text)
                return

            results: List[Dict[str, Any]] = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                result = client.call_tool(block.name, block.input)
                if result.status in BLOCKED_STATUSES:
                    print(
                        json.dumps(
                            {
                                "blocked_status": result.status,
                                "payload": result.data,
                            },
                            indent=2,
                        )
                    )
                    return
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result.text,
                        "is_error": result.is_error,
                    }
                )
            messages.append({"role": "user", "content": results})

        print("max turns reached without a final answer")


if __name__ == "__main__":
    run_agent(
        "Open Android Settings, go to Display, and turn Night Light on. "
        "If the device asks for confirmation or is locked, stop and report it."
    )
