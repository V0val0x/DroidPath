"""Tests of dry_run.py and of the run_eval.py pipeline it drives, with a stubbed android_world and a small
simulated Settings app instead of an emulator. No device, API key or android_world package needed.
Run: pytest test_dry_run.py
"""
import json
import os
import sys
import types
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_droidpath_agent  # noqa: E402,F401  (installs the android_world.agents.base_agent stub)

import dry_run  # noqa: E402

HOME = '540,885 LinearLayout "Network & internet | Mobile, Wi\u2011Fi, hotspot" [tap]\n540,1116 LinearLayout "Connected devices | Bluetooth" [tap]'
NET = '540,701 LinearLayout "Internet | Networks available" [tap]'


class Phone:
    """Settings > Network & internet > Internet > Wi-Fi switch, enough for the wifi scripts."""

    def __init__(self, state):
        self.state, self.screen, self.calls = state, "home", []

    def render(self):
        wifi = '540,500 LinearLayout "Wi\u2011Fi" [tap]\n965,500 Switch #switch_widget [%s]' % ("on" if self.state["wifi"] else "off")
        body = {"home": HOME, "net": NET, "internet": wifi}[self.screen]
        return "app: com.android.settings\n" + body

    def call_tool(self, name, args):
        self.calls.append(name)
        if name == "android_launch_app":
            self.screen = "home"
        elif name == "android_tap_element":
            x, y = args["x"], args["y"]
            if (x, y) == (540, 885) and self.screen == "home":
                self.screen = "net"
            elif (x, y) == (540, 701) and self.screen == "net":
                self.screen = "internet"
            elif (x, y) == (965, 500) and self.screen == "internet":
                self.state["wifi"] = not self.state["wifi"]
        text = self.render()
        if name in ("android_launch_app", "android_tap_element", "android_wait_for"):
            text = json.dumps({"status": "ok", "screen": text})
        return SimpleNamespace(text=text, status="ok", is_error=False, blocks=())

    def close(self):
        pass


def make_task(name, goal, start_wifi, want_wifi):
    class Task:
        app_names = ("settings",)

        def __init__(self):
            self.name, self.goal = name, goal

        def initialize_task(self, env):
            env.state["wifi"] = start_wifi

        def is_successful(self, env):
            return 1.0 if env.state["wifi"] == want_wifi else 0.0

        def tear_down(self, env):
            pass
    Task.__name__ = name
    return Task


@pytest.fixture
def pipeline(monkeypatch, tmp_path):
    """Installs a stub android_world (suite, episode runner, checkpointer) and a stub DeviceGuard."""
    state = {"wifi": False}
    log = {"released": 0, "clients": 0, "closed": 0, "snapshots": ["com.android.settings"]}
    tasks = {"SystemWifiTurnOn": make_task("SystemWifiTurnOn", "Turn wifi on.", False, True),
             "SystemWifiTurnOff": make_task("SystemWifiTurnOff", "Turn wifi off.", True, False)}

    class Checkpointer:
        def __init__(self, directory):
            self.path = os.path.join(directory, "episodes.jsonl")

        def add(self, record):
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")

        def load(self):
            if not os.path.exists(self.path):
                return []
            return [json.loads(line) for line in open(self.path, encoding="utf-8")]

    checkpointer = types.ModuleType("android_world.checkpointer")
    checkpointer.IncrementalCheckpointer = Checkpointer
    checkpointer.create_run_directory = lambda base: str(tmp_path / "created")

    episode_runner = types.ModuleType("android_world.episode_runner")

    def run_episode(goal, agent, max_n_steps=6, **_):
        agent.reset(True)
        for _step in range(max_n_steps):
            if agent.step(goal).done:
                break
    episode_runner.run_episode = run_episode

    suite_utils = types.ModuleType("android_world.suite_utils")
    suite_utils.__file__ = "/nonexistent/android_world/suite_utils.py"

    class Suite(dict):  # run_eval sets an attribute on it
        pass

    suite_utils.create_suite = lambda registry, n_task_combinations, seed, tasks, use_identical_params: Suite(
        (name, [registry[name]()]) for name in (tasks or registry))

    def run(suite, agent, checkpointer, demo_mode):
        """Like AndroidWorld: an episode that raises is recorded and the next one starts."""
        for name, instances in suite.items():
            for task in instances:
                task.initialize_task(agent.env)
                record = {"task_template": name, "goal": task.goal, "exception_info": None}
                try:
                    episode_runner.run_episode(task.goal, agent)
                    record["is_successful"] = task.is_successful(agent.env)
                except Exception as exc:
                    record.update(exception_info=repr(exc), is_successful=0.0)
                checkpointer.add(record)
    suite_utils.run = run

    registry = types.ModuleType("android_world.registry")
    registry.TaskRegistry = lambda: SimpleNamespace(get_registry=lambda family: tasks)

    env_launcher = types.ModuleType("android_world.env.env_launcher")
    env = SimpleNamespace(state=state, close=lambda: None, reset=lambda go_home=False: None, interaction_cache="")
    env_launcher.load_and_setup_env = lambda **_: env
    env_pkg = types.ModuleType("android_world.env")
    env_pkg.env_launcher = env_launcher
    env_pkg.adb_utils = SimpleNamespace(get_adb_activity=lambda app: f"com.android.{app}/.Main",
                                        extract_package_name=lambda activity: activity.split("/")[0])
    m3a = types.ModuleType("android_world.agents.m3a")

    class Guard:
        def __init__(self, serial, adb=None):
            self.adb = adb

        def shell(self, command, timeout=30):
            return "\n".join(log["snapshots"])

        def make_client(self, binary, jar, **_):
            log["clients"] += 1
            phone = Phone(state)
            phone.close = lambda: log.__setitem__("closed", log["closed"] + 1)
            return phone

        def release_for_grading(self, env):
            log["released"] += 1

        def close(self):
            pass

    import device_guard
    import run_eval

    monkeypatch.setattr(device_guard, "DeviceGuard", Guard)
    monkeypatch.setattr(run_eval, "find_adb", lambda: "adb")
    monkeypatch.setitem(sys.modules, "claude_wrapper", types.SimpleNamespace(ClaudeWrapper=object))
    pkg = sys.modules["android_world"]
    for name, module in (("checkpointer", checkpointer), ("episode_runner", episode_runner), ("suite_utils", suite_utils),
                         ("registry", registry), ("env", env_pkg)):
        monkeypatch.setattr(pkg, name, module, raising=False)
        monkeypatch.setitem(sys.modules, f"android_world.{name}", module)
    monkeypatch.setitem(sys.modules, "android_world.env.env_launcher", env_launcher)
    monkeypatch.setitem(sys.modules, "android_world.agents.m3a", m3a)
    monkeypatch.setattr(sys.modules["android_world.agents"], "m3a", m3a, raising=False)
    monkeypatch.setattr(episode_runner, "run_episode", run_episode)  # restored after run_eval patched it
    return SimpleNamespace(log=log, state=state, out=str(tmp_path / "run"), tasks=tasks)


def run_dry(pipeline, scenario, *extra):
    return dry_run.main(["--scenario", scenario, "--tasks", "SystemWifiTurnOn,SystemWifiTurnOff", "--out", pipeline.out,
                         "--droidpath_binary", "x", "--daemon_jar", "x", *extra])


def episodes(pipeline):
    return [json.loads(line) for line in open(os.path.join(pipeline.out, "episodes.jsonl"), encoding="utf-8")]


def test_mixed_scenario_scripts_pass_and_fail_as_promised(pipeline, capsys):
    assert run_dry(pipeline, "mixed") == 0
    assert "DRY RUN CHECK ok" in capsys.readouterr().out
    got = {e["task_template"]: e["is_successful"] for e in episodes(pipeline)}
    assert got == {"SystemWifiTurnOn": 1.0, "SystemWifiTurnOff": 0.0}  # the "off" script declares done without acting
    assert pipeline.log["clients"] == pipeline.log["closed"] == pipeline.log["released"] == 2  # release before grading, every episode
    meta = json.load(open(os.path.join(pipeline.out, "meta.json"), encoding="utf-8"))
    assert meta["dry_run"] is True and meta["agent"] == "droidpath"
    assert len(os.listdir(os.path.join(pipeline.out, "traces"))) == 2
    trace = json.load(open(os.path.join(pipeline.out, "traces", "episode_001.json"), encoding="utf-8"))
    assert trace["usage"]["input_tokens"] > 0 and trace["usage"]["input_tokens"] % dry_run.FAKE_INPUT_TOKENS == 0


def test_budget_guard_stops_the_run_before_the_next_episode(pipeline, capsys):
    # one wifi episode is 6 fake turns = $0.27, so $0.1 is spent after the first episode
    assert run_dry(pipeline, "budget") == 0
    out = capsys.readouterr().out
    assert "budget reached" in out and "DRY RUN CHECK ok" in out
    assert len(episodes(pipeline)) == 1 and pipeline.log["released"] == 1


def test_outage_stops_after_three_failed_episodes(pipeline, capsys):
    pipeline.tasks.update({f"Extra{i}": make_task(f"Extra{i}", "Turn wifi on.", False, True) for i in range(3)})
    assert dry_run.main(["--scenario", "outage", "--tasks", "SystemWifiTurnOn,Extra0,Extra1,Extra2", "--out", pipeline.out,
                         "--droidpath_binary", "x", "--daemon_jar", "x"]) == 0
    out = capsys.readouterr().out
    assert "three episodes in a row" in out and "DRY RUN CHECK ok" in out
    assert len(episodes(pipeline)) == 2 and pipeline.log["released"] == 3  # the third one raised SystemExit before being recorded


def test_a_run_without_app_snapshots_stops_before_any_model_call(pipeline):
    import run_eval

    pipeline.log["snapshots"] = []
    args = ["--agent", "droidpath", "--model", dry_run.MODEL, "--checkpoint_dir", pipeline.out, "--droidpath_binary", "x"]
    with pytest.raises(SystemExit, match="no app snapshot for: settings"):
        run_eval.main(args, client_factory=lambda: pytest.fail("no client may be made"))
    fake = dry_run.FakeAnthropic()
    assert run_eval.main([*args, "--allow_unprepared_apps"], client_factory=lambda: fake) == 0
    assert json.load(open(os.path.join(pipeline.out, "meta.json"), encoding="utf-8"))["apps_without_snapshot"] == ["settings"]


def test_app_setup_is_tried_again_and_reports_the_last_error(monkeypatch):
    import prepare_apps

    saved, resets, outcomes = [], [], [ValueError("slow start"), None]
    utils = types.ModuleType("android_world.utils")
    utils.app_snapshot = SimpleNamespace(save_snapshot=lambda name, controller: saved.append(name))
    monkeypatch.setitem(sys.modules, "android_world.utils", utils)

    def setup(env):
        outcome = outcomes.pop(0)
        if outcome:
            raise outcome

    app = SimpleNamespace(app_name="vlc", package_name=lambda: "org.videolan.vlc", setup=setup)
    guard = SimpleNamespace(shell=resets.append)
    env = SimpleNamespace(controller=SimpleNamespace(refresh_env=lambda: None))
    assert prepare_apps.prepare(app, env, guard) == "" and saved == ["vlc"] and len(resets) == 2
    outcomes[:] = [ValueError("still broken")] * 3
    assert "still broken" in prepare_apps.prepare(app, env, guard) and saved == ["vlc"]


def test_check_reports_a_broken_promise(pipeline, capsys):
    """A scenario whose expectation is not met must fail loudly, not print ok."""
    pipeline.tasks["SystemWifiTurnOff"] = make_task("SystemWifiTurnOff", "Turn wifi off.", False, False)  # passes without acting
    assert run_dry(pipeline, "mixed") == 1
    assert "SystemWifiTurnOff: expected fail" in capsys.readouterr().out


def test_screen_parser_reads_the_compact_format_and_the_non_breaking_hyphen():
    screen = 'app: x\n965,500 Switch #switch_widget [tap,on]\n540,500 LinearLayout "Wi\u2011Fi | On" [tap]'
    rows = dry_run.parse(screen)
    assert dry_run.find(screen, "Wi-Fi")["y"] == 500 and "on" in dry_run.find(screen, cls="Switch")["flags"] and len(rows) == 2


def test_a_script_that_cannot_find_its_target_gives_up_with_infeasible():
    fake = dry_run.FakeAnthropic()
    first = fake.create(messages=[{"role": "user", "content": [{"type": "text", "text": "Goal: Turn wifi on.\n\nCurrent screen:\napp: x"}]}])
    assert first.content[0].name == "android_launch_app"
    nothing = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "app: x"}]}
    names = []
    for _ in range(40):
        reply = fake.create(messages=[{"role": "user", "content": [{"type": "text", "text": "Goal: Turn wifi on."}]}, nothing]).content[0]
        names.append(reply.name)
        if reply.name == "task_complete":
            assert reply.input == {"status": "infeasible"}
            break
    else:
        pytest.fail(f"never gave up: {names}")
