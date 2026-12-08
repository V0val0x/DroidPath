#!/usr/bin/env python3
"""Run AndroidWorld with the DroidPath arm or the reference screenshot arm (M3A + Claude).

Prerequisites (see README.md): a running Pixel 6 / API 33 emulator prepared with AndroidWorld, adb on PATH,
`pip install -e android_world`, `pip install anthropic droidpath`, ANTHROPIC_API_KEY set.

Example:
  python run_eval.py --agent droidpath --model <model-id> --n_task_combinations 3 --task_random_seed 30
  python run_eval.py --agent m3a_claude --model <model-id> --n_task_combinations 3 --task_random_seed 30
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))


def git_sha(path: str) -> str:
    try:
        return subprocess.check_output(["git", "-C", path, "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", choices=["droidpath", "m3a_claude"], required=True)
    parser.add_argument("--model", required=True, help="Anthropic model id, identical for both arms")
    parser.add_argument("--suite_family", default="android_world")
    parser.add_argument("--tasks", default=None, help="comma separated task template names; default all")
    parser.add_argument("--n_task_combinations", type=int, default=1)
    parser.add_argument("--task_random_seed", type=int, default=30)
    parser.add_argument("--console_port", type=int, default=5554)
    parser.add_argument("--adb_path", default=os.path.expanduser("~/Android/Sdk/platform-tools/adb"))
    parser.add_argument("--perform_emulator_setup", action="store_true", help="first run only")
    parser.add_argument("--output_path", default=os.path.join(HERE, "runs"))
    parser.add_argument("--checkpoint_dir", default="")
    parser.add_argument("--auto_confirm", action="store_true", help="DroidPath arm: pass confirmed=true for gated steps")
    parser.add_argument("--droidpath_binary", default=None)
    parser.add_argument("--schema", default=os.path.join(REPO, "schemas", "anthropic-tools.json"))
    args = parser.parse_args()

    import anthropic
    from android_world import checkpointer as checkpointer_lib
    from android_world import registry, suite_utils
    from android_world.agents import m3a
    from android_world.env import env_launcher

    sys.path.insert(0, HERE)
    from claude_wrapper import ClaudeWrapper
    from droidpath_agent import DroidPathAgent, load_tools

    env = env_launcher.load_and_setup_env(
        console_port=args.console_port, emulator_setup=args.perform_emulator_setup, adb_path=args.adb_path
    )
    reg = registry.TaskRegistry()
    suite = suite_utils.create_suite(
        reg.get_registry(family=args.suite_family),
        n_task_combinations=args.n_task_combinations,
        seed=args.task_random_seed,
        tasks=args.tasks.split(",") if args.tasks else None,
        use_identical_params=False,
    )
    suite.suite_family = args.suite_family

    client = None
    if args.agent == "droidpath":
        from droidpath import DroidPathClient

        binary = args.droidpath_binary or os.path.join(REPO, "target", "release", "droidpath-mcp")
        client = DroidPathClient(
            binary if os.path.exists(binary) else None,
            serial=f"emulator-{args.console_port}",
            deploy=True,
        )
        client.__enter__()  # starts the MCP server and deploys the Android daemon
        agent = DroidPathAgent(
            env, client, anthropic.Anthropic(), args.model, load_tools(args.schema), auto_confirm=args.auto_confirm
        )
    else:
        agent = m3a.M3A(env, ClaudeWrapper(args.model))
    agent.name = args.agent
    agent.transition_pause = None

    run_dir = args.checkpoint_dir or checkpointer_lib.create_run_directory(args.output_path)
    meta = {
        "agent": args.agent,
        "model": args.model,
        "suite_family": args.suite_family,
        "n_task_combinations": args.n_task_combinations,
        "task_random_seed": args.task_random_seed,
        "auto_confirm": args.auto_confirm,
        "droidpath_commit": git_sha(REPO),
        "started": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    with open(os.path.join(run_dir, "meta.json"), "w", encoding="utf-8") as handle:
        json.dump(meta, handle, indent=2)
    print(f"Running {args.agent} -> {run_dir}")
    try:
        suite_utils.run(suite, agent, checkpointer=checkpointer_lib.IncrementalCheckpointer(run_dir), demo_mode=False)
    finally:
        if client is not None:
            client.close()
        env.close()
    print(f"Done. Summarise with: python summarize.py {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
