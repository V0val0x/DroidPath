"""Automated tests for DroidPath framework integration examples."""

from __future__ import annotations

import importlib.util
import inspect
import json
import sys
import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

INTEGRATIONS_DIR = Path(__file__).resolve().parent
REPO_ROOT = INTEGRATIONS_DIR.parents[1]
FAKE_MCP_SERVER = (
    REPO_ROOT / "packages" / "droidpath-sdk-python" / "tests" / "fake_mcp_server.py"
)


def _load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, INTEGRATIONS_DIR / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


langchain_ex = _load_module("dp_langchain_ex", "langchain_tool_example.py")
openai_ex = _load_module("dp_openai_ex", "openai_agents_example.py")
crewai_ex = _load_module("dp_crewai_ex", "crewai_tool_example.py")


@dataclass
class _StubResult:
    status: str = "ok"
    data: Any = None
    text: str = ""
    nodes: list[dict[str, Any]] | None = None
    is_error: bool = False


@dataclass
class _StubSetting:
    key: str
    value: str
    on: bool | None
    device: str = "emulator-5554"


class _StubClient:
    """In-memory stand-in for DroidPathClient covering happy and safety paths."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.next_status = "ok"
        self.next_data: Any = {"ok": True}

    def navigate_to_node(self, target: str, *, auto_explore: bool = True) -> _StubResult:
        self.calls.append(("navigate_to_node", {"target": target, "auto_explore": auto_explore}))
        return _StubResult(status=self.next_status, data=self.next_data, text=f"nav:{target}")

    def explore_and_click(self, target: str) -> _StubResult:
        self.calls.append(("explore_and_click", {"target": target}))
        return _StubResult(status=self.next_status, data=self.next_data, text=f"click:{target}")

    def get_ui_tree(self) -> _StubResult:
        self.calls.append(("get_ui_tree", {}))
        return _StubResult(
            status=self.next_status,
            data=self.next_data,
            nodes=[{"text": "Settings"}],
            text="Settings",
        )

    def get_setting(self, key: str) -> _StubSetting:
        self.calls.append(("get_setting", {"key": key}))
        return _StubSetting(key=key, value="0", on=False)

    def call_tool(self, name: str, arguments: dict[str, Any]) -> _StubResult:
        self.calls.append((name, arguments))
        return _StubResult(status=self.next_status, data=self.next_data, text=f"called:{name}")


def test_mcp_json_configs_are_valid():
    for filename in ("opencode-cline-mcp.json", "gemini_cli_mcp.json"):
        data = json.loads((INTEGRATIONS_DIR / filename).read_text(encoding="utf-8"))
        assert "mcpServers" in data
        server = data["mcpServers"]["droidpath"]
        assert server["command"] == "npx"
        assert server["args"] == ["-y", "droidpath", "mcp"]


def test_langchain_tools_happy_and_safety_paths():
    client = _StubClient()
    tools = {t["name"]: t["func"] for t in langchain_ex.make_droidpath_tools(client)}
    assert set(tools) == {
        "android_navigate_to_node",
        "android_explore_and_click",
        "android_get_ui_tree",
        "android_get_setting",
    }

    nav = tools["android_navigate_to_node"]("Battery", auto_explore=False)
    assert nav["status"] == "ok"
    assert client.calls[-1] == ("navigate_to_node", {"target": "Battery", "auto_explore": False})

    setting = tools["android_get_setting"]("wifi_on")
    assert setting == {
        "status": "ok",
        "key": "wifi_on",
        "value": "0",
        "on": False,
        "device": "emulator-5554",
    }

    client.next_status = "requires_confirmation"
    client.next_data = {
        "blocked_action": "Pay $500",
        "hazard_reason": "Payment action requires human approval",
    }
    gated = tools["android_explore_and_click"]("Pay $500")
    assert gated["requires_human_approval"] is True
    assert gated["blocked_action"] == "Pay $500"
    assert gated["hazard_reason"] == "Payment action requires human approval"

    client.next_status = "secure_screen_active"
    client.next_data = {"code": "SECURE_SCREEN_ACTIVE"}
    paused = tools["android_get_ui_tree"]()
    assert paused["privacy_pause"] is True


def test_langchain_rejects_empty_inputs():
    client = _StubClient()
    tools = {t["name"]: t["func"] for t in langchain_ex.make_droidpath_tools(client)}
    with pytest.raises(ValueError, match="target"):
        tools["android_navigate_to_node"]("   ")
    with pytest.raises(ValueError, match="target"):
        tools["android_explore_and_click"]("")
    with pytest.raises(ValueError, match="key"):
        tools["android_get_setting"]("")


def test_openai_schema_loading_has_all_18_tools():
    tools = openai_ex.load_openai_tools()
    names = [t["function"]["name"] for t in tools]
    assert len(names) == 18
    assert "android_navigate_to_node" in names
    assert "android_get_setting" in names
    assert "android_batch_actions" in names
    assert "android_run_skill" in names


def test_openai_dispatcher_blocks_model_injected_confirmed():
    client = _StubClient()

    for bad_confirmed in (True, 1, "true", "TRUE", "1", "yes"):
        blocked = openai_ex.dispatch_tool_call(
            client,
            "android_explore_and_click",
            json.dumps({"target": "Confirm Payment", "confirmed": bad_confirmed}),
        )
        assert blocked["status"] == "requires_confirmation"
        assert blocked["requires_human_approval"] is True
        assert client.calls == []  # Must NOT reach the device without allow_confirmed=True

    # Explicit false should pass through normally
    non_confirmed = openai_ex.dispatch_tool_call(
        client,
        "android_explore_and_click",
        json.dumps({"target": "Battery", "confirmed": False}),
    )
    assert non_confirmed["status"] == "ok"
    assert len(client.calls) == 1

    # Server-returned requires_confirmation surfaces blocked_action & hazard_reason
    client.next_status = "requires_confirmation"
    client.next_data = {
        "blocked_action": "Pay $500",
        "hazard_reason": "Payment requires confirmation",
    }
    server_gated = openai_ex.dispatch_tool_call(
        client,
        "android_explore_and_click",
        json.dumps({"target": "Pay $500"}),
    )
    assert server_gated["requires_human_approval"] is True
    assert server_gated["blocked_action"] == "Pay $500"
    assert server_gated["hazard_reason"] == "Payment requires confirmation"

    client.next_status = "ok"
    client.next_data = {"ok": True}
    allowed = openai_ex.dispatch_tool_call(
        client,
        "android_explore_and_click",
        json.dumps({"target": "Confirm Payment", "confirmed": True}),
        allow_confirmed=True,
    )
    assert allowed["status"] == "ok"
    assert len(client.calls) == 3


def test_openai_dispatcher_handles_bad_inputs_and_secure_screen():
    client = _StubClient()

    assert openai_ex.dispatch_tool_call(client, "", "{}")["status"] == "error"
    assert openai_ex.dispatch_tool_call(client, "android_get_ui_tree", "{bad")["status"] == "error"
    assert openai_ex.dispatch_tool_call(client, "android_get_ui_tree", "[1,2]")["status"] == "error"

    client.next_status = "secure_screen_active"
    out = openai_ex.dispatch_tool_call(client, "android_get_ui_tree", "{}")
    assert out["status"] == "secure_screen_active"
    assert out["privacy_pause"] is True


def test_crewai_toolset_happy_safety_and_validation():
    client = _StubClient()
    toolset = crewai_ex.CrewAIDroidPathToolset(client)

    nav = json.loads(toolset.navigate_to_node("Display"))
    assert nav["status"] == "ok"

    setting = json.loads(toolset.get_setting("bluetooth_on"))
    assert setting["key"] == "bluetooth_on"
    assert setting["on"] is False

    client.next_status = "requires_confirmation"
    client.next_data = {
        "blocked_action": "Delete account",
        "hazard_reason": "Irreversible deletion",
    }
    gated = json.loads(toolset.explore_and_click("Delete account"))
    assert gated["status"] == "requires_confirmation"
    assert gated["requires_human_approval"] is True
    assert gated["blocked_action"] == "Delete account"
    assert gated["hazard_reason"] == "Irreversible deletion"
    assert "STOP IMMEDIATELY" in gated["instruction"]

    client.next_status = "secure_screen_active"
    paused = json.loads(toolset.get_ui_tree())
    assert paused["status"] == "secure_screen_active"
    assert paused["privacy_pause"] is True
    assert "STOP IMMEDIATELY" in paused["instruction"]

    with pytest.raises(ValueError, match="target"):
        toolset.navigate_to_node("")
    with pytest.raises(ValueError, match="target"):
        toolset.explore_and_click("   ")
    with pytest.raises(ValueError, match="key"):
        toolset.get_setting("")


def test_live_stdio_roundtrip_with_fake_mcp_server():
    """End-to-end check against the SDK's fake MCP stdio server."""
    from droidpath import DroidPathClient

    assert FAKE_MCP_SERVER.is_file(), f"Missing {FAKE_MCP_SERVER}"
    with DroidPathClient(
        args=[sys.executable, str(FAKE_MCP_SERVER)],
        timeout=5.0,
        start_timeout=5.0,
    ) as client:
        # OpenAI dynamic schema discovery + dispatch
        openai_tools = openai_ex.load_openai_tools(client)
        assert len(openai_tools) == 18
        res = openai_ex.dispatch_tool_call(
            client, "android_get_setting", json.dumps({"key": "bluetooth_on"})
        )
        assert res["status"] == "ok"
        assert res["data"]["key"] == "bluetooth_on"

        # LangChain plain tool wrapper
        lc_tools = {t["name"]: t["func"] for t in langchain_ex.make_droidpath_tools(client)}
        lc_setting = lc_tools["android_get_setting"]("screen_brightness")
        assert lc_setting["value"] == "102"
        lc_tree = lc_tools["android_get_ui_tree"]()
        assert lc_tree["nodes"] == [{"text": "Settings", "resource_id": "mock:id/title"}]

        # CrewAI toolset
        crew_ts = crewai_ex.CrewAIDroidPathToolset(client)
        crew_nav = json.loads(crew_ts.navigate_to_node("Battery"))
        assert crew_nav["status"] == "ok"
        assert crew_nav["data"]["echo"]["target"] == "Battery"


def test_make_langchain_structured_tools_when_installed():
    pytest.importorskip("langchain_core")
    client = _StubClient()
    lc_tools = {t.name: t for t in langchain_ex.make_langchain_tools(client)}
    assert set(lc_tools) == {
        "android_navigate_to_node",
        "android_explore_and_click",
        "android_get_ui_tree",
        "android_get_setting",
    }
    # Verify JSON schemas preserve explicit parameter types (not untyped lambdas).
    nav_schema = lc_tools["android_navigate_to_node"].args_schema.model_json_schema()
    assert nav_schema["properties"]["target"]["type"] == "string"
    assert nav_schema["properties"]["auto_explore"]["type"] == "boolean"
    setting_schema = lc_tools["android_get_setting"].args_schema.model_json_schema()
    assert setting_schema["properties"]["key"]["type"] == "string"

    res = lc_tools["android_get_setting"].invoke({"key": "wifi_on"})
    assert res["status"] == "ok"
    assert res["key"] == "wifi_on"
    nav = lc_tools["android_navigate_to_node"].invoke({"target": "Display", "auto_explore": True})
    assert nav["status"] == "ok"


def test_openai_agents_sdk_and_crewai_decorators_with_stubs(monkeypatch: pytest.MonkeyPatch):
    """Exercise make_openai_agents_sdk_tools and make_crewai_tools without external installs."""
    agents_mod = types.ModuleType("agents")
    agents_mod.function_tool = lambda fn: fn  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "agents", agents_mod)

    crewai_pkg = types.ModuleType("crewai")
    crewai_tools_mod = types.ModuleType("crewai.tools")

    def _fake_tool(tool_name: str):
        def _decorator(fn):
            fn._crewai_tool_name = tool_name
            return fn

        return _decorator

    crewai_tools_mod.tool = _fake_tool  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "crewai", crewai_pkg)
    monkeypatch.setitem(sys.modules, "crewai.tools", crewai_tools_mod)

    client = _StubClient()
    oai_tools = {fn.__name__: fn for fn in openai_ex.make_openai_agents_sdk_tools(client)}
    assert set(oai_tools) == {
        "android_navigate_to_node",
        "android_explore_and_click",
        "android_get_ui_tree",
        "android_get_setting",
    }
    for fn in oai_tools.values():
        assert fn.__doc__ and fn.__doc__.strip()
    assert inspect.signature(oai_tools["android_navigate_to_node"]).parameters["target"].annotation
    assert oai_tools["android_navigate_to_node"]("Battery")["status"] == "ok"
    with pytest.raises(ValueError, match="target"):
        oai_tools["android_navigate_to_node"]("   ")
    with pytest.raises(ValueError, match="target"):
        oai_tools["android_explore_and_click"]("")
    with pytest.raises(ValueError, match="key"):
        oai_tools["android_get_setting"]("")

    crew_tools = {fn._crewai_tool_name: fn for fn in crewai_ex.make_crewai_tools(client)}
    assert set(crew_tools) == {
        "android_navigate_to_node",
        "android_explore_and_click",
        "android_get_ui_tree",
        "android_get_setting",
    }
    for fn in crew_tools.values():
        assert fn.__doc__ and fn.__doc__.strip()
    assert json.loads(crew_tools["android_get_setting"]("wifi_on"))["key"] == "wifi_on"
    with pytest.raises(ValueError, match="target"):
        crew_tools["android_explore_and_click"]("")
