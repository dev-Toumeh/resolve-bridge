#!/usr/bin/env python3
"""Camera moves for gulf_trains frames 0-1640, in the user's style
(skills/map-camera-moves/references/camera-moves.md).

Camera3D1 with Use Target on: keys on Translate X/Y/Z, Target X/Y and Rotate Z
(roll) at the story beats; Rotate X/Y 0. Each key is a pose: the target T on
the map, the distance d, the tilt (the camera sits south of T, leaning north)
and the roll. A roll equal to a line's heading (degrees, counter-clockwise
from north) makes that line run straight up the frame (checked on stills).
Handles: monotone cubic per value (no overshoot), eased only at the first and
last key; no holds; where the aim turns back, zoom or roll keep moving. From 785 the camera holds the
user's own framing (measured: it looks at (-0.249, -0.126) from
(0.0762, -0.0173, 2.38)), so everything after keeps its layout.

Writes camera.lua_table (keys per input, for build_camera.lua) and camera.json.
"""
import json
import math
from pathlib import Path

import numpy as np

import mktrain

HERE = Path(__file__).resolve().parent
CONFIG_DATA = mktrain.CONFIG_DATA
SOURCE_DIR = HERE
def video_data():
    return CONFIG_DATA if HERE == SOURCE_DIR else HERE
P0, T0 = (0.0761761762799, -0.017297297297297, 2.38), (-0.24928, -0.12582)


def station(city):
    return np.array(json.loads((video_data() / f'city_{city}.json').read_text())['station_world'])


def along(points, s):
    arc = np.r_[0, np.cumsum(np.hypot(*np.diff(points, axis=0).T))]
    return np.array([np.interp(s, arc, points[:, 0]), np.interp(s, arc, points[:, 1])]), arc


def heading_at(points, p, span=0.1):
    """Overall direction of travel around p (degrees, counter-clockwise from north),
    over ±span world units so small bends do not swing the camera."""
    arc = np.r_[0, np.cumsum(np.hypot(*np.diff(points, axis=0).T))]
    s = arc[int(np.hypot(*(points - p).T).argmin())]
    a, _ = along(points, max(0, s - span))
    b, _ = along(points, min(arc[-1], s + span))
    v = b - a
    return math.degrees(math.atan2(-v[0], v[1]))


def main():
    north = mktrain.world(mktrain.route('riyadh-qurayyat'))
    freight = mktrain.world(mktrain.route('jalamid-rasalkhair'))
    main_line = mktrain.world(np.array(json.loads((mktrain.TRACKS / 'north_paths.json').read_text())['paths'][0]))
    # The write-on head of the North main line (same ease as mktracks.py, 200-340).
    ease = lambda u: u * u * (3 - 2 * u)
    _, arc = along(main_line, 0)
    head = lambda f: along(main_line, arc[-1] * ease(min(1, max(0, (f - 200) / 140))))[0]
    allnorth = np.vstack([mktrain.world(np.array(p)) for p in json.loads((mktrain.TRACKS / 'north_paths.json').read_text())['paths']])
    centre_north = (allnorth.min(0) + allnorth.max(0)) / 2
    gulf, saudi = np.array([-0.05, -0.09]), np.array([-0.13, -0.07])
    R, Q, Hl, J, Qu, RAK = (station(c) for c in ('riyadh', 'qassim', 'hail', 'jouf', 'qurayyat', 'rasalkhair'))
    roll = lambda pts, p, k=0.8: k * heading_at(pts, p)
    Ah, Dm, Mk, Jd, Md = (station(c) for c in ('ahsa', 'dammam', 'makkah', 'jeddah', 'madinah'))
    east, har = mktrain.world(mktrain.route('riyadh-dammam')), mktrain.world(mktrain.route('makkah-madinah'))
    _, earc = along(east, 0)
    _, harc = along(har, 0)
    # The trains' fronts, roughly (as mktrain: eased from start to end frame).
    east_at = lambda f: along(east, earc[-1] * ease(min(1, max(0, (f - 796) / 177))))[0]
    haramain_at = lambda f: along(har, harc[-1] * ease(min(1, max(0, (f - 1189) / 69))))[0]
    # Freight front around 650 (as mktrain: cubic, eased, 590 -> 706).
    _, farc = along(freight, 0)
    f660 = along(freight, 0.0309 + (farc[-1] - 0.0309) * ease((660 - 590) / 116))[0]

    # frame: (target, distance, tilt deg, roll deg). The user's camera never
    # stops and never whips round (2026-10-25: "I expect always continuous
    # movement" / "you feel there is cuts between the sections"):
    # - where the aim must turn back (end of a follow), the pan slows to zero
    #   there while zoom or roll keep moving, so the camera is never still;
    # - roll is one slow drift (no zig-zag), tilt modest.
    beats = [
        (0,   gulf, 2.9, 8, -4),                                  # "How does the Gulf rail network look?"
        (60,  gulf + [-0.03, 0.005], 2.55, 10, 0),                # drifting in
        (117, saudi, 1.95, 12, 8),                                # "Let's start with Saudi Arabia"
        (160, (saudi + R) / 2, 1.6, 13, 14),                      # on towards Riyadh
        (200, R, 1.35, 14, 20),                                   # North line starts at Riyadh
        (250, head(258), 1.42, 14, 24),                           # follow the line's growing end
        (300, head(306), 1.52, 14, 27),
        (335, head(326), 1.75, 13, 28),                           # aim slows at the far end, zoom keeps opening
        (365, centre_north, 2.05, 12, 26),                        # whole North network
        (400, R, 1.08, 14, 24),                                   # down onto Riyadh as the train appears (aim turns here, zoom moving)
        (430, Q, 1.02, 15, 23),                                   # Al-Qassim
        (470, Hl, 1.02, 15, 22),                                  # Ha'il
        (490, J, 1.03, 15, 21),                                   # Al-Jouf
        (540, Qu, 1.06, 15, 18),                                  # Al-Qurayyat (zoom already opening)
        (580, (Qu + centre_north) / 2, 1.4, 14, 12),              # easing out
        (620, centre_north + [0.02, 0.02], 2.05, 12, 4),          # wide: freight leaves the mines
        (660, f660, 1.65, 13, -6),                                # with the freight
        (706, RAK, 1.05, 14, -12),                                # Ras Al-Khair (aim settles, zoom pushing)
        (742, RAK, 0.92, 14, -6),                                 # still pushing, roll easing back
        (785, None, None, None, 0),                               # through the user's framing as East appears
        # 785-1640: East, the crossing west, Haramain, the Landbridge; the
        # camera keeps drifting and settles back on the user's framing by 1640.
        (835, east_at(835) + [0.02, 0.0], 1.45, 13, -6),          # East draws in (785-815), the train sets off
        (895, east_at(895), 1.2, 14, -10),                        # with the East train
        (960, (Ah + Dm) / 2, 1.05, 14, -16),                      # Dammam 948 / Al-Ahsa 973 (roll still turning)
        (1010, (Ah + Dm) / 2 + [-0.04, -0.01], 1.5, 13, -22),     # easing out
        (1090, (R + Mk) / 2, 2.3, 10, -4),                        # long drift west across the country
        (1150, Mk + [0.03, 0.02], 1.5, 12, 2),                    # towards the Red Sea
        (1190, Mk, 1.08, 14, 5),                                  # Haramain appears (1179), the train leaves Makkah
        (1225, haramain_at(1225), 1.05, 14, 6),                   # past Jeddah
        (1258, Md, 1.05, 14, 6),                                  # Madinah
        (1310, Md + [0.04, -0.04], 1.55, 13, 2),                  # easing out
        (1400, (R + Jd) / 2 + [0.0, 0.03], 2.15, 11, -4),         # Riyadh to Jeddah in one frame
        (1480, (R + Jd) / 2, 2.02, 11, -11),                      # the Landbridge draws in (1458-1500)
        (1560, (R + Jd) / 2 + [0.03, 0.02], 2.12, 10, -16),        # still pushing in, roll already easing back
        (1640, None, None, None, 0),                              # back on the user's framing before the UAE (1659)
    ]
    keys = {k: [] for k in ('Translate.X', 'Translate.Y', 'Translate.Z', 'Target.X', 'Target.Y', 'Rotate.Z')}
    for f, T, d, tilt, rz in beats:
        if T is None:
            P, T = P0, np.array(T0)
        else:
            th = math.radians(tilt)
            P = (T[0], T[1] - d * math.sin(th), d * math.cos(th))
        for k, v in zip(keys, (P[0], P[1], P[2], T[0], T[1], rz)):
            keys[k].append((f, float(v)))

    def handles(seq):
        """Smooth keys like Fusion's Spline "Smooth" (S), as the user keys them
        (Kuwait: 26 of 34 distance keys flow through): the slope at each key comes
        from its neighbours (next minus previous), so the camera keeps moving
        through every key and turn; a key equal to a neighbour is a hold (flat).
        Eased (flat) only at the first and last key. Handles a third of the way to
        the neighbouring keys, relative to the key (SetKeyFrames wants relative)."""
        fr = np.array([f for f, _ in seq], float)
        vals = np.array([v for _, v in seq], float)
        slope = np.zeros(len(seq))
        for i in range(1, len(seq) - 1):
            hold = abs(vals[i] - vals[i - 1]) < 1e-9 or abs(vals[i] - vals[i + 1]) < 1e-9
            slope[i] = 0 if hold else (vals[i + 1] - vals[i - 1]) / (fr[i + 1] - fr[i - 1])
        out = []
        for i, (f, v) in enumerate(seq):
            k = {'f': f, 'v': v}
            # spline:SetKeyFrames() takes handles RELATIVE to their key (frames,
            # value), unlike the absolute ones a .comp file stores; absolute
            # handles made every segment bulge and snap onto the next key.
            if i > 0:
                dl = (f - seq[i - 1][0]) / 3
                k['LH'] = (-dl, -slope[i] * dl)
            if i < len(seq) - 1:
                dr = (seq[i + 1][0] - f) / 3
                k['RH'] = (dr, slope[i] * dr)
            out.append(k)
        return out

    lua = []
    for k, seq in keys.items():
        items = []
        for h in handles(seq):
            parts = [f"{h['v']:.7g}"]
            if 'LH' in h:
                parts.append(f"LH = {{ {h['LH'][0]:.4f}, {h['LH'][1]:.7g} }}")
            if 'RH' in h:
                parts.append(f"RH = {{ {h['RH'][0]:.4f}, {h['RH'][1]:.7g} }}")
            items.append(f"[{h['f']}] = {{ {', '.join(parts)} }}")
        lua.append(f'["Transform3DOp.{k}"] = {{ {", ".join(items)} }}')
    (video_data() / 'camera.lua_table').write_text("{ " + ",\n".join(lua) + " }\n")
    (video_data() / 'camera.json').write_text(json.dumps({k: v for k, v in keys.items()}, indent=1))
    for f, T, d, tilt, rz in beats:
        print(f, None if T is None else [round(x, 3) for x in T], d, tilt, round(rz, 1))


if __name__ == '__main__':
    main()
