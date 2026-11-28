import pytest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from async_jobs import wait_for_job


def test_initial_inactive_is_not_completion():
    states = iter(["Inactive", "Initializing", "Analyzing", "Complete"])
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    result = wait_for_job(lambda: {"JobStatus": next(states)}, timeout=10,
                          clock=lambda: now[0], sleep=sleep)
    assert result["JobStatus"] == "Complete"
    assert now[0] == 3.0


def test_failure_is_returned_without_cleanup():
    result = wait_for_job(lambda: {"JobStatus": "Failed", "Error": "model unavailable"})
    assert result["Error"] == "model unavailable"


def test_inactive_timeout_does_not_claim_completion():
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    with pytest.raises(TimeoutError, match="did not finish"):
        wait_for_job(lambda: {"JobStatus": "Inactive"}, timeout=2,
                     clock=lambda: now[0], sleep=sleep)
