import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import claude_bridge_client as client


class PickupTests(unittest.TestCase):
    """The bridge saves no beats while idle, so the client learns it is alive
    only by the bridge picking a request up (Busy = id)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mailbox = Path(self.tmp.name)
        patches = [mock.patch.object(client, "MAILBOX", self.mailbox), mock.patch.object(client, "PICKUP", 0.3),
                   mock.patch.object(client, "backup", lambda op: None), mock.patch.object(client.time, "sleep", lambda s: None)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def states(self, *seq):
        # Repeats the last state once the sequence runs out.
        seq = list(seq)
        return lambda: seq.pop(0) if len(seq) > 1 else seq[0]

    def test_stopped_bridge_is_refused_before_writing(self):
        with mock.patch.object(client, "bridge_state", self.states({"Status": "stopped", "Next": 5, "Busy": 0, "Response": None})):
            with self.assertRaisesRegex(SystemExit, "not running"):
                client.call("ping", {}, timeout=1)
        self.assertEqual(list(self.mailbox.glob("req_*")), [])

    def test_dead_bridge_times_out_and_withdraws_its_request(self):
        dead = {"Status": "running", "Next": 7, "Busy": 0, "Response": None}  # Resolve crashed while "running"
        with mock.patch.object(client, "bridge_state", self.states(dead)):
            with self.assertRaisesRegex(SystemExit, "not answering"):
                client.call("ping", {}, timeout=5)
        self.assertFalse((self.mailbox / "req_000007.lua").exists())

    def test_picked_up_request_waits_past_pickup_for_its_answer(self):
        idle = {"Status": "running", "Next": 3, "Busy": 0, "Response": None}
        busy = dict(idle, Busy=3)
        done = dict(idle, Response=json.dumps({"id": 3, "ok": True, "result": "pong"}))
        # Busy long enough to pass PICKUP, then the answer.
        with mock.patch.object(client, "bridge_state", self.states(idle, idle, busy, *[busy] * 50, done)):
            answer = client.call("ping", {}, timeout=60)
        self.assertEqual(answer["result"], "pong")


if __name__ == "__main__":
    unittest.main()
