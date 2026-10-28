# Tests use the fake mailbox bridge, never the live Resolve Studio.
import os

os.environ["CLAUDE_BRIDGE_DIRECT"] = "0"
