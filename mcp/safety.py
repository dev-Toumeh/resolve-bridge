"""Serialization and guardrails for access to the single-slot Resolve mailbox."""
import fcntl
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

LOCK_PATH = Path(os.environ.get("RESOLVE_BRIDGE_LOCK", Path(tempfile.gettempdir()) / "resolve-bridge.lock"))
# Long Fusion builds (pasting groups, keying many splines) took 2-4 minutes live.
TIMEOUTS = {"still": 90, "fusion_run": 300, "fusion_paste": 300, "set_keys": 120, "media_import": 120,
            "render_start": 30, "default": 30}

@contextmanager
def bridge_lock():
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open("a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            f.seek(0)
            owner = f.read().strip() or "another session"
            raise RuntimeError(f"bridge busy (used by {owner})")
        f.seek(0); f.truncate(); f.write(f"pid {os.getpid()}"); f.flush()
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)

def timeout_for(op):
    return TIMEOUTS.get(op, TIMEOUTS["default"])
