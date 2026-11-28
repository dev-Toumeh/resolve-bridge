import json
from pathlib import Path
import sys
import re
import subprocess

import numpy as np

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(KIT))
sys.path.insert(0,str(KIT.parent/'generators'))
import uae_native as u

CFG = json.loads((KIT/'configs/gulf_trains.json').read_text())
DATA = Path(CFG['data_dir'])


def test_clean_route_preserves_ends_and_removes_returns():
    meta=json.loads((Path(CFG['map_package'])/'json/metadata.json').read_text())
    line=next(l for l in CFG['lines'] if l.get('country')=='UAE')
    p,report=u.clean_route(DATA/line['route_geojson'],meta,line['cleanup'])
    raw=json.loads((DATA/line['route_geojson']).read_text())['features'][0]['geometry']['coordinates']
    np.testing.assert_allclose(p[0],u.project(raw[0],meta))
    np.testing.assert_allclose(p[-1],u.project(raw[-1],meta))
    assert len(p)>300
    assert report['loop_erased_points']>0
    assert report['max_smoothing_shift_detail_px']<.3
    from shapely.geometry import LineString
    assert LineString(p).is_simple


def test_clone_retains_live_type_and_style():
    options=CFG['country_overlays']['UAE']
    template=(DATA/options['city_template']).read_text()
    city=next(c for c in CFG['cities'] if c.get('country')=='UAE')
    text,report=u.clone_city(template,city,np.array([1920,1280]),.95/1.3,'UAE_Etihad_Rail_Edge_1')
    assert 'SAU_' not in text
    assert text.count(' = GroupOperator {')==1
    assert text.count('InstanceOutput {')==1
    assert 'CharacterOffset' not in text
    for value in ('VerticalJustificationNew = Input { Value = 3',
                  'HorizontalJustificationNew = Input { Value = 3',
                  'Font = Input { Value = "Damascus"',
                  'Style = Input { Value = "Bold"',
                  'CornerRadius = Input { Value = 0.394',
                  'Camera3D1.Transform3DOp.Rotate.Z'):
        assert value in text
    assert report['dot_z']==.00207 and report['label_z']==.01
    assert report['pop']==1670
    assert '[392]' not in text
    import tempfile
    with tempfile.NamedTemporaryFile('w',suffix='.setting') as f:
        f.write(text);f.flush()
        code='local e=setmetatable({ordered=function()return function(t)return t end end},{__index=function()return function(t)return t end end});local f=assert(io.open(PATH));local s=f:read("*a");local p=assert(loadstring("return "..s));setfenv(p,e);assert(p().Tools.UAE_City_AlGhuwaifat)'
        result=subprocess.run(['luajit','-e',code.replace('PATH',json.dumps(f.name))],capture_output=True,text=True)
        assert result.returncode==0,result.stderr


def test_virtual_framing_checks():
    report=json.loads((DATA/'uae_codex_20261026/build/uae/validation.json').read_text())
    assert not report['label_overlaps']
    assert report['route_screen_span_px'][0]<2160*.85
    assert abs(report['sau_width_screen_px_pinhole']-report['uae_width_screen_px_pinhole'])<1e-7
    assert abs(report['uae_width_screen_px_homography']/report['sau_width_screen_px_homography']-1)<.05


def test_label_offset_puts_box_beside_the_dot():
    bw,bh,gap,r=262.,104.5,8,u.RING_PX
    for side,(sx,sy) in u.SIDES.items():
        ox,oy=u.label_offset(side,gap,bw,bh)
        # box edges, station at 0,0
        x0,x1,y0,y1=ox-bw/2,ox+bw/2,oy-bh/2,oy+bh/2
        near=np.array([np.clip(0,x0,x1),np.clip(0,y0,y1)])  # box point nearest the station
        assert abs(np.linalg.norm(near)-(r+gap))<1e-9,side
        assert np.sign(ox)==sx and np.sign(oy)==sy,side


def test_clone_places_label_by_side():
    options=CFG['country_overlays']['UAE']
    template=(DATA/options['city_template']).read_text()
    city=dict(next(c for c in CFG['cities'] if c.get('country')=='UAE'),placement={'side':'n','gap':8})
    text,report=u.clone_city(template,city,np.array([1920,1280]),.95/1.3,'UAE_Etihad_Rail_Edge_1')
    ox,oy=report['offset_canvas_px']
    assert ox==0 and abs(oy-(104.5/2+u.RING_PX+8))<1e-6
    assert abs(report['offset_world'][1]-oy*report['plane_scale']/1000)<1e-12
    pivot=re.search(r'UAE_City_AlGhuwaifat_Pop = .*?Pivot = Input \{ Value = \{ ([\d.]+), ([\d.]+)',text,re.S)
    assert abs(float(pivot[2])-(.5-oy/600))<1e-7
