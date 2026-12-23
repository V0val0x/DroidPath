"""Agent loop tests: planning, safety stops, memory, and macro reuse."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

import pytest

from droidpath import (
    AgentDecision,
    AgentMemory,
    AnthropicPlanner,
    DroidPathAgent,
    Macro,
    MacroParameter,
    MacroStep,
    RulePlanner,
    ScriptedPlanner,
    ToolInfo,
    ToolResult,
)


def _result(
    name: str = "android_navigate_to_node",
    *,
    text: str = "{}",
    status: Optional[str] = None,
    is_error: bool = False,
) -> ToolResult:
    if status is not None:
        text = json.dumps({"status": status})
    return ToolResult(
        tool_name=name,
        text=text,
        blocks=({"type": "text", "text": text},),
        is_error=is_error,
        elapsed_ms=1.0,
    )


class FakeClient:
    def __init__(self, results: List[ToolResult]) -> None:
        self.results = results
        self.calls: List[tuple[str, Dict[str, Any]]] = []

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> ToolResult:
        self.calls.append((name, dict(arguments)))
        return self.results[len(self.calls) - 1]

    def list_tools(self) -> List[ToolInfo]:
        return [
            ToolInfo(
                "android_navigate_to_node",
                "navigate",
                {"type": "object", "properties": {}},
            ),
            ToolInfo("android_graph_stats", "stats", {"type": "object", "properties": {}}),
        ]


def test_scripted_agent_runs_tools_then_finishes(tmp_path: Path) -> None:
    memory = AgentMemory(tmp_path / "memory.db")
    client = FakeClient([_result(status="arrived"), _result("android_graph_stats")])
    planner = ScriptedPlanner(
        [
            AgentDecision(tool="android_navigate_to_node", arguments={"target": "Display"}),
            AgentDecision(tool="android_graph_stats", arguments={}),
            AgentDecision(finish=True, summary="done"),
        ]
    )
    try:
        agent = DroidPathAgent(client, planner=planner, memory=memory)
        run = agent.run("open display")
        assert run.success
        assert run.finished
        assert run.outcome == "success"
        assert [call[0] for call in client.calls] == [
            "android_navigate_to_node",
            "android_graph_stats",
        ]
        assert run.episode_id
        stored = memory.episodes()
        assert stored[0].goal == "open display"
        assert stored[0].outcome == "success"
        assert len(stored[0].steps) == 2
    finally:
        memory.close()


def test_agent_context_includes_memory_and_facts(tmp_path: Path) -> None:
    memory = AgentMemory(tmp_path / "memory.db")
    memory.record_episode("open night light", "success", tags=("display", "night"))
    memory.remember("Night Light is under Display and touch", tags=("display",))
    planner = ScriptedPlanner([AgentDecision(finish=True, summary="ok")])
    try:
        DroidPathAgent(FakeClient([]), planner=planner, memory=memory).run("night light")
        context = planner.contexts[0]
        assert any("open night light" in f"past: {item.goal}" for item in context.memory_episodes)
        assert any("Display and touch" in fact.text for fact in context.facts)
        assert "past:" in context.memory_summary()
        assert context.tool_names == ["android_navigate_to_node", "android_graph_stats"]
    finally:
        memory.close()


def test_blocked_status_stops_without_confirming() -> None:
    client = FakeClient([_result(status="requires_confirmation")])
    planner = ScriptedPlanner(
        [
            AgentDecision(tool="android_explore_and_click", arguments={"target": "Delete"}),
            AgentDecision(tool="android_graph_stats", arguments={}),
        ]
    )
    run = DroidPathAgent(client, planner=planner).run("delete something")
    assert not run.success
    assert run.outcome == "blocked"
    assert run.stopped_reason and "requires_confirmation" in run.stopped_reason
    assert len(client.calls) == 1


def test_tool_error_stops() -> None:
    client = FakeClient([_result(is_error=True)])
    planner = ScriptedPlanner(
        [
            AgentDecision(tool="android_graph_stats", arguments={}),
            AgentDecision(tool="android_graph_stats", arguments={}),
        ]
    )
    run = DroidPathAgent(client, planner=planner).run("fail")
    assert run.outcome == "failed"
    assert len(client.calls) == 1


def test_max_steps_is_enforced() -> None:
    client = FakeClient([_result("android_graph_stats") for _ in range(5)])
    planner = ScriptedPlanner(
        [AgentDecision(tool="android_graph_stats", arguments={}) for _ in range(5)]
    )
    run = DroidPathAgent(client, planner=planner, max_steps=2).run("loop")
    assert run.outcome == "max_steps"
    assert len(client.calls) == 2
    assert len(run.steps) == 2


def test_agent_replays_macro_with_the_shared_model() -> None:
    macro = Macro(
        name="open_display",
        steps=(MacroStep("android_navigate_to_node", {"target": "Display"}),),
    )
    client = FakeClient([_result(status="arrived")])
    planner = ScriptedPlanner(
        [AgentDecision(macro=macro), AgentDecision(finish=True, summary="ok")]
    )
    run = DroidPathAgent(client, planner=planner, macros=[macro]).run("use the macro")
    assert run.success
    assert run.steps[0].kind == "macro"
    assert run.steps[0].tool == "macro:open_display"
    assert client.calls[0][1] == {"target": "Display"}


def test_rule_planner_navigates_then_finishes() -> None:
    client = FakeClient([_result(status="arrived")])
    run = DroidPathAgent(client, planner=RulePlanner()).run("open Display and touch")
    assert run.success
    assert client.calls[0] == (
        "android_navigate_to_node",
        {"target": "Display and touch", "auto_explore": True, "step_timeout_ms": 5000},
    )


def test_rule_planner_runs_named_macro() -> None:
    macro = Macro(name="open_display", steps=(MacroStep("android_graph_stats"),))
    client = FakeClient([_result("android_graph_stats")])
    run = DroidPathAgent(client, planner=RulePlanner(), macros=[macro]).run("macro open_display")
    assert run.success
    assert run.steps[0].tool == "macro:open_display"


def test_rule_planner_stops_on_needs_selection() -> None:
    client = FakeClient([_result(status="needs_selection")])
    run = DroidPathAgent(client, planner=RulePlanner()).run("open ambiguous")
    assert run.success  # the agent finished cleanly by reporting the ambiguity
    assert "selection" in run.summary


def test_decision_validation() -> None:
    with pytest.raises(ValueError):
        AgentDecision().validate()
    with pytest.raises(ValueError):
        AgentDecision(finish=True, tool="android_graph_stats").validate()
    with pytest.raises(ValueError):
        AgentDecision(tool="  ").validate()
    with pytest.raises(ValueError):
        DroidPathAgent(FakeClient([]), max_steps=0)


def test_anthropic_planner_maps_tool_use_and_macro_tool() -> None:
    class FakeMessages:
        def __init__(self) -> None:
            self.calls: List[Dict[str, Any]] = []
            self.replies = [
                SimpleNamespace(
                    content=[
                        SimpleNamespace(type="text", text="navigate"),
                        SimpleNamespace(
                            type="tool_use",
                            name="android_navigate_to_node",
                            input={"target": "Display"},
                        ),
                    ]
                ),
                SimpleNamespace(
                    content=[
                        SimpleNamespace(
                            type="tool_use",
                            name=AnthropicPlanner.RUN_MACRO_TOOL,
                            input={"macro": "open_display", "parameters": {"x": 1}},
                        )
                    ]
                ),
            ]

        def create(self, **kwargs: Any) -> Any:
            self.calls.append(kwargs)
            return self.replies.pop(0)

    class FakeAnthropic:
        def __init__(self) -> None:
            self.messages = FakeMessages()

    macro = Macro(name="open_display", steps=(MacroStep("android_graph_stats"),))
    planner = AnthropicPlanner(client=FakeAnthropic())
    context = ScriptedPlanner([])  # only used for typing convenience
    del context
    from droidpath import AgentContext

    ctx = AgentContext(
        goal="open display",
        history=[],
        memory_episodes=[],
        facts=[],
        macros=[macro],
        tool_schemas=[{"name": "android_navigate_to_node", "description": "d", "input_schema": {}}],
    )
    first = planner.decide("open display", ctx)
    assert first.tool == "android_navigate_to_node"
    assert first.arguments == {"target": "Display"}
    assert first.thought == "navigate"

    second = planner.decide("open display", ctx)
    assert second.macro == macro
    assert second.macro_parameters == {"x": 1}
    assert planner._client.messages.calls[0]["model"]
    tool_names = [tool["name"] for tool in planner._client.messages.calls[0]["tools"]]
    assert AnthropicPlanner.RUN_MACRO_TOOL in tool_names


def test_text_typed_by_a_macro_stays_out_of_memory(tmp_path: Path) -> None:
    macro = Macro(
        name="note",
        parameters=(MacroParameter("body"), MacroParameter("app")),
        steps=(
            MacroStep("android_launch_app", {"package": "${app}"}),
            MacroStep("android_type_text", {"text": "${body}"}),
        ),
    )
    tree = _result("android_get_ui_tree", text='EditText "hunter22"')
    client = FakeClient([_result(), _result(), tree])
    planner = ScriptedPlanner(
        [
            AgentDecision(macro=macro, macro_parameters={"body": "hunter22", "app": "com.notes"}),
            AgentDecision(tool="android_get_ui_tree"),
            AgentDecision(finish=True, summary="ok"),
        ]
    )
    with AgentMemory(tmp_path / "memory.db") as memory:
        run = DroidPathAgent(client, planner=planner, memory=memory, macros=[macro]).run("note")
        assert run.success
        assert client.calls[1][1] == {"text": "hunter22"}
        steps = memory.episodes()[0].steps
        assert steps[0].arguments == {"body": "***", "app": "com.notes"}
        assert steps[1].summary == 'EditText "***"'
