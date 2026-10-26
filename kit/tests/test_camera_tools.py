import json
from pathlib import Path
import sys

import numpy as np

KIT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(KIT))
import camera_story
import camera_check

CONFIG=KIT/'configs/gulf_trains.json'
STORY=KIT/'configs/gulf_trains.story.json'

def test_story_subject_resolution(tmp_path):
    cfg=json.loads(CONFIG.read_text()); data=Path(cfg['data_dir'])
    city=camera_story.resolve_story(CONFIG, _story(tmp_path,[{'frame':0,'shot':'close','subject':{'city':'riyadh'}}]))[0]
    expected=json.loads((data/'city_riyadh.json').read_text())['station_world']
    np.testing.assert_allclose(city[1],expected)
    point=camera_story.resolve_story(CONFIG, _story(tmp_path,[{'frame':0,'shot':'wide','subject':{'point':[.1,-.2]}}]))[0]
    assert point[1]==[.1,-.2]
    train=camera_story.resolve_story(CONFIG, _story(tmp_path,[{'frame':400,'shot':'follow','subject':{'train':'passenger','at':430}}]))[0]
    assert np.isfinite(train[1]).all()
    head=camera_story.resolve_story(CONFIG, _story(tmp_path,[{'frame':250,'shot':'follow','subject':{'line_head':'north','at':258}}]))[0]
    assert np.isfinite(head[1]).all()

def _story(tmp_path,items):
    path=tmp_path/'story.json'; path.write_text(json.dumps(items)); return path

def test_drift_added_before_large_punch(tmp_path):
    items=[{'frame':0,'shot':'wide','subject':{'point':[0,0]},'distance':3},
           {'frame':80,'shot':'close','subject':{'point':[.3,0]},'distance':.6}]
    beats=camera_story.resolve_story(CONFIG,_story(tmp_path,items))
    assert [x[0] for x in beats]==[0,58,80]
    assert abs(beats[1][2]-2.88)<1e-9

def test_checker_interpolation_and_motion():
    beats=[[0,[0,0],2,0,0],[10,[.1,0],2,0,0]]
    p=camera_check.interpolate(beats,[0,5,10])
    np.testing.assert_allclose(p[0,:2],[0,0]); np.testing.assert_allclose(p[-1,:2],[.1,0])
    stats,motion=camera_check.motion_stats(beats)
    assert stats['frames']==11 and len(motion)==10
    assert stats['motion_max']>0 and stats['min_height']>0

def test_camera_check_on_gulf_config():
    beats=camera_check.load_beats(CONFIG)
    stats,_=camera_check.motion_stats([b for b in beats if b[0]<=785],0,785)
    assert stats['frames']==786 and stats['distance_min']>0

