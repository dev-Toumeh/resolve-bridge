#!/usr/bin/env python3
"""Places all city labels together, measured on a real frame.

  layout_cities.py <still.png> [--fixed Riyadh]

1. Finds the station dots (white discs) in the still and fits the map ->
   screen mapping (a homography, detail px -> frame px) from them; saves it to
   screen_map.json, which mkcity.py then uses for its own side choice.
2. For every city (city_*.json), tries label spots around its dot and keeps
   the one that covers no track, no other label or dot, no flag, and stays in
   the frame; three passes so the cities settle around each other. --fixed
   cities (hand-edited by the user) keep their spot.
Prints the side and gap per city; mkcity.py takes them as --side/--gap.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

HERE = Path(__file__).resolve().parent
import sys
sys.path.insert(0, str(HERE.parents[1] / 'generators'))
from route_config import CFG as _CFG, DATA as CONFIG_DATA
TRACKS = Path(_CFG['data_dir']).expanduser() / 'tracks'
FRAME_W, FRAME_H, MARGIN = 2160, 3840, 30
FONT_PX = 110
# Flags in the gulf_trains frame at Camera3D1 (frame px, measured on the
# frame 1300 still): Kuwait, and Bahrain/Qatar at the right edge.
FLAGS = [(1520, 850, 1800, 1130), (2060, 1440, 2160, 1760)]


def dots_in(still):
    im = np.asarray(Image.open(still).convert('RGB')).astype(int)
    lab, n = ndimage.label(im.min(axis=2) > 245)
    out = []
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if 18 <= w <= 36 and 18 <= h <= 36 and (lab[sl] == i).sum() > 0.45 * w * h:
            out.append(((sl[1].start + sl[1].stop) / 2, (sl[0].start + sl[0].stop) / 2))
    return np.array(out)


def box(side, gap, bw, bh, sx, sy):
    """Label box in frame px (y down), placed like mkcity.box_offset."""
    if side in ('e', 'w'):
        dx, dy = (gap + bw / 2) * (1 if side == 'e' else -1), 0
    else:
        dx = (bw / 2 - 27) * (1 if side in ('ne', 'se') else -1)
        dy = (gap + bh / 2) * (1 if side in ('ne', 'nw') else -1)
    return (sx + dx - bw / 2, sy - dy - bh / 2, sx + dx + bw / 2, sy - dy + bh / 2)


def overlaps(a, b, pad=0):
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('still')
    ap.add_argument('--fixed', nargs='*', default=['Riyadh'])
    args = ap.parse_args()

    cities = {}
    for f in sorted(CONFIG_DATA.glob('city_*.json')):
        c = json.loads(f.read_text())
        name = c['group'].removeprefix('SAU_City_')
        text = (CONFIG_DATA / f"city_{name.lower()}.setting").read_text()
        arabic = text.split('StyledText = Input { Value = "')[1].split('"')[0]
        bw = 0.33 * FONT_PX * len(arabic.replace(' ', '')) + 44  # as mkcity.py
        cities[name] = dict(detail=np.array(c['station_detail_px']), bw=bw, bh=0.95 * FONT_PX,
                            side=c.get('side', 'ne'), gap=c.get('gap', 113))

    # Map -> frame: match each found dot to the nearest station (rough guess
    # first), then fit an affine by least squares.
    found = dots_in(args.still)
    names = list(cities)
    D = np.array([cities[n]['detail'] for n in names])
    guess = (D - D.mean(0)) * 2.31 + found.mean(0)
    pairs = [(i, int(np.argmin(np.hypot(*(found - g).T)))) for i, g in enumerate(guess)]
    # The map is a plane seen by a slightly tilted camera: a homography (DLT).
    src, dst = D[[i for i, _ in pairs]], found[[j for _, j in pairs]]
    rows = []
    for (x, y), (u, v) in zip(src, dst):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y, -u])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y, -v])
    H = np.linalg.svd(np.array(rows))[2][-1].reshape(3, 3)
    H /= H[2, 2]
    proj = lambda P: (lambda q: q[:, :2] / q[:, 2:])(np.c_[P, np.ones(len(P))] @ H.T)
    err = np.hypot(*(proj(src) - dst).T)
    print(f"mapping from {len(pairs)} dots, error max {err.max():.1f} px")
    (CONFIG_DATA / 'screen_map.json').write_text(json.dumps({'homography_detail_to_frame': H.tolist(), 'still': str(args.still)}))
    for n in names:
        cities[n]['screen'] = proj(cities[n]['detail'][None])[0]

    track = np.vstack([proj(np.vstack([np.linspace(p[i], p[i + 1], 6) for i in range(len(p) - 1)]))
                       for f in TRACKS.glob('*_paths.json')
                       for p in (np.array(q) for q in json.loads(f.read_text())['paths'])])
    tries = [(s, g) for g in (113, 80, 50, 150, 200) for s in ('ne', 'nw', 'se', 'sw')] + \
            [(s, g) for g in (35, 70, 110) for s in ('e', 'w')]
    for c in cities.values():
        c['box'] = box(c['side'], c['gap'], c['bw'], c['bh'], *c['screen'])
    for _ in range(3):
        for n, c in cities.items():
            if n in args.fixed:
                continue
            best = None
            for k, (side, gap) in enumerate(tries):
                b = box(side, gap, c['bw'], c['bh'], *c['screen'])
                m = 18
                on_track = int(((track[:, 0] > b[0] - m) & (track[:, 0] < b[2] + m) &
                                (track[:, 1] > b[1] - m) & (track[:, 1] < b[3] + m)).sum())
                hits = sum(overlaps(b, o['box'], 12) for k2, o in cities.items() if k2 != n)
                hits += sum(overlaps(b, (o['screen'][0] - 26, o['screen'][1] - 26, o['screen'][0] + 26, o['screen'][1] + 26))
                            for k2, o in cities.items() if k2 != n)
                hits += sum(overlaps(b, f) for f in FLAGS)
                outside = not (MARGIN < b[0] and b[2] < FRAME_W - MARGIN and MARGIN < b[1] and b[3] < FRAME_H - MARGIN)
                score = on_track + 1000 * hits + 10000 * outside + k * 0.01  # earlier tries preferred
                if best is None or score < best[0]:
                    best = (score, side, gap, b)
            c['score'], c['side'], c['gap'], c['box'] = best
    for n, c in cities.items():
        print(f"{n:11s} {c['side']:2s} {c['gap']:3d}  {'fixed' if n in args.fixed else 'score %.0f' % c['score']}")


if __name__ == '__main__':
    main()
