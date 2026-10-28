#!/usr/bin/env python3
"""A train riding the cleaned track, as one Fusion group with one output.

  python3 mktrain.py passenger   # SAU_North_Train: Riyadh -> Al-Qurayyat
  python3 mktrain.py freight     # SAU_North_Freight: Al-Jalamid -> Ras Al-Khair
  python3 mktrain.py east        # SAU_East_Train: Riyadh -> Al-Ahsa -> Dammam
  python3 mktrain.py haramain    # SAU_Haramain_Train: Makkah -> Jeddah -> Madinah
  python3 mktrain.py uae         # UAE_Train: Al-Ghuwaifat -> Fujairah

- Route: tracks/north_paths.json (main path Riyadh -> Al-Jalamid,
  branches to Ras Al-Khair and Al-Qurayyat), in satellite_detail px, turned
  into map-plane world units like the tracks (scale 2 over 3840x2160).
- Each car has its own mover (a Transform3D with keys on every frame), placed
  on the route a car length behind the one in front, turned to the track, so
  all cars stay on the rails through curves. Kenney models: origin at the
  base, length along +Z (forward), up +Y; FBX units are 100x the OBJ ones.
- Timing: the front car passes the stations at the given frames; between them
  a monotone cubic gives smooth speed, easing in at the start and out at the end.
- Pops in like the cities (0 -> 1.15 -> 1 over 8 frames) and out at --hide.

Writes train_<kind>.setting and train_<kind>.json.
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, PchipInterpolator

HERE = Path(__file__).resolve().parent
import sys
sys.path.insert(0, str(HERE.parents[1] / 'generators'))
from route_config import CFG as _CFG, DATA as CONFIG_DATA
SOURCE_DIR = HERE
def video_data():
    # kit/build.py loads these templates and replaces HERE with its temp output.
    return CONFIG_DATA if HERE == SOURCE_DIR else HERE
TRACKS = Path(_CFG['data_dir']).expanduser() / 'tracks'
MODELS = Path.home() / 'edit-projects/general/3d-objects/kenney_train-kit/Models/FBX format'
COLORMAP = 'f3c7b0df-b672-46b4-9911-aca0863deb5e'  # colormap.png in the media pool
SCALE = 6e-05          # as the old train: a car ~67 screen px long, ~34 px wide
Z = 0.0025             # above the station dots (0.00207), below the labels (0.01)

# Car extents along the model's Z (OBJ units, measured): front (+Z) and back.
EXTENT = {'train-electric-double-a': (1.25, 1.25), 'train-electric-double-b': (1.319, 1.319),
          'train-electric-double-c': (1.319, 1.319), 'train-diesel-a': (1.2, 1.2), 'train-carriage-dirt': (1.35, 1.35),
          'train-electric-bullet-a': (1.4, 1.4), 'train-electric-bullet-b': (1.3, 1.3), 'train-electric-bullet-c': (1.3, 1.3),
          'train-diesel-box-a': (1.473, 1.15), 'train-diesel-box-b': (1.45, 1.15), 'train-diesel-box-c': (1.45, 1.15)}

KINDS = {
    'bahrain': dict(group='BHR_Train', scale=1.2e-05, cars=['train-electric-double-a', 'train-electric-double-b', 'train-electric-double-c'],
                    appear=2970, start=2975, end=3020, hide=3030, route='manama-dammam', stations=[]),
    'qatar': dict(group='QAT_Train', scale=3e-05, cars=['train-electric-double-a', 'train-electric-double-b', 'train-electric-double-c'],
                  appear=2881, start=2885, end=2938, hide=2945, route='doha-alahsa', stations=[]),
    # group, cars, route, frames: appear (pop starts), start (leaves), end (front
    # car at the route's end), hide (pop out ends), stations (city json, frame).
    'passenger': dict(group='SAU_North_Train', cars=['train-electric-double-a', 'train-electric-double-b', 'train-electric-double-c'],
                      appear=392, start=400, hide=785, route='riyadh-qurayyat',
                      stations=[('qassim', 430), ('hail', 470), ('jouf', 490)], end=540),
    'freight': dict(group='SAU_North_Freight', cars=['train-diesel-a', 'train-carriage-dirt', 'train-carriage-dirt'],
                    appear=582, start=590, hide=785, route='jalamid-rasalkhair', stations=[], end=706),
    # East and Haramain follow the track (user's choice, 2026-10-25): stations
    # in route order, the last one reached at its spoken frame; each disappears
    # when the next line appears (Haramain 1179, Landbridge 1458).
    'east': dict(group='SAU_East_Train', cars=['train-diesel-box-a', 'train-diesel-box-b', 'train-diesel-box-c'],
                 appear=788, start=796, hide=1179, route='riyadh-dammam', stations=[], end=973),
    'haramain': dict(group='SAU_Haramain_Train', cars=['train-electric-bullet-a', 'train-electric-bullet-b', 'train-electric-bullet-c'],
                     appear=1181, start=1189, hide=1458, route='makkah-madinah', stations=[], end=1258),
    # UAE (user's frames, 2026-10-26): on Al-Ghuwaifat at 1847, at Fujairah at
    # 1925, out with the UAE labels (their fade starts at 2000, gone at 2006).
    'uae': dict(group='UAE_Train', cars=['train-diesel-box-a', 'train-diesel-box-b', 'train-diesel-box-c'],
                appear=1847, start=1847, hide=2006, route='alghuwaifat-fujairah', stations=[], end=1925),
    # Kuwait timings are placeholders pending the user's final frames.
    'kuwait': dict(group='KWT_Train', scale=3e-05, cars=['train-electric-double-a', 'train-electric-double-b', 'train-electric-double-c'],
                   appear=2686, start=2690, end=2730, hide=2751, route='kuwaitcity-rasalkhair', stations=[]),
}


def route(name):
    paths = lambda line: [np.array(p) for p in json.loads((TRACKS / f'{line}_paths.json').read_text())['paths']]
    join = lambda a, b: np.vstack([a, b[1:]])
    near = lambda p, q: int(np.hypot(*(p - q).T).argmin())
    station = lambda city: np.array(json.loads((video_data() / f'city_{city}.json').read_text())['station_detail_px'])
    if name == 'manama-dammam':
        return join(paths('bhr')[0], paths('bhr_saudi_link')[0])
    if name == 'doha-alahsa':
        # Qatar line to the Salwa junction, then the Saudi section on to Al-Ahsa.
        return join(paths('qat')[0], paths('salwa_alahsa')[0])
    if name == 'riyadh-dammam':
        # The direct Riyadh - Al-Ahsa line (via Al-Kharj), then the main line
        # from Al-Ahsa to Dammam's station.
        main, direct = paths('east')
        return join(direct, main[near(main, direct[-1]):near(main, station('dammam')) + 1])
    if name == 'kuwaitcity-nuwaiseeb':
        return paths('kwt')[0]
    if name == 'kuwaitcity-rasalkhair':
        # Kuwait line, then the future link to the Saudi line at Ras Al-Khair.
        return join(paths('kwt')[0], paths('saudi_link')[0])
    if name == 'alghuwaifat-fujairah':
        return paths('uae')[0]
    if name == 'makkah-madinah':
        return paths('haramain')[0]
    main, rak, qur = paths('north')
    if name == 'riyadh-qurayyat':
        return join(main[:near(main, qur[0]) + 1], qur)
    if name == 'jalamid-rasalkhair':
        return join(main[near(main, rak[0]):][::-1], rak)
    raise ValueError(name)


def world(d):
    return np.c_[(d[:, 0] / 3840 - 0.5) * 2, (0.5 - d[:, 1] / 2160) * 1.125]


def keys(name, frames, values, linear=True):
    k = ", ".join(f"[{f}] = {{ {v:.7g}, Flags = {{ Linear = true }} }}" for f, v in zip(frames, values))
    return f"\t\t\t\t{name} = BezierSpline {{ SplineColor = {{ Red = 220, Green = 220, Blue = 220 }}, KeyFrames = {{ {k} }}, }},"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('kind', choices=KINDS)
    args = ap.parse_args()
    K = KINDS[args.kind]
    G = K['group']

    pts = world(route(K['route']))
    seg = np.hypot(*np.diff(pts, axis=0).T)
    arc = np.r_[0, np.cumsum(seg)]
    at = lambda s: np.c_[np.interp(s, arc, pts[:, 0]), np.interp(s, arc, pts[:, 1])]
    scale = K.get('scale', SCALE)  # a short route at close zoom needs a smaller train
    ext = [np.array(EXTENT[m]) * 100 * scale for m in K['cars']]  # FBX = 100 x OBJ
    lengths = [f + b for f, b in ext]
    # Front car origin to each car's origin: this car's back + the next one's front (coupled).
    lag = np.r_[0, np.cumsum([(a[1] + b[0]) * 0.98 for a, b in zip(ext, ext[1:])])]

    # Front car: whole train on the rails at the start (last car on the first
    # station), front car at the route's end at K['end'].
    anchors = [(K['start'], lag[-1])]
    for city, frame in K['stations']:
        st = world(np.array([json.loads((video_data() / f'city_{city}.json').read_text())['station_detail_px']]))[0]
        anchors.append((frame, arc[int(np.hypot(*(pts - st).T).argmin())]))
    anchors.append((K['end'], arc[-1]))
    fx, sx = np.array(anchors, float).T
    slopes = PchipInterpolator(fx, sx).derivative()(fx)
    slopes[0] = slopes[-1] = 0  # ease in and out
    s_of = CubicHermiteSpline(fx, sx, slopes)

    frames = np.arange(K['start'], K['end'] + 1)
    front = np.clip(s_of(frames), 0, arc[-1])
    tools, names = [], []
    pop = [(K['appear'], 0), (K['appear'] + 5, 1.15), (K['appear'] + 8, 1),
           (K['hide'] - 6, 1), (K['hide'] - 3, 1.1), (K['hide'], 0)]
    tools.append(keys(f"{G}_PopScale", [f for f, _ in pop], [max(v * scale, 1e-9) for _, v in pop]))
    report = {'group': G, 'route_world_len': float(arc[-1]), 'anchors': anchors, 'cars': []}
    for i, (model, d) in enumerate(zip(K['cars'], lag), 1):
        s = np.clip(front - d, 0, arc[-1])
        xy = at(s)
        # Heading from the track around the car (over its length), unwrapped.
        ahead, behind = at(np.clip(s + lengths[i - 1] / 2, 0, arc[-1])), at(np.clip(s - lengths[i - 1] / 2, 0, arc[-1]))
        v = ahead - behind
        heading = np.degrees(np.unwrap(np.arctan2(-v[:, 0], v[:, 1])))
        # Hold the first and last pose before/after the run.
        fr = np.r_[K['appear'], frames, K['hide']]
        X, Y, H = np.r_[xy[0, 0], xy[:, 0], xy[-1, 0]], np.r_[xy[0, 1], xy[:, 1], xy[-1, 1]], np.r_[heading[0], heading, heading[-1]]
        N = f"{G}_Car{i}"
        tools += [keys(f"{N}_X", fr, X), keys(f"{N}_Y", fr, Y), keys(f"{N}_Heading", fr, H)]
        tools.append(f"""\t\t\t\t{N} = SurfaceFBXMesh {{ NameSet = true, Inputs = {{
\t\t\t\t\tImportFile = Input {{ Value = "{MODELS / (model + '.fbx')}", }},
\t\t\t\t\tMaterialInput = Input {{ SourceOp = "{G}_Texture", Source = "Output", }},
\t\t\t\t}}, }},""")
        tools.append(f"""\t\t\t\t{N}_Move = Transform3D {{ NameSet = true, Inputs = {{
\t\t\t\t\tSceneInput = Input {{ SourceOp = "{N}", Source = "Output", }},
\t\t\t\t\t["Transform3DOp.Translate.X"] = Input {{ SourceOp = "{N}_X", Source = "Value", }},
\t\t\t\t\t["Transform3DOp.Translate.Y"] = Input {{ SourceOp = "{N}_Y", Source = "Value", }},
\t\t\t\t\t["Transform3DOp.Translate.Z"] = Input {{ Value = {Z}, }},
\t\t\t\t\t["Transform3DOp.Rotate.X"] = Input {{ Value = -90, }},
\t\t\t\t\t["Transform3DOp.Rotate.Y"] = Input {{ Value = 180, }},
\t\t\t\t\t["Transform3DOp.Rotate.Z"] = Input {{ SourceOp = "{N}_Heading", Source = "Value", }},
\t\t\t\t\t["Transform3DOp.Scale.X"] = Input {{ SourceOp = "{G}_PopScale", Source = "Value", }},
\t\t\t\t}}, }},""")
        names.append(N)
        report['cars'].append({'model': model, 'lag': float(d), 'heading_range': [float(heading.min()), float(heading.max())]})
    tools.append(f"""\t\t\t\t{G}_Texture = MediaIn {{ NameSet = true, Inputs = {{ MediaID = Input {{ Value = "{COLORMAP}", }}, GlobalOut = Input {{ Value = 3478, }}, Loop = Input {{ Value = 1, }}, }}, }},""")
    merge = " ".join(f'SceneInput{i} = Input {{ SourceOp = "{n}_Move", Source = "Output", }},' for i, n in enumerate(names, 1))
    tools.append(f"\t\t\t\t{G}_Merge = Merge3D {{ NameSet = true, Inputs = {{ {merge} }}, }},")
    group = (f"\t\t{G} = GroupOperator {{ NameSet = true,\n"
             f'\t\t\tOutputs = {{ MainOutput1 = InstanceOutput {{ SourceOp = "{G}_Merge", Source = "Output", }}, }},\n'
             f"\t\t\tViewInfo = GroupInfo {{ Pos = {{ 0, 0 }} }},\n\t\t\tTools = ordered() {{\n" + "\n".join(tools) + "\n\t\t\t},\n\t\t},")
    (video_data() / f'train_{args.kind}.setting').write_text("{\n\tTools = ordered() {\n" + group + "\n\t},\n}\n")
    report['inner'] = [f"{G}_Texture", f"{G}_Merge"] + [x for n in names for x in (n, f"{n}_Move")]
    (video_data() / f'train_{args.kind}.json').write_text(json.dumps(report, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k != 'inner'}))


if __name__ == '__main__':
    main()
