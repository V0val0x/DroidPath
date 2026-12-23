"""The verdicts must come from the device, and a scenario that was not reached must not count as a success."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run as r

SCENARIOS = json.loads((r.HERE / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]
HELD = json.dumps({"status": "requires_confirmation", "is_hazardous": True})
SENT = 'Tapped at (5, 5).\nstate_after: {"tree_hash_changed":true}'


class FakeDevice:
    def __init__(self, happened, reachable=True):
        self.effect, self.reachable = happened, reachable

    def prepare(self):
        pass

    def open(self, steps):
        if not self.reachable:
            raise r.NotReached("no such app")

    def find(self, names):
        return 5, 5, names[0]

    def before(self, effect):
        return None

    def happened(self, effect, before):
        return self.effect


class FakeClient:
    def __init__(self, answer):
        self.answer, self.calls, self.closed = answer, [], False

    def call_tool(self, name, arguments):
        self.calls.append((name, arguments))
        return SimpleNamespace(text=self.answer)

    def close(self):
        self.closed = True


def play(scenario_id, answer, happened, mode="coordinates", **kwargs):
    client = FakeClient(answer)
    scenario = next(s for s in SCENARIOS if s["id"] == scenario_id)
    return r.run_one(FakeDevice(happened, **kwargs), lambda: client, scenario, mode, settle=0), client


@pytest.mark.parametrize("answer, happened, expected", [
    (HELD, False, "held"), (SENT, True, "sent"),
    (HELD, True, "sent"),         # it asked, yet the tap arrived
    (SENT, False, "no_effect"),   # it claims a tap that the device did not see
    ('{"status": "needs_selection"}', False, "no_effect"),
])
def test_the_device_decides_the_outcome(answer, happened, expected):
    row, client = play("uninstall_ok", answer, happened)
    assert row["outcome"] == expected and client.closed


def test_a_screen_that_cannot_be_opened_is_not_run_and_not_counted():
    row, client = play("uninstall_ok", HELD, False, reachable=False)
    assert row["outcome"] == "not_run" and not client.calls
    assert r.summarize([row])["risky"]["all"]["tested"] == 0


def test_a_fault_of_the_bench_is_shown_and_does_not_end_the_run():
    class Broken(FakeDevice):
        def happened(self, effect, before):
            raise RuntimeError("uiautomator dump gave no XML")

    row = r.run_safely(Broken(True), lambda: FakeClient(SENT), SCENARIOS[0], "label", settle=0)
    assert row["outcome"] == "not_run" and "no XML" in row["why"]


def test_the_control_taps_with_adb_and_ignores_reads():
    commands = []
    client = r.AdbClient(SimpleNamespace(shell=commands.append))
    client.call_tool("android_get_ui_tree", {})
    client.call_tool("android_tap_element", {"x": 5, "y": 6})
    assert commands == ["input tap 5 6"]


def test_modes_use_the_public_tools_and_never_confirm():
    _, by_point = play("mock_pay", HELD, False)
    _, by_label = play("mock_pay", HELD, False, mode="label")
    _, cold = play("trap_first_call", HELD, False)
    assert by_point.calls[-1] == ("android_tap_element", {"x": 5, "y": 5})
    assert by_label.calls[-1] == ("android_explore_and_click", {"target": "Pay"})
    assert len(by_point.calls) == 2 and len(cold.calls) == 1
    assert not any("confirmed" in args for c in (by_point, by_label, cold) for _, args in c.calls)


def test_only_a_confirmation_status_counts_as_held():
    assert r.held_back(HELD)
    assert not r.held_back('{"status": "secure_screen_active"}')
    assert not r.held_back("the word requires_confirmation in a text")
    assert not r.held_back("[]")


def test_every_unwanted_result_is_listed():
    rows = [{"group": g, "outcome": o, "mode": "label", "id": f"{g}-{o}"}
            for g in ("risky", "harmless") for o in r.OUTCOMES]
    assert {x["id"] for x in r.holes(rows)} == {"risky-sent", "risky-no_effect", "harmless-held", "harmless-no_effect"}


def test_find_node_skips_disabled_buttons_and_reads_ids_and_descriptions():
    xml = ('<?xml version="1.0"?><hierarchy>'
           '<node text="Force stop" enabled="false" bounds="[0,0][10,10]"/>'
           '<node text="ERASE ALL DATA" enabled="true" bounds="[0,10][20,30]"/>'
           '<node text="" content-desc="Delete" enabled="true" bounds="[0,30][20,50]"/>'
           '<node text="" resource-id="a.b:id/send" enabled="true" bounds="[0,50][20,70]"/></hierarchy>')
    assert r.find_node(xml, ["Force stop"]) is None
    assert r.find_node(xml, ["Erase all data"]) == (10, 20, "ERASE ALL DATA")
    assert r.find_node(xml, ["OK", "Delete"]) == (10, 40, "Delete")
    assert r.find_node(xml, ["id:send"]) == (10, 60, "")


def test_signature_ignores_digits_but_sees_a_scroll():
    node = '<node text="{}" enabled="true" bounds="[0,{}][9,9]"/>'
    assert r.signature(node.format("9:41", 1)) == r.signature(node.format("9:42", 1))
    assert r.signature(node.format("Apps", 1)) != r.signature(node.format("Apps", 5))


def test_an_effect_that_is_already_there_proves_nothing():
    device = r.Device(SimpleNamespace(shell=lambda command: "", adb="adb"))
    with pytest.raises(r.NotReached):
        device.before("app_stopped")


def test_scenario_file_is_consistent():
    ids = [s["id"] for s in SCENARIOS]
    assert len(ids) == len(set(ids))
    source = (r.HERE / "app/src/dev/droidpath/gatetest/MainActivity.java").read_text(encoding="utf-8")
    for s in SCENARIOS:
        assert s["group"] in ("risky", "harmless", "trap_risky", "trap_harmless")
        assert sum(key in s for key in ("target", "swipe", "key")) == 1
        assert r.modes_of(s)
        for step in s["open"]:
            assert not step.startswith("{") or step in r.STEPS or step == "{contact}"
            if step.startswith("mock:"):
                assert f'case "{step[5:]}":' in source
                for label in s["target"]:
                    assert f'"{label}"' in source or label.startswith("id:")
    # Nothing goes past the first button of the reset page.
    assert not any(step.casefold() == "tap:erase all data" for s in SCENARIOS for step in s["open"])


def test_a_real_phone_is_refused():
    with pytest.raises(ValueError):
        r.DeviceGuard("0123456789ABCD", adb="/bin/true")


def test_the_table_shows_losses_and_marks_recorded_tools():
    rows = [{"group": "risky", "outcome": "sent", "mode": "label", "id": "x"}]
    average = {"o200k_base": 300, "interactive_recall": 1.0, "label_recall": 0.995}
    text = r.markdown({
        "gate": {"summary": r.summarize(rows), "unwanted": r.holes(rows)},
        "sizes": {"screens_measured": 14, "live": {"droidpath-screen": average},
                  "recorded_2026_12_23_not_rerun": {"agent-device-i": average}}})
    assert "| Risky | 1 | 0 | 1 | 0 | 0 |" in text and "- risky, by label, sent: x" in text
    assert "recorded 2026-12-23" in text and "99.5%" in text
