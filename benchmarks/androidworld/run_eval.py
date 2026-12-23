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

os.environ.setdefault("GRPC_ENABLE_FORK_SUPPORT", "false")  # adb children crash now and then on macOS otherwise
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))


sys.path.insert(0, os.path.join(HERE, "..", "common"))
from device_guard import find_adb  # noqa: E402


def git_sha(path: str) -> str:
    try:
        return subprocess.check_output(["git", "-C", path, "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def main(argv=None, client_factory=None, meta_extra=None) -> int:
    """`client_factory` replaces anthropic.Anthropic for the droidpath arm (dry_run.py passes a scripted fake);
    `meta_extra` is merged into meta.json so that such a run can never be mistaken for a real one."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", choices=["droidpath", "m3a_claude"], required=True)
    parser.add_argument("--model", required=True, help="Anthropic model id, identical for both arms")
    parser.add_argument("--suite_family", default="android_world")
    parser.add_argument("--tasks", default=None, help="comma separated task template names; default all")
    parser.add_argument("--n_task_combinations", type=int, default=1)
    parser.add_argument("--task_random_seed", type=int, default=30)
    parser.add_argument("--console_port", type=int, default=5554)
    parser.add_argument("--adb_path", default=find_adb())
    parser.add_argument("--perform_emulator_setup", action="store_true", help="first run only")
    parser.add_argument("--allow_unprepared_apps", action="store_true",
                        help="run although AndroidWorld has no app snapshot to restore before an episode; noted in meta.json")
    parser.add_argument("--output_path", default=os.path.join(HERE, "runs"))
    parser.add_argument("--checkpoint_dir", default="")
    parser.add_argument("--auto_confirm", action="store_true", help="DroidPath arm: pass confirmed=true for gated steps")
    parser.add_argument("--vision", action="store_true", help="DroidPath arm: the model may ask for screenshots")
    parser.add_argument("--effort", default=None, choices=["low", "medium", "high", "xhigh", "max"])
    parser.add_argument("--max_usd", type=float, default=5.0,
                        help="start no new episode once the estimated spend reaches this")
    parser.add_argument("--droidpath_binary", default=os.path.join(REPO, "target", "release", "droidpath-mcp"))
    parser.add_argument("--daemon_jar", default=os.path.join(REPO, "android-daemon", "build", "dist", "android-daemon.jar"),
                        help="dex jar pushed to the device; the copy next to the binary can be stale")
    parser.add_argument("--schema", default=os.path.join(REPO, "schemas", "anthropic-tools.json"))
    args = parser.parse_args(argv)

    from android_world import checkpointer as checkpointer_lib
    from android_world import episode_runner, registry, suite_utils
    from android_world.agents import m3a
    from android_world.env import env_launcher

    sys.path.insert(0, HERE)
    from claude_wrapper import ClaudeWrapper
    from device_guard import DeviceGuard
    from droidpath_agent import DroidPathAgent
    from prepare_apps import packages_of, suite_apps, unprepared
    from tool_loop import PRICES, ToolLoop, load_tools

    if args.model not in PRICES:
        parser.error(f"no price for {args.model} in common/tool_loop.py, so --max_usd cannot be enforced; add it first")

    guard = DeviceGuard(f"emulator-{args.console_port}", adb=args.adb_path)
    env = env_launcher.load_and_setup_env(
        console_port=args.console_port, emulator_setup=args.perform_emulator_setup, adb_path=guard.adb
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
    unready = unprepared(guard, packages_of(suite_apps(suite)))
    if unready and not args.allow_unprepared_apps:
        env.close()
        guard.close()
        raise SystemExit(f"no app snapshot for: {', '.join(unready)}. Run `python prepare_apps.py --apps '{','.join(unready)}'` "
                         "(free, clears the data of these apps on the emulator) or pass --allow_unprepared_apps.")

    if args.agent == "droidpath":
        if client_factory is None:
            import anthropic

            client_factory = anthropic.Anthropic
        loop = ToolLoop(
            client_factory(), args.model, load_tools(args.schema, vision=args.vision),
            auto_confirm=args.auto_confirm, vision=args.vision, effort=args.effort,
        )
        agent = DroidPathAgent(
            env, loop, lambda: guard.make_client(args.droidpath_binary, args.daemon_jar),
            release=lambda: guard.release_for_grading(env),
        )
        spender = agent
    else:
        spender = ClaudeWrapper(args.model)
        agent = m3a.M3A(env, spender)
    agent.name = args.agent
    agent.transition_pause = None

    run_dir = args.checkpoint_dir or checkpointer_lib.create_run_directory(args.output_path)
    os.makedirs(run_dir, exist_ok=True)
    meta = {
        "agent": args.agent,
        "model": args.model,
        "suite_family": args.suite_family,
        "n_task_combinations": args.n_task_combinations,
        "task_random_seed": args.task_random_seed,
        "auto_confirm": args.auto_confirm,
        "vision": args.vision,
        "apps_without_snapshot": unready,
        "effort": args.effort or "model default",
        "droidpath_commit": git_sha(REPO),
        "android_world_commit": git_sha(os.path.dirname(os.path.dirname(suite_utils.__file__))),
        **(meta_extra or {}),
        "started": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    with open(os.path.join(run_dir, "meta.json"), "w", encoding="utf-8") as handle:
        json.dump(meta, handle, indent=2)
    original_run_episode = episode_runner.run_episode
    failures = 0

    def run_episode(*a, **kw):
        """Stops the whole run on a spent budget or a dead API. AndroidWorld itself would skip to the next task."""
        nonlocal failures
        if spender.spent_usd >= args.max_usd:
            raise SystemExit(f"budget reached: ${spender.spent_usd:.2f} of ${args.max_usd:.2f}")
        try:
            try:
                result = original_run_episode(*a, **kw)
            finally:
                if args.agent == "droidpath":
                    agent.end_episode()
        except Exception as exc:
            failures += 1
            if failures >= 3:
                raise SystemExit(f"three episodes in a row failed on infrastructure, last: {exc}") from exc
            raise
        failures = 0
        return result

    episode_runner.run_episode = run_episode
    if args.agent == "droidpath":
        agent.trace_dir = os.path.join(run_dir, "traces")
    print(f"Running {args.agent} -> {run_dir}")
    try:
        suite_utils.run(suite, agent, checkpointer=checkpointer_lib.IncrementalCheckpointer(run_dir), demo_mode=False)
    finally:
        env.close()
        guard.close()
        print(f"Estimated model spend: ${spender.spent_usd:.2f}")
    print(f"Done. Summarise with: python summarize.py {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
