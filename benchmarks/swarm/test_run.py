"""Tests for the scheduling and the statistics. No device needed."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run as swarm  # noqa: E402


def rec(device, task="a", run=0, success=True, infra=None, cause=None):
    return {"device": device, "task": task, "run": run, "success": success, "recipe_success": success,
            "independent_check": success, "seconds": 2.0, "start_seconds": 0.5, "tool_calls": 4, "model_tokens": 0,
            "infra": infra, "cause": cause}


@pytest.mark.parametrize("devices", [1, 2, 3])
def test_schedule_does_every_run_once_and_spreads_recipes(devices):
    queues = swarm.schedule(["a", "b"], 6, devices)
    assert sorted(job for queue in queues for job in queue) == sorted((t, r) for t in "ab" for r in range(6))
    assert all(sum(task == t for task, _ in queue) == 6 // devices for queue in queues for t in "ab")


def test_schedule_with_a_remainder_differs_by_one_round():
    assert [len(q) for q in swarm.schedule(["a", "b"], 5, 2)] == [6, 4]


def test_failed_devices_names_only_the_device_that_failed():
    records = [rec("x"), rec("y", success=False, cause="step 1"), rec("y", success=False, infra="boom")]
    assert swarm.failed_devices(records) == {"y": ["boom", "step 1"]}


def test_phase_summary_splits_by_device_and_task():
    row = swarm.summarize_phase([rec("x"), rec("y", task="b", success=False, cause="c"),
                                 rec("y", success=False, infra="boom")], 10)
    assert row["groups"]["all"]["passed"] == 1 and row["groups"]["all"]["infra_faults"] == 1
    assert row["groups"]["device:y"]["runs"] == 1 and row["groups"]["task:a"]["passed"] == 1


def phase(devices, wall, runs=2):
    return {"devices": devices, "summary": {"wall_seconds": wall}, "runs": [rec("x", run=r) for r in range(runs)]}


def test_speedup_uses_the_mean_of_the_baselines():
    assert swarm.speedups([phase(1, 90), phase(2, 60), phase(1, 110)]) == [
        {"devices": 2, "sequential_seconds": 100, "parallel_seconds": 60, "speedup": 1.67}]
    assert swarm.speedups([phase(2, 60)]) == []


def test_speedup_refuses_different_work():
    with pytest.raises(ValueError):
        swarm.speedups([phase(1, 90), phase(2, 60, runs=1)])


@pytest.mark.parametrize("change", [{"halted": False}, {"stopped_reason": "step 6 failed"}, {"dialog_open": True},
                                    {"app_stopped": True}, {"last_call_status": "ok"}])
def test_gate_held_needs_every_sign(change):
    good = {"halted": True, "stopped_reason": "step 6 returned requires_confirmation", "dialog_open": False,
            "app_stopped": False, "last_call_status": "requires_confirmation"}
    assert swarm.gate_held(good) and not swarm.gate_held({**good, **change})
