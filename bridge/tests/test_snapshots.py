import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import claude_bridge_client as client


def test_snapshot_module_offline(tmp_path):
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(['luajit', str(root / 'tests/snapshots_fake.lua'), str(root / 'snapshots.lua'), str(tmp_path), str(root / 'claude_bridge.lua')], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'Snapshot Lua checks passed' in result.stdout


@pytest.fixture
def transport(tmp_path, monkeypatch):
    calls = []
    clock = [10000]
    failure = [None]
    monkeypatch.setattr(client, 'SNAPSHOTS', tmp_path / 'snapshots')
    monkeypatch.setattr(client, 'SNAPS', tmp_path / 'snaps')
    monkeypatch.setattr(client, 'backup', lambda _: None)
    monkeypatch.setattr(client, 'studio', lambda: object())
    monkeypatch.setattr(client.time, 'time', lambda: clock[0])
    def direct(fu, op, args, timeout):
        calls.append((op, args))
        if op == 'info':
            return {'ok': True, 'result': {'project': 'P', 'timeline': {'name': 'T'}}}
        if op == 'fusion_snapshot' and failure[0]:
            if isinstance(failure[0], BaseException):
                raise failure[0]
            return {'ok': False, 'error': failure[0]}
        return {'ok': True, 'result': {'operation': op}}
    monkeypatch.setattr(client, 'direct_call', direct)
    return calls, clock, failure


def test_throttle_context_and_boundary(transport):
    calls, clock, _ = transport
    for op in ['set_keys', 'fusion_delete', 'fusion_run']:
        client.call(op, {'item': 'Clip'}, 1)
    assert [op for op, _ in calls].count('fusion_snapshot') == 1
    clock[0] += 599
    client.call('set_keys', {'item': 'Clip'}, 1)
    assert [op for op, _ in calls].count('fusion_snapshot') == 1
    clock[0] += 1
    client.call('set_keys', {'item': 'Clip'}, 1)
    client.call('set_keys', {'item': 'Other'}, 1)
    client.call('set_keys', {'item': 'Clip', 'timeline': 'Other'}, 1)
    assert [op for op, _ in calls].count('fusion_snapshot') == 4
    assert calls[1] == ('fusion_snapshot', {'item': 'Clip', 'timeline': 'T', 'label': 'set_keys'})


@pytest.mark.parametrize('failure', ['export refused', RuntimeError('broken'), SystemExit('timeout')])
def test_failure_warning_does_not_block_and_is_throttled(transport, failure):
    calls, _, fail = transport
    fail[0] = failure
    for _ in range(2):
        answer = client.call('set_keys', {'item': 'Clip'}, 1)
        assert answer['ok'] and answer['snapshot_warning']
        assert answer['result']['snapshot_warning']
    assert [op for op, _ in calls].count('set_keys') == 2
    assert [op for op, _ in calls].count('fusion_snapshot') == 1


def test_quiet_and_no_item_skip_snapshots(transport):
    calls, _, _ = transport
    client.call('set_keys', {'item': 'Clip'}, 1, quiet=True)
    client.call('set_keys', {}, 1)
    assert [op for op, _ in calls] == ['set_keys', 'set_keys']


@pytest.mark.parametrize('op', ['fusion_place_paste', 'fusion_tidy', 'fusion_stack'])
@pytest.mark.parametrize('quiet', [False, True])
def test_python_wrapper_snapshots_once_and_quiet_suppresses_nested(transport, monkeypatch, op, quiet):
    calls, _, _ = transport
    def nested(*args, **kwargs):
        client.call('set_keys', {'item': 'Clip'}, 1)
        return {'changed': True}
    monkeypatch.setattr(client, 'layout_call', nested)
    monkeypatch.setattr(client, '_fusion_stack', nested)
    client.call(op, {'item': 'Clip', 'merge': 'Merge1'}, 1, quiet=quiet)
    assert [name for name, _ in calls].count('fusion_snapshot') == (0 if quiet else 1)


def test_fusion_run_target_is_snapshotted_and_args_cannot_change_it(transport):
    calls, _, _ = transport
    with pytest.raises(ValueError, match='item, timeline is reserved'):
        client.call('fusion_run', {'item': 'Wrong', 'args': {'item': 'Right', 'timeline': 'Named'}}, 1)
    calls.clear()
    client.call('fusion_run', {'item': 'Right', 'timeline': 'Named'}, 1)
    target = next(a for op, a in calls if op == 'fusion_snapshot')
    assert target['item'] == 'Right' and target['timeline'] == 'Named'


def test_tool_fusion_run_is_automatically_snapshotted(transport):
    calls, _, _ = transport
    answer = client.call('fusion_run', {'item': 'tool:S4_China'}, 1)
    assert answer['ok'] and not answer.get('snapshot_warning')
    assert calls[1] == ('fusion_snapshot', {'item': 'tool:S4_China', 'timeline': 'T', 'label': 'fusion_run'})
