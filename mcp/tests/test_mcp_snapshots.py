import inspect
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


def test_snapshot_tools_defaults_and_timeline(monkeypatch):
    seen = []
    def call(op, args):
        seen.append((op, args))
        return [] if op == 'fusion_snapshots' else {'ok': True}
    monkeypatch.setattr(server, '_call', call)
    assert server.fusion_snapshot('Clip') == {'ok': True}
    assert server.fusion_snapshots('Clip') == []
    assert server.fusion_rollback('Clip') == {'ok': True}
    assert seen == [
        ('fusion_snapshot', {'item': 'Clip', 'label': 'manual'}),
        ('fusion_snapshots', {'item': 'Clip'}),
        ('fusion_rollback', {'item': 'Clip', 'snapshot': 'latest'}),
    ]
    server.fusion_snapshot('Clip', 'named', 'Timeline')
    server.fusion_snapshots('Clip', 'Timeline')
    server.fusion_rollback('Clip', '20261128-120000_named.comp', 'Timeline')
    assert all(args['timeline'] == 'Timeline' for _, args in seen[-3:])
    for name in ['fusion_snapshot', 'fusion_snapshots', 'fusion_rollback']:
        tool = server.mcp._tool_manager.get_tool(name)
        assert tool and len(tool.description.splitlines()) == 1
        assert inspect.signature(getattr(server, name)).parameters['timeline'].default == ''
