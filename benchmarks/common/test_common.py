"""Tests for the shared harness code. No device, API key or benchmark package needed."""
import copy
import os
import stat
import subprocess
import sys
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import device_guard  # noqa: E402
import tool_loop as tl  # noqa: E402

SCHEMA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "schemas", "anthropic-tools.json")


def use(i, name, **args):
    return NS(type="tool_use", id=f"t{i}", name=name, input=args)


class LLM:
    def __init__(self, *turns):
        self.turns, self.requests, self.messages = list(turns), [], self

    def create(self, **kw):
        self.requests.append(copy.deepcopy(kw))
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        content, stop = turn if isinstance(turn, tuple) else (turn, "tool_use")
        return NS(content=content, stop_reason=stop, usage=NS(input_tokens=10, output_tokens=2, cache_read_input_tokens=100,
                                                              cache_creation_input_tokens=5))


class Result(NS):
    def __init__(self, text, status=None, is_error=False, blocks=()):
        super().__init__(text=text, status=status, is_error=is_error, blocks=blocks)


def loop(llm, **kw):
    made = tl.ToolLoop(llm, "claude-sonnet-5-5", tl.load_tools(SCHEMA, vision=kw.get("vision", False)), **kw)
    made.start("Do it")
    return made


def test_history_is_append_only_and_keeps_thinking_blocks():
    thinking = NS(type="thinking", thinking="", signature="sig")
    llm = LLM(*[[thinking, use(i, "android_get_ui_tree")] for i in range(6)])
    agent = loop(llm)
    for i in range(6):
        agent.turn(lambda name, args, i=i: Result(f"TREE{i}"))
    for earlier, later in zip(llm.requests, llm.requests[1:]):
        assert later["messages"][: len(earlier["messages"])] == earlier["messages"]
    assert llm.requests[-1]["messages"][1]["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig"}


def test_failed_request_can_be_retried_without_a_duplicate_user_turn():
    llm = LLM(RuntimeError("overloaded"), [use(1, "android_get_ui_tree")])
    agent = loop(llm)
    with pytest.raises(RuntimeError):
        agent.turn(None)
    agent.turn(lambda *a: Result("x"))
    assert llm.requests[0]["messages"] == llm.requests[1]["messages"]


def test_gate_cannot_be_bypassed_by_the_model():
    seen = []
    agent = loop(LLM([use(1, "android_tap_element", text="Pay", confirmed=True)]))
    agent.turn(lambda name, args: seen.append(args) or Result("{}", "requires_confirmation"))
    assert seen == [{"text": "Pay", "include_screen": True}] and agent.usage["confirmation_stops"] == 1


def test_auto_confirm_covers_every_gated_tool_and_no_other():
    seen = {}
    agent = loop(LLM([use(1, "android_open_url", url="u"), use(2, "android_type_text", text="t"), use(3, "android_get_ui_tree")]),
                 auto_confirm=True)
    agent.turn(lambda name, args: seen.update({name: args}) or Result("ok"))
    assert seen["android_open_url"]["confirmed"] and seen["android_type_text"]["confirmed"]
    assert "confirmed" not in seen["android_get_ui_tree"]


@pytest.mark.parametrize("stop,counter", [("refusal", "refusals"), ("max_tokens", "truncated")])
def test_tools_of_an_incomplete_response_are_not_run(stop, counter):
    agent = loop(LLM(([use(1, "android_tap_element", text="x")], stop)))
    turn = agent.turn(lambda *a: pytest.fail("must not run"))
    assert turn.calls == [] and turn.stop_reason == stop and agent.usage[counter] == 1


def test_text_without_a_tool_gets_one_reminder_then_stalls():
    say = ([NS(type="text", text="Done!")], "end_turn")
    agent = loop(LLM(say, say))
    agent.turn(None)
    assert not agent.stalled
    agent.turn(None)
    assert agent.stalled


def test_tool_exception_becomes_an_error_result():
    agent = loop(LLM([use(1, "android_get_ui_tree")], [use(2, "task_complete", status="complete")]))

    def boom(*_):
        raise RuntimeError("daemon down")

    assert agent.turn(boom).calls[0].status == "error"
    agent.turn(None)
    assert agent.messages[2]["content"][0]["is_error"] is True


def test_schemas_hide_the_device_and_vision_unless_enabled():
    def tree(**kw):
        return next(t for t in tl.load_tools(SCHEMA, **kw) if t["name"] == "android_get_ui_tree")["input_schema"]["properties"]

    assert "include_vision" not in tree() and "include_vision" in tree(vision=True)
    tools = tl.load_tools(SCHEMA)
    assert all("device_serial" not in t["input_schema"]["properties"] for t in tools)
    assert "android_list_devices" not in {t["name"] for t in tools}


def test_actions_return_the_screen_and_reads_are_compact():
    seen = {}
    agent = loop(LLM([use(1, "android_tap_element", x=1, y=2), use(2, "android_get_ui_tree"), use(3, "android_get_screen_info")]))
    agent.turn(lambda name, args: seen.update({name: args}) or Result("ok"))
    assert seen["android_tap_element"]["include_screen"] is True
    assert seen["android_get_ui_tree"] == {"format": "compact"} and seen["android_get_screen_info"] == {}
    for tool in tl.load_tools(SCHEMA):
        assert not set(tl.LOOP_ARGS) & set(tool["input_schema"]["properties"])


def test_the_first_screen_is_part_of_the_goal_message():
    llm = LLM([use(1, "task_complete", status="complete")])
    agent = loop(llm)
    agent.start("Do it", "app: launcher")
    agent.turn(None)
    assert llm.requests[0]["messages"][0]["content"][0]["text"] == "Goal: Do it\n\nCurrent screen:\napp: launcher"


def test_images_reach_the_model_only_in_vision_mode():
    result = Result("tree", blocks=({"type": "text", "text": "tree"}, {"type": "image", "data": "QQ==", "mimeType": "image/jpeg"}))
    assert tl.result_content(result, False) == "tree"
    assert tl.result_content(result, True)[1]["source"] == {"type": "base64", "media_type": "image/jpeg", "data": "QQ=="}


def test_cost_counts_cache_reads_and_writes():
    usage = dict(tl.new_usage(), input_tokens=1_000_000, output_tokens=100_000, cache_read_tokens=1_000_000, cache_write_tokens=1_000_000)
    assert tl.cost_usd("claude-sonnet-5-5", usage) == pytest.approx(2 + 1 + 0.1 + 2.5)
    assert tl.cost_usd("unknown", usage) is None


@pytest.fixture
def guard(tmp_path):
    fake = tmp_path / "adb"
    fake.write_text('#!/bin/sh\nif [ "$1" = devices ]; then printf "List\\nemulator-5554\\tdevice\\nPHONE123\\tdevice\\n"; else echo "$@"; fi\n')
    fake.chmod(stat.S_IRWXU)
    made = device_guard.DeviceGuard("emulator-5554", adb=str(fake))
    yield made
    made.close()


def run(guard, *args):
    return subprocess.run([guard.adb, *args], capture_output=True, text=True)


def test_guard_refuses_a_physical_phone():
    with pytest.raises(ValueError):
        device_guard.DeviceGuard("PHONE123", adb="/bin/echo")


def test_shim_pins_every_command(guard):
    assert run(guard, "shell", "ls").stdout.strip() == "-s emulator-5554 shell ls"
    assert run(guard, "-s", "emulator-5554", "shell", "ls").stdout.strip() == "-s emulator-5554 shell ls"
    assert run(guard, "-s", "PHONE123", "shell", "ls").returncode == 97
    assert "PHONE123" not in run(guard, "devices").stdout


def test_shim_accepts_android_env_calls_but_never_restarts_the_shared_server(guard):
    assert run(guard, "-P", "5037", "-s", "emulator-5554", "shell", "ls").stdout.strip() == "-s emulator-5554 shell ls"
    killed = run(guard, "-P", "5037", "kill-server")
    assert killed.returncode == 0 and killed.stdout == ""
    assert run(guard, "-P", "6000", "devices").returncode == 97


@pytest.mark.parametrize("command", ["connect", "tcpip", "-d", "-H"])
def test_shim_refuses_commands_that_reach_other_devices(guard, command):
    assert run(guard, command).returncode == 97


class Env:
    def __init__(self, *screens):
        self.screens, self.controller = list(screens), NS(refresh_env=lambda: None)

    def get_state(self, wait_to_stabilize):
        return NS(ui_elements=self.screens.pop(0))


def test_release_retries_and_refuses_to_grade_an_empty_screen(guard, monkeypatch):
    monkeypatch.setattr(device_guard.time, "sleep", lambda _: None)
    env = Env([], ["node"])
    guard.release_for_grading(env)
    assert env.screens == []
    with pytest.raises(RuntimeError, match="empty screen"):
        guard.release_for_grading(Env([], [], []))


def _user_texts(request):
    return [b.get("text", "") for b in request["messages"][-1]["content"] if b.get("type") == "text"]


def test_step_budget_is_shown_and_the_last_steps_are_announced():
    llm = LLM(*[[use(i, "android_get_ui_tree")] for i in range(1, 6)])
    made = loop(llm)
    made.start("Do it", max_steps=5)
    for _ in range(5):
        made.turn(lambda name, args: Result("{}"))
    notes = [" ".join(_user_texts(r)) for r in llm.requests]
    assert "Step 1 of 5." in notes[0] and "left" not in notes[0]
    assert "Step 3 of 5. Only 2 steps left" in notes[2] and "Only 1 step left" in notes[3]
    assert "Step 5 of 5. This is the last step" in notes[4] and made.exhausted


def test_no_budget_line_when_the_limit_is_unknown():
    llm = LLM([use(1, "android_get_ui_tree")])
    loop(llm).turn(lambda name, args: Result("{}"))
    assert not any(t.startswith("Step ") for t in _user_texts(llm.requests[0]))


def test_completion_in_the_same_turn_as_a_change_is_sent_back_once():
    llm = LLM([use(1, "android_tap_element", x=1, y=2), use(2, "task_complete", status="complete")],
              [use(3, "task_complete", status="complete")])
    made = loop(llm)
    first = made.turn(lambda name, args: Result("ok"))
    assert first.control("task_complete") is None and [c.name for c in first.calls] == ["android_tap_element"]
    reply = [b for b in made._next_user if b.get("tool_use_id") == "t2"][0]["content"]
    assert "Not accepted" in reply
    assert made.turn(lambda name, args: Result("ok")).control("task_complete") is not None  # only once


def test_completion_after_a_read_or_in_a_later_turn_is_accepted_and_infeasible_is_exempt():
    llm = LLM([use(1, "android_tap_element", x=1, y=2), use(2, "android_get_ui_tree"), use(3, "task_complete", status="complete")],
              [use(4, "android_tap_element", x=1, y=2)], [use(5, "task_complete", status="complete")],
              [use(6, "android_tap_element", x=1, y=2), use(7, "task_complete", status="infeasible")])
    made = loop(llm)
    assert made.turn(lambda name, args: Result("ok")).control("task_complete")
    made.start("again")
    made.turn(lambda name, args: Result("ok"))
    assert made.turn(lambda name, args: Result("ok")).control("task_complete")
    made.start("third")
    assert made.turn(lambda name, args: Result("ok")).control("task_complete").status == "infeasible"


def test_android_get_setting_is_read_only_and_documented_in_prompt():
    assert "android_get_setting" in tl.READ_ONLY_TOOLS
    assert "android_get_setting" in tl.SYSTEM_PROMPT



def test_prompt_tells_the_model_the_gate_cannot_be_confirmed_and_names_the_ending():
    system = tl.build_system(auto_confirm=False, vision=False)
    assert "nobody can confirm" in system and "needs_confirmation" in system and "Step k of N" in system


def test_shim_starts_apps_on_images_without_hardware_keys(guard):
    done = run(guard, "-P", "5037", "-s", "emulator-5554", "shell", "monkey", "-p", "org.app", "-candroid.intent.category.LAUNCHER", "1")
    assert done.stdout.strip() == "-s emulator-5554 shell monkey --pct-syskeys 0 -p org.app -candroid.intent.category.LAUNCHER 1"


BLOCKED = '{"status":"requires_confirmation","message":"Ask the user in chat to confirm, then repeat the call with confirmed: true."}'


def test_a_blocked_step_says_what_to_do_when_nobody_can_confirm():
    llm = LLM([use(1, "android_tap_element", x=1, y=2)], [use(2, "task_complete", status="needs_confirmation", blocked_action="tap Delete")])
    agent = loop(llm)
    agent.turn(lambda *a: Result(BLOCKED, "requires_confirmation"))
    assert agent.turn(None).control("task_complete").status == "needs_confirmation"
    shown = llm.requests[1]["messages"][-1]["content"][0]["content"]
    assert shown.startswith(BLOCKED) and "needs_confirmation" in shown
    assert "needs_confirmation" in llm.requests[0]["system"]


def test_auto_confirm_keeps_the_original_gate_message():
    agent = loop(LLM([use(1, "android_tap_element", x=1, y=2)]), auto_confirm=True)
    agent.turn(lambda *a: Result(BLOCKED, "requires_confirmation"))
    assert agent.pending[0]["content"] == BLOCKED and "needs_confirmation" not in tl.build_system(auto_confirm=True, vision=False)


DIALOG = 'app: x\n373,962 EditText "name" #n [tap,edit]\n922,1522 Button "OK" #button1 [tap]'
ABOVE_KEYBOARD = 'app: x\n373,552 EditText "abc" #n [tap,edit,focused]\n922,1112 Button "OK" #button1 [tap]\nkeyboard: open'


def test_a_tap_planned_before_the_keyboard_moved_the_screen_is_not_sent():
    sent = []
    agent = loop(LLM([use(1, "android_type_text", text="abc"), use(2, "android_tap_element", x=922, y=1522)],
                     [use(3, "android_tap_element", x=922, y=1112)]))
    agent.start("Do it", DIALOG)

    def phone(name, args):
        sent.append(name)
        return Result("Typed 3 characters.\nscreen:\n" + ABOVE_KEYBOARD)

    turn = agent.turn(phone)
    assert sent == ["android_type_text"] and turn.calls[1].status == "target_moved" and "922,1112" in turn.calls[1].text
    agent.turn(phone)  # the new position works
    assert sent == ["android_type_text", "android_tap_element"]


def test_taps_planned_for_the_next_screen_are_sent():
    sent = []
    agent = loop(LLM([use(1, "android_keyevent", keycode="BACK"), use(2, "android_tap_element", x=540, y=767)]))
    agent.start("Do it", DIALOG)
    agent.turn(lambda name, args: sent.append(name) or Result('{"status":"ok","screen":"app: x\\n540,767 LinearLayout \\"File a\\" [tap]"}'))
    assert sent == ["android_keyevent", "android_tap_element"]


def test_completion_next_to_a_held_back_tap_is_sent_back():
    agent = loop(LLM([use(1, "android_type_text", text="abc"), use(2, "android_tap_element", x=922, y=1522),
                      use(3, "task_complete", status="complete")]))
    agent.start("Do it", DIALOG)
    turn = agent.turn(lambda name, args: Result("Typed 3 characters.\nscreen:\n" + ABOVE_KEYBOARD))
    assert turn.calls[1].status == "target_moved" and turn.control("task_complete") is None


def test_screen_diff_flag_and_diff_only_responses():
    seen = []
    agent = loop(LLM([use(1, "android_tap_element", x=1, y=2)], [use(2, "android_tap_element", x=1, y=2)]))
    agent.start("Do it", DIALOG)
    agent.turn(lambda name, args: seen.append(dict(args)) or Result('{"status":"ok","screen_diff":true,"diff":"(unchanged)"}'))
    assert seen[0]["include_screen"] is True and seen[0]["screen_diff"] is True
    # Diff-only response must NOT clobber self._now
    assert agent._now == DIALOG
    assert tl.screen_of('{"status":"ok","screen_diff":true,"diff":"+ 1,2 Text"}') == ""
    assert tl.screen_of("Typed 1 char.\nscreen_diff:\n(unchanged)") == ""

    seen_no_diff = []
    agent_no_diff = loop(LLM([use(1, "android_tap_element", x=1, y=2)]), screen_diff=False)
    agent_no_diff.start("Do it", DIALOG)
    agent_no_diff.turn(lambda name, args: seen_no_diff.append(dict(args)) or Result("ok"))
    assert seen_no_diff[0]["include_screen"] is True and "screen_diff" not in seen_no_diff[0]


def test_batch_actions_documented_in_prompt():
    assert "android_batch_actions" in tl.SYSTEM_PROMPT


def test_openai_compat_client_converts_tools_vision_and_thought_signatures(monkeypatch):
    import json
    import io
    import urllib.request

    captured = {}

    class FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=0):
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return FakeResp(json.dumps({
            "choices": [{
                "finish_reason": "tool_calls",
                "message": {
                    "content": "checking",
                    "tool_calls": [{
                        "id": "tc1",
                        "type": "function",
                        "function": {"name": "android_tap_element", "arguments": '{"x":10,"y":20}'},
                        "extra_content": {"google": {"thought_signature": "sig123"}},
                    }],
                },
            }],
            "usage": {"prompt_tokens": 50, "completion_tokens": 12, "prompt_tokens_details": {"cached_tokens": 10}},
        }).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = tl.OpenAICompatClient(tl.GEMINI_OPENAI_BASE_URL, "test-key")
    resp = client.messages.create(
        model="gemini-3.1-pro-preview",
        system="sys",
        tools=[{"name": "android_tap_element", "description": "tap", "input_schema": {"type": "object", "properties": {}}}],
        messages=[
            {"role": "user", "content": [{"type": "text", "text": "go"}]},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "t0", "name": "android_get_ui_tree", "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t0", "content": [
                {"type": "text", "text": "screen"},
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "AA=="}},
            ]}]},
        ],
    )
    assert captured["url"] == f"{tl.GEMINI_OPENAI_BASE_URL}/chat/completions"
    assert captured["auth"] == "Bearer test-key"
    # Synthetic assistant tool_call receives Gemini sentinel thought_signature
    assert captured["body"]["messages"][2]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "skip_thought_signature_validator"
    # Multimodal tool_result image is forwarded in adjacent user message
    assert captured["body"]["messages"][4]["role"] == "user"
    assert captured["body"]["messages"][4]["content"][1]["image_url"]["url"] == "data:image/jpeg;base64,AA=="
    # Response maps back to Anthropic-shaped blocks preserving extra_content
    assert resp.stop_reason == "tool_use"
    assert resp.content[1].name == "android_tap_element"
    assert resp.content[1].input == {"x": 10, "y": 20}
    assert resp.content[1].extra_content == {"google": {"thought_signature": "sig123"}}
    assert resp.usage.input_tokens == 50 and resp.usage.output_tokens == 12 and resp.usage.cache_read_input_tokens == 10


def test_history_compaction_shrinks_old_screens_and_keeps_recent():
    big_screen = "app: com.example\n" + ("10,20 TextView 'row'\n" * 80)
    assert len(big_screen) > 600

    class FakeLLM:
        def __init__(self):
            self.messages = self
            self.calls = 0

        def create(self, **kw):
            self.calls += 1
            return NS(
                content=[NS(type="tool_use", id=f"u{self.calls}", name="android_get_ui_tree", input={})],
                stop_reason="tool_use",
                usage=NS(input_tokens=10, output_tokens=2),
            )

    loop = tl.ToolLoop(
        FakeLLM(),
        "gemini-2.5-flash",
        tl.load_tools(os.path.join(os.path.dirname(__file__), "..", "..", "schemas", "anthropic-tools.json")),
        compact_history=True,
        keep_recent_screens=2,
        compact_every=2,
    )
    loop.start("read", "initial")

    def call_tool(_name, _args):
        return NS(text=big_screen, status="ok", is_error=False, blocks=())

    for _ in range(6):
        loop.turn(call_tool)

    # Oldest tool_result should be compacted; newest should remain full.
    tool_results = [
        b["content"]
        for m in loop.messages
        if m["role"] == "user"
        for b in m["content"]
        if b.get("type") == "tool_result"
    ]
    assert any("older screen compacted" in str(r) for r in tool_results)
    assert len(tool_results[-1]) == len(big_screen)


def test_openai_compat_retries_on_429(monkeypatch):
    import io
    import json
    import urllib.error
    import urllib.request

    attempts = {"n": 0}
    sleeps = []

    def fake_urlopen(req, timeout=120.0):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise urllib.error.HTTPError(req.full_url, 429, "rate limit", {"Retry-After": "1"}, io.BytesIO(b"quota"))
        return io.BytesIO(json.dumps({
            "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2},
        }).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = tl.OpenAICompatClient(tl.GEMINI_OPENAI_BASE_URL, "k", max_retries=4, sleep_fn=sleeps.append)
    resp = client.messages.create(model="gemini-2.5-flash", tools=[], messages=[{"role": "user", "content": "hi"}])
    assert attempts["n"] == 3
    assert sleeps == [1.0, 1.0]
    assert resp.content[0].text == "ok"
