"""``record``: step commands, stops for a person, and the choice of device."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, ClassVar, Dict, List, Optional

import pytest

from droidpath import (
    DroidPathClient,
    DroidPathConfigurationError,
    Recipe,
    ToolInfo,
    ToolResult,
    cli,
)
from droidpath.record import NeedsPerson, Recorder, StepError, record_steps

from .test_verified_recipes import HOME, recipe_server_tool, tapped, wifi_page


class Server:
    """A client double that also writes the trace file the real server would write."""

    answers: ClassVar[List[Any]] = []
    devices: ClassVar[List[str]] = ["emulator-5554"]
    tools: ClassVar[List[ToolInfo]] = [recipe_server_tool()]
    calls: ClassVar[List[tuple[str, Dict[str, Any]]]] = []
    deployed: ClassVar[List[str]] = []
    server_info = None

    def __init__(self, **options: Any) -> None:
        self.screen = "app: launcher"
        trace = options.get("trace_dir")
        self.trace: Optional[Path] = Path(trace) / "trace-1.jsonl" if trace else None

    def __enter__(self) -> Server:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def list_tools(self) -> List[ToolInfo]:
        return self.tools

    def deploy(self, serial: str) -> None:
        self.deployed.append(serial)

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> ToolResult:
        type(self).calls.append((name, dict(arguments)))
        if name == "android_list_devices":
            text = json.dumps([{"serial": serial} for serial in self.devices])
        elif name == "android_get_ui_tree":
            text = self.screen
        else:
            answer = self.answers.pop(0)
            if isinstance(answer, str):
                self.screen, text = answer, tapped(answer)
            else:
                text = json.dumps(answer)
        shown = dict(arguments)
        if name == "android_type_text":
            shown["text"] = "***"
        if self.trace is not None:
            self.trace.parent.mkdir(parents=True, exist_ok=True)
            entry = {
                "seq": len(self.calls),
                "tool": name,
                "arguments": shown,
                "is_error": False,
                "result_preview": "ok" if name == "android_type_text" else text,
            }
            with self.trace.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry) + "\n")
        return ToolResult(name, text, ({"type": "text", "text": text},), False, 0.0)


@pytest.fixture(autouse=True)
def server(monkeypatch: pytest.MonkeyPatch) -> type[Server]:
    for name in ("ANDROID_SERIAL", "DROIDPATH_DAEMON_PORT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(Server, "answers", [])
    monkeypatch.setattr(Server, "devices", ["emulator-5554"])
    monkeypatch.setattr(Server, "tools", [recipe_server_tool()])
    monkeypatch.setattr(Server, "calls", [])
    monkeypatch.setattr(Server, "deployed", [])
    monkeypatch.setattr(cli, "DroidPathClient", Server)
    return Server


def actions(server: type[Server]) -> List[tuple[str, Dict[str, Any]]]:
    reads = ("android_get_ui_tree", "android_list_devices")
    return [call for call in server.calls if call[0] not in reads]


def record(out: Path, *steps: str, extra: Optional[List[str]] = None) -> int:
    do = [part for step in steps for part in ("--do", step)]
    return cli.main(["record", str(out), "--goal", "g", *do, *(extra or [])])


def test_records_a_switch_as_an_element_with_a_state(
    tmp_path: Path, server: type[Server], capsys: pytest.CaptureFixture[str]
) -> None:
    server.answers = [HOME, wifi_page("on"), wifi_page("off")]
    out = tmp_path / "wifi.json"
    assert record(out, "launch com.set", "tap Network", "tap Wi-Fi") == 0
    recipe = Recipe.load(out)
    assert [step.tool for step in recipe.macro.steps] == [
        "android_launch_app",
        "android_explore_and_click",
        "android_tap_element",
    ]
    assert recipe.macro.steps[0].arguments["first_page"] is True
    assert (recipe.anchors[2].row, recipe.anchors[2].state) == ("Wi-Fi", "on")
    assert recipe.postconditions[0].value == "Wi-Fi=off"
    assert "confirmed" not in out.read_text(encoding="utf-8")
    assert all(args["device_serial"] == "emulator-5554" for _, args in actions(server))
    assert "run-recipe" in capsys.readouterr().out
    assert record(out, "launch com.set") == 1  # never overwrites without --force
    assert len(actions(server)) == 3


@pytest.mark.parametrize("status", ["requires_confirmation", "secure_screen_active"])
def test_a_gated_step_ends_the_recording(
    tmp_path: Path, server: type[Server], status: str, capsys: pytest.CaptureFixture[str]
) -> None:
    server.answers = [HOME, {"status": status, "hazard_reason": "Pay"}, HOME]
    out = tmp_path / "pay.json"
    assert record(out, "launch com.set", "tap Pay", "key HOME") == cli.EXIT_NEEDS_PERSON
    assert not out.exists() and len(actions(server)) == 2
    assert all("confirmed" not in args for _, args in server.calls)
    assert status in capsys.readouterr().err


def test_a_gated_step_ends_the_prompt_too(server: type[Server]) -> None:
    server.answers = [{"status": "requires_confirmation"}, HOME]
    recorder = Recorder(Server(), say=lambda text: None)
    lines = [("prompt", "tap Pay"), ("prompt", "tap Network")]
    with pytest.raises(NeedsPerson):
        record_steps(recorder, lines, keep_going=True)
    assert len(actions(server)) == 1


def test_first_failed_step_ends_a_script_and_names_it(
    tmp_path: Path, server: type[Server], capsys: pytest.CaptureFixture[str]
) -> None:
    server.answers = [HOME, {"status": "needs_selection", "candidates": [{"label": "Network"}]}]
    out = tmp_path / "x.json"
    assert record(out, "launch com.set", "tap Netwrk", "key BACK") == 1
    assert "step 2: tap Netwrk: no exact match" in (err := capsys.readouterr().err)
    assert "Network" in err and not out.exists() and len(actions(server)) == 2


def test_a_step_that_tapped_nothing_is_not_recorded(
    tmp_path: Path, server: type[Server], capsys: pytest.CaptureFixture[str]
) -> None:
    server.answers = [HOME, {"status": "not_tapped", "message": "Nothing was tapped"}]
    out = tmp_path / "x.json"
    assert record(out, "launch com.set", "tap Delete", "key BACK") == 1
    assert "not_tapped" in capsys.readouterr().err
    assert not out.exists() and len(actions(server)) == 2


def test_typed_text_becomes_a_parameter_and_is_not_shown(
    tmp_path: Path, server: type[Server], capsys: pytest.CaptureFixture[str]
) -> None:
    found = 'app: com.set\n5,5 EditText "Ada" [edit]\n5,50 TextView "Ada" [tap]'
    server.answers = [HOME, found]
    out = tmp_path / "search.json"
    steps = tmp_path / "steps.txt"
    steps.write_text("# find a person\nlaunch com.set\n\ntype who=Ada\ncheck Ada\n", "utf-8")
    assert cli.main(["record", str(out), "--goal", "g", "--steps", str(steps)]) == 0
    saved, shown = out.read_text(encoding="utf-8"), capsys.readouterr().out
    assert "Ada" not in saved and "Ada" not in shown.replace("check Ada", "")
    recipe = Recipe.load(out)
    assert recipe.macro.steps[1].arguments["text"] == "${who}"
    assert recipe.postconditions[0].value == "${who}"
    assert "-p who=VALUE" in shown


def test_bad_steps_send_nothing(server: type[Server]) -> None:
    recorder = Recorder(Server(), say=lambda text: None)
    for line in ("fly away", "tap", "type Ada", "type 1x=y", "open https://a.b/?q=1"):
        with pytest.raises(StepError):
            recorder.run(line)
    assert server.calls == []


def test_check_must_hold_when_it_is_given(server: type[Server]) -> None:
    server.answers = [HOME]
    recorder = Recorder(Server(), say=lambda text: None)
    recorder.run("launch com.set")
    with pytest.raises(StepError, match="On screen: Settings"):
        recorder.run("check Nope")
    assert recorder.checks == []


def test_prompt_goes_on_after_a_mistake_and_quit_saves_nothing(
    tmp_path: Path, server: type[Server], monkeypatch: pytest.MonkeyPatch
) -> None:
    server.answers = [HOME]
    lines = iter(["fly away", "launch com.set", "quit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(lines))
    out = tmp_path / "x.json"
    assert cli.main(["record", str(out), "--goal", "g"]) == 0
    assert len(actions(server)) == 1 and not out.exists()


@pytest.mark.parametrize("command", ["record", "run-recipe"])
def test_several_devices_need_a_choice(
    tmp_path: Path,
    server: type[Server],
    command: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    server.answers = [HOME, wifi_page("on"), wifi_page("off")]
    out = tmp_path / "wifi.json"
    assert record(out, "launch com.set", "tap Network", "tap Wi-Fi") == 0
    server.calls.clear()
    server.devices = ["emulator-5554", "PHONE1"]
    target = tmp_path / "new.json" if command == "record" else out
    options = ["--goal", "g", "--do", "launch com.set"] if command == "record" else []
    assert cli.main([command, str(target), *options, "--deploy"]) == 1
    assert "--serial" in capsys.readouterr().err
    assert actions(server) == [] and server.deployed == []
    monkeypatch.setenv("ANDROID_SERIAL", "PHONE1")
    server.answers = [HOME, wifi_page("on"), wifi_page("off")]
    cli.main([command, str(target), *options, "--deploy"])
    assert server.deployed == ["PHONE1"]
    assert {args["device_serial"] for _, args in actions(server)} == {"PHONE1"}


def test_no_device_and_old_server_are_explained(
    tmp_path: Path, server: type[Server], capsys: pytest.CaptureFixture[str]
) -> None:
    server.devices = []
    assert record(tmp_path / "x.json", "launch com.set") == 1
    assert "droidpath doctor" in capsys.readouterr().err
    server.tools = [ToolInfo("android_get_ui_tree", "", {"properties": {}})]
    assert record(tmp_path / "x.json", "launch com.set") == 1
    assert "too old for recipes" in capsys.readouterr().err
    assert actions(server) == []


def test_client_takes_port_and_trace_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    binary = tmp_path / "droidpath-mcp"
    binary.write_text("", encoding="utf-8")
    monkeypatch.setenv("DROIDPATH_DAEMON_PORT", "27400")
    client = DroidPathClient(str(binary), trace_dir="traces", auto_start=False)
    assert client._build_command()[2:] == ["--daemon-port", "27400", "--trace", "traces"]
    monkeypatch.setenv("DROIDPATH_DAEMON_PORT", "nope")
    with pytest.raises(ValueError, match="DROIDPATH_DAEMON_PORT"):
        DroidPathClient(str(binary), auto_start=False)


def test_binary_is_found_where_the_installers_put_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DROIDPATH_MCP_BIN", raising=False)
    monkeypatch.setenv("DROIDPATH_HOME", str(tmp_path))
    monkeypatch.setattr("droidpath.client.shutil.which", lambda name: None)
    # As if installed in site-packages, with no repository around it.
    monkeypatch.setattr("droidpath.client.__file__", str(tmp_path / "a/b/c/d/e/client.py"))
    monkeypatch.setattr("droidpath.client.Path.home", lambda: tmp_path / "home")
    client = DroidPathClient(auto_start=False)
    with pytest.raises(DroidPathConfigurationError, match="droidpath quickstart"):
        client._resolve_binary()
    monkeypatch.setattr("droidpath.client.sys.platform", "linux")
    binary = tmp_path / "bin" / "droidpath-mcp"
    binary.parent.mkdir()
    binary.write_text("", encoding="utf-8")
    assert client._resolve_binary() == str(binary)
