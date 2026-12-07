"""Drop-in Anthropic computer-use loop backed by DroidPath on Android.

    pip install anthropic droidpath droidpath-computer-use
    ANTHROPIC_API_KEY=... python examples/anthropic_computer_use.py "Open Night Light"

No screenshot-specific coordinate code is required. DroidPath supplies both the
accessibility tree and a downscaled screenshot, executes Anthropic's `computer`
actions, and applies its `requires_confirmation` / `FLAG_SECURE` safety gates.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Mapping, Optional

from droidpath import DroidPathClient

from droidpath_computer_use import ComputerUseAdapter

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5")
COMPUTER_TOOL_TYPE = "computer_20250124"
COMPUTER_TOOL_BETA = "computer-use-2025-01-24"
BLOCKED_STATUSES = {"requires_confirmation", "secure_screen_active"}


def _block_type(block: Any) -> str:
    if isinstance(block, Mapping):
        return str(block.get("type", ""))
    return str(getattr(block, "type", ""))


def _field(block: Any, name: str, default: Any = None) -> Any:
    if isinstance(block, Mapping):
        return block.get(name, default)
    return getattr(block, name, default)


def _print_text(response: Any) -> None:
    for block in _field(response, "content", []) or []:
        if _block_type(block) == "text":
            print(_field(block, "text", ""))


def run_agent(
    goal: str,
    *,
    max_turns: int = 12,
    anthropic_client: Any = None,
    droid_client: Optional[DroidPathClient] = None,
) -> None:
    if anthropic_client is None:
        try:
            import anthropic
        except ImportError as exc:
            raise SystemExit("pip install anthropic") from exc
        anthropic_client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    owns_droid = droid_client is None
    if droid_client is None:
        droid_client = DroidPathClient(deploy=True).start()
    try:
        adapter = ComputerUseAdapter(droid_client)
        tools: List[Dict[str, Any]] = [adapter.tool_definition(model=COMPUTER_TOOL_TYPE)]
        messages: List[Dict[str, Any]] = [{"role": "user", "content": goal}]

        for _ in range(max_turns):
            response = anthropic_client.messages.create(
                model=MODEL,
                max_tokens=1024,
                tools=tools,
                messages=messages,
                betas=[COMPUTER_TOOL_BETA],
            )
            messages.append({"role": "assistant", "content": _field(response, "content", [])})
            if _field(response, "stop_reason") != "tool_use":
                _print_text(response)
                return

            results: List[Dict[str, Any]] = []
            for block in _field(response, "content", []) or []:
                if _block_type(block) != "tool_use":
                    continue
                tool_use_id = str(_field(block, "id", "unknown"))
                name = _field(block, "name")
                raw_input = _field(block, "input", {}) or {}
                if name != "computer":
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": tool_use_id,
                            "content": [{"type": "text", "text": f"Unsupported tool {name!r}"}],
                            "is_error": True,
                        }
                    )
                    continue
                if not isinstance(raw_input, Mapping):
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": tool_use_id,
                            "content": [
                                {"type": "text", "text": "computer input must be an object"}
                            ],
                            "is_error": True,
                        }
                    )
                    continue
                action_result = adapter.execute_action(raw_input)
                results.append(action_result.tool_result(tool_use_id))
                if action_result.status in BLOCKED_STATUSES or action_result.blocked:
                    print(
                        json.dumps(
                            {
                                "blocked_status": action_result.status,
                                "detail": action_result.detail,
                                "payload": action_result.payload,
                            },
                            indent=2,
                        )
                    )
                    return

            if not results:
                return
            messages.append({"role": "user", "content": results})

        print("max turns reached without a final answer")
    finally:
        if owns_droid and droid_client is not None:
            droid_client.close()


if __name__ == "__main__":
    run_agent(" ".join(sys.argv[1:]) or "Open Android Settings and enable Night Light.")
