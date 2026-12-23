"""Macro model, recorder, replay, and store tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List

import pytest

from droidpath import (
    DroidPathClient,
    Macro,
    MacroError,
    MacroParameter,
    MacroStep,
    MacroStore,
    MacroValidationError,
    ToolResult,
    run_macro,
)

FAKE_SERVER = Path(__file__).parent / "fake_mcp_server.py"


def _result(
    name: str = "android_graph_stats",
    *,
    text: str = "{}",
    is_error: bool = False,
) -> ToolResult:
    return ToolResult(
        tool_name=name,
        text=text,
        blocks=({"type": "text", "text": text},),
        is_error=is_error,
        elapsed_ms=0.0,
    )


def sample_macro() -> Macro:
    return Macro(
        name="open_night_light",
        description="Open Night Light in Android Settings",
        parameters=(
            MacroParameter("target", description="screen or element", example="Night Light"),
            MacroParameter("steps", required=False, default=6),
        ),
        tags=("settings", "demo"),
        steps=(
            MacroStep("android_navigate_to_node", {"target": "${target}", "max_steps": "${steps}"}),
            MacroStep(
                "android_get_ui_tree",
                {"include_vision": False, "device_note": "prefix ${target}"},
            ),
        ),
    )


@pytest.fixture()
def fake_client() -> Iterator[DroidPathClient]:
    client = DroidPathClient(
        args=[sys.executable, str(FAKE_SERVER)], timeout=5.0, start_timeout=5.0
    )
    try:
        yield client
    finally:
        client.close()


def test_round_trip_preserves_document() -> None:
    macro = sample_macro().validate()
    restored = Macro.from_json(macro.to_json())
    assert restored == macro
    payload = macro.to_dict()
    assert payload["schema_version"] == 1
    assert payload["steps"][0]["tool"] == "android_navigate_to_node"
    assert Macro.from_dict(payload) == macro


def test_future_schema_is_rejected() -> None:
    payload = sample_macro().to_dict()
    payload["schema_version"] = 99
    with pytest.raises(MacroValidationError, match="schema_version"):
        Macro.from_dict(payload)


def test_validation_rejects_bad_documents() -> None:
    with pytest.raises(MacroValidationError, match="at least one step"):
        Macro(name="empty", steps=()).validate()
    with pytest.raises(MacroValidationError, match="duplicate"):
        Macro(
            name="dupe",
            steps=(MacroStep("android_graph_stats"),),
            parameters=(MacroParameter("a"), MacroParameter("a")),
        ).validate()
    with pytest.raises(MacroValidationError, match="undeclared"):
        Macro(
            name="undeclared",
            steps=(MacroStep("android_type_text", {"text": "${missing}"}),),
        ).validate()
    with pytest.raises(MacroValidationError, match="identifier"):
        MacroParameter("bad-name").validate()
    with pytest.raises(MacroValidationError, match="must not declare a default"):
        MacroParameter("required_with_default", required=True, default="x").validate()


def test_parameter_resolution_and_plan() -> None:
    macro = sample_macro().validate()
    plan = macro.plan({"target": "Display > Night Light"})
    assert plan[0].arguments == {"target": "Display > Night Light", "max_steps": 6}
    assert plan[1].arguments["device_note"] == "prefix Display > Night Light"

    exact = Macro(
        name="typed",
        parameters=(MacroParameter("count"),),
        steps=(MacroStep("android_navigate_to_node", {"max_steps": "${count}"}),),
    )
    assert exact.plan({"count": 3})[0].arguments["max_steps"] == 3

    with pytest.raises(MacroValidationError, match="missing required"):
        macro.plan({})
    with pytest.raises(MacroValidationError, match="unknown macro parameters"):
        macro.plan({"target": "x", "nope": 1})


def test_recorder_captures_calls_and_skips_errors(fake_client: DroidPathClient) -> None:
    with fake_client.recording("stats", description="record graph stats") as recording:
        fake_client.graph_stats()
        fake_client.call_tool("test_error")
    macro = recording.finish()
    assert [step.tool for step in macro.steps] == ["android_graph_stats"]
    assert recording.skipped == [("test_error", "tool error")]


def test_approvals_are_neither_recorded_nor_replayed(fake_client: DroidPathClient) -> None:
    with fake_client.recording("approved") as recording:
        fake_client.call_tool("android_graph_stats", {"confirmed": True})
    assert "confirmed" not in recording.finish().steps[0].arguments

    macro = Macro(
        name="by hand",
        steps=(MacroStep("android_tap_element", {"text": "Pay", "confirmed": True}),),
    )
    caller = FakeCaller([_result()])
    run_macro(caller, macro)
    assert caller.calls == [("android_tap_element", {"text": "Pay"})]


def test_recorder_without_steps_cannot_finish(fake_client: DroidPathClient) -> None:
    with fake_client.recording("nothing") as recording:
        fake_client.call_tool("test_error")
    with pytest.raises(MacroValidationError, match="nothing was recorded"):
        recording.finish()


def test_recorder_restores_previous_state(fake_client: DroidPathClient) -> None:
    assert fake_client._macro_recorder is None
    with fake_client.recording("outer") as outer:
        assert fake_client._macro_recorder is outer
        with fake_client.recording("inner") as inner:
            assert fake_client._macro_recorder is inner
            fake_client.graph_stats()
        assert fake_client._macro_recorder is outer
    assert fake_client._macro_recorder is None


class FakeCaller:
    def __init__(self, results: List[ToolResult]) -> None:
        self.results = results
        self.calls: List[tuple[str, Dict[str, Any]]] = []

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> ToolResult:
        self.calls.append((name, dict(arguments)))
        return self.results[len(self.calls) - 1]


def test_replay_executes_steps_in_order() -> None:
    macro = sample_macro().validate()
    caller = FakeCaller([_result(), _result("android_get_ui_tree", text='{"nodes": []}')])
    run = run_macro(caller, macro, {"target": "Night Light"})
    assert run.success
    assert [call[0] for call in caller.calls] == [
        "android_navigate_to_node",
        "android_get_ui_tree",
    ]
    assert caller.calls[0][1]["max_steps"] == 6
    assert len(run.outcomes) == 2


def test_replay_stops_on_blocked_status_without_confirming() -> None:
    macro = Macro(
        name="hazard",
        steps=(
            MacroStep("android_explore_and_click", {"target": "Delete account"}),
            MacroStep("android_graph_stats"),
        ),
    )
    caller = FakeCaller([_result(text=json.dumps({"status": "requires_confirmation"})), _result()])
    run = run_macro(caller, macro)
    assert not run.success
    assert run.stopped_reason and "requires_confirmation" in run.stopped_reason
    assert len(caller.calls) == 1
    with pytest.raises(MacroError):
        run.require_success()


def test_replay_stops_on_tool_error() -> None:
    macro = Macro(
        name="error",
        steps=(MacroStep("android_graph_stats"), MacroStep("android_graph_stats")),
    )
    caller = FakeCaller([_result(is_error=True), _result()])
    run = run_macro(caller, macro)
    assert not run.success
    assert len(caller.calls) == 1


def test_dry_run_never_calls_the_device() -> None:
    caller = FakeCaller([])
    run = run_macro(caller, sample_macro(), {"target": "x"}, dry_run=True)
    assert run.success
    assert run.dry_run
    assert caller.calls == []
    assert all(outcome.result is None for outcome in run.outcomes)


def test_store_lifecycle(tmp_path: Path) -> None:
    store = MacroStore(tmp_path / "macros")
    macro = sample_macro().validate()
    path = store.save(macro)
    assert path.is_file()
    assert [item.macro_id for item in store.list()] == [macro.macro_id]
    assert store.load(macro.name) == macro
    assert store.load(macro.macro_id) == macro
    assert store.load(str(path)) == macro

    exported = store.export(macro.name, tmp_path / "exported.json")
    assert Macro.load(exported) == macro

    other = MacroStore(tmp_path / "other")
    imported = other.import_macro(exported)
    assert imported == macro
    assert other.load(imported.macro_id) == macro

    assert store.delete(macro.name)
    assert store.list() == []
    with pytest.raises(MacroError, match="not found"):
        store.load(macro.name)


def test_store_ignores_corrupt_files(tmp_path: Path) -> None:
    root = tmp_path / "macros"
    root.mkdir()
    (root / "broken.json").write_text("{not json", encoding="utf-8")
    store = MacroStore(root)
    assert store.list() == []


def test_macro_parameter_accepts_valid_names() -> None:
    MacroParameter("target").validate()
    MacroParameter("_private1", required=False, default=3).validate()


@pytest.mark.parametrize("name", ["bad name", "", "1leading", "bad-name"])
def test_macro_parameter_rejects_bad_names(name: str) -> None:
    with pytest.raises(MacroValidationError) as info:
        MacroParameter(name).validate()
    assert str(info.value) == (
        f"parameter name {name!r} must be an identifier (letters, digits, _)"
    )


def test_macro_parameter_required_with_default_is_rejected() -> None:
    with pytest.raises(MacroValidationError) as info:
        MacroParameter("count", required=True, default=5).validate()
    assert str(info.value) == "parameter 'count' is required and must not declare a default"


def test_typed_text_becomes_a_parameter(fake_client: DroidPathClient, tmp_path: Path) -> None:
    with fake_client.recording("note", parameters=(MacroParameter("text_1"),)) as recording:
        fake_client.call_tool("android_type_text", {"text": "hunter22", "press_enter": True})
        fake_client.call_tool("android_type_text", {"text": ""})
        fake_client.call_tool("android_type_text", {"text": "second"})
    macro = recording.finish()
    assert [step.arguments["text"] for step in macro.steps] == ["${text_2}", "", "${text_3}"]
    assert recording.typed_text == {"text_2": "hunter22", "text_3": "second"}
    saved = macro.save(tmp_path / "note.json").read_text(encoding="utf-8")
    assert "hunter22" not in saved and "second" not in saved

    # The replay asks for the text instead of typing an old one.
    with pytest.raises(MacroValidationError, match="missing required macro parameter"):
        macro.plan({"text_1": "x"})
    plan = Macro.load(tmp_path / "note.json").plan({"text_1": "x", **recording.typed_text})
    assert plan[0].arguments == {"text": "hunter22", "press_enter": True}
