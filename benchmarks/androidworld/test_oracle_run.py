"""require_clicked in oracle_run.py: a tap that was not sent is a failed step. No device needed."""
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
import oracle_run  # noqa: E402


@pytest.mark.parametrize("status", ["explored_and_clicked", "arrived_via_graph"])
def test_sent_taps_pass(status):
    oracle_run.require_clicked(SimpleNamespace(status=status), "Display")


@pytest.mark.parametrize("status", ["not_tapped", "needs_selection", "requires_confirmation"])
def test_other_statuses_fail(status):
    with pytest.raises(oracle_run.StepFailed, match=status):
        oracle_run.require_clicked(SimpleNamespace(status=status, data={"reason": "not_clickable"}), "Display")
