"""Offline tests using the Military exports; no Studio connection."""
import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bridge'))
import layout as l
import claude_bridge_client as client

FIX = ROOT / 'tests/fixtures'
LANE = ['Map_3D_Scene','Map_3D_Camera','Map_3D_Renderer','MediaOut1']
STACKS = {'world':['Map_World_BG','Map_3D_World_BG','Map_3D_World_BG_Wrap'],
          'paper':['Paper_','MediaIn2'], 'borders':['Borders_'],
          'forces':['S1Fa_'], 'bases':['S1_Bases'], 'flag':['S1_Flag'],
          'legend':['S1_Legend'], 'straits':['S2_Straits'], 'fleets':['S2_Fleets','S2F_Formation2']}


def fixture(name='export_layout_arranged.comp'):
    return (FIX/name).read_text()


def no_overlaps(nodes, pos):
    for i,n in enumerate(pos):
        for m in list(pos)[i+1:]:
            assert not l.overlaps(l.rect(nodes[n],pos[n]),l.rect(nodes[m],pos[m])), (n,m)


def test_parser_both_tables():
    for ordered in ('','ordered() '):
        c = l.parse('{ Tools = '+ordered+'{ A = Background { ViewInfo = OperatorInfo { Pos = { 1, 2 } } }, } }')
        assert c['A']['pos']==(1,2)
    c=l.parse(fixture())
    assert c['S1L_Shadow']['parent']=='S1_Legend'
    assert ('S1L_Shadow','Background') in c['S1_Legend']['published']


def test_s1fa_layer():
    c=l.parse(fixture()); nodes={n:t for n,t in c.items() if n.startswith('S1Fa_') and 'pos' in t}
    before={n:t['pos'] for n,t in nodes.items()}
    assert l.crossings(before,l.edges(c))==4
    p=l.layer(nodes,l.edges(c))
    assert l.crossings(p,l.edges(c))==0
    no_overlaps(nodes,p)
    assert p==l.layer(nodes,l.edges(c))


def test_arrange():
    c=l.parse(fixture()); p=l.arrange(c,LANE,STACKS)
    after=copy.deepcopy(c)
    for n,pos in p.items(): after[n]['pos']=pos
    assert not [i for i in l.check(after) if i.startswith(('stacked','covered','hidden'))]
    stack_bounds=[]
    for members in STACKS.values():
        names={n:t for n,t in c.items() if t['parent'] is None and 'pos' in t and any(n==m or (m.endswith('_') and n.startswith(m)) for m in members)}
        sp={n:p[n] for n in names}
        assert l.crossings(sp,l.edges(c))==0
        stack_bounds.append(l.bounds(names,sp))
    half=(len(stack_bounds)+1)//2
    for side in (stack_bounds[:half],stack_bounds[half:]):
        for a,b in zip(side,side[1:]):
            assert 0 <= b[1]-a[3] <= 4*l.NODE_W


def chain():
    return l.parse('''{ Tools = ordered() {
      NewA = Background { ViewInfo = OperatorInfo { Pos = { 0,0 } } },
      NewB = Transform { Inputs = { Input = Input { SourceOp = "NewA", Source = "Output" } }, ViewInfo = OperatorInfo { Pos = { 0,0 } } },
      NewC = ImagePlane3D { Inputs = { Input = Input { SourceOp = "NewB", Source = "Output" } }, ViewInfo = OperatorInfo { Pos = { 0,0 } } }
    } }''')


def test_place_new():
    c=l.parse(fixture()); original=copy.deepcopy(c); new=chain()
    # The exported consumer's external connection supplies the new block's anchor.
    c['Map_3D_Scene']['links'].add('NewC'); original=copy.deepcopy(c)
    p=l.place_new(c,new)
    assert set(p)==set(new) and c==original
    assert l.bounds(new,p)[2] < l.rect(c['Map_3D_Scene'])[0]
    no_overlaps(new,p)
    for n,pos in p.items():
        for t in c.values():
            if t['parent'] is None and 'pos' in t:
                assert not l.overlaps(l.rect(new[n],pos),l.rect(t))


def test_group_text():
    original=l.parse(fixture('export_layout_check.comp'))
    text=l.group_text(fixture('export_layout_check.comp'),'S1_Legend', [('S1L_Shadow','Background','Map_3D_Renderer')])
    c=l.parse(text); g=c['S1_Legend']['group']
    assert ('S1L_Shadow','Background') in c['S1_Legend']['published']
    assert ('Background','Map_3D_Renderer') in c['S1L_Shadow']['inputs']
    inner={n:t for n,t in c.items() if t['parent']=='S1_Legend' and 'pos' in t}
    p={n:t['pos'] for n,t in inner.items()}
    assert l.crossings(p,l.edges(c))==0
    px0,py0,px1,py1 = l.group_panel(g)   # verified panel rule, see tests/test_group_view.py
    for n,(x,y) in p.items():
        assert px0 <= x+g['offset'][0]-55 and x+g['offset'][0]+55 <= px1
        assert py0 <= y+g['offset'][1]-16.5 and y+g['offset'][1]+16.5 <= py1
        assert inner[n]['inputs']==original[n]['inputs']
    assert not l.check(c)
    # Publishing again must not duplicate the port.
    assert l.group_text(text,'S1_Legend',[]).count('InstanceInput')==text.count('InstanceInput')


def test_rewrite_preserves_values_and_wires():
    text=fixture(); c=l.parse(text); p={'S1Fa_Carriers_Icon':(123,456),'S1_Legend':(789,987)}
    rewritten=l.parse(l.rewrite_positions(text,p))
    for n,t in c.items():
        assert rewritten[n]['links']==t['links']
        assert rewritten[n]['inputs']==t['inputs']
        if 'pos' in t:
            assert rewritten[n]['pos']==p.get(n,t['pos'])


def test_cycle_and_duplicate_rejected():
    with pytest.raises(ValueError,match='cyclic'):
        l.layer(['A','B'],[('A','B'),('B','A')])
    with pytest.raises(ValueError,match='already exist'):
        l.place_new(chain(),chain())


def test_paste_wrapper_dispatch(monkeypatch,tmp_path):
    existing=chain(); before='{ Tools = { Old = Background { ViewInfo = OperatorInfo { Pos = { 0,0 } } } } }'
    before_path=tmp_path/'before.comp'; before_path.write_text(before)
    after_path=tmp_path/'after.comp'; calls=[]; sent={}
    def fake(op,args,timeout,**kwargs):
        if op == 'fusion_place_paste':
            return {'ok': True, 'result': client.layout_call(op, args, timeout)}
        calls.append(op)
        if op=='fusion_export':
            path=after_path if 'settings' in sent else before_path
            return {'ok':True,'result':{'path':str(path)}}
        assert op=='fusion_paste'
        sent.update(args)
        pasted=l.parse(args['settings'])
        assert set(pasted)==set(existing)
        after_path.write_text(before.replace('Old = Background', 'Old = Background'))
        # Build a valid full export from both top-level table bodies.
        old=before[before.index('Old ='):before.rindex('} }')]
        incoming=args['settings']; ic=l.parse(incoming)
        blocks=[incoming[t['span'][0]:t['span'][1]].lstrip(' ,\n\t') for t in ic.values() if t['parent'] is None]
        after_path.write_text('{ Tools = { '+old+', '+', '.join(blocks)+' } }')
        return {'ok':True,'result':{'pasted':True}}
    monkeypatch.setattr(client,'call',fake)
    settings='{ Tools = { '+', '.join(f'{n} = Background {{ ViewInfo = OperatorInfo {{ Pos = {{ 0,0 }} }} }}' for n in existing)+' } }'
    result=client.fusion_place_paste('clip',settings,'test paste')
    assert calls==['fusion_export','fusion_paste','fusion_export']
    assert result['pasted'] and set(result['positions'])==set(existing)
    assert sent['label']=='test paste'


def test_tidy_wrapper_dispatch(monkeypatch,tmp_path):
    path=tmp_path/'export.comp'; path.write_text(fixture()); calls=[]
    def fake(op,args,timeout,**kwargs):
        if op == 'fusion_tidy':
            return {'ok': True, 'result': client.layout_call(op, args, timeout)}
        calls.append(op)
        if op=='fusion_export':
            return {'ok':True,'result':{'path':str(path)}}
        assert op=='fusion_set_positions'
        assert all(n.startswith('S1Fa_') for n in args['positions'])
        positions={n:(xy[0]*110+55,xy[1]*33+16.5) for n,xy in args['positions'].items()}
        path.write_text(l.rewrite_positions(path.read_text(),positions))
        return {'ok':True,'result':{'moved':len(positions)}}
    monkeypatch.setattr(client,'call',fake)
    result=client.fusion_tidy('clip',prefix='S1Fa_')
    assert calls==['fusion_export','fusion_set_positions','fusion_export','fusion_export']  # + direction check (groups face their output)
    assert l.crossings(result['positions'],l.edges(l.parse(fixture())))==0


def test_group_external_wire_without_source_in_setting():
    text=l.group_text(fixture('export_layout_check.comp'),'S1_Legend',[])
    # Strip the published port to emulate an incoming raw setting where the
    # renderer exists only in the destination comp, not in the paste text.
    import re
    text=re.sub(r'Input1 = InstanceInput \{[^}]*\},', '', text)
    assert 'Map_3D_Renderer' not in l.parse(text)
    c=l.parse(l.group_text(text,'S1_Legend',[]))
    assert ('S1L_Shadow','Background') in c['S1_Legend']['published']


def test_lua_positions_offline(tmp_path):
    import subprocess
    # Extend the existing fake Studio harness in a temp file, leaving its
    # existing requests and undo bookkeeping intact.
    harness=(ROOT/'bridge/bridge_test.lua').read_text()
    harness += '''
local moved = {}
comp.CurrentFrame.FlowView.SetPos = function(_, tool, gx, gy)
  moved[tool.name] = {gx, gy}
end
request("fusion_set_positions", {item="main", positions={Map_Wide={1.5, -2}}}, true)
assert(moved.Map_Wide[1] == 1.5 and moved.Map_Wide[2] == -2)
request("fusion_set_positions", {item="main", positions={missing={0,0}}}, false)
comp.CurrentFrame = nil
assert(request("fusion_set_positions", {item="main", positions={Map_Wide={0,0}}}, false):find("Fusion page",1,true))
'''
    script=tmp_path/'layout_test.lua'; script.write_text(harness)
    result=subprocess.run(['luajit',str(script),str(ROOT/'bridge/claude_bridge.lua'),str(tmp_path)],capture_output=True,text=True)
    assert result.returncode==0, result.stdout+result.stderr


@pytest.mark.parametrize('refusal', ['tidy', 'value_error', 'postcheck'])
def test_pasted_but_tidy_refused_reports_actual_changes(monkeypatch, tmp_path, refusal):
    before = '{ Tools = { Old = Background { ViewInfo = OperatorInfo { Pos = { 0,0 } } } } }'
    incoming = '{ Tools = { Added = Background { ViewInfo = OperatorInfo { Pos = { 0,0 } } } } }'
    path = tmp_path/'export.comp'; path.write_text(before)
    def fake(op, args, timeout):
        if op == 'fusion_export': return {'ok': True, 'result': {'path': str(path)}}
        if op == 'fusion_paste':
            path.write_text('{ Tools = { Old = Background {}, Added = Background {} } }')
            return {'ok': True, 'result': {'pasted': True, 'tools': ['Added']}}
        assert op == 'fusion_run'
        return {'ok': True, 'result': {'ok': True}}
    monkeypatch.setattr(client, 'call', fake)
    def retidy(*args):
        if refusal == 'tidy': raise RuntimeError('tidy (nothing was moved) refused: stacked MediaOut1')
        if refusal == 'value_error': raise ValueError('tidy refused: stacked MediaOut1')
    monkeypatch.setattr(client, 'retidy', retidy)
    if refusal == 'postcheck':
        def faults(before, after, what): raise RuntimeError('paste refused: far Added')
        monkeypatch.setattr(client, 'refuse_new_faults', faults)
    with pytest.raises(RuntimeError, match='pasted, tidy refused:') as exc:
        client.layout_call('fusion_place_paste', {'item': 'clip', 'settings': incoming, 'connect': ['Old.Input=Added']})
    assert 'pasted: Added' in str(exc.value)
    assert 'nothing was changed' not in str(exc.value)
    assert 'stacked MediaOut1' in str(exc.value) if refusal != 'postcheck' else 'far Added' in str(exc.value)
