#!/usr/bin/env python3
"""Preview of the stroked track style on the satellite map, outside Resolve.

Draws every line's cleaned paths (tracks/<line>_paths.json) the way the Fusion
comp does: all sleepers, then all rail edges, then all rail centres; sleepers
are rigid rectangles at equal arc-length steps (dash 0.19 W, gap 0.38 W), so
they never bend into wedges. W is in output pixels, like on screen.

  preview_style.py <out.png> <cx> <cy> <px_per_detail_px> [W] [width height]

cx, cy: centre in satellite_detail pixels. Run with  .venv/bin/python.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from route_config import DATA, MAP_PACKAGE
DETAIL = MAP_PACKAGE / 'images/satellite_detail.png'
TRACKS = DATA / 'tracks'
# Base colour per line, as set in the comp's <CC>_<Line>_Track_Color controls.
COLOURS = {'north': (1.0, 0.22, 0.2), 'east': (0.25, 0.42, 0.35),
           'haramain': (0.2, 0.6, 1.0), 'landbridge': (1.0, 1.0, 1.0)}
DARKEN, LIGHTEN = 0.45, 0.80
SS = 2  # supersampling


def shades(c):
    sleeper = tuple(v * (1 - DARKEN) for v in c)
    centre = tuple(v + (1 - v) * LIGHTEN for v in c)
    return [tuple(int(255 * min(1, v)) for v in s) for s in (sleeper, c, centre)]


def sleepers(dr, p, W, colour):
    seg = np.diff(p, axis=0)
    seglen = np.hypot(*seg.T)
    d = np.r_[0, np.cumsum(seglen)]
    dash, period = 0.19 * W, 0.57 * W
    for s in np.arange(period / 2, d[-1], period):
        i = min(np.searchsorted(d, s) - 1, len(seg) - 1)
        i = max(i, 0)
        t = (s - d[i]) / (seglen[i] or 1)
        c = p[i] + seg[i] * t
        # Tangent over a short window so a sleeper follows the curve, rigid.
        a = np.interp(s - W / 2, d, p[:, 0]), np.interp(s - W / 2, d, p[:, 1])
        b = np.interp(s + W / 2, d, p[:, 0]), np.interp(s + W / 2, d, p[:, 1])
        u = np.subtract(b, a)
        u = u / (np.hypot(*u) or 1)
        n = np.array([-u[1], u[0]])
        corners = [c + u * sx * dash / 2 + n * sy * W / 2 for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        dr.polygon([tuple(q) for q in corners], fill=colour)


def main(argv):
    out, cx, cy, scale = argv[0], *map(float, argv[1:4])
    W = float(argv[4]) if len(argv) > 4 else 32
    w, h = (int(argv[5]), int(argv[6])) if len(argv) > 6 else (2160, 2160)
    base = Image.open(DETAIL).convert('RGB')
    # Map crop scaled to the output.
    box = (cx - w / 2 / scale, cy - h / 2 / scale, cx + w / 2 / scale, cy + h / 2 / scale)
    img = base.transform((w * SS, h * SS), Image.EXTENT, box, Image.BICUBIC)
    dr = ImageDraw.Draw(img)
    lines = {}
    for name in COLOURS:
        data = json.loads((Path(__file__).parent / f'{name}_paths.json').read_text())
        lines[name] = [(np.array(p) - [box[0], box[1]]) * scale * SS for p in data['paths']]
    Ws = W * SS
    for layer in range(3):
        for name, paths in lines.items():
            colour = shades(COLOURS[name])[layer]
            for p in paths:
                if layer == 0:
                    sleepers(dr, p, Ws, colour)
                else:
                    width = Ws * (0.56 if layer == 1 else 0.31)
                    pts = [tuple(q) for q in p]
                    dr.line(pts, fill=colour, width=max(1, round(width)), joint='curve')
                    # Butt ends would show the line as cut; PIL has no caps, so
                    # nothing extra is drawn at the ends.
    img.resize((w, h), Image.LANCZOS).save(out)


if __name__ == '__main__':
    main(sys.argv[1:])
