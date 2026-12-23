"""Plumbing tests for DroidPathAgent with stubbed android_world and a scripted fake model.
They do not need an emulator, an API key or the android_world package.  Run: pytest test_droidpath_agent.py
"""
import dataclasses
import json
import sys
import types
from types import SimpleNamespace


def _install_stubs():
    pkg = types.ModuleType("android_world")
    agents = types.ModuleType("android_world.agents")
    base = types.ModuleType("android_world.agents.base_agent")

    @dataclasses.dataclass
    class AgentInteractionResult:
        done: bool
        data: dict

    class EnvironmentInteractingAgent:
        def __init__(self, env, name="", transition_pause=1.0):
            self._env, self._name = env, name

        @property
        def env(self):
            return self._env

        def reset(self, go_home=False):
            self.env.reset(go_home=go_home)

    base.AgentInteractionResult = AgentInteractionResult
    base.EnvironmentInteractingAgent = EnvironmentInteractingAgent
    agents.base_agent = base
    pkg.agents = agents
    sys.modules.update({"android_world": pkg, "android_world.agents": agents, "android_world.agents.base_agent": base})


_install_stubs()
sys.path.insert(0, __file__.rsplit("/", 1)[0])
import droidpath_agent as da  # noqa: E402
from tool_loop import TASK_COMPLETE_TOOL  # noqa: E402


class FakeEnv:
    def __init__(self):
        self.interaction_cache = ""

    def reset(self, go_home=False):
        pass


class FakeClient:
    def __init__(self, log):
        self.log = log

    def call_tool(self, name, args):
        self.log.append(name)
        return SimpleNamespace(text="{}", status="ok", is_error=False, blocks=())

    def close(self):
        self.log.append("close")


class FakeLLM:
    def __init__(self, turns):
        self.turns, self.messages = list(turns), self

    def create(self, **_):
        return SimpleNamespace(content=self.turns.pop(0), stop_reason="tool_use",
                               usage=SimpleNamespace(input_tokens=100, output_tokens=10))


def tool_use(i, name, **inp):
    return SimpleNamespace(type="tool_use", id=f"t{i}", name=name, input=inp)


def make_agent(*turns, **kw):
    log = []
    tools = [{"name": "android_get_ui_tree", "description": "d", "input_schema": {"type": "object"}}, TASK_COMPLETE_TOOL]
    agent = da.DroidPathAgent(FakeEnv(), da.ToolLoop(FakeLLM(turns), "claude-sonnet-5-5", tools), lambda: FakeClient(log),
                              release=lambda: log.append("release"), **kw)
    return agent, log


def test_one_model_turn_per_step_and_the_answer_is_submitted():
    agent, log = make_agent([tool_use(1, "android_get_ui_tree")], [tool_use(2, "task_complete", status="complete", answer="42")])
    agent.reset()
    first = agent.step("How many?")
    assert not first.done and first.data["tools"] == ["android_get_ui_tree"] and first.data["input_tokens"] == 100
    assert agent.step("How many?").done
    assert agent.env.interaction_cache == "42" and log == ["android_get_ui_tree"] * 2  # the first screen is read by the harness


def test_infeasible_ends_the_episode_without_an_answer():
    agent, _ = make_agent([tool_use(1, "task_complete", status="infeasible")])
    agent.reset()
    assert agent.step("Impossible").done and agent.env.interaction_cache == ""


def test_daemon_is_released_after_the_client_closes(tmp_path):
    agent, log = make_agent([tool_use(1, "task_complete", status="complete")], trace_dir=str(tmp_path))
    agent.reset()
    agent.step("g")
    agent.end_episode()
    assert log == ["android_get_ui_tree", "close", "release"] and agent.spent_usd > 0
    assert json.loads((tmp_path / "episode_001.json").read_text())["goal"] == "g"


def test_repeated_goal_in_a_new_episode_starts_a_new_conversation():
    agent, _ = make_agent([tool_use(1, "task_complete", status="complete")], [tool_use(2, "task_complete", status="complete")])
    for _ in range(2):
        agent.reset()
        agent.step("same goal")
        agent.end_episode()
    assert len(agent.loop.messages) == 2


def texts(agent):
    return [b["text"] for m in agent.loop.messages if m["role"] == "user" for b in m["content"] if b["type"] == "text"]


def test_the_model_learns_its_step_budget():
    agent, _ = make_agent(*[[tool_use(i, "android_get_ui_tree")] for i in range(7)])
    agent.reset()
    agent._max_steps = 7  # AndroidWorld calls set_max_steps after reset
    for _ in range(7):
        agent.step("g")
    said = [t for t in texts(agent) if "turns" in t.lower()]
    assert [t.split(",")[0] for t in said] == ["You have 7 turns", "Turns left: 5", "Turns left: 1"]


def test_a_gate_stop_is_recorded_and_not_submitted_as_an_answer(tmp_path):
    agent, _ = make_agent([tool_use(1, "task_complete", status="needs_confirmation", answer="please confirm")], trace_dir=str(tmp_path))
    agent.reset()
    result = agent.step("Delete it")
    agent.end_episode()
    assert result.done and result.data["final_status"] == "needs_confirmation" and agent.env.interaction_cache == ""
    trace = json.loads((tmp_path / "episode_001.json").read_text())
    assert trace["steps"] == 1 and trace["last_results"][0]["type"] == "tool_result"


def test_summary_counts_failures_after_a_gate_stop():
    import summarize

    def episode(success, *statuses):
        return {"is_successful": success, "episode_data": {"statuses": [list(s) for s in statuses]}}

    made = summarize.summarise([episode(0.0, ["ok"], ["requires_confirmation"]), episode(0.0, ["ok"]), episode(1.0, ["requires_confirmation"])], 0, 0)
    assert made["failed_at_gate"] == 1
