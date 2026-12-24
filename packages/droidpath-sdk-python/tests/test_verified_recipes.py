"""Verified recipes: trace compilation, postconditions, replay, fallback, safety."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import pytest

from droidpath import (
    DroidPathTimeout,
    Recipe,
    RecipeError,
    SettingCheck,
    ToolInfo,
    ToolResult,
    cli,
    recipe_from_trace,
    run_recipe,
)
from droidpath.recipes import (
    Postcondition,
    evaluate_check,
    label_absent,
    label_present,
    text_contains,
)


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


def recipe_server_tool() -> ToolInfo:
    return ToolInfo("android_get_ui_tree", "", {"properties": {"format": {}}})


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


@pytest.mark.parametrize("value", [None, "false", 0, 1])
def test_only_a_plain_false_counts_as_not_confirmed(tmp_path: Path, value: Any) -> None:
    events = [event(1, "android_launch_app", {"package": "com.x", "confirmed": value})]
    with pytest.raises(RecipeError, match="confirmed"):
        recipe_from_trace(write_trace(tmp_path, events), "x", "y")


def test_trace_from_the_sdk_compiles_without_its_confirmed_false(tmp_path: Path) -> None:
    events = [event(1, "android_launch_app", {"package": "com.x", "confirmed": False})]
    recipe = recipe_from_trace(write_trace(tmp_path, events), "x", "y")
    assert recipe.macro.steps[0].arguments == {"package": "com.x"}


@pytest.mark.parametrize(
    "stop",
    [
        {"preview": '{"blocked_action":"Pay","screen":"app: com.x\\n1,2 Te'},
        {"preview": '{"screen":"app: com.x', "status": "requires_confirmation"},
        {"preview": '{"screen":"app: com.x', "status": "secure_screen_active"},
    ],
)
def test_refuses_a_stop_whose_status_was_cut_off(tmp_path: Path, stop: Dict[str, str]) -> None:
    last = event(7, "android_explore_and_click", {"target": "Pay"}, stop["preview"])
    if "status" in stop:
        last["status"] = stop["status"]
    with pytest.raises(RecipeError, match="hazardous or secure"):
        recipe_from_trace(write_trace(tmp_path, [*good_events(), last]), "x", "y")


def test_failed_step_whose_status_was_cut_off_is_left_out(tmp_path: Path) -> None:
    old = event(7, "android_explore_and_click", {"target": "Nope"}, '{"candidates":[{"lab')
    new = event(8, "android_explore_and_click", {"target": "Nope"}, '{"screen":"app: c')
    new["status"] = "target_not_found"
    recipe = recipe_from_trace(write_trace(tmp_path, [*good_events(), old, new]), "x", "y")
    assert len(recipe.macro.steps) == 2


def test_link_that_the_trace_shortened_is_refused(tmp_path: Path) -> None:
    events = [event(1, "android_open_url", {"url": "https://example.com/q?***"})]
    with pytest.raises(RecipeError, match="hides the part of the URL"):
        recipe_from_trace(write_trace(tmp_path, events), "x", "y")


def test_typed_text_in_a_later_label_becomes_its_parameter(tmp_path: Path) -> None:
    events = [
        event(1, "android_type_text", {"text": "***"}),
        event(2, "android_explore_and_click", {"target": "*** size"}),
    ]
    recipe = recipe_from_trace(write_trace(tmp_path, events), "x", "y", {"query": "***"})
    assert recipe.macro.steps[1].arguments["target"] == "${query} size"
    second = event(3, "android_type_text", {"text": "***"})
    path = write_trace(tmp_path, [events[0], second, events[1]])
    with pytest.raises(RecipeError, match="redacted"):  # two texts: not clear which one
        recipe_from_trace(path, "x", "y", {"a": "***", "b": "***"})


def test_tool_error_is_shown_without_typed_text(tmp_path: Path) -> None:
    events = [event(1, "android_type_text", {"text": "***"})]
    path = write_trace(tmp_path, events)
    recipe = recipe_from_trace(path, "x", "y", {"pin": "***"}, [text_contains("ok")])

    class Broken(FakeClient):
        def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> ToolResult:
            text = "ADB failed: cannot type hunter2\nmore"
            return ToolResult(name, text, ({"type": "text", "text": text},), True, 0.0)

    result = run_recipe(Broken(), recipe, {"pin": "hunter2"})
    assert (result.stopped_reason or "").endswith("isError: ADB failed: cannot type ***")
    assert "droidpath doctor" in (result.hint or "")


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
    assert [a["phase"] for a in result.audit] == ["step", "read_screen", "read_screen"]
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


# ------------------------------------------------ anchors, derived checks, safe failure

HOME = (
    'app: com.set\n540,200 TextView "Settings"\n540,885 LinearLayout "Network | Wi-Fi, SIM" [tap]'
)


def wifi_page(state: str, y: int = 889, row: str = "Wi-Fi") -> str:
    return (
        "app: com.set\n540,1168 ScrollView #content [scroll] [0,0][1080,2337]\n"
        f'540,{y} LinearLayout "{row}" [tap]\n965,{y} Switch #switch_widget [{state}]\n'
        '540,1293 LinearLayout "Airplane mode" [tap]\n965,1293 Switch #switch_widget [off]'
    )


def tapped(screen: str) -> str:
    return f"Tapped at (1, 2).\nstate_after: {{}}\nscreen:\n{screen}"


def wifi_events() -> List[Dict[str, Any]]:
    launched = json.dumps({"status": "launched", "screen": HOME})
    return [
        event(1, "android_launch_app", {"package": "com.set"}, launched),
        event(2, "android_tap_element", {"x": 540, "y": 885}, tapped(wifi_page("on"))),
        event(3, "android_tap_element", {"x": 965, "y": 889}, tapped(wifi_page("off"))),
    ]


def wifi_recipe(tmp_path: Path) -> Recipe:
    return recipe_from_trace(
        write_trace(tmp_path, wifi_events()), "wifi", "Turn Wi-Fi off", derive=True
    )


class ScreenClient:
    """Answers each action with the next screen; a dict answer is sent as JSON."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.calls: List[tuple[str, Dict[str, Any]]] = []
        self.screen = "app: launcher"

    def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> ToolResult:
        self.calls.append((name, dict(arguments or {})))
        text = self.screen
        if name != "android_get_ui_tree" and self.answers:
            answer = self.answers.pop(0)
            if isinstance(answer, dict):
                text = json.dumps(answer)
            else:
                self.screen, text = answer, tapped(answer)
        return ToolResult(name, text, ({"type": "text", "text": text},), False, 0.0)

    def actions(self) -> List[tuple[str, Dict[str, Any]]]:
        return [call for call in self.calls if call[0] != "android_get_ui_tree"]


class Clock:
    """Time that only passes when the code sleeps or a simulated call takes long."""

    def __init__(self) -> None:
        self.now = 0.0

    def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr("droidpath.recipes.time.sleep", clock.sleep)
    monkeypatch.setattr("droidpath.recipes._now", lambda: clock.now, raising=False)
    return clock


def test_compile_anchors_taps_and_derives_checks(tmp_path: Path) -> None:
    recipe = wifi_recipe(tmp_path)
    assert recipe.anchors[1].label == "Network"
    assert (recipe.anchors[2].row, recipe.anchors[2].state) == ("Wi-Fi", "on")
    assert [(c.kind, c.value) for c in recipe.postconditions] == [
        ("element_state", "Wi-Fi=off"),
        ("package", "com.set"),
    ]
    assert Recipe.from_json(recipe.to_json()) == recipe


def test_replay_taps_where_the_element_is_now(tmp_path: Path) -> None:
    moved = HOME.replace("540,885", "540,1000")
    client = ScreenClient(moved, wifi_page("on", y=700), wifi_page("off", y=700))
    result = run_recipe(client, wifi_recipe(tmp_path))
    assert result.success and result.verified
    points = [(args.get("x"), args.get("y")) for _, args in client.actions()]
    assert points == [(None, None), (540, 1000), (965, 700)]
    assert result.tool_calls == len(client.calls) == 4  # the end is read once more


def test_missing_element_stops_with_step_hint_and_cleanup(tmp_path: Path) -> None:
    client = ScreenClient(HOME.replace("Network", "Netzwerk"))
    result = run_recipe(client, wifi_recipe(tmp_path), on_failure="home")
    assert not result.success and not result.halted
    assert result.failed_step == 1 and "not on screen" in (result.stopped_reason or "")
    assert "compile a new recipe" in (result.hint or "")
    assert "page it was left on" in (result.hint or "")  # right after a plain launch
    assert result.cleanup == "home"
    assert [name for name, _ in client.actions()] == ["android_launch_app", "android_keyevent"]


def test_ambiguous_element_is_not_guessed(tmp_path: Path) -> None:
    twice = HOME + '\n540,1200 LinearLayout "Network | other" [tap]'
    client = ScreenClient(twice)
    result = run_recipe(client, wifi_recipe(tmp_path))
    assert "2 times" in (result.stopped_reason or "") and len(client.actions()) == 1


def test_switch_already_flipped_is_left_alone(tmp_path: Path) -> None:
    client = ScreenClient(HOME, wifi_page("off"))
    result = run_recipe(client, wifi_recipe(tmp_path))
    assert result.success and len(client.actions()) == 2
    assert [e["skipped"] for e in result.audit if "skipped" in e] == ["already off"]


@pytest.mark.parametrize("status", ["requires_confirmation", "secure_screen_active"])
def test_gated_step_stops_without_cleanup_or_confirmation(tmp_path: Path, status: str) -> None:
    client = ScreenClient(HOME, {"status": status}, wifi_page("off"))
    fallbacks: List[str] = []
    result = run_recipe(
        client, wifi_recipe(tmp_path), fallback=lambda g, s: fallbacks.append(g), on_failure="home"
    )
    assert result.halted and result.failed_step == 1 and result.cleanup is None
    assert fallbacks == [] and len(client.actions()) == 2
    assert all("confirmed" not in args for _, args in client.calls)


def test_protected_screen_found_while_reading_halts(tmp_path: Path) -> None:
    client = ScreenClient({"status": "launched"})
    client.screen = '{"status":"secure_screen_active"}'
    result = run_recipe(client, wifi_recipe(tmp_path), on_failure="home")
    assert result.halted and len(client.actions()) == 1


def test_compact_protected_screen_halts(tmp_path: Path) -> None:
    client = ScreenClient({"status": "launched"})
    client.screen = "secure_screen_active: unlock the phone"
    result = run_recipe(client, wifi_recipe(tmp_path), on_failure="home")
    assert result.halted and len(client.actions()) == 1


def test_unreadable_screen_points_to_the_helper_not_to_the_app(tmp_path: Path) -> None:
    client = ScreenClient({"status": "launched"})
    client.screen = '[{"text":"Network"}]'
    result = run_recipe(client, wifi_recipe(tmp_path))
    assert "droidpath start" in (result.hint or "")


def test_failed_check_reports_and_cleans_up(tmp_path: Path) -> None:
    client = ScreenClient(HOME, wifi_page("on"), wifi_page("on"))
    result = run_recipe(client, wifi_recipe(tmp_path), on_failure="back")
    assert result.failed_step is None and result.cleanup == "back"
    assert "Wi-Fi=off" in (result.stopped_reason or "")
    assert client.actions()[-1] == ("android_keyevent", {"keycode": "BACK"})
    with pytest.raises(RecipeError, match="on_failure"):
        run_recipe(client, wifi_recipe(tmp_path), on_failure="reboot")


def test_blind_coordinates_and_false_checks_are_refused(tmp_path: Path) -> None:
    slip = event(4, "android_tap_element", {"x": 3, "y": 3}, tapped(wifi_page("off")))
    path = write_trace(tmp_path, [*wifi_events(), slip])
    with pytest.raises(RecipeError, match="shows no element"):
        recipe_from_trace(path, "w", "g")
    assert len(recipe_from_trace(path, "w", "g", drop=[4]).macro.steps) == 3
    assert 3 not in recipe_from_trace(path, "w", "g", allow_raw_coordinates=True).anchors
    with pytest.raises(RecipeError, match="seq"):
        recipe_from_trace(path, "w", "g", drop=[9])
    with pytest.raises(RecipeError, match="does not hold"):
        recipe_from_trace(path, "w", "g", postconditions=[label_present("Nope")], drop=[4])
    unseen = [event(1, "android_tap_element", {"x": 540, "y": 885})]
    with pytest.raises(RecipeError, match="no screen before it"):
        recipe_from_trace(write_trace(tmp_path, unseen), "w", "g")


def test_each_redacted_text_gets_its_own_parameter(tmp_path: Path) -> None:
    typed = [event(n, "android_type_text", {"text": "***"}) for n in (1, 2)]
    path = write_trace(tmp_path, typed)
    recipe = recipe_from_trace(path, "w", "g", {"first": "***", "last": "***"})
    planned = recipe.macro.plan({"first": "Ada", "last": "Miller"})
    assert [step.arguments["text"] for step in planned] == ["Ada", "Miller"]
    with pytest.raises(RecipeError, match="one for each typed text"):
        recipe_from_trace(path, "w", "g", {"name": "***"})
    with pytest.raises(RecipeError, match="no typed text in the trace for phone"):
        recipe_from_trace(path, "w", "g", {"first": "***", "last": "***", "phone": "***"})


def test_only_a_package_is_not_a_derived_check(tmp_path: Path) -> None:
    launched = json.dumps({"status": "launched", "screen": HOME})
    events = [event(1, "android_launch_app", {"package": "com.set"}, launched)]
    recipe = recipe_from_trace(write_trace(tmp_path, events), "w", "g", derive=True)
    assert recipe.unverified


@pytest.mark.parametrize("cut", [1, 2])  # 3 would cut the last line of the screen
def test_truncated_result_still_gives_the_screen(tmp_path: Path, cut: int) -> None:
    events = wifi_events()
    events[0]["result_preview"] = events[0]["result_preview"][:-cut]
    recipe = recipe_from_trace(write_trace(tmp_path, events), "w", "g")
    assert recipe.anchors[1].label == "Network"


SHIPPED = sorted((Path(__file__).resolve().parents[3] / "recipes" / "verified").glob("*.json"))


@pytest.mark.parametrize("path", SHIPPED, ids=lambda path: path.stem)
def test_shipped_recipes_are_verified_and_never_confirm(path: Path) -> None:
    recipe = Recipe.load(path)
    assert recipe.verified and "confirmed" not in path.read_text(encoding="utf-8")
    for index, step in enumerate(recipe.macro.steps):
        assert "x" not in step.arguments or index in recipe.anchors


def test_cli_compiles_runs_and_exports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    trace, out = write_trace(tmp_path, wifi_events()), tmp_path / "wifi.json"
    compile_args = ["compile-recipe", str(trace), "-o", str(out), "--name", "w", "--goal", "g"]
    assert cli.main(compile_args) == 0
    assert "Wi-Fi=off" in capsys.readouterr().out
    assert cli.main(compile_args) == 1  # never overwrites without --force

    clients: List[ScreenClient] = []

    class Session(ScreenClient):
        def __init__(self, **options: Any) -> None:
            super().__init__(*script)
            clients.append(self)

        def list_tools(self) -> List[ToolInfo]:
            return [recipe_server_tool()]

        def __enter__(self) -> Session:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    monkeypatch.setattr(cli, "DroidPathClient", Session)
    script: List[Any] = [HOME, wifi_page("on"), wifi_page("off")]
    monkeypatch.setenv("ANDROID_SERIAL", "emulator-5554")
    assert cli.main(["run-recipe", str(out), "--dry-run"]) == 0 and clients == []
    assert cli.main(["run-recipe", str(out)]) == 0
    capsys.readouterr()
    script = ["app: com.set"]
    assert cli.main(["run-recipe", str(out), "--json", "--on-failure", "back"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["failed_step"] == 1 and payload["cleanup"] == "back"
    script = [HOME, {"status": "requires_confirmation"}]
    assert cli.main(["run-recipe", str(out)]) == cli.EXIT_NEEDS_PERSON

    macro = tmp_path / "macro.json"
    Recipe.load(out).macro.save(macro)
    assert cli.main(["run-recipe", str(macro)]) == 1  # a plain macro has no check
    assert "unverified" in capsys.readouterr().err
    assert cli.main(["export-test", str(out), "-o", "-"]) == 0
    source = capsys.readouterr().out
    assert "run_recipe(client, Recipe.from_dict(RECIPE)" in source
    compile(source, "exported", "exec")


# --------------------------------------------------- a slow phone, old and passing screens


def bluetooth_page(state: str, title: str = "Bluetooth") -> str:
    return (
        f'app: com.set\n540,299 FrameLayout "{title}"\n73,201 ImageButton "Navigate up" [tap]\n'
        '540,738 LinearLayout "Use Bluetooth" #switch_bar [tap]\n'
        f"912,738 Switch #switch_widget [{state}]"
    )


BLUETOOTH_HOME = 'app: com.set\n540,200 TextView "Settings"\n540,885 LinearLayout "Bluetooth" [tap]'
OLD = "stale: the device did not send a newer screen\n"


def bluetooth_recipe(tmp_path: Path) -> Recipe:
    launched = json.dumps({"status": "launched", "screen": BLUETOOTH_HOME})
    events = [
        event(1, "android_launch_app", {"package": "com.set"}, launched),
        event(2, "android_tap_element", {"x": 540, "y": 885}, tapped(bluetooth_page("on"))),
        event(3, "android_tap_element", {"x": 912, "y": 738}, tapped(bluetooth_page("off"))),
    ]
    return recipe_from_trace(write_trace(tmp_path, events), "b", "Bluetooth off", derive=True)


class SlowPhone:
    """A phone on a busy host. *shows* lists ``(seconds after the page opened, state)``.

    The setting stays on until the switch is tapped while it shows "on", as Android keeps it
    while it restarts the Bluetooth service.
    """

    def __init__(self, clock: Clock, *shows: tuple[float, str], call_seconds: float = 1.0) -> None:
        self.clock, self.shows, self.call_seconds = clock, shows, call_seconds
        self.opened: Optional[float] = None
        self.setting = "on"
        self.title = "Bluetooth"
        self.old_reads = 0
        self.calls: List[tuple[str, Dict[str, Any]]] = []

    def page(self) -> str:
        if self.opened is None:
            return BLUETOOTH_HOME
        passed = self.clock.now - self.opened
        state = [shown for start, shown in self.shows if start <= passed][-1]
        return bluetooth_page("off" if self.setting == "off" else state, self.title)

    def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> ToolResult:
        self.calls.append((name, dict(arguments or {})))
        self.clock.sleep(self.call_seconds)
        if name == "android_launch_app":
            text = '{"status":"launched"}'
        elif name == "android_get_ui_tree":
            text = self.page()
            if self.opened is not None and self.old_reads:
                self.old_reads -= 1
                text = OLD + bluetooth_page("off")
        else:
            if self.opened is None:
                self.opened = self.clock.now
            elif "[on]" in self.page():
                self.setting = "off"
            text = tapped(self.page())
        return ToolResult(name, text, ({"type": "text", "text": text},), False, 0.0)

    def switch_taps(self) -> int:
        return sum(args.get("y") == 738 for _, args in self.calls)


RESTART = ((0.0, "off"), (8.0, "off,disabled"), (10.0, "on"))


def test_switch_that_reads_off_while_its_service_restarts_is_tapped(
    tmp_path: Path, clock: Clock
) -> None:
    # Measured on an overloaded emulator: "off" is true for seconds, then Android goes on.
    phone = SlowPhone(clock, *RESTART, call_seconds=4.0)
    result = run_recipe(phone, bluetooth_recipe(tmp_path))
    assert phone.setting == "off" and phone.switch_taps() == 1
    assert result.success


@pytest.mark.parametrize("seconds,success", [(1.0, True), (4.0, True), (7.0, False)])
def test_end_state_of_a_switch_is_not_believed_on_an_overloaded_phone(
    tmp_path: Path, clock: Clock, seconds: float, success: bool
) -> None:
    phone = SlowPhone(clock, (0.0, "on"), call_seconds=seconds)
    result = run_recipe(phone, bluetooth_recipe(tmp_path))
    assert phone.switch_taps() == 1 and result.success is success
    if not success:
        assert "overloaded, one call took 7 s" in (result.stopped_reason or "")
        assert "overloaded" in (result.hint or "")


def test_lost_tap_during_a_restart_is_not_a_success(tmp_path: Path, clock: Clock) -> None:
    class LostTap(SlowPhone):
        def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> ToolResult:
            if (arguments or {}).get("y") == 738:  # the service ends just before the finger lands
                self.opened, self.shows = self.clock.now, RESTART
            return super().call_tool(name, arguments)

    phone = LostTap(clock, (0.0, "on"), call_seconds=3.0)
    result = run_recipe(phone, bluetooth_recipe(tmp_path))
    assert phone.setting == "on" and not result.success
    assert "it did not last" in (result.stopped_reason or "")


def test_waiting_on_purpose_does_not_make_a_phone_overloaded(tmp_path: Path, clock: Clock) -> None:
    class Waits(SlowPhone):
        def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> ToolResult:
            if name == "android_wait_for":
                self.clock.sleep(9.0)
                text = '{"status":"appeared"}'
                return ToolResult(name, text, ({"type": "text", "text": text},), False, 0.0)
            return super().call_tool(name, arguments)

    recipe = bluetooth_recipe(tmp_path)
    launch, *taps = recipe.macro.steps
    wait = replace(launch, tool="android_wait_for", arguments={"text": "Bluetooth"})
    recipe = replace(
        recipe,
        macro=replace(recipe.macro, steps=(launch, wait, *taps)),
        anchors={index + 1: anchor for index, anchor in recipe.anchors.items()},
    )
    result = run_recipe(Waits(clock, (0.0, "on")), recipe)
    assert result.success and result.slowest_call_seconds == 1.0


def test_switch_that_stays_off_is_watched_and_left_alone(tmp_path: Path, clock: Clock) -> None:
    phone = SlowPhone(clock, (0.0, "off"), call_seconds=4.0)
    result = run_recipe(phone, bluetooth_recipe(tmp_path))
    assert result.success and phone.switch_taps() == 0
    assert phone.opened is not None and clock.now - phone.opened >= 12.0  # 3 x the slowest call
    assert result.slowest_call_seconds == 4.0


def test_already_off_is_not_believed_on_an_overloaded_phone(tmp_path: Path, clock: Clock) -> None:
    # A service that keeps failing under load can read "off" for minutes while it is set to on.
    phone = SlowPhone(clock, (0.0, "off"), (600.0, "on"), call_seconds=7.0)
    result = run_recipe(phone, bluetooth_recipe(tmp_path))
    assert not result.success and result.failed_step == 2 and phone.switch_taps() == 0
    assert "overloaded, one call took 7 s" in (result.stopped_reason or "")


def test_restart_that_never_ends_is_not_a_success(tmp_path: Path, clock: Clock) -> None:
    phone = SlowPhone(clock, (0.0, "off"), (1.5, "off,disabled"))
    result = run_recipe(phone, bluetooth_recipe(tmp_path))
    assert not result.success and result.failed_step == 2 and phone.switch_taps() == 0
    assert "greyed out" in (result.stopped_reason or "")
    assert "overloaded" in (result.hint or "")


def test_already_off_on_another_page_stops_the_run(tmp_path: Path, clock: Clock) -> None:
    recipe = bluetooth_recipe(tmp_path)
    assert recipe.anchors[2].page == "Bluetooth" and recipe.anchors[1].page == ""
    assert Recipe.from_json(recipe.to_json()) == recipe
    phone = SlowPhone(clock, (0.0, "off"))
    phone.title = "Tablet Bluetooth"
    result = run_recipe(phone, recipe)
    assert not result.success and result.failed_step == 2
    assert "page 'Bluetooth' is not open" in (result.stopped_reason or "")


def test_old_screens_prove_nothing(tmp_path: Path, clock: Clock) -> None:
    phone = SlowPhone(clock, (0.0, "on"))
    phone.old_reads = 3
    recipe = bluetooth_recipe(tmp_path)
    recipe = replace(recipe, macro=replace(recipe.macro, steps=recipe.macro.steps[:2]), anchors={})
    result = run_recipe(phone, recipe)  # the switch is never tapped, only old screens say "off"
    assert not result.success and "Use Bluetooth=off" in (result.stopped_reason or "")
    phone = SlowPhone(clock, (0.0, "on"))
    phone.old_reads = 10_000
    result = run_recipe(phone, recipe)
    assert not result.success and "no new screen" in (result.stopped_reason or "")
    assert "overloaded" in (result.hint or "")


@pytest.mark.parametrize("mark", ["stale", "still_changing"])
def test_unsettled_result_is_read_again(tmp_path: Path, mark: str) -> None:
    class Marked(ScreenClient):
        def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> ToolResult:
            result = super().call_tool(name, arguments)
            if (arguments or {}).get("y") != 885:
                return result
            # The result shows the switch as off; the phone already shows it as on.
            text = tapped(wifi_page("off")).replace("{}", json.dumps({mark: True}))
            return ToolResult(name, text, ({"type": "text", "text": text},), False, 0.0)

    client = Marked(HOME, wifi_page("on"), wifi_page("off"))
    result = run_recipe(client, wifi_recipe(tmp_path))
    assert result.success and len(client.actions()) == 3
    assert not any("skipped" in entry for entry in result.audit)


def test_one_passing_look_is_not_enough(tmp_path: Path) -> None:
    class Flicker(ScreenClient):
        def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> ToolResult:
            result = super().call_tool(name, arguments)
            if not self.answers and name != "android_get_ui_tree":
                self.screen = wifi_page("on")  # the result says off, every later look says on
            return result

    client = Flicker(HOME, wifi_page("on"), wifi_page("off"))
    result = run_recipe(client, wifi_recipe(tmp_path))
    assert not result.success and "Wi-Fi=off" in (result.stopped_reason or "")


def test_greyed_out_switch_is_not_tapped_and_proves_no_end(tmp_path: Path) -> None:
    client = ScreenClient(HOME, wifi_page("on,disabled"))
    result = run_recipe(client, wifi_recipe(tmp_path))
    assert len(client.actions()) == 2 and "greyed out" in (result.stopped_reason or "")
    client = ScreenClient(HOME, wifi_page("on"), wifi_page("off,disabled"))
    assert not run_recipe(client, wifi_recipe(tmp_path)).success


@pytest.mark.parametrize("name", ["wifi_off", "bluetooth_off"])
def test_shipped_switch_recipes_know_their_page(name: str) -> None:
    recipe = Recipe.load(SHIPPED[0].with_name(f"{name}.json"))
    assert recipe.anchors[max(recipe.anchors)].page in ("Internet", "Bluetooth")


# ------------------------------------------------------- the stored setting behind a switch


class SettingClient(ScreenClient):
    """Answers ``android_get_setting`` from *settings*, the last answer again and again."""

    def __init__(self, *settings: Any) -> None:
        super().__init__(HOME, wifi_page("on"), wifi_page("off"))
        self.settings = list(settings)

    def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> ToolResult:
        if name != "android_get_setting":
            return super().call_tool(name, arguments)
        self.calls.append((name, dict(arguments or {})))
        answer = self.settings.pop(0) if len(self.settings) > 1 else self.settings[0]
        if isinstance(answer, Exception):
            raise answer
        is_error = not isinstance(answer, dict)
        text = answer if is_error else json.dumps({"key": "wifi_on", "device": "e", **answer})
        return ToolResult(name, text, ({"type": "text", "text": text},), is_error, 0.0)

    def setting_reads(self) -> int:
        return sum(name == "android_get_setting" for name, _ in self.calls)


IS_OFF, IS_ON = {"value": "0", "on": False}, {"value": "1", "on": True}


def wifi_setting_recipe(tmp_path: Path) -> Recipe:
    recipe = wifi_recipe(tmp_path)
    first, *others = recipe.postconditions
    checked = replace(first, setting=SettingCheck("wifi_on", "off"))
    return recipe.with_postconditions([checked, *others])


def test_stored_setting_confirms_the_switch(tmp_path: Path) -> None:
    client = SettingClient(IS_ON, IS_OFF)  # stored a moment after the switch moved
    result = run_recipe(client, wifi_setting_recipe(tmp_path))
    assert result.success and result.verified and result.notes == ()
    assert client.setting_reads() == 2
    assert client.calls[-1] == ("android_get_setting", {"key": "wifi_on"})
    assert result.audit[-1]["value"] == "0"


@pytest.mark.parametrize(
    "answer,reason",
    [
        (IS_ON, "wifi_on is 1, not off"),
        ({"value": "2", "on": None}, "wifi_on is 2, not off"),
        ("adb: device offline", "could not be read"),
        ({"key": "bluetooth_on", **IS_OFF}, "could not be read"),
        (DroidPathTimeout("slow"), "could not be read"),
    ],
)
def test_switch_that_the_stored_setting_does_not_confirm_is_no_success(
    tmp_path: Path, answer: Any, reason: str
) -> None:
    client = SettingClient(answer)
    result = run_recipe(client, wifi_setting_recipe(tmp_path))
    assert not result.success and reason in (result.stopped_reason or "")
    assert [outcome.passed for outcome in result.checks] == [False, True]


@pytest.mark.parametrize(
    "answer,note",
    [
        ("Unknown tool 'android_get_setting'.", "server is older"),
        ("android_get_setting needs a local adb connection", "relay mode"),
        ({"value": None, "on": None}, "does not store it"),
    ],
)
def test_setting_that_nobody_can_tell_is_left_out_with_a_note(
    tmp_path: Path, answer: Any, note: str
) -> None:
    client = SettingClient(answer)
    result = run_recipe(client, wifi_setting_recipe(tmp_path))
    assert result.success and client.setting_reads() == 1
    assert len(result.notes) == 1 and note in result.notes[0]


def test_setting_does_not_replace_the_screen(tmp_path: Path) -> None:
    client = SettingClient(IS_OFF)
    client.answers[-1] = wifi_page("on")
    assert not run_recipe(client, wifi_setting_recipe(tmp_path)).success
    assert client.setting_reads() == 0


def test_setting_check_is_stored_and_validated(tmp_path: Path) -> None:
    recipe = wifi_setting_recipe(tmp_path)
    assert Recipe.from_json(recipe.to_json()) == recipe
    base = {"kind": "element_state", "value": "Wi-Fi=off"}
    for setting in (
        {"key": "android_id", "expected": "off"},
        {"key": "screen_brightness", "expected": "off"},
        {"key": "wifi_on", "expected": "0"},
        {"key": "wifi_on"},
        "wifi_on",
    ):
        with pytest.raises(RecipeError):
            Postcondition.from_dict({**base, "setting": setting})
    good = {"key": "wifi_on", "expected": "off"}
    with pytest.raises(RecipeError):
        Postcondition.from_dict({"kind": "package", "value": "com.set", "setting": good})


@pytest.mark.parametrize("name,key", [("wifi_off", "wifi_on"), ("bluetooth_off", "bluetooth_on")])
def test_shipped_switch_recipes_check_the_stored_setting(name: str, key: str) -> None:
    checks = Recipe.load(SHIPPED[0].with_name(f"{name}.json")).postconditions
    assert checks[0].kind == "element_state" and checks[0].setting == SettingCheck(key, "off")
    assert checks[1].kind == "package"
