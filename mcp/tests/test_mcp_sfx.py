"""Sound tools stay offline and use the shared implementation."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


def test_sfx_tools(tmp_path, monkeypatch):
    monkeypatch.setenv('FRAMES_SFX_LIB', str(tmp_path))
    (tmp_path / 'sfx_index.json').write_text(json.dumps([dict(path='whoosh.mp3', category='air', seconds=.6, lufs=-20, tags=['whoosh'])]))
    found = server.sfx_find(['whoosh'], max_seconds=1)
    assert found == [dict(path=str(tmp_path / 'whoosh.mp3'), category='air', seconds=.6, lufs=-20)]
    assert not server.sfx_find(min_seconds=1)
    calls=[]
    monkeypatch.setattr(server.frames_cli, 'ensure', lambda *a: None)
    monkeypatch.setattr(server.frames_cli, 'request', lambda url, data=None: calls.append((url,data)) or {'cues':[]})
    assert server.sfx_cues() == {'cues':[]}
    server.sfx_cues([{'id':'a'}])
    assert calls[-1][1] == {'cues':[{'id':'a'}]}
    import sfx_generate
    import sfx
    monkeypatch.setattr(sfx_generate, 'generate', lambda *a: calls.append(a) or [tmp_path / 'new.mp3'])
    monkeypatch.setattr(sfx, 'reindex', lambda: [])
    monkeypatch.setattr(server.frames_cli.frames_server, 'read_data', lambda p: {'video':'test'})
    assert server.sfx_generate('whoosh') == [str(tmp_path / 'new.mp3')]
    assert calls[-1] == ('whoosh', None, .3, 1, False, 'test')
    names = {t.name for t in server.mcp._tool_manager.list_tools()}
    assert {'sfx_find','sfx_cues','sfx_generate'} <= names
