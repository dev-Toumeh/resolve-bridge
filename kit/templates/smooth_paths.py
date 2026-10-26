#!/usr/bin/env python3
"""Clean railway paths for the stroked track style (gulf_trains, 2026-10-25).

Reads each line's route GeoJSON, projects it to satellite_detail pixels (the
map package's own transform), joins its sections into as few long paths as
possible, and cleans them:
  - drops dead-end spurs shorter than SPUR_KM (station sidings),
  - cuts out small loops (balloon loops, pigtails) where a path comes back
    within LOOP_TOUCH_PX of itself after LOOP_MIN_PX..LOOP_MAX_PX of track,
  - smooths jitter with a Gaussian of SIGMA_PX, ends pinned,
  - snaps branch ends onto the smoothed path they join, so junctions meet.
Writes tracks/<line>_paths.json ({"paths": [[[x, y], ...], ...]} in detail
pixels, x right, y down) and tracks/<line>_preview.png.

Run from the repo root: .venv/bin/python generators/smooth_paths.py
"""
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0, str(ROOT / 'generators'))
from route_config import DATA, MAP_PACKAGE, ROUTES
LINES = ROUTES
KM_PER_PX = 1.886579  # detail pixel size (metadata meters_per_pixel / 1000)
STEP_PX = 0.2         # resampling step (~380 m)
SPUR_KM = 3.0
LOOP_TOUCH_PX = 0.35
LOOP_MIN_PX, LOOP_MAX_PX = 2.0, 30.0
SIGMA_PX = 3.0        # ~6 km
HOOK_MAX_PX = 12      # ~22 km
END_STRAIGHT_PX = 10  # ~19 km
SNAP_PX = 0.05        # section ends closer than this are the same node
# Minimum curve radius = 1 x track width (spec: ~1.5 W; 1.5 W moved North up
# to 38 km off its track, so 1 W with a 4 px cap; rigid sleepers only crowd). The track is W = 32 screen px
# (16 px at 1080p on the 2160-wide frame); Camera3D1 shows ~2.31 screen px per
# detail px, so W ~ 13.9 px. Change with the camera.
RMIN_PX = 14.0
MAX_TURN_DEG = 60
MAX_SHIFT_PX = 4.0   # about 0.3 track width


def projector():
    t = json.loads((MAP_PACKAGE / 'json/metadata.json').read_text())['detail']['pixel_transform']
    ox, oy = t['origin_top_left_mercator']
    mx, my = t['meters_per_pixel_x'], t['meters_per_pixel_y']

    def project(lon, lat):
        x = 6378137 * math.radians(lon)
        y = 6378137 * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
        return ((x - ox) / mx, (oy - y) / my)
    return project


def length(p):
    return float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())


def resample(p, step=STEP_PX):
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    keep = np.r_[True, np.diff(d) > 1e-9]
    p, d = p[keep], d[keep]
    n = max(2, int(math.ceil(d[-1] / step)) + 1)
    s = np.linspace(0, d[-1], n)
    return np.c_[np.interp(s, d, p[:, 0]), np.interp(s, d, p[:, 1])]


def sections(path):
    project = projector()
    out = []
    for f in json.loads(path.read_text())['features']:
        g = f['geometry']
        for coords in ([g['coordinates']] if g['type'] == 'LineString' else g['coordinates']):
            out.append(np.array([project(*c[:2]) for c in coords]))
    return out


def direction(p, at_end, span=8.0):
    """Unit direction of the path over its first/last `span` px."""
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    if at_end:
        q = p[np.searchsorted(d, d[-1] - span).clip(0, len(p) - 1)]
        v = p[-1] - q
    else:
        v = p[np.searchsorted(d, span).clip(0, len(p) - 1)] - p[0]
    return v / (np.hypot(*v) or 1)


def turn(incoming, outgoing):
    """Angle in degrees between arriving along one piece and leaving on the next."""
    c = float(np.dot(direction(incoming, True), direction(outgoing, False)))
    return math.degrees(math.acos(max(-1, min(1, c))))


def trails(secs):
    """Joins sections at shared ends into long trails (longest first)."""
    nodes = []

    def node(pt):
        for i, q in enumerate(nodes):
            if np.hypot(*(pt - q)) < SNAP_PX:
                return i
        nodes.append(pt)
        return len(nodes) - 1
    edges = [(node(s[0]), node(s[-1]), s) for s in secs]
    degree = lambda n: sum((a == n) + (b == n) for a, b, _ in edges)
    # Station sidings: short sections with a dead end, hanging off a junction.
    edges = [e for e in edges
             if not (length(e[2]) * KM_PER_PX < SPUR_KM
                     and min(degree(e[0]), degree(e[1])) == 1 and max(degree(e[0]), degree(e[1])) >= 3)]
    found = []
    unused = set(range(len(edges)))
    while unused:
        best = (0, None)

        def walk(n, seen, used, chain, total):
            nonlocal best
            if total > best[0]:
                best = (total, list(chain))
            for i in unused - used:
                a, b, s = edges[i]
                nxt = b if a == n else a
                # Simple paths only: a path never comes back to a junction.
                if n in (a, b) and nxt not in seen:
                    pts = s if a == n else s[::-1]
                    # Go straight on through a junction, never round a sharp
                    # corner onto a branch (rounding it would move the track).
                    if chain and turn(chain[-1], pts) > MAX_TURN_DEG:
                        continue
                    walk(nxt, seen | {nxt}, used | {i}, chain + [pts], total + length(s))
        for n in {x for i in unused for x in edges[i][:2]}:
            walk(n, frozenset([n]), frozenset(), [], 0)
        if best[1] is None or best[0] < 1.0:
            break  # only zero-length links are left
        chain = best[1]
        # Chain pieces are the edges' arrays or reversed views of them.
        used = {i for i in unused if any(np.shares_memory(edges[i][2], c) for c in chain)}
        unused -= used
        found.append(np.vstack([chain[0]] + [c[1:] for c in chain[1:]]))
    return found


def drop_loops(p):
    """Removes stretches where the path returns close to itself (loops, pigtails)."""
    i = 0
    while i < len(p):
        lo, hi = i + int(LOOP_MIN_PX / STEP_PX), i + int(LOOP_MAX_PX / STEP_PX)
        near = np.where(np.hypot(*(p[lo:hi] - p[i]).T) < LOOP_TOUCH_PX)[0]
        if len(near):
            j = lo + near[-1]
            p = np.vstack([p[:i + 1], p[j + 1:]])
        i += 1
    # A hook at a line end (a pigtail or a station curve that never closes):
    # trim the end while its last 4 px turn more than 60 degrees away from the
    # track 8-20 px before the end, by at most HOOK_MAX_PX.
    def heading(q, d, s0, s1):
        i0, i1 = np.searchsorted(d, d[-1] - s0), np.searchsorted(d, d[-1] - s1)
        v = q[min(i1, len(q) - 1)] - q[min(i0, len(q) - 1)]
        return v / (np.hypot(*v) or 1)
    # Then make the last END_STRAIGHT_PX straight towards the end point: the
    # zig-zags OSM has in station throats read as hooks at track width.
    for _ in range(2):
        n = int(END_STRAIGHT_PX / STEP_PX)
        if len(p) > 3 * n:
            t = np.linspace(0, 1, n + 1)[:, None]
            p = np.vstack([p[:-n - 1], p[-n - 1] * (1 - t) + p[-1] * t])
        p = p[::-1]
    for _ in range(2):
        trimmed = 0
        while trimmed < HOOK_MAX_PX and len(p) > int(40 / STEP_PX):
            d = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
            if np.dot(heading(p, d, 20, 8), heading(p, d, 4, 0)) > math.cos(math.radians(60)):
                break
            p = p[:-int(1 / STEP_PX)]
            trimmed += 1
        p = p[::-1]
    return p


def smooth(p, sigma=SIGMA_PX):
    r = int(3 * sigma / STEP_PX)
    if len(p) < 3:
        return p
    # Point reflection at both ends keeps the end positions and directions.
    pad = np.vstack([2 * p[0] - p[r:0:-1], p, 2 * p[-1] - p[-2:-r - 2:-1]])
    x = np.arange(-r, r + 1) * STEP_PX
    w = np.exp(-x * x / (2 * sigma * sigma))
    w /= w.sum()
    out = np.c_[np.convolve(pad[:, 0], w, 'valid'), np.convolve(pad[:, 1], w, 'valid')]
    out[0], out[-1] = p[0], p[-1]
    return out


def radii(p, rmin):
    """Circumradius at each point through its neighbours rmin/3 away."""
    k = max(2, int(rmin / 3 / STEP_PX))
    r = np.full(len(p), np.inf)
    if len(p) <= 2 * k:
        return r
    a, b, c = p[:-2 * k], p[k:-k], p[2 * k:]
    ab, bc, ca = np.hypot(*(b - a).T), np.hypot(*(c - b).T), np.hypot(*(a - c).T)
    cross = np.abs((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0])
    r[k:-k] = np.where(cross > 1e-12, ab * bc * ca / (2 * np.maximum(cross, 1e-12)), np.inf)
    return r


def round_tight_curves(p, rmin=RMIN_PX):
    """Rounds only the curves tighter than rmin: a heavier smoothing is blended
    in around them, so straight runs and wide curves keep their place."""
    start = p
    sigma = rmin * 0.4
    for _ in range(8):
        tight = (radii(p, rmin) < rmin).astype(float)
        if not tight.any():
            break
        # Spread the blend weight about rmin along the track, then soften it.
        n = int(rmin / STEP_PX)
        w = np.convolve(tight, np.ones(2 * n + 1), 'same').clip(0, 1)
        w = np.convolve(w, np.ones(n) / n, 'same')[:, None]
        p = p * (1 - w) + smooth(p, sigma) * w
        # Keep the paths: no point moves more than MAX_SHIFT_PX; a real corner
        # sharper than that stays a little tight.
        shift = p - start
        size = np.hypot(*shift.T)[:, None]
        p = start + shift * np.minimum(1, MAX_SHIFT_PX / np.maximum(size, 1e-9))
        sigma *= 1.3
    return p


def nearest_on(paths, pt):
    best = (1e9, None)
    for q in paths:
        d = np.hypot(*(q - pt).T)
        i = int(d.argmin())
        if d[i] < best[0]:
            best = (d[i], q[i])
    return best


def snap_end(p, target, at_start):
    """Moves one end onto target, fading the shift out over ~6 px of track."""
    p = p.copy()
    n = min(len(p), int(6 / STEP_PX))
    fade = np.linspace(1, 0, n)[:, None]
    if at_start:
        p[:n] += (target - p[0]) * fade
    else:
        p[-n:] += (target - p[-1]) * fade[::-1]
    return p


def simplify(p, tol=0.05):
    keep = np.zeros(len(p), bool)
    keep[[0, -1]] = True
    stack = [(0, len(p) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        d = p[b] - p[a]
        n = np.hypot(*d) or 1
        dist = np.abs(d[0] * (p[a + 1:b, 1] - p[a, 1]) - d[1] * (p[a + 1:b, 0] - p[a, 0])) / n
        i = int(dist.argmax())
        if dist[i] > tol:
            keep[a + 1 + i] = True
            stack += [(a, a + 1 + i), (a + 1 + i, b)]
    return p[keep]


def clean(name, src):
    secs = sections(src)
    if name == 'landbridge':
        # The dashed schematic: rejoin the dashes into one continuous line.
        raw = [np.vstack(secs)]
    else:
        raw = trails(secs)
    done = []
    for p in raw:
        p = round_tight_curves(smooth(drop_loops(resample(p))))
        # A branch that started or ended on an earlier path joins it there.
        for at_start in (True, False):
            d, q = nearest_on(done, p[0] if at_start else p[-1]) if done else (1e9, None)
            if d < 1.0:
                p = snap_end(p, q, at_start)
        done.append(p)
    return [simplify(p) for p in done]


def preview(name, paths, path_png):
    pts = np.vstack(paths)
    x0, y0 = pts.min(0) - 3
    x1, y1 = pts.max(0) + 3
    s = 1600 / max(x1 - x0, y1 - y0)
    img = Image.new('RGB', (int((x1 - x0) * s), int((y1 - y0) * s)), (236, 226, 205))
    dr = ImageDraw.Draw(img)
    for p in paths:
        q = [((x - x0) * s, (y - y0) * s) for x, y in p]
        dr.line(q, fill=(60, 60, 60), width=4, joint='curve')
        for x, y in q[:1] + q[-1:]:
            dr.ellipse((x - 6, y - 6, x + 6, y + 6), outline=(200, 0, 0), width=2)
    img.save(path_png)


def main():
    out = DATA / 'tracks'
    for name, src in LINES.items():
        paths = clean(name, src)
        (out / f'{name}_paths.json').write_text(json.dumps(
            {'line': name, 'source': str(src.relative_to(DATA)), 'units': 'satellite_detail px',
             'paths': [[[round(x, 4), round(y, 4)] for x, y in p] for p in paths]}))
        preview(name, paths, out / f'{name}_preview.png')
        tight = [float(radii(resample(p), RMIN_PX).min()) for p in paths]
        print(name, len(paths), 'paths', [f'{length(p) * KM_PER_PX:.0f} km/{len(p)} pts' for p in paths],
              'min radius px', [round(t, 1) for t in tight])


if __name__ == '__main__':
    main()
