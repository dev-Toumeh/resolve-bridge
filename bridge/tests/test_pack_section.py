import json
import subprocess
from pathlib import Path

import pytest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import claude_bridge_client as client


def test_real_pack_lua_with_resolve_fakes():
    root = Path(__file__).resolve().parents[1]
    answer = subprocess.run(['luajit', str(root / 'tests/pack_section_fake.lua'), str(root / 'pack_section.lua')], capture_output=True, text=True)
    assert answer.returncode == 0, answer.stdout + answer.stderr
    assert 'Pack section Lua checks passed' in answer.stdout


def test_pack_refusal_never_captures_or_applies(monkeypatch):
    seen = []
    def call(op, args, timeout):
        seen.append((op, args))
        return {'ok': True, 'result': {'status': 'refused', 'refused': ['pack by hand: Text+']}}
    monkeypatch.setattr(client, 'call', call)
    assert client.pack_section('Timeline 1 - test', 100, 200, 'x')['status'] == 'refused'
    assert len(seen) == 1 and seen[0][1]['action'] == 'plan'


@pytest.mark.parametrize('timeline,start,end,handles', [('Timeline 1',100,200,20), ('Timeline 1 - test',200,100,20), ('Timeline 1 - test',100,200,-1)])
def test_pack_guard_before_live_access(monkeypatch,timeline,start,end,handles):
    monkeypatch.setattr(client, 'call', lambda *a: pytest.fail('live call before guard'))
    with pytest.raises(ValueError): client.pack_section(timeline,start,end,'x',handles)


@pytest.mark.parametrize('mismatch', [False, True])
def test_pack_orchestration_compares_absolute_frames(tmp_path,monkeypatch,mismatch):
    from PIL import Image
    seen=[]
    plan={'status':'planned','signature':'state','timelineStart':80,'items':[{'enabled':False}]}
    def call(op,args,timeout):
        seen.append((op,args))
        if op=='pack_section_edit':
            return {'ok':True,'result':plan if args['action']=='plan' else {'status':'packed','warnings':[]}}
        if op=='timeline_video_items': return {'ok':True,'result':{'items':[{'name':'x'}]}}
        path=tmp_path/(args['name']+'.png')
        Image.new('RGB',(3,3),'white' if mismatch and '_after_' in args['name'] else 'black').save(path)
        return {'ok':True,'result':{'path':str(path)}}
    monkeypatch.setattr(client,'call',call)
    monkeypatch.setattr(client,'SNAPS',tmp_path)
    monkeypatch.setattr(client.time,'sleep',lambda _:None)
    result=client.pack_section('Timeline 1 - test',100,200,'x')
    assert result['verified'] is (not mismatch)
    assert result['status']==('VISUAL MISMATCH' if mismatch else 'packed')
    assert [x['frame'] for x in result['still_comparison']]==[100,149,199]
    assert [a['frame'] for op,a in seen if op=='still']==[20,20,69,69,119,119]*2
    assert all(a['timeline']=='Timeline 1 - test' for op,a in seen if op=='still')
    assert Path(result['manifest']).exists()
    assert any('disabled' in s for s in result['warnings'])


def test_png_comparison_detects_real_change(tmp_path):
    from PIL import Image
    a,b=tmp_path/'a.png',tmp_path/'b.png'
    Image.new('RGB',(10,10),'black').save(a)
    Image.new('RGB',(10,10),'black').save(b)
    assert client.compare_pack_stills(a,b)['mean_absolute_error']==0
    Image.new('RGB',(10,10),'red').save(b)
    result=client.compare_pack_stills(a,b)
    assert not result['match'] and result['max_channel_error']==255


@pytest.mark.parametrize('failure', [False, True])
@pytest.mark.parametrize('operation', ['still', 'pack_section_edit'])
def test_named_request_waits_for_selection_and_restores_on_error(tmp_path,monkeypatch,failure,operation):
    class Timeline:
        def __init__(self,name): self.name=name
        def GetName(self): return self.name
    previous,target=Timeline('Timeline 1'),Timeline('Timeline 1 - test')
    class Project:
        current=previous
        def GetCurrentTimeline(self): return self.current
        def GetTimelineCount(self): return 2
        def GetTimelineByIndex(self,i): return [previous,target][i-1]
        def SetCurrentTimeline(self,timeline): self.current=timeline;return True
    project=Project()
    class App:
        def GetProjectManager(self): return self
        def GetCurrentProject(self): return project
        def GetCurrentPage(self): return 'edit'
    class Studio:
        def GetResolve(self): return App()
    waited=[]
    def direct(fu,op,args,timeout):
        assert project.current is target and waited==[0.6]
        assert ('timeline' not in args) is (operation == 'still')
        if failure: raise RuntimeError('export failed')
        return {'ok':True,'result':{'path':'x.png'}}
    monkeypatch.setattr(client,'studio',lambda:Studio())
    monkeypatch.setattr(client,'backup',lambda _:None)
    monkeypatch.setattr(client,'direct_call',direct)
    monkeypatch.setattr(client.time,'sleep',waited.append)
    if failure:
        with pytest.raises(RuntimeError,match='export failed'):
            client.call(operation,{'timeline':target.name,'frame':0,'_legacy':True},90)
    else:
        assert client.call(operation,{'timeline':target.name,'frame':0,'_legacy':True},90)['ok']
    assert project.current is previous and waited==[0.6,0.6]


@pytest.mark.parametrize('export_failure', [False, True])
def test_held_capture_uses_clip_edges_and_cleans_up_before_apply(tmp_path, monkeypatch, export_failure):
    from PIL import Image
    plan = {'status': 'planned', 'signature': 'original', 'timelineStart': 80,
            'items': [{'enabled': True, 'heldBefore': 20, 'heldAfter': 20}]}
    actions, holds = [], []
    def call(op, args, timeout):
        if op == 'pack_section_edit':
            action = args['action']; actions.append(action)
            if action == 'plan': result = plan
            elif action == 'prepare_hold':
                assert args['signature'] == 'original'
                result = {'start': 1200, 'duration': 100, 'track': 1, 'trackEnabled': False}
            elif action == 'cleanup_hold':
                assert args['scratch']['trackEnabled'] is False
                result = {'status': 'cleaned'}
            else:
                assert actions[-2] == 'cleanup_hold'
                assert set(args['holds']['1']) == {'Before', 'After'}
                result = {'status': 'packed', 'warnings': []}
        elif op == 'timeline_video_items': result = {'items': []}
        else:
            if '_hold_' in args['name']:
                holds.append(args['frame'])
                if export_failure: raise RuntimeError('held export failed')
            path = tmp_path / (args['name'] + '.png')
            Image.new('RGB', (2, 2), 'white').save(path)
            result = {'path': str(path)}
        return {'ok': True, 'result': result}
    monkeypatch.setattr(client, 'call', call)
    monkeypatch.setattr(client, 'SNAPS', tmp_path)
    monkeypatch.setattr(client.time, 'sleep', lambda _: None)
    if export_failure:
        with pytest.raises(RuntimeError, match='held export failed'):
            client.pack_section('fresh - test', 100, 200, 'x')
        assert actions[-1] == 'cleanup_hold' and 'apply' not in actions
    else:
        assert client.pack_section('fresh - test', 100, 200, 'x')['verified']
        assert holds == [1120, 1120, 1219, 1219]
