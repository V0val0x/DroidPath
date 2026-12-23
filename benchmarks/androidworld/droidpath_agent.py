"""DroidPath-backed agent for AndroidWorld (https://github.com/google-research/android_world).

A Claude model drives the emulator through DroidPath's MCP tools. One model turn is one AndroidWorld step, so
AndroidWorld's per-task step budget applies unchanged.

Notes for an honest comparison:
* The model is told its step budget, which AndroidWorld hands to every agent (`set_max_steps`): an episode that
  reaches the limit fails even when the phone is in the right state. M3A does not pass it on to its model.
* The baseline arm (M3A, see claude_wrapper.py) uses the same model and step budget. Only the observation
  and action layer and the prompt differ.
* The safety gate (requires_confirmation) is on by default. `auto_confirm=True` makes the harness act as the
  user who wrote the goal. With the gate on an episode that needs an approval fails, and summarize.py counts it
  as such. `vision=True` lets the model ask for screenshots. Report each setting separately.
"""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Any, Callable, Optional

from android_world.agents import base_agent

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
from tool_loop import ToolLoop, cost_usd  # noqa: E402

LOW_STEPS = 5


class DroidPathAgent(base_agent.EnvironmentInteractingAgent):
    """The daemon lives for one episode: AndroidWorld's checkers need the accessibility feed it occupies."""

    def __init__(self, env: Any, loop: ToolLoop, client_factory: Callable[[], Any], *, name: str = "DroidPath",
                 release: Optional[Callable[[], None]] = None, trace_dir: Optional[str] = None) -> None:
        super().__init__(env, name=name)
        self.loop = loop
        self._client_factory, self._release, self.trace_dir = client_factory, release, trace_dir
        self._client: Any = None
        self._goal = ""
        self._episode_no = self._steps = 0
        self.spent_usd = 0.0

    def reset(self, go_home: bool = False) -> None:
        super().reset(go_home)
        self._close_client()
        self._client = self._client_factory()
        self._goal, self._steps = "", 0

    def _close_client(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            client.close()

    def end_episode(self) -> None:
        """Called after every episode, before grading: save the trace, hand the screen back to AndroidWorld."""
        self._episode_no += 1
        self.spent_usd += cost_usd(self.loop.model, self.loop.usage) or 0.0
        if self.trace_dir:
            os.makedirs(self.trace_dir, exist_ok=True)
            path = os.path.join(self.trace_dir, f"episode_{self._episode_no:03d}.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"goal": self._goal, "usage": self.loop.usage, "messages": self.loop.messages,
                           # Results of the last turn: no request followed that would have put them in `messages`.
                           "last_results": self.loop.pending, "steps": self._steps,
                           "max_steps": getattr(self, "_max_steps", None)}, handle, indent=1)
        self._close_client()
        if self._release is not None:
            self._release()

    def _announce_budget(self) -> None:
        """One turn is one step. Said at the start and again when few are left; history stays append-only."""
        limit = getattr(self, "_max_steps", None)
        self._steps += 1
        if not limit:
            return
        left = limit - self._steps + 1
        if left == limit:
            self.loop.add_user_text(f"You have {limit} turns, the call to task_complete included.")
        elif left in (LOW_STEPS, 1):
            self.loop.add_user_text(f"Turns left: {left}, the call to task_complete included.")

    def step(self, goal: str) -> base_agent.AgentInteractionResult:
        started = time.time()
        if goal != self._goal:
            self._goal = goal
            self.loop.start(goal, self._client.call_tool("android_get_ui_tree", {"format": "compact"}).text)
        self._announce_budget()
        turn = self.loop.turn(self._client.call_tool)
        finish = turn.control("task_complete")
        if finish is not None and finish.args.get("answer") and finish.status != "needs_confirmation":
            self.env.interaction_cache = str(finish.args["answer"])
        done = finish is not None or self.loop.stalled or turn.stop_reason in ("refusal", "max_tokens")
        return base_agent.AgentInteractionResult(done, {
            "tools": [c.name for c in turn.calls],
            "statuses": [c.status for c in turn.calls],
            "stop_reason": turn.stop_reason,
            "final_status": finish.status if finish is not None else None,
            "step_seconds": time.time() - started,
            **turn.usage,
        })
