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


def _fake_bridge(monkeypatch, tmp_path, after_paste):
    """A fake bridge: export returns the current file; paste writes `after_paste`; records every call."""
    path = tmp_path/'export.comp'
    path.write_text('{ Tools = { Old = Background { ViewInfo = OperatorInfo { Pos = { 0,0 } } } } }')
    calls = []
    def fake(op, args, timeout):
        calls.append((op, args))
        if op == 'fusion_export': return {'ok': True, 'result': {'path': str(path)}}
        if op == 'fusion_paste':
            path.write_text(after_paste)
            return {'ok': True, 'result': {'pasted': True, 'tools': ['Added']}}
        return {'ok': True, 'result': {'ok': True}}
    monkeypatch.setattr(client, 'call', fake)
    monkeypatch.setattr(client, 'retidy', lambda *a, **k: pytest.fail('a paste must never re-tidy the whole comp'))
    return calls


INCOMING = '{ Tools = { Added = Background { ViewInfo = OperatorInfo { Pos = { 0,0 } } } } }'


def test_paste_never_moves_existing_nodes(monkeypatch, tmp_path):
    """2026-12-02: a paste re-tidied the whole comp and scrambled the map app's SAU stack."""
    calls = _fake_bridge(monkeypatch, tmp_path, '{ Tools = { Old = Background { ViewInfo = OperatorInfo { Pos = { 0,0 } } }, '
                         'Added = Background { ViewInfo = OperatorInfo { Pos = { 440,0 } } } } }')
    client.layout_call('fusion_place_paste', {'item': 'clip', 'settings': INCOMING, 'connect': ['Old.Input=Added']})
    for op, args in calls:
        if op == 'fusion_set_positions':
            assert set(args['positions']) <= {'Added'}


def test_paste_refusal_says_existing_nodes_untouched(monkeypatch, tmp_path):
    _fake_bridge(monkeypatch, tmp_path, '{ Tools = { Old = Background { ViewInfo = OperatorInfo { Pos = { 0,0 } } }, '
                 'Added = Background { ViewInfo = OperatorInfo { Pos = { 440,0 } } } } }')
    def faults(before, after, what): raise RuntimeError('paste refused: ... Undo it (Cmd+Z in Fusion) or run fusion_tidy. Problems: far Added')
    monkeypatch.setattr(client, 'refuse_new_faults', faults)
    with pytest.raises(RuntimeError, match='existing nodes untouched') as exc:
        client.layout_call('fusion_place_paste', {'item': 'clip', 'settings': INCOMING, 'connect': ['Old.Input=Added']})
    assert 'pasted: Added' in str(exc.value) and 'far Added' in str(exc.value)


def test_paste_into_an_open_group_is_removed(monkeypatch, tmp_path):
    """2026-12-02: ESP_Flag landed inside SAU_Border_Highlight_Group because that group was open in Fusion."""
    calls = _fake_bridge(monkeypatch, tmp_path, '{ Tools = { Old = Background { ViewInfo = OperatorInfo { Pos = { 0,0 } } }, '
                         'G = GroupOperator { ViewInfo = GroupInfo { Pos = { 0, 200 } }, Tools = ordered() { '
                         'Added = Background { ViewInfo = OperatorInfo { Pos = { 0,0 } } } } } } }')
    with pytest.raises(RuntimeError, match='inside group G'):
        client.layout_call('fusion_place_paste', {'item': 'clip', 'settings': INCOMING, 'connect': ['Old.Input=Added']})
    assert ('fusion_delete' in [op for op, _ in calls]) and not any(op == 'fusion_run' for op, _ in calls)


def _group_setting(n, name="X_Big"):
    inner = "\n".join(f'{name}_N{i} = Background {{ NameSet = true, Inputs = {{ }}, ViewInfo = OperatorInfo {{ Pos = {{ {i * 110}, 0 }} }}, }},'
                      for i in range(n))
    curve = f'{name}_N0Blend = BezierSpline {{ KeyFrames = {{ [0] = {{ 0 }}, [10] = {{ 1 }} }} }},'
    return ('{ Tools = ordered() { ' + name + ' = GroupOperator { NameSet = true, Outputs = { }, '
            'ViewInfo = GroupInfo { Pos = { 0, 0 } }, Tools = ordered() {\n' + inner + '\n' + curve + '\n} }, } }')


def test_group_node_limit_rule_10(tmp_path, monkeypatch):
    """More than 35 nodes in a group is refused with the reason (user, 2026-12-01: 131 nodes for a dotted line);
    only a written big_group_reason lets it through, and that is logged."""
    from bridge import layout
    monkeypatch.setattr(layout, "BIG_GROUP_LOG", tmp_path / "big.log")
    ok = layout.parse(_group_setting(35))
    assert layout.group_sizes(ok)["X_Big"] == 35          # the curve doesn't count
    assert layout.too_big_groups(ok) is None
    big = layout.parse(_group_setting(36))
    msg = layout.too_big_groups(big)
    assert "X_Big has 36 nodes" in msg and "at most 35" in msg and "rule 10" in msg and "big_group_reason" in msg
    assert layout.too_big_groups(big, reason="ok") == msg                  # not a reason
    why = "imported client template, cannot be split without breaking its rig"
    assert layout.too_big_groups(big, reason=why, item="clip") is None
    assert why in (tmp_path / "big.log").read_text()


def test_pasted_group_is_placed_next_to_what_its_inner_output_feeds():
    """2026-12-02: Map_3D_Scene is wired to ESPF_Scene, inside the pasted group ESP_Flag; the group must land beside
    the scene, not at the far right as if it connected to nothing."""
    from bridge import layout
    comp = layout.parse('{ Tools = ordered() { '
        'Far = Background { ViewInfo = OperatorInfo { Pos = { 3520, 0 } } }, '
        'Map_3D_Scene = Merge3D { Inputs = { SceneInput5 = Input { SourceOp = "ESPF_Scene", Source = "Output", }, }, '
        'ViewInfo = OperatorInfo { Pos = { 2860, 100 } } }, '
        'ESP_Flag = GroupOperator { ViewInfo = GroupInfo { Pos = { 3685, 16 } }, Tools = ordered() { '
        'ESPF_Scene = Merge3D { ViewInfo = OperatorInfo { Pos = { 0, 0 } } } } } } }')
    new = {'ESP_Flag': comp['ESP_Flag']}
    stationary = {n: t for n, t in comp.items() if n != 'ESP_Flag'}
    x, y = layout.place_new(stationary, new)['ESP_Flag']
    assert x < 2860 and abs(x - 2860) <= layout.FAR_TOP and abs(y - 100) < layout.NODE_H


def test_country_stack_groups_may_exceed_rule_10():
    """user, 2026-12-02: a map-app country group (ESP_Flag, SYR_Flag, USA_Flag) is allowed past 35 nodes, with the
    groups inside it; any other big group is still refused."""
    from bridge import layout
    big = layout.parse(_group_setting(48, name="ESP_Flag"))
    assert layout.too_big_groups(big) is None
    assert layout.is_country_group("ESP_Flag", big) and layout.is_country_group("ESP_Flag_N3", big)
    assert layout.too_big_groups(layout.parse(_group_setting(48, name="X_Big"))) is not None
    assert not layout.is_country_group("ESP_Flags", {}) and not layout.is_country_group("X_ESP_Flag", {})


def test_fusion_run_args_alias_and_reserved_keys():
    """2026-12-02: `args.x` failed ("attempt to index global 'args'") and args={"comp": ...} silently chose the comp."""
    assert "local args = ctx.args" in client.as_function("return args.x")
    client.check_run_args({"path": "/x.comp", "d": 110})
    for bad in ({"comp": "/x.comp"}, {"item": "clip"}, {"timeline": "t"}):
        with pytest.raises(ValueError, match="reserved"):
            client.check_run_args(bad)
    with pytest.raises(ValueError, match="reserved"):
        client.call("fusion_run", {"run": "return 1", "item": "clip", "args": {"comp": "/x.comp"}}, 5)
