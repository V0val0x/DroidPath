"""Verified recipes: trace compilation, postconditions, replay, fallback, safety."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import pytest

from droidpath import (
    Recipe,
    RecipeError,
    ToolResult,
    recipe_from_trace,
    run_recipe,
)
from droidpath.recipes import evaluate_check, label_absent, label_present, text_contains


def event(
    seq: int,
    tool: str,
    arguments: Optional[Dict[str, Any]] = None,
    preview: str = '{"status":"ok"}',
    is_error: bool = False,
) -> Dict[str, Any]:
    return {
        "seq": seq,
        "ts": "2026-12-22T10:00:00Z",
        "tool": tool,
        "arguments": arguments or {},
        "is_error": is_error,
        "duration_ms": 5,
        "result_preview": preview,
        "state_before": "aaaa",
        "state_after": "bbbb",
        "top_labels": [],
    }


def write_trace(tmp_path: Path, events: Sequence[Dict[str, Any]]) -> Path:
    path = tmp_path / "trace.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    return path


def good_events() -> List[Dict[str, Any]]:
    return [
        event(1, "android_get_ui_tree", {}, "[]"),
        event(2, "android_launch_app", {"package": "com.android.settings"}),
        event(3, "android_explore_and_click", {"target": "Wi-Fi"}, '{"status":"no_route"}'),
        event(4, "android_explore_and_click", {"target": "Battery"}),
        event(5, "android_tap_element", {"x": 1}, "boom", is_error=True),
        event(6, "android_graph_stats", {}, "{}"),
    ]


class FakeClient:
    def __init__(
        self, screen: str = '[{"text":"Battery"}]', statuses: Optional[Dict[int, str]] = None
    ):
        self.screen = screen
        self.statuses = statuses or {}
        self.errors: set[int] = set()
        self.calls: List[tuple[str, Dict[str, Any]]] = []

    def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> ToolResult:
        self.calls.append((name, dict(arguments or {})))
        if name == "android_get_ui_tree":
            text = self.screen
            return ToolResult(name, text, ({"type": "text", "text": text},), False, 0.0)
        index = sum(1 for call in self.calls if call[0] != "android_get_ui_tree") - 1
        status = self.statuses.get(index)
        text = json.dumps({"status": status}) if status else '{"status":"ok"}'
        return ToolResult(name, text, ({"type": "text", "text": text},), index in self.errors, 0.0)

    def action_calls(self) -> List[tuple[str, Dict[str, Any]]]:
        return [call for call in self.calls if call[0] != "android_get_ui_tree"]


def compile_good(tmp_path: Path, **kwargs: Any) -> Recipe:
    return recipe_from_trace(
        write_trace(tmp_path, good_events()), "battery", "Open Battery", **kwargs
    )


def test_compile_keeps_only_successful_state_changes(tmp_path: Path) -> None:
    recipe = compile_good(tmp_path, postconditions=[label_present("Battery")])
    assert [(s.tool, s.arguments) for s in recipe.macro.steps] == [
        ("android_launch_app", {"package": "com.android.settings"}),
        ("android_explore_and_click", {"target": "Battery"}),
    ]
    assert recipe.verified


@pytest.mark.parametrize("status", ["requires_confirmation", "secure_screen_active"])
def test_refuses_trace_with_stop_status(tmp_path: Path, status: str) -> None:
    stop = event(7, "android_keyevent", {"keycode": 66}, f'{{"status":"{status}"}}')
    events = [*good_events(), stop]
    with pytest.raises(RecipeError, match=status):
        recipe_from_trace(write_trace(tmp_path, events), "x", "y")


def test_refuses_truncated_stop_preview(tmp_path: Path) -> None:
    preview = '{"blocked":"requires_confirmation","hazard'
    events = [*good_events(), event(7, "android_type_text", {"text": "***"}, preview)]
    with pytest.raises(RecipeError):
        recipe_from_trace(write_trace(tmp_path, events), "x", "y")


def test_refuses_confirmed_argument(tmp_path: Path) -> None:
    events = [event(1, "android_tap_element", {"x": 1, "confirmed": True})]
    with pytest.raises(RecipeError, match="confirmed"):
        recipe_from_trace(write_trace(tmp_path, events), "x", "y")


def test_refuses_unknown_tool_and_empty_trace(tmp_path: Path) -> None:
    with pytest.raises(RecipeError, match="unknown tool"):
        recipe_from_trace(write_trace(tmp_path, [event(1, "android_format_disk")]), "x", "y")
    with pytest.raises(RecipeError, match="no successful"):
        recipe_from_trace(
            write_trace(tmp_path, [event(1, "android_get_ui_tree", {}, "[]")]), "x", "y"
        )


def test_parameter_substitution_and_redacted_text(tmp_path: Path) -> None:
    events = [
        event(1, "android_explore_and_click", {"target": "Search"}),
        event(2, "android_type_text", {"text": "***", "press_enter": False}),
        event(3, "android_open_url", {"url": "https://example.com/q?x=cats"}),
    ]
    path = write_trace(tmp_path, events)
    with pytest.raises(RecipeError, match="redacted"):
        recipe_from_trace(path, "s", "search")
    recipe = recipe_from_trace(
        path,
        "s",
        "search",
        parameters={"query": "***", "topic": "cats"},
        postconditions=[text_contains("${query}")],
    )
    steps = recipe.macro.plan({"query": "pizza", "topic": "dogs"})
    assert steps[1].arguments["text"] == "pizza"
    assert steps[2].arguments["url"] == "https://example.com/q?x=dogs"
    assert recipe.macro.parameters[0].example is None


def test_unverified_refuses_unless_allowed(tmp_path: Path) -> None:
    recipe = compile_good(tmp_path)
    assert recipe.unverified
    client = FakeClient()
    with pytest.raises(RecipeError, match="unverified"):
        run_recipe(client, recipe)
    assert client.calls == []
    result = run_recipe(client, recipe, allow_unverified=True)
    assert result.success and not result.verified and result.steps_run == 2


def test_postcondition_pass_and_fail(tmp_path: Path) -> None:
    recipe = compile_good(
        tmp_path, postconditions=[label_present("battery"), label_absent("Error")]
    )
    ok = run_recipe(FakeClient(), recipe)
    assert ok.success and ok.verified and not ok.used_fallback
    assert [c.passed for c in ok.checks] == [True, True]
    bad = run_recipe(FakeClient(screen='[{"text":"Error"}]'), recipe)
    assert not bad.success and not bad.used_fallback
    assert [c.passed for c in bad.checks] == [False, False]
    assert "postcondition failed" in (bad.stopped_reason or "")


def test_compact_text_screen_checks() -> None:
    screen = "Battery 83% [button]\nSettings"
    assert evaluate_check(label_present("battery"), screen, {})
    assert evaluate_check(label_absent("Wi-Fi"), screen, {})
    assert evaluate_check(text_contains("83%"), screen, {})


def test_fallback_called_once_on_failed_check(tmp_path: Path) -> None:
    recipe = compile_good(tmp_path, postconditions=[label_present("Battery")])
    client = FakeClient(screen='[{"text":"Home"}]')
    seen: List[tuple[str, str]] = []

    def fallback(goal: str, screen: str) -> None:
        seen.append((goal, screen))
        client.screen = '[{"text":"Battery"}]'

    result = run_recipe(client, recipe, fallback=fallback)
    assert len(seen) == 1 and seen[0][0] == "Open Battery" and "Home" in seen[0][1]
    assert result.used_fallback and result.success


def test_fallback_called_once_on_step_error_and_drift(tmp_path: Path) -> None:
    recipe = compile_good(tmp_path, postconditions=[label_present("Battery")])
    erroring = FakeClient()
    erroring.errors.add(0)
    for client in (erroring, FakeClient(statuses={1: "target_not_found"})):
        goals: List[str] = []

        def fallback(goal: str, screen: str, sink: List[str] = goals) -> None:
            sink.append(goal)

        result = run_recipe(client, recipe, fallback=fallback)
        assert goals == ["Open Battery"]
        assert result.used_fallback
        assert result.steps_run <= 2


def test_fallback_that_does_not_fix_fails(tmp_path: Path) -> None:
    recipe = compile_good(tmp_path, postconditions=[label_present("Nope")])
    calls: List[str] = []
    result = run_recipe(FakeClient(), recipe, fallback=lambda g, s: calls.append(g))
    assert len(calls) == 1 and result.used_fallback and not result.success


@pytest.mark.parametrize("status", ["requires_confirmation", "secure_screen_active"])
def test_stop_status_halts_replay_without_fallback(tmp_path: Path, status: str) -> None:
    recipe = compile_good(tmp_path, postconditions=[label_present("Battery")])
    client = FakeClient(statuses={0: status})
    calls: List[str] = []
    result = run_recipe(client, recipe, fallback=lambda g, s: calls.append(g))
    assert result.halted and not result.success and calls == []
    assert len(client.action_calls()) == 1


def test_confirmed_is_never_injected_or_forwarded(tmp_path: Path) -> None:
    recipe = compile_good(tmp_path, postconditions=[label_present("Battery")])
    client = FakeClient(statuses={1: "requires_confirmation"})
    run_recipe(client, recipe)
    run_recipe(FakeClient(), recipe)
    assert all("confirmed" not in args for _, args in client.calls)
    assert "confirmed" not in recipe.to_json()
    tampered = json.loads(recipe.to_json())
    tampered["macro"]["steps"][0]["arguments"]["confirmed"] = True
    with pytest.raises(RecipeError, match="confirmed"):
        Recipe.from_dict(tampered)


def test_audit_lists_every_call_and_redacts_typed_text(tmp_path: Path) -> None:
    events = [event(1, "android_type_text", {"text": "***"})]
    recipe = recipe_from_trace(
        write_trace(tmp_path, events),
        "t",
        "type",
        parameters={"msg": "***"},
        postconditions=[text_contains("hello")],
    )
    client = FakeClient(screen="hello")
    result = run_recipe(client, recipe, {"msg": "hello"})
    assert client.action_calls()[0][1]["text"] == "hello"
    assert [a["phase"] for a in result.audit] == ["step", "read_screen"]
    assert result.audit[0]["arguments"]["text"] == "***"
    assert len(result.audit) == len(client.calls)


def test_missing_parameter_and_schema_version(tmp_path: Path) -> None:
    events = [event(1, "android_launch_app", {"package": "com.x"})]
    recipe = recipe_from_trace(
        write_trace(tmp_path, events),
        "p",
        "g",
        parameters={"pkg": "com.x"},
        postconditions=[text_contains("ok")],
    )
    with pytest.raises(RecipeError, match="pkg"):
        run_recipe(FakeClient(), recipe)
    payload = recipe.to_dict()
    payload["recipe_schema_version"] = 99
    with pytest.raises(RecipeError, match="schema_version"):
        Recipe.from_dict(payload)


def test_save_load_round_trip(tmp_path: Path) -> None:
    recipe = compile_good(tmp_path, postconditions=[label_present("Battery")])
    target = recipe.save(tmp_path / "out" / "battery.json")
    loaded = Recipe.load(target)
    assert loaded.postconditions == recipe.postconditions
    assert loaded.macro.steps == recipe.macro.steps
    assert json.loads(target.read_text())["recipe_schema_version"] == 1
