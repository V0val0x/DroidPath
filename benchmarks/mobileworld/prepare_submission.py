#!/usr/bin/env python3
"""Generate a Tongyi-MAI/MobileWorld leaderboard.json entry and bundle command.

Stdlib-only helper matching MobileWorld's docs/submit.md schema (`category: "Agentic"`).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from typing import Optional


def build_entry(
    *,
    model: str,
    organization: str,
    gui_only: float,
    user_int: Optional[float] = None,
    mcp: Optional[float] = None,
    max_steps: int = 50,
    runs: int = 1,
    link: str = "https://github.com/V0val0x/DroidPath",
    date: Optional[str] = None,
    slug: str = "droidpath-v280",
    notes: Optional[str] = None,
) -> dict:
    return {
        "model": model,
        "organization": organization,
        "date": date or dt.date.today().isoformat(),
        "link": link,
        "category": "Agentic",
        "model_type": "Agent Framework (MCP + Shadow DOM)",
        "max_steps": max_steps,
        "runs": runs,
        "gui_only": round(gui_only, 2),
        "user_int": round(user_int, 2) if user_int is not None else None,
        "mcp": round(mcp, 2) if mcp is not None else None,
        "agent_type": "droidpath_hybrid",
        "num_images_in_history": 0,
        "notes": notes
        or "DroidPath v2.8.0 (Rust + Kotlin Shadow DOM, screen_diff, android_batch_actions, optional vision fallback).",
        "traj_file": f"trajs/{slug}.json.gz",
    }


def render_markdown_card(entry: dict) -> str:
    """Render a hyperfine-style reproducible Markdown summary card for README/articles."""
    user_int = f"{entry['user_int']:.2f}%" if entry.get("user_int") is not None else "—"
    mcp = f"{entry['mcp']:.2f}%" if entry.get("mcp") is not None else "—"
    return (
        f"### MobileWorld Result — {entry['model']}\n\n"
        "| Category | Model | GUI-Only | User-Int | MCP | Max Steps |\n"
        "| --- | --- | ---: | ---: | ---: | ---: |\n"
        f"| `{entry['category']}` | {entry['model']} | **{entry['gui_only']:.2f}%** | {user_int} | {mcp} | {entry['max_steps']} |\n\n"
        f"Source: `{entry['traj_file']}` · Date: `{entry['date']}`\n"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Prepare a MobileWorld leaderboard submission snippet.")
    ap.add_argument("--traj-dir", required=True, help="MobileWorld trajectory log dir (e.g. traj_logs/droidpath)")
    ap.add_argument("--model", required=True, help="Display name (e.g. 'DroidPath + claude-sonnet-5-5')")
    ap.add_argument("--organization", default="DroidPath (Open Source)")
    ap.add_argument("--gui-only", type=float, required=True, help="GUI-only success rate (0-100)")
    ap.add_argument("--user-int", type=float, default=None, help="User-interaction success rate (0-100)")
    ap.add_argument("--mcp", type=float, default=None, help="MCP category success rate (0-100)")
    ap.add_argument("--max-steps", type=int, default=50)
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--slug", default="droidpath-v280")
    ap.add_argument("--out-json", default=None, help="Optional path to write the JSON entry")
    ap.add_argument("--out-md", default=None, help="Optional path to write a Markdown summary card")
    args = ap.parse_args()

    entry = build_entry(
        model=args.model,
        organization=args.organization,
        gui_only=args.gui_only,
        user_int=args.user_int,
        mcp=args.mcp,
        max_steps=args.max_steps,
        runs=args.runs,
        slug=args.slug,
    )
    rendered = json.dumps(entry, indent=2)
    if args.out_json:
        Path(args.out_json).write_text(rendered + "\n", encoding="utf-8")
        print(f"Wrote {args.out_json}")
    else:
        print(rendered)
    if args.out_md:
        Path(args.out_md).write_text(render_markdown_card(entry), encoding="utf-8")
        print(f"Wrote {args.out_md}")

    print("\nBundle command (run inside Tongyi-MAI/MobileWorld):")
    print(
        f"  uv run python site/bundle_trajs.py {args.traj_dir} "
        f"-o site/trajs/{args.slug}.json.gz --with-screenshots"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
