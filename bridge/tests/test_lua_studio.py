"""Execute the actual bridge Lua against offline Resolve/Fusion objects."""
import subprocess
from pathlib import Path


def test_real_lua_dispatch_and_cleanup(tmp_path):
    bridge = Path(__file__).resolve().parents[1]
    result = subprocess.run(["luajit", str(bridge / "bridge_test.lua"),
                             str(bridge / "claude_bridge.lua"), str(tmp_path)],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr + result.stdout
    assert "Studio Lua checks passed" in result.stdout


def test_delete_graph_offline():
    bridge = Path(__file__).resolve().parents[1]
    result = subprocess.run(["luajit", str(bridge / "tests/delete_fake.lua"),
                             str(bridge / "claude_bridge.lua")],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr + result.stdout
    assert "Delete Lua checks passed" in result.stdout
