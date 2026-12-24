"""Recipe repair with a fake local model: what it may change, and when nothing happens."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

import pytest

from droidpath import (
    LocalModel,
    ModelRepair,
    Recipe,
    RecipeError,
    RecipeResult,
    ToolInfo,
    ToolResult,
    cli,
    run_recipe,
)

HOME = (
    'app: com.set\n540,200 TextView "Einstellungen"\n'
    '540,885 LinearLayout "Netzwerk | WLAN, SIM" [tap]\n'
    '540,1116 LinearLayout "Akku" [tap]\n540,1300 LinearLayout "Leer" [tap,disabled]'
)
ENGLISH_HOME = HOME.replace("Netzwerk", "Network")


def page(state: str) -> str:
    return (
        'app: com.set\n540,300 TextView "Drahtlos"\n'
        f'540,889 LinearLayout "WLAN" [tap]\n965,889 Switch #switch_widget [{state}]\n'
        '540,1293 LinearLayout "Flugmodus" [tap]\n965,1293 Switch #switch_widget [off]'
    )


def recipe(check: str = "Drahtlos", second: str = "Wi-Fi") -> Recipe:
    def anchor(step: int, class_name: str, **fields: Any) -> Dict[str, Any]:
        return {"step": step, "class_name": class_name, **fields}

    tap = {"tool": "android_tap_element", "arguments": {"x": 1, "y": 1}}
    launch = {"tool": "android_launch_app", "arguments": {"package": "com.set"}}
    return Recipe.from_dict(
        {
            "recipe_schema_version": 1,
            "name": "wifi",
            "goal": "Turn Wi-Fi off",
            "postconditions": [
                {"kind": "label_present", "value": check},
                {"kind": "element_state", "value": "WLAN=off"},
            ],
            "anchors": [
                anchor(1, "LinearLayout", label="Network"),
                anchor(2, "Switch", resource_id="switch_widget", row=second, state="on"),
            ],
            "macro": {"schema_version": 1, "name": "wifi", "steps": [launch, tap, tap]},
        }
    )


class Phone:
    """Shows HOME, then the page, then the page with the switch off. ``stops`` gates a tap."""

    def __init__(self, stops: Optional[Dict[int, str]] = None, home: str = HOME) -> None:
        self.screens = [home, page("on"), page("off")]
        self.screen = "app: launcher"
        self.stops = stops or {}
        self.actions: List[Tuple[str, Dict[str, Any]]] = []

    def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> ToolResult:
        text = self.screen
        if name != "android_get_ui_tree":
            status = self.stops.get(len(self.actions))
            self.actions.append((name, dict(arguments or {})))
            if status:
                text = json.dumps({"status": status})
            elif self.screens:
                self.screen = self.screens.pop(0)
                text = f"ok\nscreen:\n{self.screen}"
        return ToolResult(name, text, ({"type": "text", "text": text},), False, 0.0)


class FakeModel:
    """A tiny OpenAI-compatible server that sends the given replies in turn."""

    def __init__(self) -> None:
        self.replies: List[Any] = []
        self.requests: List[Dict[str, Any]] = []
        self.http_status = 200
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                fake.requests.append({"path": self.path, **json.loads(body)})
                reply = fake.replies.pop(0) if fake.replies else ""
                content = reply if isinstance(reply, str) else json.dumps(reply)
                data = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
                self.send_response(fake.http_status)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Location", "http://127.0.0.1:1/v1/elsewhere")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format: str, *args: Any) -> None:
                return None

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def question(self, number: int = 0) -> str:
        return str(self.requests[number]["messages"][-1]["content"])


@pytest.fixture
def model() -> Iterator[FakeModel]:
    fake = FakeModel()
    yield fake
    fake.close()


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [0.0]

    def sleep(seconds: float) -> None:
        now[0] += seconds

    monkeypatch.setattr("droidpath.recipes.time.sleep", sleep)
    monkeypatch.setattr("droidpath.recipes._now", lambda: now[0])


def run(
    model: FakeModel, phone: Phone, wanted: Optional[Recipe] = None
) -> Tuple[RecipeResult, ModelRepair]:
    repair = ModelRepair(LocalModel("tiny", model.url, timeout=5))
    return run_recipe(phone, wanted or recipe(), repair=repair), repair


NETWORK = {"id": 1, "label": "Netzwerk"}
SWITCH = {"id": 1, "label": "WLAN"}


def test_good_proposals_are_tapped_and_the_checks_still_decide(model: FakeModel) -> None:
    model.replies = [NETWORK, SWITCH]
    phone = Phone()
    result, repair = run(model, phone)
    assert result.success and result.verified and result.repaired_steps == (1, 2)
    assert [(a["x"], a["y"]) for name, a in phone.actions if name == "android_tap_element"] == [
        (540, 885),
        (965, 889),
    ]
    assert [attempt["outcome"] for attempt in repair.attempts] == ["proposed", "proposed"]
    fixed = result.repaired_recipe
    assert fixed is not None and fixed.anchors[1].label == "Netzwerk"
    assert (fixed.anchors[2].row, fixed.anchors[2].state) == ("WLAN", "on")
    assert fixed.postconditions == recipe().postconditions
    assert all("confirmed" not in arguments for _, arguments in phone.actions)


def test_the_model_sees_the_screen_and_only_elements_of_the_same_kind(model: FakeModel) -> None:
    model.replies = [NETWORK, SWITCH]
    run(model, Phone())
    request = model.requests[0]
    assert (request["path"], request["model"]) == ("/v1/chat/completions", "tiny")
    first, second = model.question(0), model.question(1)
    assert 'used the button or row "Network"' in first and "Turn Wi-Fi off" in first
    assert '1: "Netzwerk" (LinearLayout, WLAN, SIM)' in first and '2: "Akku"' in first
    assert 'text: "Leer"' in first  # disabled, so it has no number
    assert '1: "WLAN" (Switch' in second and '2: "Flugmodus" (Switch' in second
    assert "3:" not in second and 'text: "WLAN"' in second


@pytest.mark.parametrize(
    "reply",
    [
        {"id": 9, "label": "Netzwerk"},
        {"id": 1, "label": "Network & internet"},
        {"id": 1},
        {"id": True, "label": "Netzwerk"},
        {"label": "Netzwerk"},
        ["Netzwerk"],
        "tap Netzwerk",
        "",
    ],
)
def test_an_answer_that_is_not_on_the_screen_is_rejected(model: FakeModel, reply: Any) -> None:
    model.replies = [reply]
    phone = Phone()
    result, repair = run(model, phone)
    assert not result.success and not result.halted and result.failed_step == 1
    assert "'Network' is not on screen" in (result.stopped_reason or "")
    assert repair.attempts[0]["outcome"] == "rejected" and len(model.requests) == 1
    assert [name for name, _ in phone.actions] == ["android_launch_app"]
    assert result.repaired_steps == () and result.repaired_recipe is None


def test_the_model_may_say_that_nothing_matches(model: FakeModel) -> None:
    model.replies = [{"id": None, "label": None}]
    result, repair = run(model, Phone())
    assert not result.success and repair.attempts[0]["outcome"] == "no_match"


@pytest.mark.parametrize("status", ["requires_confirmation", "secure_screen_active"])
def test_a_gated_step_stops_and_the_model_is_not_asked(model: FakeModel, status: str) -> None:
    phone = Phone({1: status}, home=ENGLISH_HOME)
    result, _ = run(model, phone)
    assert result.halted and not result.success and result.failed_step == 1
    assert model.requests == [] and len(phone.actions) == 2


@pytest.mark.parametrize("status", ["requires_confirmation", "secure_screen_active"])
def test_a_repaired_step_meets_the_same_gate(model: FakeModel, status: str) -> None:
    model.replies = [NETWORK, SWITCH]
    phone = Phone({1: status})
    result, _ = run(model, phone)
    assert result.halted and not result.success and result.repaired_recipe is None
    assert status in (result.stopped_reason or "")
    assert len(model.requests) == 1 and len(phone.actions) == 2


def test_a_protected_screen_is_never_shown_to_the_model(model: FakeModel) -> None:
    phone = Phone(home="secure_screen_active: hidden")
    result, _ = run(model, phone)
    assert result.halted and model.requests == []


def test_an_unreachable_model_fails_the_run_as_before(model: FakeModel) -> None:
    plain = run_recipe(Phone(), recipe())
    model.close()
    try:
        result, repair = run(model, Phone())
    finally:
        model.__init__()  # type: ignore[misc]  # the fixture closes it again
    assert not result.success and not result.halted
    assert (result.stopped_reason, result.failed_step, result.hint) == (
        plain.stopped_reason,
        plain.failed_step,
        plain.hint,
    )
    assert repair.attempts[0]["outcome"] == "unavailable"
    assert "no answer from tiny" in result.notes[0]


@pytest.mark.parametrize("status", [404, 307])
def test_a_refusal_or_a_redirect_is_not_an_answer(model: FakeModel, status: int) -> None:
    model.http_status, model.replies = status, [NETWORK]
    result, repair = run(model, Phone())
    assert not result.success and repair.attempts[0]["outcome"] == "unavailable"
    assert len(model.requests) == 1 and f"HTTP {status}" in result.notes[0]


def test_a_failed_check_after_a_repair_fails_the_run(model: FakeModel) -> None:
    model.replies = [NETWORK, SWITCH]
    result, _ = run(model, Phone(), recipe(check="Wireless"))
    assert not result.success and result.repaired_steps == (1, 2)
    assert "postcondition failed: label_present 'Wireless'" in (result.stopped_reason or "")
    assert result.repaired_recipe is None


def test_a_wrong_but_visible_element_fails_the_run(model: FakeModel) -> None:
    model.replies = [NETWORK, {"id": 2, "label": "Flugmodus"}]
    phone = Phone()
    phone.screens[2] = page("on").replace("[off]", "[on]")
    result, _ = run(model, phone)
    assert not result.success and result.repaired_recipe is None


def test_target_step_becomes_a_tap_on_the_chosen_element(model: FakeModel) -> None:
    payload = recipe(second="WLAN").to_dict()
    payload["anchors"] = payload["anchors"][1:]
    payload["macro"]["steps"][1] = {
        "tool": "android_explore_and_click",
        "arguments": {"target": "Network"},
    }
    model.replies = [NETWORK]

    class Exploring(Phone):
        def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> ToolResult:
            if name == "android_explore_and_click":
                self.actions.append((name, dict(arguments or {})))
                text = json.dumps({"status": "needs_selection", "candidates": []})
                return ToolResult(name, text, ({"type": "text", "text": text},), False, 0.0)
            return super().call_tool(name, arguments)

    result, _ = run(model, Exploring(), Recipe.from_dict(payload))
    assert result.success and result.repaired_recipe is not None
    step = result.repaired_recipe.macro.steps[1]
    assert (step.tool, step.arguments) == ("android_tap_element", {"x": 540, "y": 885})


def test_no_repair_without_a_check_or_with_a_model_elsewhere() -> None:
    unverified = recipe().with_postconditions(())
    with pytest.raises(RecipeError, match="postcondition"):
        run_recipe(
            Phone(), unverified, allow_unverified=True, repair=ModelRepair(LocalModel("tiny"))
        )
    for url in ("http://example.com/v1", "https://api.example.com", "http://10.0.0.5:1/v1", "x"):
        with pytest.raises(RecipeError, match="this computer"):
            LocalModel("tiny", url)


Command = Callable[..., int]


@pytest.fixture
def command(monkeypatch: pytest.MonkeyPatch, model: FakeModel, tmp_path: Path) -> Command:
    class Session(Phone):
        def __init__(self, **options: Any) -> None:
            super().__init__()

        def list_tools(self) -> List[ToolInfo]:
            return [ToolInfo("android_get_ui_tree", "", {"properties": {"format": {}}})]

        def __enter__(self) -> Session:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    monkeypatch.setattr(cli, "DroidPathClient", Session)

    def call(*extra: str) -> int:
        path = str(tmp_path / "wifi.json")
        options = ["--serial", "emulator-5554", "--repair-url", model.url]
        return cli.main(["run-recipe", path, *options, *extra])

    return call


def test_cli_writes_a_proposal_and_leaves_the_recipe_alone(
    command: Command, model: FakeModel, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = recipe().save(tmp_path / "wifi.json")
    before = source.read_bytes()
    assert command() == 1 and model.requests == []  # off by default
    capsys.readouterr()
    model.replies = [NETWORK, SWITCH]
    assert command("--repair-with", "tiny") == 0
    shown = capsys.readouterr().out
    assert "REVIEW NEEDED" in shown and "wifi.proposed.json" in shown
    assert source.read_bytes() == before
    proposed = tmp_path / "wifi.proposed.json"
    saved = Recipe.load(proposed)
    note = saved.metadata["repaired_by"]
    assert (note["model"], note["reviewed"], len(note["date"])) == ("tiny", False, 10)
    assert note["steps"][0] == {
        "step": 1,
        "was": "LinearLayout 'Network'",
        "now": "LinearLayout 'Netzwerk'",
    }
    assert "not reviewed" in saved.macro.steps[1].note and not saved.macro.steps[0].note
    assert run_recipe(Phone(), saved).success  # the proposal runs without a model

    first = proposed.read_bytes()
    model.replies = [NETWORK, SWITCH]
    assert command("--repair-with", "tiny", "--json") == 0
    out = capsys.readouterr()
    payload = json.loads(out.out)
    assert payload["proposal"].endswith("wifi.proposed-2.json") and "REVIEW" in out.err
    assert proposed.read_bytes() == first


def test_cli_writes_nothing_when_the_run_fails(
    command: Command, model: FakeModel, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    recipe(check="Wireless").save(tmp_path / "wifi.json")
    model.replies = [NETWORK, SWITCH]
    assert command("--repair-with", "tiny") == 1
    assert "REVIEW" not in capsys.readouterr().out
    assert [path.name for path in tmp_path.iterdir()] == ["wifi.json"]


def test_typed_values_do_not_end_up_in_the_proposal(model: FakeModel) -> None:
    payload = recipe().to_dict()
    payload["macro"]["parameters"] = [{"name": "who"}]
    payload["anchors"][0]["label"] = "Call ${who}"
    model.replies = [{"id": 1, "label": "Anruf Ada Miller"}, SWITCH]
    phone = Phone(home=HOME.replace("Netzwerk", "Anruf Ada Miller"))
    repair = ModelRepair(LocalModel("tiny", model.url))
    result = run_recipe(phone, Recipe.from_dict(payload), {"who": "Ada Miller"}, repair=repair)
    assert result.success and result.repaired_recipe is not None
    assert result.repaired_recipe.anchors[1].label == "Anruf ${who}"


def test_a_field_that_this_run_has_filled_cannot_be_chosen(model: FakeModel) -> None:
    payload = recipe().to_dict()
    payload["macro"]["parameters"] = [{"name": "first"}, {"name": "phone"}]
    payload["anchors"][0] = {"step": 1, "class_name": "EditText", "label": "Phone"}
    fields = ["Ada", "+1 555-010-0002", "Firma"]
    lines = [f'540,{900 + 200 * n} EditText "{name}" [edit]' for n, name in enumerate(fields)]
    model.replies = [{"id": None}]
    values = {"first": "Ada", "phone": "+15550100002"}
    repair = ModelRepair(LocalModel("tiny", model.url))
    phone = Phone(home="\n".join(["app: com.set", *lines]))
    run_recipe(phone, Recipe.from_dict(payload), values, repair=repair)
    assert '1: "Firma"' in model.question() and repair.attempts[0]["choices"] == 1
    assert 'text: "Ada"' in model.question()
