"""Offline geometry, graph, style and native setting syntax checks."""
import json
import math
from pathlib import Path
import re
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from city_label import build_city_label, camera_factor
from uae_native import block_span, clone_city, tool_block, value

TEMPLATE = Path('/Users/naseemtoumeh/edit-projects/project2/shorts/gulf_trains_lines/kit/uae_codex_20261026/live_sau_template.comp')
NAME = 'QAT_City_Doha'


@pytest.fixture(scope='module')
def template():
    return TEMPLATE.read_text()


def spec(**changes):
    return dict(group=NAME, arabic='الدوحة', station_detail_px=[1912.9136, 1216.6598],
                offset_px=[154.9, 76.3], appear=2876, fade={'on': True, 'frame': 3000},
                leader=True, colour_control='QAT_Rail_Edge_1', scale=.95/1.3, **changes)


def changed(**changes):
    result = spec()
    result.update(changes)
    return result


def native(text, tmp_path, assertions):
    path = tmp_path/'city.setting'
    path.write_text(text)
    code = '''local e=setmetatable({ordered=function()return function(t)return t end end},
{__index=function()return function(t)return t end end})
local f=assert(io.open(PATH));local p=assert(loadstring("return "..f:read("*a")))
setfenv(p,e);local root=p();local g=root.Tools.QAT_City_Doha;assert(g)
local t=g.Tools
'''.replace('PATH', json.dumps(str(path))) + assertions
    result = subprocess.run(['luajit', '-e', code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def input_body(text, tool, key):
    block = tool_block(text, tool)
    token = '["'+key+'"]' if '.' in key else key
    a, b = block_span(block, re.escape(token)+r'\s*=\s*Input\s*\{')
    return block[a:b]


def spline_keys(text, suffix):
    block = tool_block(text, NAME+suffix)
    return [(int(f), float(v)) for f, v in re.findall(r'\[(-?\d+)\]\s*=\s*\{\s*([\d.]+)', block)]


def test_native_graph_and_style(template, tmp_path):
    text, report = build_city_label(spec(), template)
    native(text, tmp_path, '''
assert(g.Outputs.MainOutput1.SourceOp == 'QAT_City_Doha_Scene');assert(g.Outputs.Output2 == nil)
assert(t.QAT_City_Doha_Pop.Inputs.Size.SourceOp == 'QAT_City_Doha_LabelSize')
assert(t.QAT_City_Doha_Dot_Pop.Inputs.Size.SourceOp == 'QAT_City_Doha_Dot_PopSize')
assert(t.QAT_City_Doha_Pop.Inputs.Input.SourceOp == 'QAT_City_Doha_Label')
assert(t.QAT_City_Doha_Label.Inputs.Background.SourceOp == 'QAT_City_Doha_Box')
assert(t.QAT_City_Doha_Box.Inputs.Input.SourceOp == 'QAT_City_Doha_Label_Shapes')
assert(t.QAT_City_Doha_Label_Shapes.Inputs.Input1.SourceOp == 'QAT_City_Doha_Leader')
assert(t.QAT_City_Doha_Label_Shapes.Inputs.Input2.SourceOp == 'QAT_City_Doha_Box_Shape')
assert(t.QAT_City_Doha_Leader.Inputs.Solid.Value == 0)
assert(t.QAT_City_Doha_Leader.Inputs.BorderWidth.Value == 0.005)
assert(t.QAT_City_Doha_Leader.Inputs.Red.Value == 0.4745)
for _,node in pairs(t) do
 if node.Inputs then for _,input in pairs(node.Inputs) do
  if input.SourceOp then assert(t[input.SourceOp],input.SourceOp) end
 end end
end
''')
    for suffix, keys in {
        '_Text': ['Font', 'Style', 'Size', 'Red1', 'Green1', 'Blue1', 'VerticalJustificationNew', 'HorizontalJustificationNew', 'Width', 'Height'],
        '_Box_Shape': ['Height', 'CornerRadius', 'Red', 'Green', 'Blue'],
        '_Dot': ['Width', 'Height', 'Translate.X', 'Translate.Y'],
        '_Dot_Ring': ['Width', 'Height', 'Translate.X', 'Translate.Y'],
        '_Box': ['Width', 'Height'], '_Dot_Render': ['Width', 'Height'],
    }.items():
        for key in keys:
            assert input_body(text, NAME+suffix, key) == input_body(template, 'SAU_City_Riyadh'+suffix, key)
    for channel in ('Red', 'Green', 'Blue'):
        assert f'Expression = "QAT_Rail_Edge_1.{channel}"' in input_body(text, NAME+'_Dot_Ring', channel)
    assert report['box_px'] == pytest.approx([.0363*6*1000+44, 104.5])
    assert 'SAU_' not in text


@pytest.mark.parametrize('roll', [0, 30])
def test_plane_geometry_and_pivot(template, roll):
    text, report = build_city_label(spec(), template)
    sx, sy = [(1912.9136/3840-.5)*2, (.5-1216.6598/2160)*1.125]
    size = .22537751*.95/1.3
    dx, dy = [154.9*size/1000, 76.3*size/1000]
    angle = math.radians(roll)
    expected = [sx+math.cos(angle)*dx-math.sin(angle)*dy,
                sy+math.sin(angle)*dx+math.cos(angle)*dy]
    for axis, result in zip('XY', expected):
        body = input_body(text, NAME+'_Plane', 'Transform3DOp.Translate.'+axis)
        expression = re.search(r'Expression = "([^"]+)"', body)[1]
        expression = expression.replace('Camera3D1.Transform3DOp.Rotate.Z', str(roll))
        assert eval(expression, {'__builtins__': {}}, dict(cos=math.cos, sin=math.sin, pi=math.pi)) == pytest.approx(result, abs=1e-14)
    assert report['station_world'] == pytest.approx([sx, sy])
    assert report['offset_world'] == pytest.approx([dx, dy])
    pivot = re.findall(r'Value = \{ ([^}]+)', input_body(text, NAME+'_Pop', 'Pivot'))[0]
    assert list(map(float, pivot.split(','))) == pytest.approx([.5-154.9/1000, .5-76.3/600])
    assert report['pivot'] == pytest.approx([.5-154.9/1000, .5-76.3/600])
    assert value(text, NAME+'_Dot_Plane', 'Transform3DOp.Translate.X') == pytest.approx(sx+.3*size)
    assert value(text, NAME+'_Dot_Plane', 'Transform3DOp.Translate.Y') == pytest.approx(sy+.15*size)
    for suffix, z in (('_Dot_Plane', .00207), ('_Plane', .01)):
        assert value(text, NAME+suffix, 'Transform3DOp.Translate.Z') == z
        for axis in 'XYZ':
            assert value(text, NAME+suffix, 'Transform3DOp.Scale.'+axis) == pytest.approx(size)
    # The user's live centering adjustment stays relative to the centred box.
    assert 'Value = { 0.5, 0.525 }' in input_body(text, NAME+'_Text', 'Center')
    assert 'Value = { 0.5, 0.5 }' in input_body(text, NAME+'_Pop', 'Center')
    assert 'Expression = "Camera3D1.Transform3DOp.Rotate.Z"' in input_body(text, NAME+'_Plane', 'Transform3DOp.Rotate.Z')


@pytest.mark.parametrize('fade_on', [False, True])
def test_keys_and_absolute_handles(template, tmp_path, fade_on):
    text, report = build_city_label(changed(fade={'on': fade_on, 'frame': 3000}), template)
    pop = [(2870, 0), (2876, 1.15), (2880, 1)]
    keys = pop + ([(3000, 1), (3003, 1.1), (3006, 0)] if fade_on else [])
    assert spline_keys(text, '_LabelSize') == keys == report['keys']
    assert spline_keys(text, '_Dot_PopSize') == pop == report['dot_keys']
    for suffix, frames in (('_LabelSize', keys), ('_Dot_PopSize', pop)):
        for i, (f, v) in enumerate(frames):
            for tag, j in (('LH', i-1), ('RH', i+1)):
                if 0 <= j < len(frames):
                    other, val = frames[j]
                    native(text, tmp_path, f'''local k=t.{NAME+suffix}.KeyFrames[{f}]
assert(math.abs(k.{tag}[1]-{f+(other-f)/3}) < 1e-10)
assert(math.abs(k.{tag}[2]-{v}) < 1e-10)''')  # flat handles: smooth standard pop


@pytest.mark.parametrize('offset', [[154.9, 76.3], [-154.9, 76.3], [0, -140], [250, 0]])
@pytest.mark.parametrize('leader', [True, False])
def test_leader_geometry(template, tmp_path, offset, leader):
    text, report = build_city_label(changed(offset_px=offset, leader=leader), template)
    assert (NAME+'_Leader = sPolygon') in text if leader else NAME+'_Leader' not in text
    if not leader:
        assert report['leader_points_px'] is None
        native(text, tmp_path, f'assert(t.{NAME}_Box.Inputs.Input.SourceOp == "{NAME}_Box_Shape")')
        return
    points = re.findall(r'Linear = true, X = ([^,]+), Y = ([^,]+)', tool_block(text, NAME+'_Leader'))
    start, end = [[float(x)*1000, float(y)*1000] for x, y in points]
    station = [-offset[0], -offset[1]]
    bw, bh = report['box_px']
    assert end == pytest.approx([max(-bw/2, min(station[0], bw/2)), max(-bh/2, min(station[1], bh/2))])
    # starts on the dot ring's edge (radius 26 px), on the way to the box
    assert math.hypot(start[0]-station[0], start[1]-station[1]) == pytest.approx(26)
    assert math.hypot(end[0]-start[0], end[1]-start[1]) == pytest.approx(math.hypot(end[0]-station[0], end[1]-station[1])-26)
    assert abs(end[0]) == pytest.approx(bw/2) or abs(end[1]) == pytest.approx(bh/2)
    assert report['leader_points_px'][1] == pytest.approx(end)


@pytest.mark.parametrize('offset', [[500, 0], [-500, 100], [100, 300], [100, -300], [0, 0], [0, 60], [150, 0], [float('nan'), 0]])
def test_invalid_placement(template, offset):
    with pytest.raises(ValueError):
        build_city_label(changed(offset_px=offset), template)


def test_box_override_and_fade_order(template):
    _, report = build_city_label(changed(box=[.2, .08]), template)
    assert report['box_px'] == [200, 80]
    with pytest.raises(ValueError):
        build_city_label(changed(fade={'on': True, 'frame': 2880}), template)


def test_ui_answer_to_spec_round_trip(template):
    # A UI answer serializes placement.offset directly; no screen/world conversion.
    answer = json.loads('{"offset_px": [154.9, 76.3]}')
    item = dict(country='QAT', name='Doha', arabic='الدوحة', pop=2870,
                placement={'offset': answer['offset_px']}, leader=True,
                fade={'on': True, 'frame': 3000})
    wrapped, report = clone_city(template, item, [1912.9136, 1216.6598], .95/1.3, 'QAT_Rail_Edge_1')
    direct, direct_report = build_city_label(spec(), template)
    assert wrapped == direct
    assert report['offset_px'] == direct_report['offset_px'] == answer['offset_px']


def test_follow_camera_scales_label_and_offset_together(template):
    text, report = build_city_label(changed(follow_camera={'ref': .72, 'power': .7}), template)
    factor = camera_factor(.72, .7)
    assert report['follow_camera'] == {'ref': .72, 'power': .7}
    plane = tool_block(text, NAME+'_Plane')
    # size and offset both multiplied by the same factor, so the label stays beside its dot
    assert plane.count(factor) >= 5  # scale X/Y/Z + both offsets in each Translate expression
    dot = tool_block(text, NAME+'_Dot_Plane')
    assert dot.count(factor) == 5  # scale X/Y/Z + translate X/Y
    static, _ = build_city_label(changed(), template)
    assert factor not in static


def test_reappear_pops_again_after_the_fade(template):
    text, report = build_city_label(changed(fade={'on': True, 'frame': 3000}, reappear=[3105]), template)
    assert report['keys'][-3:] == [(3099, 0), (3105, 1.15), (3109, 1)]
    with pytest.raises(ValueError):
        build_city_label(changed(fade={'on': False}, reappear=[3105]), template)  # no fade first


def test_label_without_its_own_dot(template):
    text, report = build_city_label(changed(dot=False), template)
    assert spline_keys(text, '_Dot_PopSize') == [(2870, 0)]
    assert spline_keys(text, '_LabelSize')[:3] == [(2870, 0), (2876, 1.15), (2880, 1)]


def test_follow_camera_brings_label_down_to_its_dot(template):
    text, _ = build_city_label(changed(follow_camera={'ref': .72, 'power': .7}), template)
    z = re.search(r'\["Transform3DOp.Translate.Z"\] = Input \{ Expression = "([^"]+)"', tool_block(text, NAME+'_Plane'))[1]
    assert z.startswith('0.00207 + 0.00793 * (') and camera_factor(.72, .7) in z
    static, _ = build_city_label(changed(), template)
    assert 'Expression = "0.00207' not in static
