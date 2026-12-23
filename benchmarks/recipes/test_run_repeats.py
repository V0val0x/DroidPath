"""Tests for the statistics and the trace conversion. No device needed."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_recipes  # noqa: E402
import run_repeats as rr  # noqa: E402


def run(success, recipe=None, seconds=1.0, infra=None):
    return {"success": success, "recipe_success": success if recipe is None else recipe, "independent_check": success,
            "seconds": seconds, "start_seconds": 2.0, "tool_calls": 5, "model_tokens": 0, "infra": infra}


def test_wilson_matches_known_values():
    low, high = rr.wilson(20, 20)
    assert round(low, 3) == 0.839 and high == 1.0
    assert [round(x, 3) for x in rr.wilson(50, 54)] == [0.824, 0.971]


def test_summary_counts_faults_and_false_success_apart():
    row = rr.summarize([run(True, seconds=s) for s in range(1, 20)] + [run(False, recipe=True, seconds=99)]
                       + [run(False, infra="boom")])
    assert (row["runs"], row["passed"], row["infra_faults"], row["false_success"]) == (20, 19, 1, 1)
    assert row["p95_seconds"] == 19 and row["median_seconds"] == 10.5


def test_extract_keeps_order_and_marks_unanswered_calls(tmp_path):
    use = lambda i, name: {"type": "tool_use", "id": i, "name": name, "input": {}}  # noqa: E731
    document = {"messages": [
        {"role": "user", "content": "goal"},
        {"role": "assistant", "content": [use("a", "android_launch_app"), use("b", "android_keyevent")]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": "ok"}]},
        {"role": "assistant", "content": [use("c", "task_complete")]}]}
    path = tmp_path / "episode.json"
    path.write_text(json.dumps(document))
    assert [(e["seq"], e["tool"], e["is_error"]) for e in build_recipes.extract(path)] == [
        (1, "android_launch_app", False), (2, "android_keyevent", True)]


def test_shipped_recipes_match_their_traces():
    for name in build_recipes.SOURCES:
        assert build_recipes.build(name).to_json() == (build_recipes.OUT / f"{name}.json").read_text(encoding="utf-8")
