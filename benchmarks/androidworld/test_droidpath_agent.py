"""Plumbing tests for DroidPathAgent with stubbed android_world and a scripted fake model.
They do not need an emulator, an API key or the android_world package.  Run: pytest test_droidpath_agent.py
"""
import copy
import dataclasses
import sys
import types
from types import SimpleNamespace

import pytest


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


class FakeEnv:
    def __init__(self):
        self.interaction_cache = ""
        self.resets = 0

    def reset(self, go_home=False):
        self.resets += 1


class FakeResult:
    def __init__(self, text, status=None):
        self.text, self.status, self.is_error = text, status, False


class FakeClient:
    def __init__(self, script):
        self.calls, self._script = [], list(script)

    def call_tool(self, name, args):
        self.calls.append((name, dict(args)))
        return self._script.pop(0) if self._script else FakeResult("{}", "ok")


def tool_use(i, name, **inp):
    return SimpleNamespace(type="tool_use", id=f"t{i}", name=name, input=inp)


class FakeLLM:
    def __init__(self, turns):
        self._turns, self.requests = list(turns), []
        self.messages = self

    def create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))  # snapshot: what the model actually saw
        content = self._turns.pop(0)
        return SimpleNamespace(content=content, usage=SimpleNamespace(input_tokens=100, output_tokens=10))


TOOLS = [{"name": "android_navigate_to_node", "description": "d", "input_schema": {"type": "object"}}, da.TASK_COMPLETE_TOOL]


def make_agent(turns, script=(), **kw):
    env, client, llm = FakeEnv(), FakeClient(script), FakeLLM(turns)
    return da.DroidPathAgent(env, client, llm, "m", TOOLS, **kw), env, client, llm


def test_navigate_then_complete():
    agent, env, client, llm = make_agent(
        [[tool_use(1, "android_navigate_to_node", target="Night Light", auto_explore=True)], [tool_use(2, "task_complete", status="complete")]],
        [FakeResult('{"status":"arrived"}', "arrived")],
    )
    agent.reset()
    first = agent.step("Turn on night light")
    assert not first.done and first.data["tools"] == ["android_navigate_to_node"]
    second = agent.step("Turn on night light")
    assert second.done
    assert client.calls == [("android_navigate_to_node", {"target": "Night Light", "auto_explore": True})]
    assert agent.usage["input_tokens"] == 200
    # the second model call must have seen the first tool result
    assert llm.requests[1]["messages"][-1]["role"] == "user"
    assert llm.requests[1]["messages"][-1]["content"][0]["content"] == '{"status":"arrived"}'


def test_answer_is_written_to_interaction_cache():
    agent, env, *_ = make_agent([[tool_use(1, "task_complete", status="complete", answer="42")]])
    agent.reset()
    assert agent.step("How many?").done
    assert env.interaction_cache == "42"


def test_infeasible_ends_episode_without_answer():
    agent, env, *_ = make_agent([[tool_use(1, "task_complete", status="infeasible")]])
    agent.reset()
    assert agent.step("Impossible").done
    assert env.interaction_cache == ""


def test_confirmation_gate_is_counted_and_not_auto_confirmed():
    agent, _, client, _ = make_agent(
        [[tool_use(1, "android_navigate_to_node", target="Send")]], [FakeResult('{"status":"requires_confirmation"}', "requires_confirmation")]
    )
    agent.reset()
    agent.step("Send it")
    assert "confirmed" not in client.calls[0][1]
    assert agent.usage["confirmation_stops"] == 1


def test_auto_confirm_sets_flag_only_for_gated_tools():
    agent, _, client, _ = make_agent(
        [[tool_use(1, "android_navigate_to_node", target="Send"), tool_use(2, "android_get_ui_tree")]], auto_confirm=True
    )
    agent.reset()
    agent.step("Send it")
    assert client.calls[0][1]["confirmed"] is True
    assert "confirmed" not in client.calls[1][1]


def test_tool_exception_is_returned_to_model_not_raised():
    class Boom(FakeClient):
        def call_tool(self, name, args):
            raise RuntimeError("daemon down")

    env, llm = FakeEnv(), FakeLLM([[tool_use(1, "android_navigate_to_node", target="x")], [tool_use(2, "task_complete", status="infeasible")]])
    agent = da.DroidPathAgent(env, Boom([]), llm, "m", TOOLS)
    agent.reset()
    assert not agent.step("g").done
    agent.step("g")
    last_user = [m for m in llm.requests[1]["messages"] if m["role"] == "user"][-1]
    assert last_user["content"][0]["is_error"] is True


def test_old_ui_trees_are_pruned():
    turns = [[tool_use(i, "android_get_ui_tree")] for i in range(1, 5)]
    agent, _, _, llm = make_agent(turns, [FakeResult("TREE%d" % i) for i in range(4)])
    agent.reset()
    for _ in range(4):
        agent.step("g")
    # the 4th request was built before the 4th result existed; prune happens before each call
    contents = [b["content"] for m in llm.requests[3]["messages"] if m["role"] == "user" and isinstance(m["content"], list) for b in m["content"]]
    assert contents.count("[older UI tree omitted]") == 1 and "TREE1" in contents and "TREE2" in contents


def test_text_only_reply_ends_episode():
    agent, *_ = make_agent([[SimpleNamespace(type="text", text="I cannot do that")]])
    agent.reset()
    assert agent.step("g").done


def test_load_tools_adds_task_complete(tmp_path):
    path = tmp_path / "t.json"
    path.write_text('[{"name":"a","description":"d","input_schema":{"type":"object"}}]')
    tools = da.load_tools(str(path))
    assert [t["name"] for t in tools] == ["a", "task_complete"]


def test_empty_text_blocks_are_not_replayed_to_the_api():
    agent, _, _, llm = make_agent(
        [[SimpleNamespace(type="text", text=""), tool_use(1, "android_get_ui_tree")], [tool_use(2, "task_complete", status="complete")]],
        [FakeResult("TREE")],
    )
    agent.reset()
    agent.step("g")
    agent.step("g")
    assistant = [m for m in llm.requests[1]["messages"] if m["role"] == "assistant"][0]
    assert all(b["type"] != "text" or b["text"].strip() for b in assistant["content"])
