#!/usr/bin/env python3
"""Merge two AndroidWorld run directories into one JSON report and one Markdown table.

The columns are Success Rate, Latency, Tokens and Cost. Prices are USD per
million tokens and are required: there is no default, because a made-up price
would produce a made-up number.

Examples:
  python report.py runs/x/droidpath runs/x/m3a_claude --in-price 3 --out-price 15
  python report.py runs/x/droidpath runs/x/m3a_claude --in-price 3 --out-price 15 \
      --json-out report.json --md-out report.md

Run directories are the ones written by benchmarks/androidworld/run_eval.py:
a meta.json plus one JSON file per episode, as written by AndroidWorld's
IncrementalCheckpointer. This script is stdlib only and does not import
android_world.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

EPISODE_KEYS = (
    "is_successful",
    "episode_data",
    "episode_length",
    "run_time",
    "exception_info",
    "task_template",
)
TASK_SET_KEYS = ("suite_family", "n_task_combinations", "task_random_seed", "tasks")


class ReportError(Exception):
    """The two arms cannot be compared."""


def load_meta(run_dir: Path) -> Dict[str, Any]:
    path = Path(run_dir) / "meta.json"
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _looks_like_episode(payload: Dict[str, Any]) -> bool:
    return any(key in payload for key in EPISODE_KEYS)


def load_episodes(run_dir: Path) -> List[Dict[str, Any]]:
    """Read episode JSON files from a run directory, ignoring anything else."""
    episodes: List[Dict[str, Any]] = []
    directory = Path(run_dir)
    if not directory.is_dir():
        return episodes
    for path in sorted(directory.glob("*.json")):
        if path.name == "meta.json":
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(payload, dict) and _looks_like_episode(payload):
            episodes.append(payload)
        elif isinstance(payload, list):
            episodes.extend(
                item for item in payload if isinstance(item, dict) and _looks_like_episode(item)
            )
    return episodes


def _token_total(episode: Dict[str, Any], key: str) -> Optional[int]:
    data = episode.get("episode_data")
    if not isinstance(data, dict):
        return None
    values = data.get(key)
    if not isinstance(values, list):
        return None
    numbers = [value for value in values if isinstance(value, (int, float))]
    if not numbers:
        return None
    return int(sum(numbers))


def _numbers(episodes: Iterable[Dict[str, Any]], key: str) -> List[float]:
    values = []
    for episode in episodes:
        value = episode.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            values.append(float(value))
    return values


def summarise(episodes: List[Dict[str, Any]], in_price: float, out_price: float) -> Dict[str, Any]:
    """Aggregate one arm. Missing data stays None, never 0."""
    ok = [episode for episode in episodes if episode.get("exception_info") is None]
    n = len(ok)

    scored = [episode for episode in ok if episode.get("is_successful") is not None]
    wins = sum(1 for episode in scored if episode.get("is_successful") in (1.0, True))
    success_rate = wins / len(scored) if scored else None

    latencies = _numbers(ok, "run_time")
    input_tokens = [_token_total(episode, "input_tokens") for episode in ok]
    output_tokens = [_token_total(episode, "output_tokens") for episode in ok]
    have_input = [value for value in input_tokens if value is not None]
    have_output = [value for value in output_tokens if value is not None]
    has_tokens = bool(have_input or have_output)

    mean_input = statistics.mean(have_input) if have_input else None
    mean_output = statistics.mean(have_output) if have_output else None
    mean_tokens = None
    mean_cost = None
    if has_tokens:
        mean_tokens = (mean_input or 0) + (mean_output or 0)
        mean_cost = ((mean_input or 0) * in_price + (mean_output or 0) * out_price) / 1e6

    return {
        "episodes": len(episodes),
        "excluded": len(episodes) - n,
        "n": n,
        "success_rate": success_rate,
        "median_latency_s": statistics.median(latencies) if latencies else None,
        "mean_input_tokens": mean_input,
        "mean_output_tokens": mean_output,
        "mean_tokens": mean_tokens,
        "mean_cost_usd": mean_cost,
    }


def _task_set(meta: Dict[str, Any]) -> Dict[str, Any]:
    return {key: meta.get(key) for key in TASK_SET_KEYS}


def build_report(
    droidpath_dir: Path,
    vision_dir: Path,
    in_price: float,
    out_price: float,
) -> Dict[str, Any]:
    """Merge both arms, or raise ReportError when they are not comparable."""
    meta_droidpath = load_meta(droidpath_dir)
    meta_vision = load_meta(vision_dir)

    models = {meta.get("model") for meta in (meta_droidpath, meta_vision) if meta.get("model")}
    if len(models) > 1:
        raise ReportError(f"the arms used different models: {', '.join(sorted(models))}")
    if not models:
        raise ReportError("neither arm has a model id in meta.json")
    if not (meta_droidpath.get("model") and meta_vision.get("model")):
        raise ReportError("one arm has no model id in meta.json")

    task_set_droidpath = _task_set(meta_droidpath)
    task_set_vision = _task_set(meta_vision)
    if task_set_droidpath != task_set_vision:
        raise ReportError(
            "the arms used different task sets: "
            f"{task_set_droidpath} != {task_set_vision}"
        )

    model = models.pop()
    commit = meta_droidpath.get("droidpath_commit") or meta_vision.get("droidpath_commit")
    date = meta_droidpath.get("started") or meta_vision.get("started")

    return {
        "model": model,
        "commit": commit,
        "date": date,
        "prices": {"input_per_mtok": in_price, "output_per_mtok": out_price},
        "arms": {
            "droidpath": summarise(load_episodes(droidpath_dir), in_price, out_price),
            "m3a_claude": summarise(load_episodes(vision_dir), in_price, out_price),
        },
    }


def _no_data(value: Any, spec: str) -> str:
    return "no data" if value is None else format(value, spec)


def _rate(value: Optional[float]) -> str:
    return "no data" if value is None else f"{100 * value:.1f}%"


def render_markdown(report: Dict[str, Any]) -> str:
    model = report.get("model") or "no data"
    commit = report.get("commit") or "no data"
    date = report.get("date") or "no data"
    lines = [
        "| arm | model | n | success rate | latency (s) | tokens | cost (USD) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for arm, summary in report["arms"].items():
        lines.append(
            "| "
            + " | ".join(
                [
                    arm,
                    model,
                    str(summary["n"]),
                    _rate(summary["success_rate"]),
                    _no_data(summary["median_latency_s"], ".1f"),
                    _no_data(summary["mean_tokens"], ".0f"),
                    _no_data(summary["mean_cost_usd"], ".3f"),
                ]
            )
            + " |"
        )
    prices = report["prices"]
    lines += [
        "",
        f"Model `{model}`, commit `{commit}`, date `{date}`.",
        f"Prices are USD per million tokens: input {prices['input_per_mtok']}, "
        f"output {prices['output_per_mtok']}.",
        "`no data` means the run did not record that value. It is not zero.",
    ]
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Merge two AndroidWorld run directories.")
    parser.add_argument("droidpath_run", help="run directory of the DroidPath arm")
    parser.add_argument("vision_run", help="run directory of the pure-vision arm (m3a_claude)")
    parser.add_argument("--in-price", type=float, required=True, help="USD per million input tokens")
    parser.add_argument("--out-price", type=float, required=True, help="USD per million output tokens")
    parser.add_argument("--json-out", default=None, help="write the merged JSON here")
    parser.add_argument("--md-out", default=None, help="write the Markdown table here")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = build_report(Path(args.droidpath_run), Path(args.vision_run), args.in_price, args.out_price)
    except ReportError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    markdown = render_markdown(report)
    print(markdown, end="")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.md_out:
        Path(args.md_out).write_text(markdown, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
