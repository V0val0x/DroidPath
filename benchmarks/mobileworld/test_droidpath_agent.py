"""Plumbing tests for the MobileWorld agent with stubs. They say nothing about its score on the real benchmark."""
import dataclasses
import importlib.util
import json
import os
import sys
import types
from types import SimpleNamespace as NS

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))


@dataclasses.dataclass
class JSONAction:
    action_type: str
    text: str = None


class BaseAgent:
    def __init__(self, *args, **kwargs):
        self._total_completion_tokens = self._total_prompt_tokens = self._total_cached_tokens = 0

    def initialize(self, instruction):
        self.instruction = instruction
        self.initialize_hook(instruction)


@pytest.fixture
def module(monkeypatch):
    for name in ("mobile_world", "mobile_world.agents", "mobile_world.agents.base", "mobile_world.runtime",
                 "mobile_world.runtime.utils", "mobile_world.runtime.utils.models"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    sys.modules["mobile_world.agents.base"].BaseAgent = BaseAgent
    sys.modules["mobile_world.runtime.utils.models"].JSONAction = JSONAction
    # Loaded under its own name: AndroidWorld's adapter is also called droidpath_agent.
    spec = importlib.util.spec_from_file_location("mw_droidpath_agent", os.path.join(HERE, "droidpath_agent.py"))
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


class Guard:
    def __init__(self):
        self.log = []

    def make_client(self, *_):
        return self

    def call_tool(self, name, args):
        self.log.append(name)
        return NS(text="{}", status="ok", is_error=False, blocks=())

    def close(self):
        self.log.append("close")

    def stop_daemon(self):
        self.log.append("stop_daemon")


class LLM:
    def __init__(self, turns):
        self.turns, self.requests, self.messages = list(turns), [], self

    def create(self, **kw):
        self.requests.append(kw)
        name, args = self.turns.pop(0)
        block = NS(type="tool_use", id=f"t{len(self.requests)}", name=name, input=args)
        return NS(content=[block], stop_reason="tool_use", usage=NS(input_tokens=1, output_tokens=1, cache_read_input_tokens=3))


def start(module, *turns):
    agent = module.DroidPathMobileWorldAgent("claude-sonnet-5-5", llm=LLM(turns), guard=Guard())
    agent.initialize("goal")
    return agent


OBS = {"screenshot": None, "tool_call": None, "ask_user_response": None}


def test_reads_are_free_and_an_action_ends_the_step(module):
    agent = start(module, ("android_get_ui_tree", {}), ("android_launch_app", {"package": "p"}))
    prediction, action = agent.predict(OBS)
    assert action.action_type == "wait"
    assert [c["tool"] for turn in json.loads(prediction) for c in turn["calls"]] == ["android_get_ui_tree", "android_launch_app"]
    assert agent._total_prompt_tokens == 8 and agent._total_cached_tokens == 6


def test_endless_reading_still_uses_up_steps(module):
    agent = start(module, *[("android_get_ui_tree", {})] * 20)
    assert agent.predict(OBS)[1].action_type == "wait"
    assert len(agent._guard.log) == 1 + module.MAX_READS_PER_STEP  # the first screen is read by the harness


@pytest.mark.parametrize("args,expected", [({"status": "complete"}, ("finished", None)),
                                           ({"status": "complete", "answer": 7}, ("answer", "7"))])
def test_finish_releases_the_daemon_before_grading(module, args, expected):
    agent = start(module, ("task_complete", args))
    action = agent.predict(OBS)[1]
    assert (action.action_type, action.text) == expected
    assert agent._guard.log == ["android_get_ui_tree", "close", "stop_daemon"]


def test_last_allowed_step_also_releases_the_daemon(module, monkeypatch):
    monkeypatch.setenv("DROIDPATH_MW_MAX_ROUND", "1")
    agent = start(module, ("android_launch_app", {"package": "p"}))
    agent.predict(OBS)
    assert agent._guard.log[-1] == "stop_daemon"


def test_user_reply_becomes_the_result_of_ask_user(module):
    agent = start(module, ("ask_user", {"question": "Which one?"}), ("task_complete", {"status": "complete"}))
    assert agent.predict(OBS)[1].text == "Which one?"
    agent.predict({**OBS, "ask_user_response": "The blue one"})
    assert agent.loop.messages[2]["content"][0]["content"] == "The blue one"


def test_prepare_submission_builds_valid_agentic_entry(tmp_path):
    sys.path.insert(0, HERE)
    import prepare_submission  # noqa: E402

    entry = prepare_submission.build_entry(
        model="DroidPath + claude-sonnet-5-5",
        organization="DroidPath",
        gui_only=85.47,
        user_int=72.73,
        mcp=65.0,
        slug="droidpath-test",
    )
    assert entry["category"] == "Agentic"
    assert entry["max_steps"] == 50
    assert entry["gui_only"] == 85.47
    assert entry["traj_file"] == "trajs/droidpath-test.json.gz"
    md = prepare_submission.render_markdown_card(entry)
    assert "85.47%" in md and "`Agentic`" in md and "droidpath-test.json.gz" in md


def test_gemini_model_auto_selects_openai_compat_client(module, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    agent = module.DroidPathMobileWorldAgent(
        "gemini-3.1-pro-preview",
        guard=Guard(),
    )
    assert agent.loop._llm.__class__.__name__ == "OpenAICompatClient"
    assert agent.loop._llm.base_url == "https://generativelanguage.googleapis.com/v1beta/openai"
    assert agent.loop._llm.api_key == "test-gemini-key"


def test_budget_cap_blocks_llm_calls_once_reached(module, monkeypatch):
    monkeypatch.setenv("DROIDPATH_MW_MAX_USD", "0.0001")
    calls = []

    class CostlyLLM:
        def __init__(self):
            self.messages = self

        def create(self, **kw):
            calls.append(1)
            return NS(
                content=[NS(type="tool_use", id="t1", name="android_launch_app", input={"package": "p"})],
                stop_reason="tool_use",
                usage=NS(input_tokens=1000, output_tokens=50, cache_read_input_tokens=0, cache_creation_input_tokens=0),
            )

    agent = module.DroidPathMobileWorldAgent("gemini-3.1-pro-preview", llm=CostlyLLM(), guard=Guard())
    agent.initialize_hook("Do it")
    # Turn 1 executes and exceeds $0.0001 (1000 in + 50 out on Pro = $0.0026)
    _, a1 = agent.predict(OBS)
    assert a1.action_type == "wait" and len(calls) == 1 and agent._spent_usd > 0.0001
    # Turn 2 must NOT call LLM again
    log2, a2 = agent.predict(OBS)
    assert a2.action_type == "unknown" and len(calls) == 1
    assert json.loads(log2)[0]["stop_reason"] == "budget_exceeded"
    assert agent._guard.log[-1] == "stop_daemon"


def test_circuit_breaker_stops_after_consecutive_errors(module, monkeypatch):
    monkeypatch.setenv("DROIDPATH_MW_MAX_ERRORS", "2")
    attempts = []

    class FailingLLM:
        def __init__(self):
            self.messages = self

        def create(self, **kw):
            attempts.append(1)
            raise RuntimeError("API timeout")

    agent = module.DroidPathMobileWorldAgent("gemini-3.5-flash", llm=FailingLLM(), guard=Guard())
    agent.initialize_hook("Do task 1")
    agent.predict(OBS)
    agent.initialize_hook("Do task 2")
    agent.predict(OBS)
    assert len(attempts) == 2 and agent._consecutive_errors == 2
    # 3rd step must trip circuit breaker without calling LLM
    agent.initialize_hook("Do next task")
    log3, a3 = agent.predict(OBS)
    assert a3.action_type == "unknown" and len(attempts) == 2
    assert json.loads(log3)[0]["stop_reason"] == "circuit_breaker_open"
    assert agent._guard.log[-1] == "stop_daemon"


def test_agent_passes_max_steps_and_enforces_token_cap(module, monkeypatch):
    assert "contradiction" in module.SYSTEM_EXTRA.lower()
    assert "ask_user" in module.SYSTEM_EXTRA
    monkeypatch.setenv("DROIDPATH_MW_MAX_ROUND", "12")
    monkeypatch.setenv("DROIDPATH_MW_MAX_PROMPT_TOKENS", "5")
    agent = start(module, ("android_get_ui_tree", {}), ("android_get_ui_tree", {}))
    assert agent.loop.max_steps == 12
    # First read returns 1+3=4 tokens (<5), second read trips the cap on next iteration
    agent._total_prompt_tokens = 10
    _, action = agent.predict(OBS)
    assert action.action_type == "unknown"
    assert agent._guard.log[-1] == "stop_daemon"
