"""License, entitlement, and usage-metering tests."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from droidpath import (
    AgentDecision,
    DroidPathAgent,
    FeatureNotAvailable,
    LicenseError,
    LicenseSigner,
    LicenseVerifier,
    QuotaExceeded,
    RulePlanner,
    ScriptedPlanner,
    ToolResult,
    UsageGuard,
    UsageMeter,
    describe_license,
    free_entitlements,
    load_entitlements,
    tier,
)

SECRET = "test-license-secret-0123456789"


def test_license_round_trip_and_entitlements() -> None:
    key = LicenseSigner(SECRET).issue(license_id="lic-1", tier_name="pro", seats=2, customer="acme")
    license = LicenseVerifier(SECRET).verify(key)
    assert license.license_id == "lic-1"
    assert license.tier == "pro"
    assert license.seats == 2
    entitlements = license.entitlements()
    assert entitlements.tier_name == "pro"
    assert entitlements.has("agent")
    assert entitlements.has("memory")
    assert not entitlements.has("team")
    assert "tier: pro" in describe_license(entitlements)


def test_tampered_or_wrong_secret_is_rejected() -> None:
    key = LicenseSigner(SECRET).issue(license_id="lic-1", tier_name="pro")
    prefix, payload, signature = key.split(".")
    with pytest.raises(LicenseError, match="invalid"):
        LicenseVerifier(SECRET).verify(f"{prefix}.{payload}x.{signature}")
    with pytest.raises(LicenseError, match="invalid"):
        LicenseVerifier("another-secret-0123456789").verify(key)
    with pytest.raises(LicenseError, match="DP1"):
        LicenseVerifier(SECRET).verify("not-a-license")


def test_expired_license_falls_back_to_free() -> None:
    key = LicenseSigner(SECRET).issue(
        license_id="lic-old", tier_name="pro", expires_at="2020-01-01T00:00:00+00:00"
    )
    now = datetime(2026, 12, 7, tzinfo=timezone.utc)
    with pytest.raises(LicenseError, match="expired"):
        LicenseVerifier(SECRET).verify(key, now=now)


def test_load_entitlements_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    assert load_entitlements().tier_name == "free"
    key = LicenseSigner(SECRET).issue(license_id="lic-env", tier_name="team")
    monkeypatch.setenv("DROIDPATH_LICENSE_KEY", key)
    monkeypatch.setenv("DROIDPATH_LICENSE_SECRET", SECRET)
    assert load_entitlements().tier_name == "team"
    monkeypatch.delenv("DROIDPATH_LICENSE_SECRET")
    with pytest.raises(LicenseError, match="DROIDPATH_LICENSE_SECRET"):
        load_entitlements()


def test_unknown_tier_is_rejected() -> None:
    with pytest.raises(LicenseError, match="unknown tier"):
        tier("platinum")


def test_usage_meter_counts_limits_and_resets(tmp_path: Path) -> None:
    meter = UsageMeter(tmp_path / "usage.json", today="2026-12-07")
    assert meter.used("macro_runs") == 0
    assert meter.consume("macro_runs", limit=2) == 1
    assert meter.consume("macro_runs", limit=2) == 2
    with pytest.raises(QuotaExceeded, match="quota exceeded"):
        meter.consume("macro_runs", limit=2)
    meter.reset()
    assert meter.used("macro_runs") == 0

    # A new UTC day starts from zero.
    meter._today_override = "2026-12-08"
    assert meter.used("macro_runs") == 0


def test_usage_guard_checks_feature_and_quota(tmp_path: Path) -> None:
    guard = UsageGuard(free_entitlements(), UsageMeter(tmp_path / "usage.json"))
    guard.require("macros")
    with pytest.raises(FeatureNotAvailable, match="agent"):
        guard.require("agent")
    guard.consume("macro_runs")
    status = guard.status()
    assert status["used"]["macro_runs"] == 1
    assert status["limits"]["macro_runs"] == 20
    assert status["remaining"]["macro_runs"] == 19


def test_macro_run_consumes_quota_and_denies_when_exhausted(tmp_path: Path) -> None:
    from droidpath import Macro, MacroStep, run_macro

    class Caller:
        def __init__(self) -> None:
            self.calls = 0

        def call_tool(self, name: str, arguments: dict[str, object]) -> ToolResult:
            self.calls += 1
            return ToolResult(name, "{}", (), False, 0.0)

    macro = Macro(name="one", steps=(MacroStep("android_graph_stats"),))
    guard = UsageGuard(free_entitlements(), UsageMeter(tmp_path / "usage.json"))
    caller = Caller()
    run = run_macro(caller, macro, usage=guard)
    assert run.success
    assert caller.calls == 1

    guard.meter.reset()
    for _ in range(20):
        guard.consume("macro_runs")
    denied = run_macro(caller, macro, usage=guard)
    assert not denied.success
    assert denied.stopped_reason and "usage denied" in denied.stopped_reason
    assert caller.calls == 1


def test_agent_is_denied_on_free_tier_and_allowed_on_pro(tmp_path: Path) -> None:
    class Caller:
        def call_tool(self, name: str, arguments: dict[str, object]) -> ToolResult:
            text = '{"status": "arrived"}' if name == "android_navigate_to_node" else "{}"
            return ToolResult(name, text, (), False, 0.0)

        def list_tools(self) -> list[object]:
            return []

    planner = ScriptedPlanner([AgentDecision(finish=True, summary="ok")])
    free = DroidPathAgent(
        Caller(),
        planner=planner,
        usage=UsageGuard(free_entitlements(), UsageMeter(tmp_path / "free.json")),
    ).run("anything")
    assert free.outcome == "usage_denied"
    assert "agent" in (free.stopped_reason or "")

    key = LicenseSigner(SECRET).issue(license_id="pro-1", tier_name="pro")
    pro_entitlements = LicenseVerifier(SECRET).verify(key).entitlements()
    pro = DroidPathAgent(
        Caller(),
        planner=RulePlanner(),
        usage=UsageGuard(pro_entitlements, UsageMeter(tmp_path / "pro.json")),
    ).run("open Display")
    assert pro.success
    assert pro.outcome == "success"
