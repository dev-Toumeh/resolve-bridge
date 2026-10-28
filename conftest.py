# Disable live Studio connections in all tests, including subprocesses.
import os

os.environ["CLAUDE_BRIDGE_FAKE"] = "1"
