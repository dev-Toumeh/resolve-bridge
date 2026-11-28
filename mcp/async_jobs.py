"""Wait for Resolve's asynchronous jobs before changing their timeline."""

import time


TERMINAL = {"Complete", "Failed", "Cancelled"}
ACTIVE = {"Initializing", "Analyzing", "Cancelling"}


def wait_for_job(read_status, *, timeout=1800, poll_interval=1, clock=time.monotonic, sleep=time.sleep):
    """Return a terminal status; never mistake the initial Inactive for completion.

    Resolve may report Inactive immediately after accepting an asynchronous job.
    The caller must leave the project and timeline in place on timeout/failure.
    """
    deadline = clock() + timeout
    observed_active = False
    while True:
        status = read_status() or {}
        state = status.get("JobStatus", "Inactive")
        if state in ACTIVE:
            observed_active = True
        elif state in TERMINAL:
            return status
        elif state != "Inactive":
            raise RuntimeError(f"Unknown Resolve job status: {state}")
        elif observed_active:
            raise RuntimeError("Resolve job returned to Inactive without a terminal result")
        if clock() >= deadline:
            raise TimeoutError(f"Resolve job did not finish within {timeout}s; last status: {status}")
        sleep(min(poll_interval, max(0, deadline - clock())))
