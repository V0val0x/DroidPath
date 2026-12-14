#!/usr/bin/env python3
"""Run the same AndroidWorld suite for two arms on a headless emulator.

The two arms are DroidPath and a pure-vision VLM (AndroidWorld's M3A agent),
both with the same model id. This script only orchestrates: it starts
``docker-compose.headless.yml``, then calls ``benchmarks/androidworld/run_eval.py``
once per arm.

Examples:
  python run.py --dry-run
  python run.py --model <model-id> --n-task-combinations 1
"""

from __future__ import annotations

import argparse
import datetime
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
COMPOSE_FILE = REPO / "docker-compose.headless.yml"
RUN_EVAL = REPO / "benchmarks" / "androidworld" / "run_eval.py"
KVM = Path("/dev/kvm")
ARMS = ("droidpath", "m3a_claude")


def missing_prerequisites() -> list[str]:
    """Return the names of what a real run needs and does not have."""
    missing = []
    if shutil.which("docker") is None:
        missing.append("docker")
    if not KVM.exists():
        missing.append("/dev/kvm")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        missing.append("ANTHROPIC_API_KEY")
    return missing


def compose_command(*args: str) -> list[str]:
    return ["docker", "compose", "-f", str(COMPOSE_FILE), *args]


def eval_command(arm: str, args: argparse.Namespace, run_root: Path) -> list[str]:
    command = [
        sys.executable,
        str(RUN_EVAL),
        "--agent",
        arm,
        "--model",
        args.model,
        "--n_task_combinations",
        str(args.n_task_combinations),
        "--task_random_seed",
        str(args.task_random_seed),
        "--console_port",
        str(args.console_port),
        "--checkpoint_dir",
        str(run_root / arm),
    ]
    if args.tasks:
        command += ["--tasks", args.tasks]
    return command


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Two-arm AndroidWorld run on a headless emulator.")
    parser.add_argument("--model", default=None, help="model id, identical for both arms")
    parser.add_argument("--n-task-combinations", type=int, default=1)
    parser.add_argument("--task-random-seed", type=int, default=30)
    parser.add_argument("--tasks", default=None, help="comma separated task template names")
    parser.add_argument("--console-port", type=int, default=5554)
    parser.add_argument("--output-dir", default=None, help="run root; default runs/<timestamp>")
    parser.add_argument("--dry-run", action="store_true", help="print the commands and exit")
    parser.add_argument("--keep-compose", action="store_true", help="leave the emulator running")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.dry_run and not args.model:
        parser.error("--model is required for a real run")
    if args.dry_run and not args.model:
        args.model = "<model-id>"

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_root = Path(args.output_dir) if args.output_dir else HERE / "runs" / stamp

    up = compose_command("up", "-d", "--wait")
    down = compose_command("down")
    commands = [up, *(eval_command(arm, args, run_root) for arm in ARMS)]

    if args.dry_run:
        print(f"run root: {run_root}")
        for command in commands:
            print(" ".join(command))
        if not args.keep_compose:
            print(" ".join(down))
        missing = missing_prerequisites()
        if missing:
            print(f"a real run would refuse to start, missing: {', '.join(missing)}")
        return 0

    missing = missing_prerequisites()
    if missing:
        print(
            f"refusing to start: missing {', '.join(missing)}",
            file=sys.stderr,
        )
        return 2
    if not RUN_EVAL.is_file():
        print(f"refusing to start: {RUN_EVAL} is missing", file=sys.stderr)
        return 2

    run_root.mkdir(parents=True, exist_ok=True)
    print(f"run root: {run_root}")

    code = 0
    try:
        print(" ".join(up))
        code = subprocess.run(up).returncode
        if code == 0:
            for arm in ARMS:
                command = eval_command(arm, args, run_root)
                print(" ".join(command))
                code = subprocess.run(command).returncode
                if code != 0:
                    break
    finally:
        if not args.keep_compose:
            print(" ".join(down))
            subprocess.run(down)

    if code == 0:
        print(f"done. Merge the arms with: python report.py {run_root / 'droidpath'} {run_root / 'm3a_claude'} --in-price <usd> --out-price <usd>")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
