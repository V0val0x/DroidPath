#!/usr/bin/env python3
"""Compare DroidPath computer-use against a screenshot-only vision loop.

The harness runs the same five Settings tasks against the same mock Android
daemon. Both policies are scripted oracles, so success rate measures the
transport/observation layer, not an LLM's reasoning. Latency and token counts
are measured where possible; LLM turn latency is a configurable model constant.

Usage:
    python benchmarks/compare_computer_use.py
    python benchmarks/compare_computer_use.py --json report.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[3]
SDK_TESTS = REPO_ROOT / "packages" / "droidpath-sdk-python" / "tests"
sys.path.insert(0, str(SDK_TESTS))

from droidpath import DroidPathClient  # noqa: E402
from mock_daemon import MockAndroidDaemon  # type: ignore[import-not-found]  # noqa: E402
from support import fake_adb_env, resolve_mcp_binary  # type: ignore[import-not-found]  # noqa: E402

# Anthropic documents image tokens as ceil(width * height / 750).
IMAGE_TOKEN_DIVISOR = 750
VISION_PROMPT_TOKENS = 400
VISION_OUTPUT_TOKENS = 120
VISION_TOOL_SCHEMA_TOKENS = 600
DROIDPATH_PROMPT_TOKENS = 300
DROIDPATH_OUTPUT_TOKENS = 100


@dataclass(frozen=True)
class Task:
    task_id: str
    name: str
    route: Tuple[str, ...]
    droid_target: str
    target_screen: str


TASKS: Tuple[Task, ...] = (
    Task(
        "night_light", "Open Night Light", ("Display", "Night Light"), "Night Light", "Night Light"
    ),
    Task(
        "internet",
        "Open Internet settings",
        ("Network & internet", "Internet"),
        "Internet",
        "Internet",
    ),
    Task("battery", "Open Battery settings", ("Battery",), "Battery", "Battery"),
    Task("apps", "Open Apps settings", ("Apps",), "Apps", "Apps"),
    Task("about_phone", "Open About phone", ("About phone",), "About phone", "About phone"),
)


@dataclass
class PolicyResult:
    task_id: str
    success: bool
    steps: int
    measured_ms: float
    modeled_ms: float
    input_tokens: int
    output_tokens: int
    cost_usd: float
    notes: List[str] = field(default_factory=list)


def text_tokens(value: str) -> int:
    return math.ceil(len(value) / 4)


def image_tokens(width: int, height: int) -> int:
    return math.ceil(width * height / IMAGE_TOKEN_DIVISOR)


def find_node(nodes: List[Dict[str, Any]], text: str) -> Optional[Dict[str, Any]]:
    needle = text.lower()
    for node in nodes:
        label = str(node.get("text") or node.get("content_desc") or "")
        if needle == label.lower():
            return node
    for node in nodes:
        label = str(node.get("text") or node.get("content_desc") or "")
        if needle in label.lower():
            return node
    return None


def tap_node(client: DroidPathClient, node: Dict[str, Any]) -> None:
    result = client.tap_element(x=int(node["center_x"]), y=int(node["center_y"]))
    if result.is_error:
        raise RuntimeError(result.text)


def run_vision_policy(
    client: DroidPathClient,
    daemon: MockAndroidDaemon,
    task: Task,
    *,
    model_latency_ms: float,
    input_price: float,
    output_price: float,
) -> PolicyResult:
    daemon.reset()
    client.get_ui_tree()  # refresh the bridge after the daemon-side reset
    measured_ms = 0.0
    input_tokens = 0
    steps = 0
    notes: List[str] = []
    try:
        for screen in task.route:
            started = time.perf_counter()
            observation = client.get_ui_tree(include_vision=True)
            measured_ms += (time.perf_counter() - started) * 1000.0
            steps += 1
            vision = observation.vision or {}
            width = int(vision.get("width") or 0)
            height = int(vision.get("height") or 0)
            input_tokens += (
                VISION_PROMPT_TOKENS
                + VISION_TOOL_SCHEMA_TOKENS
                + text_tokens(observation.text)
                + (image_tokens(width, height) if observation.image is not None else 0)
            )
            node = find_node(observation.nodes, screen)
            if node is None:
                notes.append(f"could not find {screen!r}")
                return PolicyResult(
                    task.task_id,
                    False,
                    steps,
                    measured_ms,
                    0.0,
                    input_tokens,
                    steps * VISION_OUTPUT_TOKENS,
                    0.0,
                    notes,
                )
            started = time.perf_counter()
            tap_node(client, node)
            measured_ms += (time.perf_counter() - started) * 1000.0
        started = time.perf_counter()
        final = client.get_ui_tree(include_vision=True)
        measured_ms += (time.perf_counter() - started) * 1000.0
        steps += 1
        vision = final.vision or {}
        width = int(vision.get("width") or 0)
        height = int(vision.get("height") or 0)
        input_tokens += (
            VISION_PROMPT_TOKENS
            + VISION_TOOL_SCHEMA_TOKENS
            + text_tokens(final.text)
            + (image_tokens(width, height) if final.image is not None else 0)
        )
        success = daemon.current_screen == task.target_screen
    except Exception as exc:  # pragma: no cover - defensive benchmark path
        notes.append(str(exc))
        success = False
    output_tokens = steps * VISION_OUTPUT_TOKENS
    cost = (input_tokens * input_price + output_tokens * output_price) / 1_000_000
    return PolicyResult(
        task_id=task.task_id,
        success=success,
        steps=steps,
        measured_ms=measured_ms,
        modeled_ms=measured_ms + steps * model_latency_ms,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost,
        notes=notes,
    )


def run_droidpath_policy(
    client: DroidPathClient,
    daemon: MockAndroidDaemon,
    task: Task,
    *,
    tool_tokens: int,
    model_latency_ms: float,
    input_price: float,
    output_price: float,
) -> PolicyResult:
    daemon.reset()
    client.get_ui_tree()  # refresh the bridge after the daemon-side reset
    measured_ms = 0.0
    input_tokens = tool_tokens + DROIDPATH_PROMPT_TOKENS
    steps = 0
    notes: List[str] = []
    try:
        started = time.perf_counter()
        result = client.navigate_to_node(
            task.droid_target,
            auto_explore=True,
            max_steps=6,
            step_timeout_ms=500,
        )
        measured_ms += (time.perf_counter() - started) * 1000.0
        steps = 1
        input_tokens += text_tokens(task.droid_target) + text_tokens(result.text)
        if result.is_error or result.status not in {"arrived", "already_at_target"}:
            notes.append(f"{task.droid_target!r} -> {result.status or 'error'}")
            success = False
        else:
            success = daemon.current_screen == task.target_screen
    except Exception as exc:  # pragma: no cover - defensive benchmark path
        notes.append(str(exc))
        success = False
    output_tokens = steps * DROIDPATH_OUTPUT_TOKENS
    cost = (input_tokens * input_price + output_tokens * output_price) / 1_000_000
    return PolicyResult(
        task_id=task.task_id,
        success=success,
        steps=steps,
        measured_ms=measured_ms,
        modeled_ms=measured_ms + steps * model_latency_ms,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_usd=cost,
        notes=notes,
    )


def markdown_table(results: List[Tuple[Task, PolicyResult, PolicyResult]]) -> str:
    lines = [
        "| Task | Vision steps | DroidPath calls | Vision tokens | DroidPath tokens | "
        "Vision $/task | DroidPath $/task | Vision latency | DroidPath latency | "
        "Success (V/D) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |",
    ]
    for task, vision, droid in results:
        lines.append(
            f"| {task.name} | {vision.steps} | {droid.steps} | "
            f"{vision.input_tokens + vision.output_tokens:,} | "
            f"{droid.input_tokens + droid.output_tokens:,} | "
            f"${vision.cost_usd:.5f} | ${droid.cost_usd:.5f} | "
            f"{vision.modeled_ms / 1000:.1f}s | {droid.modeled_ms / 1000:.1f}s | "
            f"{'✅' if vision.success else '❌'}/{'✅' if droid.success else '❌'} |"
        )
    return "\n".join(lines)


def aggregate(results: List[Tuple[Task, PolicyResult, PolicyResult]]) -> Dict[str, Any]:
    vision_tokens = sum(v.input_tokens + v.output_tokens for _, v, _ in results)
    droid_tokens = sum(d.input_tokens + d.output_tokens for _, _, d in results)
    vision_cost = sum(v.cost_usd for _, v, _ in results)
    droid_cost = sum(d.cost_usd for _, _, d in results)
    return {
        "tasks": len(results),
        "vision_success_rate": sum(1 for _, v, _ in results if v.success) / len(results),
        "droidpath_success_rate": sum(1 for _, _, d in results if d.success) / len(results),
        "vision_tokens": vision_tokens,
        "droidpath_tokens": droid_tokens,
        "token_reduction": vision_tokens / droid_tokens if droid_tokens else 0.0,
        "vision_cost_usd": vision_cost,
        "droidpath_cost_usd": droid_cost,
        "cost_reduction": vision_cost / droid_cost if droid_cost else 0.0,
        "vision_modeled_latency_s": sum(v.modeled_ms for _, v, _ in results) / 1000,
        "droidpath_modeled_latency_s": sum(d.modeled_ms for _, _, d in results) / 1000,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="write the raw report as JSON")
    parser.add_argument("--model-latency-ms", type=float, default=1950.0)
    parser.add_argument("--input-price", type=float, default=3.0, help="USD per 1M input tokens")
    parser.add_argument("--output-price", type=float, default=15.0, help="USD per 1M output tokens")
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()

    binary = resolve_mcp_binary(REPO_ROOT)
    if binary is None:
        print("droidpath-mcp is not built; run `cargo build -p droidpath-mcp`", file=sys.stderr)
        return 2

    daemon = MockAndroidDaemon().start()
    tmp = Path(tempfile.mkdtemp(prefix="droidpath-bench-"))
    client = DroidPathClient(
        binary=str(binary),
        daemon_port=daemon.port,
        graph_path=str(tmp / "graph.json"),
        env=fake_adb_env(tmp),
        timeout=60.0,
    )
    try:
        tools = client.list_tools()
        tool_tokens = text_tokens(json.dumps([tool.input_schema for tool in tools]))
        results: List[Tuple[Task, PolicyResult, PolicyResult]] = []
        for _ in range(max(1, args.repeat)):
            for task in TASKS:
                vision = run_vision_policy(
                    client,
                    daemon,
                    task,
                    model_latency_ms=args.model_latency_ms,
                    input_price=args.input_price,
                    output_price=args.output_price,
                )
                droid = run_droidpath_policy(
                    client,
                    daemon,
                    task,
                    tool_tokens=tool_tokens,
                    model_latency_ms=args.model_latency_ms,
                    input_price=args.input_price,
                    output_price=args.output_price,
                )
                results.append((task, vision, droid))
        summary = aggregate(results)
    finally:
        client.close()
        daemon.stop()

    print("# DroidPath vs screenshot-only computer use")
    print()
    print(markdown_table(results))
    print()
    print(f"Tool schema tokens (measured): {tool_tokens:,}")
    print(f"Model latency assumption: {args.model_latency_ms:.0f} ms per LLM turn")
    print(
        "Vision per-step overhead: "
        f"{VISION_PROMPT_TOKENS} prompt + {VISION_TOOL_SCHEMA_TOKENS} tool schema tokens"
    )
    print()
    print("## Aggregate")
    for key, value in summary.items():
        print(f"- {key}: {value:.3f}" if isinstance(value, float) else f"- {key}: {value}")

    if args.json:
        report = {
            "summary": summary,
            "tool_schema_tokens": tool_tokens,
            "assumptions": {
                "model_latency_ms": args.model_latency_ms,
                "input_price_usd_per_mtok": args.input_price,
                "output_price_usd_per_mtok": args.output_price,
                "image_token_divisor": IMAGE_TOKEN_DIVISOR,
            },
            "results": [
                {
                    "task": task.task_id,
                    "vision": vision.__dict__,
                    "droidpath": droid.__dict__,
                }
                for task, vision, droid in results
            ],
        }
        args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nJSON report: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
