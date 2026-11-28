import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_fusion_run_all_or_nothing_and_stray_keys():
    result = subprocess.run(['luajit', str(ROOT / 'bridge/tests/atomic_keys_fake.lua'), str(ROOT / 'bridge/claude_bridge.lua')],
                            capture_output=True, text=True)
    assert result.returncode == 0 and 'ok' in result.stdout, result.stdout + result.stderr
