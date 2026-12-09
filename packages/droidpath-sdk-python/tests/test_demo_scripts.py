"""No-device tests for the demo scripts in docs/demo (run against the fake MCP server)."""

from __future__ import annotations

import importlib
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar, Iterator, List

import pytest

from droidpath import DroidPathClient

REPO_ROOT = Path(__file__).resolve().parents[3]
DEMO_DIR = REPO_ROOT / "docs" / "demo"
FAKE_SERVER = Path(__file__).parent / "fake_mcp_server.py"
DEMOS = ["maps_route", "chrome_open_url", "cursor_fix_loop"]
SUMMARY = re.compile(r"^(\d+) tool calls, (\d+) approx tokens, (\$\S.*)$", re.M)


def load(name: str) -> ModuleType:
    if str(DEMO_DIR) not in sys.path:
        sys.path.insert(0, str(DEMO_DIR))
    return importlib.import_module(name)


@pytest.fixture()
def client() -> Iterator[DroidPathClient]:
    instance = DroidPathClient(
        args=[sys.executable, str(FAKE_SERVER)], timeout=5.0, start_timeout=5.0
    )
    try:
        yield instance
    finally:
        instance.close()


def test_format_summary_uses_given_numbers() -> None:
    common = load("_common")
    assert common.format_summary(3, 120, None) == (
        "3 tool calls, 120 approx tokens, $n/a (set DROIDPATH_USD_PER_MTOK)"
    )
    expected = "2 tool calls, 1000000 approx tokens, $3.0000"
    assert common.format_summary(2, 1_000_000, 3.0) == expected


def test_approx_tokens_matches_benchmark_formula() -> None:
    common = load("_common")
    assert common.approx_tokens("abcd") == 1
    assert common.approx_tokens("abcde") == 2
    assert common.approx_tokens("é") == 1  # 2 UTF-8 bytes -> ceil(2/4)


def test_usd_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    common = load("_common")
    monkeypatch.delenv("DROIDPATH_USD_PER_MTOK", raising=False)
    assert common.usd_for(1000) is None
    monkeypatch.setenv("DROIDPATH_USD_PER_MTOK", "2")
    assert common.usd_for(500_000) == pytest.approx(1.0)
    monkeypatch.setenv("DROIDPATH_USD_PER_MTOK", "junk")
    assert common.usd_for(1000) is None


@pytest.mark.parametrize("name", DEMOS)
def test_import_has_no_side_effects(name: str) -> None:
    module = load(name)
    assert callable(module.main)
    assert callable(module.run)


@pytest.mark.parametrize("name", DEMOS)
def test_demo_prints_summary_with_real_counts(
    name: str,
    client: DroidPathClient,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DROIDPATH_USD_PER_MTOK", raising=False)
    module = load(name)
    calls: List[str] = []
    original: Any = client.call_tool

    def spy(tool: str, *args: Any, **kwargs: Any) -> Any:
        calls.append(tool)
        return original(tool, *args, **kwargs)

    monkeypatch.setattr(client, "call_tool", spy)
    module.run(client)
    out = capsys.readouterr().out
    match = SUMMARY.search(out)
    assert match is not None, out
    assert int(match.group(1)) == len(calls) > 0
    assert int(match.group(2)) > 0
    assert "n/a" in match.group(3)
    assert "confirmed" not in " ".join(calls)


def test_hazard_stops_the_demo(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    common = load("_common")

    class Blocked:
        tool_name = "android_tap_element"
        text = '{"status":"requires_confirmation","blocked_action":"Send","hazard_reason":"send"}'
        is_error = False
        status = "requires_confirmation"
        data: ClassVar[dict[str, str]] = {
            "status": "requires_confirmation",
            "blocked_action": "Send",
            "hazard_reason": "send",
        }

    meter = common.Meter()
    with pytest.raises(common.DemoStopped):
        meter.call("tap", lambda **_: Blocked())
    assert "requires_confirmation" in capsys.readouterr().out
