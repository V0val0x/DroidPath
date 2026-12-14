"""Tests for the headless two-arm runner and reporter."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


runner = _load("headless_run", "run.py")
report = _load("headless_report", "report.py")

META = {
    "agent": "droidpath",
    "model": "test-model",
    "suite_family": "android_world",
    "n_task_combinations": 1,
    "task_random_seed": 30,
    "droidpath_commit": "abc1234",
    "started": "2026-12-14T12:00:00",
}


def episode(
    *,
    successful: float,
    run_time: float,
    input_tokens=None,
    output_tokens=None,
    exception=None,
    template: str = "TaskA",
):
    data = {}
    if input_tokens is not None:
        data["input_tokens"] = input_tokens
    if output_tokens is not None:
        data["output_tokens"] = output_tokens
    return {
        "task_template": template,
        "is_successful": successful,
        "episode_length": 4,
        "run_time": run_time,
        "exception_info": exception,
        "episode_data": data,
    }


def write_run(root: Path, meta: dict, episodes: list) -> Path:
    root.mkdir(parents=True)
    (root / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    for index, payload in enumerate(episodes):
        (root / f"episode_{index:03d}.json").write_text(json.dumps(payload), encoding="utf-8")
    return root


def build_arms(tmp_path: Path) -> tuple:
    droidpath = write_run(
        tmp_path / "droidpath",
        META,
        [
            episode(successful=1.0, run_time=60.0, input_tokens=[100, 200], output_tokens=[10, 20]),
            episode(successful=0.0, run_time=80.0, input_tokens=[50, 50], output_tokens=[5, 5]),
        ],
    )
    vision = write_run(
        tmp_path / "m3a_claude",
        {**META, "agent": "m3a_claude"},
        [episode(successful=1.0, run_time=90.0), episode(successful=0.0, run_time=110.0)],
    )
    return droidpath, vision


def test_merges_the_two_arms_into_one_report(tmp_path: Path) -> None:
    droidpath, vision = build_arms(tmp_path)
    merged = report.build_report(droidpath, vision, in_price=3.0, out_price=15.0)

    assert merged["model"] == "test-model"
    assert merged["commit"] == "abc1234"
    assert merged["date"] == "2026-12-14T12:00:00"

    dp = merged["arms"]["droidpath"]
    assert dp["n"] == 2
    assert dp["success_rate"] == pytest.approx(0.5)
    assert dp["median_latency_s"] == pytest.approx(70.0)
    assert dp["mean_input_tokens"] == pytest.approx(200.0)
    assert dp["mean_output_tokens"] == pytest.approx(20.0)
    assert dp["mean_tokens"] == pytest.approx(220.0)
    assert dp["mean_cost_usd"] == pytest.approx((200 * 3.0 + 20 * 15.0) / 1e6)

    vlm = merged["arms"]["m3a_claude"]
    assert vlm["n"] == 2
    assert vlm["success_rate"] == pytest.approx(0.5)
    assert vlm["median_latency_s"] == pytest.approx(100.0)
    assert vlm["mean_tokens"] is None
    assert vlm["mean_cost_usd"] is None

    markdown = report.render_markdown(merged)
    assert "Success" not in markdown  # header uses lower case column names
    assert "success rate" in markdown
    assert "50.0%" in markdown
    assert "test-model" in markdown
    assert "abc1234" in markdown


def test_missing_data_is_no_data_never_zero(tmp_path: Path) -> None:
    droidpath, vision = build_arms(tmp_path)
    merged = report.build_report(droidpath, vision, in_price=3.0, out_price=15.0)
    markdown = report.render_markdown(merged)
    vision_row = next(line for line in markdown.splitlines() if line.startswith("| m3a_claude"))
    assert vision_row.count("no data") == 2  # tokens and cost
    assert "0.000" not in vision_row


def test_different_models_are_an_error(tmp_path: Path) -> None:
    droidpath, vision = build_arms(tmp_path)
    (vision / "meta.json").write_text(json.dumps({**META, "model": "other-model"}), encoding="utf-8")
    with pytest.raises(report.ReportError, match="different models"):
        report.build_report(droidpath, vision, in_price=3.0, out_price=15.0)


def test_different_task_sets_are_an_error(tmp_path: Path) -> None:
    droidpath, vision = build_arms(tmp_path)
    (vision / "meta.json").write_text(
        json.dumps({**META, "task_random_seed": 31}), encoding="utf-8"
    )
    with pytest.raises(report.ReportError, match="different task sets"):
        report.build_report(droidpath, vision, in_price=3.0, out_price=15.0)


def test_prices_are_required() -> None:
    with pytest.raises(SystemExit):
        report.build_parser().parse_args(["a", "b"])
    args = report.build_parser().parse_args(["a", "b", "--in-price", "3", "--out-price", "15"])
    assert args.in_price == 3.0
    assert args.out_price == 15.0


def test_empty_run_still_prints_no_data(tmp_path: Path) -> None:
    droidpath = write_run(tmp_path / "droidpath", META, [])
    vision = write_run(tmp_path / "m3a_claude", {**META, "agent": "m3a_claude"}, [])
    merged = report.build_report(droidpath, vision, in_price=3.0, out_price=15.0)
    assert merged["arms"]["droidpath"]["n"] == 0
    assert merged["arms"]["droidpath"]["success_rate"] is None
    markdown = report.render_markdown(merged)
    assert "no data" in markdown


def test_exceptions_are_excluded_and_counted(tmp_path: Path) -> None:
    droidpath = write_run(
        tmp_path / "droidpath",
        META,
        [
            episode(successful=1.0, run_time=10.0),
            episode(successful=0.0, run_time=999.0, exception={"type": "EmulatorCrash"}),
        ],
    )
    vision = write_run(tmp_path / "m3a_claude", {**META, "agent": "m3a_claude"}, [])
    merged = report.build_report(droidpath, vision, in_price=3.0, out_price=15.0)
    summary = merged["arms"]["droidpath"]
    assert summary["episodes"] == 2
    assert summary["excluded"] == 1
    assert summary["n"] == 1
    assert summary["success_rate"] == pytest.approx(1.0)
    assert summary["median_latency_s"] == pytest.approx(10.0)


def test_dry_run_prints_both_arms_with_one_model() -> None:
    proc = subprocess.run(
        [sys.executable, str(HERE / "run.py"), "--dry-run", "--model", "test-model"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "docker compose" in proc.stdout
    assert "--agent droidpath" in proc.stdout
    assert "--agent m3a_claude" in proc.stdout
    assert proc.stdout.count("--model test-model") == 2


def test_missing_prerequisites_are_named(monkeypatch) -> None:
    monkeypatch.setattr(runner.shutil, "which", lambda name: None)
    monkeypatch.setattr(runner, "KVM", Path("/definitely/not/here"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert runner.missing_prerequisites() == ["docker", "/dev/kvm", "ANTHROPIC_API_KEY"]


def test_run_refuses_to_start_without_prerequisites(monkeypatch, capsys) -> None:
    monkeypatch.setattr(runner.shutil, "which", lambda name: None)
    monkeypatch.setattr(runner, "KVM", Path("/definitely/not/here"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert runner.main(["--model", "test-model"]) == 2
    err = capsys.readouterr().err
    assert "refusing to start" in err
    for name in ("docker", "/dev/kvm", "ANTHROPIC_API_KEY"):
        assert name in err
