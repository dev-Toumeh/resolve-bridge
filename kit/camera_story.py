#!/usr/bin/env python3
"""Resolve a short camera story into Fusion camera beats."""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, PchipInterpolator

KIT = Path(__file__).resolve().parent
TEMPLATES = KIT / 'templates'
SHOT_DISTANCE = {'wide': 3.35, 'reveal': 2.9, 'medium': 1.3, 'close': .62,
                 'follow': .75, 'whip': 1.65}


def load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def world(detail):
    d = np.asarray(detail, dtype=float)
    return np.c_[(d[..., 0] / 3840 - .5) * 2, (.5 - d[..., 1] / 2160) * 1.125]


def along(points, s):
    arc = np.r_[0, np.cumsum(np.hypot(*np.diff(points, axis=0).T))]
    return np.array([np.interp(s, arc, points[:, 0]), np.interp(s, arc, points[:, 1])]), arc


def resolve_story(config_path, story_path):
    config_path, story_path = Path(config_path), Path(story_path)
    cfg, moments = load_json(config_path), load_json(story_path)
    data = Path(cfg['data_dir']).expanduser()
    sys.path.insert(0, str(TEMPLATES))
    import mktrain
    mktrain.HERE, mktrain.TRACKS = data, data / 'tracks'
    mktrain.KINDS = {t['kind']: dict(group=t['group'], cars=t['cars'], route=t['route'],
        appear=t['appear'], start=t['start'], end=t['end'], hide=t['hide'],
        stations=[tuple(x) for x in t.get('stations', [])]) for t in cfg['trains']}
    trains, lines = {}, {}

    def train_at(kind, frame):
        if kind not in trains:
            k = mktrain.KINDS[kind]
            pts = world(mktrain.route(k['route']))
            arc = np.r_[0, np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]
            seg = np.hypot(*np.diff(pts, axis=0).T)
            ext = {'train-electric-double-a': (1.25, 1.25), 'train-electric-double-b': (1.319, 1.319),
                   'train-electric-double-c': (1.319, 1.319), 'train-diesel-a': (1.2, 1.2),
                   'train-carriage-dirt': (1.35, 1.35), 'train-diesel-box-a': (1.473, 1.15),
                   'train-diesel-box-b': (1.45, 1.15), 'train-diesel-box-c': (1.45, 1.15),
                   'train-electric-bullet-a': (1.4, 1.4), 'train-electric-bullet-b': (1.3, 1.3),
                   'train-electric-bullet-c': (1.3, 1.3)}
            lag = sum((ext[k['cars'][i]][1] + ext[k['cars'][i+1]][0]) * .98 * 100 * 6e-5 for i in range(len(k['cars'])-1))
            anchors = [(k['start'], lag)]
            for city, f in k['stations']:
                st = np.asarray(load_json(data / f'city_{city}.json')['station_detail_px'])
                pt = world(st[None])[0]
                anchors.append((f, arc[np.hypot(*(pts-pt).T).argmin()]))
            anchors.append((k['end'], arc[-1]))
            fx, sx = np.array(anchors, float).T
            slopes = PchipInterpolator(fx, sx).derivative()(fx); slopes[0] = slopes[-1] = 0
            trains[kind] = (pts, arc, CubicHermiteSpline(fx, sx, slopes))
        pts, arc, spline = trains[kind]
        s = float(np.clip(spline(float(frame)), 0, arc[-1]))
        return along(pts, s)[0]

    def line_head(name, frame):
        if name not in lines:
            paths = load_json(data / 'tracks' / f'{name}_paths.json')['paths']
            pts = world(np.asarray(paths[0], float)); _, arc = along(pts, 0)
            reveal = next((x['reveal'] for x in cfg['lines'] if x['key'] == name), None)
            if reveal is None:
                raise ValueError(f'unknown line: {name}')
            lines[name] = (pts, arc, reveal)
        pts, arc, (start, end) = lines[name]
        u = min(1., max(0., (float(frame)-start)/(end-start))); u = u*u*(3-2*u)
        return along(pts, arc[-1]*u)[0]

    cities = {c['name'].lower(): np.array(load_json(data / c.get('anchor_file', f"city_{c['name'].lower()}.json"))['station_world'], float) for c in cfg['cities']}
    sticker_file = data / 'mining_sticker.json'
    sticker = load_json(sticker_file) if sticker_file.exists() else {}

    def point(subj, frame):
        if subj.get('user'): return None
        if 'point' in subj: return np.array(subj['point'], float)
        if 'city' in subj:
            key = subj['city'].lower()
            if key not in cities: raise ValueError(f'unknown city: {key}')
            return cities[key]
        if 'sticker' in subj:
            key = subj['sticker']
            for v in (key+'_world', 'sticker_world' if key == 'mining_sticker' else key):
                if v in sticker: return np.array(sticker[v], float)
            raise ValueError(f'unknown sticker: {key}')
        if 'train' in subj: return train_at(subj['train'], subj.get('at', frame))
        if 'line_head' in subj: return line_head(subj['line_head'], subj.get('at', frame))
        if 'between' in subj: return np.mean([point(x, frame) for x in subj['between']], axis=0)
        if 'region' in subj:
            a = np.asarray(subj['region'], float); return (a.min(0)+a.max(0))/2
        raise ValueError(f'unsupported subject: {subj}')

    resolved = []
    for m in moments:
        shot = m['shot']; subj = m['subject']; p = point(subj, m['frame'])
        if p is not None and 'offset' in m: p += np.asarray(m['offset'], float)
        default_distance = (resolved[-1]['distance'] * 1.04 if shot == 'drift' and resolved and resolved[-1]['distance'] is not None
                            else SHOT_DISTANCE.get(shot, 1.3))
        d = float(m.get('distance', default_distance))
        if 'region' in subj and 'distance' not in m:
            box = np.asarray(subj['region'], float); span = np.ptp(box, axis=0)
            aov = math.radians(19.26); req = max(span[1], span[0]/(2160/3840))/(2*math.tan(aov/2))
            d = max(d, req*1.08)
        resolved.append({'frame':int(m['frame']), 'target':None if p is None else p.tolist(), 'distance':None if p is None else d,
            'tilt':None if p is None else float(m.get('tilt', 12 if shot in ('wide','reveal') else 14)), 'roll':m.get('roll'), 'shot':shot})

    # Interpolate explicit roll anchors; endpoints default to zero.
    explicit = [(i, float(x['roll'])) for i,x in enumerate(resolved) if x['roll'] is not None]
    anchors = [(-1, 0.), *explicit, (len(resolved), 0.)]
    for i,x in enumerate(resolved):
        if x['roll'] is None:
            lo = max((a for a in anchors if a[0] < i), key=lambda a:a[0]); hi = min((a for a in anchors if a[0] > i), key=lambda a:a[0])
            x['roll'] = lo[1] + (hi[1]-lo[1])*(i-lo[0])/(hi[0]-lo[0])
    out=[]
    for i,x in enumerate(resolved):
        if i:
            prev=resolved[i-1]
            punch=x['target'] is not None and prev['target'] is not None and (abs(x['distance']-prev['distance']) > .4*prev['distance'] or np.linalg.norm(np.array(x['target'])-prev['target']) > .1)
            if x['frame']-prev['frame']>50 and punch:
                f=x['frame']-22; u=(f-prev['frame'])/(x['frame']-prev['frame'])
                t=np.array(prev['target'])*(1-u)+np.array(x['target'])*u
                d=prev['distance']*.96; tilt=prev['tilt']+(x['tilt']-prev['tilt'])*u; roll=prev['roll']+(x['roll']-prev['roll'])*u
                out.append([f,t.tolist(),d,tilt,roll])
        out.append([x['frame'],x['target'],x['distance'],x['tilt'],float(x['roll'])])
    return out


def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('config',type=Path); ap.add_argument('--story',type=Path); ap.add_argument('--write',action='store_true'); a=ap.parse_args()
    story=a.story or a.config.with_suffix('.story.json'); beats=resolve_story(a.config, story)
    print(json.dumps(beats, indent=2))
    if a.write:
        cfg=load_json(a.config); cfg.setdefault('camera',{})['beats']=beats; cfg['camera']['story']=load_json(story)
        a.config.write_text(json.dumps(cfg,indent=2)+'\n',encoding='utf-8')

if __name__=='__main__': main()
