"""Run a macro-aware agent that remembers what it did.

    python examples/agent_memory.py

Requires a connected Android device and ``droidpath-mcp`` on PATH.
"""

from __future__ import annotations

from pathlib import Path

from droidpath import AgentMemory, DroidPathAgent, DroidPathClient, RulePlanner


def main() -> None:
    memory = AgentMemory(Path.home() / ".droidpath" / "memory.db")
    try:
        with DroidPathClient(deploy=True) as client:
            agent = DroidPathAgent(client, planner=RulePlanner(), memory=memory)
            run = agent.run("open Display and touch")
            print("success:", run.success, "| outcome:", run.outcome)
            print("summary:", run.summary[:300])
            print("episode:", run.episode_id)

            for episode in memory.recall("display"):
                print("remembered:", episode.goal, "->", episode.outcome, episode.score)
    finally:
        memory.close()


if __name__ == "__main__":
    main()
