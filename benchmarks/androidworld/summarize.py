#!/usr/bin/env python3
"""Summarise one or two AndroidWorld run directories into a markdown table.

  python summarize.py runs/<droidpath-run> [runs/<m3a-run>] [--in_price 3 --out_price 15]

Prices are USD per million tokens; pass the real prices of the model you used. Token counts for the
DroidPath arm come from the agent's per-step data; the M3A arm reports no token data, so its cost column
is left blank unless you pass --m3a_tokens_per_episode from your own API logs.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import statistics


def load_episodes(run_dir: str) -> list[dict]:
    from android_world import checkpointer as checkpointer_lib

    return checkpointer_lib.IncrementalCheckpointer(run_dir).load()


def _sum_steps(episode: dict, key: str) -> int:
    data = episode.get("episode_data") or {}
    values = data.get(key) or []
    return int(sum(v for v in values if isinstance(v, (int, float))))


def _gate_stopped(episode: dict) -> bool:
    """The safety gate blocked a step in this episode, so a failure is not (only) the agent's."""
    steps = (episode.get("episode_data") or {}).get("statuses") or []
    return any("requires_confirmation" in (statuses or []) for statuses in steps)


def summarise(episodes: list[dict], in_price: float, out_price: float, strict: bool = False) -> dict:
    ok = [e for e in episodes if e.get("exception_info") is None]
    n = len(ok)
    wins = sum(1 for e in ok if e.get("is_successful") == 1.0 or e.get("is_successful") is True)
    in_tok = [_sum_steps(e, "input_tokens") for e in ok]
    out_tok = [_sum_steps(e, "output_tokens") for e in ok]
    have_tokens = any(in_tok) or any(out_tok)
    by_task: dict[str, list[float]] = collections.defaultdict(list)
    for e in ok:
        by_task[e.get("task_template", "?")].append(1.0 if e.get("is_successful") in (1.0, True) else 0.0)
    return {
        "episodes": len(episodes),
        "excluded_exceptions": len(episodes) - n,
        "success_rate": wins / (len(episodes) if strict else n) if n else None,
        "failed_at_gate": sum(1 for e in ok if e.get("is_successful") not in (1.0, True) and _gate_stopped(e)),
        "median_steps": statistics.median([e.get("episode_length", 0) for e in ok]) if n else None,
        "median_seconds": statistics.median([e.get("run_time", 0.0) for e in ok]) if n else None,
        "mean_input_tokens": statistics.mean(in_tok) if have_tokens and n else None,
        "mean_output_tokens": statistics.mean(out_tok) if have_tokens and n else None,
        "mean_cost_usd": None if not (in_price or out_price) else (statistics.mean(in_tok) * in_price + statistics.mean(out_tok) * out_price) / 1e6 if have_tokens and n else None,
        "worst_templates": sorted(((statistics.mean(v), k) for k, v in by_task.items()))[:8],
    }


def fmt(value, spec="{:.1f}"):
    return "n/a" if value is None else spec.format(value)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+")
    parser.add_argument("--strict", action="store_true",
                        help="count episodes lost to exceptions as failures (the number to publish)")
    parser.add_argument("--in_price", type=float, default=0.0)
    parser.add_argument("--out_price", type=float, default=0.0)
    args = parser.parse_args()
    rows = []
    for run in args.runs:
        meta_path = os.path.join(run, "meta.json")
        meta = json.load(open(meta_path, encoding="utf-8")) if os.path.exists(meta_path) else {}
        s = summarise(load_episodes(run), args.in_price, args.out_price, args.strict)
        rows.append((meta, s))
    print("| arm | model | episodes | success | failed after a gate stop | median steps | median s | mean in tok | mean out tok | mean cost $ |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for meta, s in rows:
        rate = None if s["success_rate"] is None else 100 * s["success_rate"]
        print(f"| {meta.get('agent', '?')} | {meta.get('model', '?')} | {s['episodes']} (excl. {s['excluded_exceptions']}) | "
              f"{fmt(rate)}% | {s['failed_at_gate']} | {fmt(s['median_steps'])} | {fmt(s['median_seconds'])} | {fmt(s['mean_input_tokens'], '{:.0f}')} | "
              f"{fmt(s['mean_output_tokens'], '{:.0f}')} | {fmt(s['mean_cost_usd'], '{:.3f}')} |")
    print()
    for meta, s in rows:
        print(f"Weakest templates for {meta.get('agent', '?')}:", ", ".join(f"{k} ({v:.2f})" for v, k in s["worst_templates"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
