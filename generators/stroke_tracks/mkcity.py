#!/usr/bin/env python3
"""One city on the stroked tracks: a station dot on the line and an Arabic label.

  python3 mkcity.py Riyadh الرياض --line north --lonlat 46.757 24.853 --pop 392

Everything is one group, SAU_City_<Name>, with one output (a Merge3D for
Merge3D1) and the city name published.
- Station dot: two sEllipses (a ring in the line's colour, following
  SAU_<Line>_Rail_Edge_1, and a white disc) at the nearest point of the line's
  cleaned path, on its own plane over the tracks (Z 0.00207, set by the user on
  Riyadh so the dot draws over the lines).
- Label: the city_label template's look (Damascus Bold, light text 0.92 on a
  grey 0.47 box; text raised 0.01 by CharacterOffset to sit mid-box, as the user
  set on Al-Jouf) as Text+ over a rounded sRectangle on a 1000x600 canvas, popped
  in by a Transform scaling from the station, on SAU_City_<Name>_Plane just
  above the map (Z 0.01, above the train). 1 canvas px = 1 screen px at
  Camera3D1, so sizes below are screen pixels on the 2160-wide frame.
- Pop: 0 at --pop, 1.15 six frames later, 1 at ten frames.
- --side ne|nw|se|sw puts the label where no line runs.

Writes city_<name>.setting and city_<name>.json; build.lua pastes it.
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
import sys
sys.path.insert(0, str(HERE.parents[1] / 'generators'))
from route_config import CFG as _CFG, DATA as CONFIG_DATA
SOURCE_DIR = HERE
def video_data():
    return CONFIG_DATA if HERE == SOURCE_DIR else HERE
TRACKS = Path(_CFG['data_dir']).expanduser() / 'tracks'
MAP = Path(_CFG['map_package']).expanduser() / 'json/metadata.json'
CANVAS_W, CANVAS_H = 1000, 600
SCREEN_PER_UNIT = 4437.0   # Camera3D1: screen px per world unit on the map
GREY, TEXT = 0.4745, 0.9216


def detail_px(lon, lat):
    t = json.loads(MAP.read_text())['detail']['pixel_transform']
    ox, oy = t['origin_top_left_mercator']
    x = 6378137 * math.radians(lon)
    y = 6378137 * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    return np.array([(x - ox) / t['meters_per_pixel_x'], (oy - y) / t['meters_per_pixel_y']])


# Screen position on the 2160x3840 frame at Camera3D1, from Riyadh's station
# measured on a still (2026-10-25): 2.31 screen px per detail px.
RIYADH_DETAIL, RIYADH_SCREEN = np.array([1632.1331, 1244.2237]), np.array([1547.83, 1722.71])
FRAME_W, FRAME_H, MARGIN = 2160, 3840, 30


def to_screen(d):
    return RIYADH_SCREEN + 2.31 * (np.asarray(d) - RIYADH_DETAIL)


def box_offset(side, gap, bw, bh):
    """Box centre from the station in screen px (y up), as on the user's Riyadh:
    the box's near edge 27 px past the station, `gap` px above or below it;
    e/w: beside the station, `gap` px from it."""
    if side in ('e', 'w'):
        return ((gap + bw / 2) * (1 if side == 'e' else -1), 0)
    return ((bw / 2 - 27) * (1 if side in ('ne', 'se') else -1),
            (gap + bh / 2) * (1 if side in ('ne', 'nw') else -1))


def choose_side(args, station, bw, bh):
    """The first side where the box covers no track, no other city's box or
    dot, and stays in the frame; else the least crowded."""
    if args.side != 'auto':
        return args.side, args.gap, 0
    track = np.vstack([to_screen(q) for f in TRACKS.glob('*_paths.json')
                       for p in json.loads(f.read_text())['paths'] for q in resample(np.array(p), 0.5)])
    others = []
    for f in video_data().glob('city_*.json'):
        o = json.loads(f.read_text())
        if o.get('group') != f"SAU_City_{args.name}" and 'box_screen' in o:
            others.append(o['box_screen'])
            cx, cy = to_screen(o['station_detail_px'])
            others.append([cx - 25, cy - 25, cx + 25, cy + 25])
    sx, sy = to_screen(station)
    best = None
    tries = [('ne', args.gap), ('nw', args.gap), ('ne', 60), ('nw', 60), ('se', 60), ('sw', 60),
             ('se', args.gap), ('sw', args.gap), ('e', 40), ('w', 40), ('ne', 200), ('nw', 200),
             ('se', 200), ('sw', 200), ('e', 120), ('w', 120)]
    for side, gap in tries:
        dx, dy = box_offset(side, gap, bw, bh)
        x0, y0, x1, y1 = sx + dx - bw / 2, sy - dy - bh / 2, sx + dx + bw / 2, sy - dy + bh / 2
        m = 18  # half a track width
        on_track = int(((track[:, 0] > x0 - m) & (track[:, 0] < x1 + m) & (track[:, 1] > y0 - m) & (track[:, 1] < y1 + m)).sum())
        on_city = sum(1 for a in others if not (x1 < a[0] or a[2] < x0 or y1 < a[1] or a[3] < y0))
        outside = not (MARGIN < x0 and x1 < FRAME_W - MARGIN and MARGIN < y0 and y1 < FRAME_H - MARGIN)
        score = on_track + 1000 * on_city + 10000 * outside
        if best is None or score < best[2]:
            best = (side, gap, score)
        if score == 0:
            break
    return best


def resample(p, step):
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    t = np.arange(0, d[-1], step)
    return np.c_[np.interp(t, d, p[:, 0]), np.interp(t, d, p[:, 1])]


def keys(name, frames):
    k = ", ".join(f"[{f}] = {{ {v:.6g}, Flags = {{ Linear = true }} }}" for f, v in frames)
    return f"\t\t{name} = BezierSpline {{ SplineColor = {{ Red = 220, Green = 220, Blue = 220 }}, KeyFrames = {{ {k} }}, }},"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('name')
    ap.add_argument('arabic')
    ap.add_argument('--line', required=True, help='north, east, haramain, landbridge')
    ap.add_argument('--lonlat', type=float, nargs=2, required=True)
    ap.add_argument('--pop', type=int, required=True, help='first frame of the pop-in')
    ap.add_argument('--side', default='auto', choices=('auto', 'ne', 'nw', 'se', 'sw', 'e', 'w'),
                    help='auto: the first free spot, preferring ne at gap 113 (the user\'s Riyadh)')
    ap.add_argument('--font-px', type=float, default=110)
    ap.add_argument('--offset', type=float, nargs=2, help='box centre from the station, screen px (x right, y up); draws a leader')
    ap.add_argument('--gap', type=float, default=113, help='screen px between the station and the box, up or down (Riyadh: 113)')
    ap.add_argument('--box', type=float, nargs=2, help='box width height, screen px (default: from the text)')
    args = ap.parse_args()

    meta = json.loads((video_data() / 'tracks.json').read_text())
    x0, y0, x1, y1 = meta['x0'], meta['y0'], meta['x1'], meta['y1']
    w, h = x1 - x0, y1 - y0
    paths = [np.array(p) for p in json.loads((TRACKS / f'{args.line}_paths.json').read_text())['paths']]
    want = detail_px(*args.lonlat)
    station = min((q for p in paths for q in p), key=lambda q: np.hypot(*(q - want)))
    # Shape space of SAU_Tracks_Render and world space of the map plane.
    wx, wy = (station[0] / 3840 - 0.5) * 2, (0.5 - station[1] / 2160) * 1.125

    N = f"SAU_City_{args.name}"
    line = args.line.capitalize()
    control = f"SAU_{line}_Rail_Edge_1"
    p0 = args.pop
    pop_keys = [(p0, 0), (p0 + 6, 1.15), (p0 + 10, 1)]

    # Anchor (the station) on the canvas, label box on the free side.
    # Measured on 10 labels: Damascus Bold ~0.33 em per Arabic letter (spaces
    # add little); +44 px keeps ~22 px of box on each side of the text.
    bw, bh = args.box or (0.33 * args.font_px * len(args.arabic.replace(' ', '')) + 44, 0.95 * args.font_px)
    if args.offset:
        # A spot chosen by layout_cities.py: the box centre this many screen px
        # from the station (y up), the station placed so both fit the canvas.
        side, gap, crowded = 'offset', 0, 0
        ax, ay = 0.5 - args.offset[0] / 2 / CANVAS_W, 0.5 - args.offset[1] / 2 / CANVAS_H
    else:
        side, gap, crowded = choose_side(args, station, bw, bh)
        ax, ay = {'ne': (0.2, 0.25), 'nw': (0.8, 0.25), 'se': (0.2, 0.75), 'sw': (0.8, 0.75),
                  'e': (0.15, 0.5), 'w': (0.85, 0.5)}[side]
    # Measured on Riyadh: Damascus Bold ~0.36 em per Arabic letter.
    # Box and offset as the user set them on Riyadh (2026-10-25): tight box
    # (~0.36 em per Arabic letter + 31 px), its near edge 27 px past the station.
    dx, dy = args.offset or box_offset(side, gap, bw, bh)
    bx, by = ax + dx / CANVAS_W, ay + dy / CANVAS_H
    # A leader line from the dot to the box when the box sits away from it.
    ex = min(max(0.0, dx - bw / 2), dx + bw / 2) if dx > 0 else max(min(0.0, dx + bw / 2), dx - bw / 2)
    ey = min(max(0.0, dy - bh / 2), dy + bh / 2) if dy > 0 else max(min(0.0, dy + bh / 2), dy - bh / 2)
    leader = np.hypot(ex, ey) > 90
    size = CANVAS_W / SCREEN_PER_UNIT
    tx, ty = wx + (0.5 - ax) * size, wy + (0.5 - ay) * size * CANVAS_H / CANVAS_W

    ring_px, disc_px = 46, 28
    canvas = lambda x, y: (x - 0.5, (y - 0.5) * CANVAS_H / CANVAS_W)  # canvas 0..1 -> shape space
    dot_x, dot_y = canvas(ax, ay)
    box_x, box_y = canvas(bx, by)

    def plane(name, src, z, oid):
        return f"""\t\t\t\t{name} = ImagePlane3D {{ NameSet = true, Inputs = {{
\t\t\t\t\t["Transform3DOp.Translate.X"] = Input {{ Value = {tx:.8f}, }},
\t\t\t\t\t["Transform3DOp.Translate.Y"] = Input {{ Value = {ty:.8f}, }},
\t\t\t\t\t["Transform3DOp.Translate.Z"] = Input {{ Value = {z:g}, }},
\t\t\t\t\t["Transform3DOp.Scale.X"] = Input {{ Value = {size:.8f}, }},
\t\t\t\t\t["Transform3DOp.Scale.Y"] = Input {{ Value = {size:.8f}, }},
\t\t\t\t\t["Transform3DOp.Scale.Z"] = Input {{ Value = {size:.8f}, }},
\t\t\t\t\t["SurfacePlaneInputs.ObjectID.ObjectID"] = Input {{ Value = {oid}, }},
\t\t\t\t\t["MtlStdInputs.MaterialID"] = Input {{ Value = {oid}, }},
\t\t\t\t\tMaterialInput = Input {{ SourceOp = "{src}", Source = "Output", }},
\t\t\t\t}}, }},"""

    def pop(name, src):
        # Center stays 0.5 (it moves the image); Pivot alone scales about the station.
        return f"""\t\t\t\t{name} = Transform {{ NameSet = true, Inputs = {{
\t\t\t\t\tPivot = Input {{ Value = {{ {ax}, {ay} }}, }},
\t\t\t\t\tSize = Input {{ SourceOp = "{N}_PopSize", Source = "Value", }},
\t\t\t\t\tInput = Input {{ SourceOp = "{src}", Source = "Output", }},
\t\t\t\t}}, }},"""

    def render(name, src):
        return f"""\t\t\t\t{name} = sRender {{ NameSet = true, Inputs = {{
\t\t\t\t\tGlobalOut = Input {{ Value = 3478, }},
\t\t\t\t\tWidth = Input {{ Value = {CANVAS_W}, }}, Height = Input {{ Value = {CANVAS_H}, }}, UseFrameFormatSettings = Input {{ Value = 0, }},
\t\t\t\t\tInput = Input {{ SourceOp = "{src}", Source = "Output", }},
\t\t\t\t}}, }},"""

    inner = [
        "\t" + keys(f"{N}_PopSize", pop_keys),
        # Station dot: its own plane just above the tracks, so the train covers it.
        f"""\t\t\t\t{N}_Dot_Ring = sEllipse {{ NameSet = true, Inputs = {{
\t\t\t\t\tWidth = Input {{ Value = {ring_px / CANVAS_W:.5f}, }}, Height = Input {{ Value = {ring_px / CANVAS_W:.5f}, }},
\t\t\t\t\t["Translate.X"] = Input {{ Value = {dot_x:.5f}, }}, ["Translate.Y"] = Input {{ Value = {dot_y:.5f}, }},
\t\t\t\t\tRed = Input {{ Expression = "{control}.Red", }}, Green = Input {{ Expression = "{control}.Green", }}, Blue = Input {{ Expression = "{control}.Blue", }},
\t\t\t\t}}, }},""",
        f"""\t\t\t\t{N}_Dot = sEllipse {{ NameSet = true, Inputs = {{
\t\t\t\t\tWidth = Input {{ Value = {disc_px / CANVAS_W:.5f}, }}, Height = Input {{ Value = {disc_px / CANVAS_W:.5f}, }},
\t\t\t\t\t["Translate.X"] = Input {{ Value = {dot_x:.5f}, }}, ["Translate.Y"] = Input {{ Value = {dot_y:.5f}, }},
\t\t\t\t}}, }},""",
        *([f"""\t\t\t\t{N}_Leader = sPolygon {{ NameSet = true, Inputs = {{
\t\t\t\t\tPolyline = Input {{ Value = Polyline {{ Closed = false, Points = {{
\t\t\t\t\t\t{{ Linear = true, X = {dot_x:.5f}, Y = {dot_y:.5f}, LX = 0, LY = 0, RX = 0, RY = 0 }},
\t\t\t\t\t\t{{ Linear = true, X = {dot_x + ex / CANVAS_W:.5f}, Y = {dot_y + ey / CANVAS_W:.5f}, LX = 0, LY = 0, RX = 0, RY = 0 }},
\t\t\t\t\t}} }}, }},
\t\t\t\t\tSolid = Input {{ Value = 0, }}, BorderWidth = Input {{ Value = {5 / CANVAS_W:.5f}, }}, CapStyle = Input {{ Value = 0, }},
\t\t\t\t\tRed = Input {{ Value = {GREY}, }}, Green = Input {{ Value = {GREY}, }}, Blue = Input {{ Value = {GREY}, }},
\t\t\t\t}}, }},"""] if leader else []),
        f"""\t\t\t\t{N}_Dot_Shapes = sMerge {{ NameSet = true, Inputs = {{
\t\t\t\t\t{' '.join(f'Input{i} = Input {{ SourceOp = "{N}_{part}", Source = "Output", }},' for i, part in enumerate((['Leader'] if leader else []) + ['Dot_Ring', 'Dot'], 1))}
\t\t\t\t}}, }},""",
        render(f"{N}_Dot_Render", f"{N}_Dot_Shapes"),
        pop(f"{N}_Dot_Pop", f"{N}_Dot_Render"),
        plane(f"{N}_Dot_Plane", f"{N}_Dot_Pop", 0.00207, 15),
        # Label: the city_label look, above the train.
        f"""\t\t\t\t{N}_Box_Shape = sRectangle {{ NameSet = true, Inputs = {{
\t\t\t\t\t["Translate.X"] = Input {{ Value = {box_x:.5f}, }}, ["Translate.Y"] = Input {{ Value = {box_y:.5f}, }},
\t\t\t\t\tWidth = Input {{ Value = {bw / CANVAS_W:.5f}, }}, Height = Input {{ Value = {bh / CANVAS_W:.5f}, }},
\t\t\t\t\tCornerRadius = Input {{ Value = 0.394, }},
\t\t\t\t\tRed = Input {{ Value = {GREY}, }}, Green = Input {{ Value = {GREY}, }}, Blue = Input {{ Value = {GREY}, }},
\t\t\t\t}}, }},""",
        render(f"{N}_Box", f"{N}_Box_Shape"),
        f"""\t\t\t\t{N}_Text = TextPlus {{ NameSet = true, Inputs = {{
\t\t\t\t\tWidth = Input {{ Value = {CANVAS_W}, }}, Height = Input {{ Value = {CANVAS_H}, }}, UseFrameFormatSettings = Input {{ Value = 0, }},
\t\t\t\t\tGlobalOut = Input {{ Value = 3478, }},
\t\t\t\t\tCenter = Input {{ Value = {{ {bx:.5f}, {by:.5f} }}, }},
\t\t\t\t\tCharacterOffset = Input {{ Value = {{ 0, 0.01 }}, }},
\t\t\t\t\tStyledText = Input {{ Value = "{args.arabic}", }},
\t\t\t\t\tFont = Input {{ Value = "Damascus", }}, Style = Input {{ Value = "Bold", }},
\t\t\t\t\tSize = Input {{ Value = {args.font_px / CANVAS_W:.4f}, }},
\t\t\t\t\tRed1 = Input {{ Value = {TEXT}, }}, Green1 = Input {{ Value = {TEXT}, }}, Blue1 = Input {{ Value = {TEXT}, }},
\t\t\t\t}}, }},""",
        f"""\t\t\t\t{N}_Label = Merge {{ NameSet = true, Inputs = {{
\t\t\t\t\tBackground = Input {{ SourceOp = "{N}_Box", Source = "Output", }},
\t\t\t\t\tForeground = Input {{ SourceOp = "{N}_Text", Source = "Output", }},
\t\t\t\t}}, }},""",
        pop(f"{N}_Pop", f"{N}_Label"),
        plane(f"{N}_Plane", f"{N}_Pop", 0.01, 16),
        f"""\t\t\t\t{N}_Scene = Merge3D {{ NameSet = true, Inputs = {{
\t\t\t\t\tSceneInput1 = Input {{ SourceOp = "{N}_Dot_Plane", Source = "Output", }},
\t\t\t\t\tSceneInput2 = Input {{ SourceOp = "{N}_Plane", Source = "Output", }},
\t\t\t\t}}, }},""",
    ]
    group = (f"\t\t{N} = GroupOperator {{ NameSet = true,\n"
             f'\t\t\tInputs = ordered() {{ Input1 = InstanceInput {{ SourceOp = "{N}_Text", Source = "StyledText", Name = "City Name", }}, }},\n'
             f'\t\t\tOutputs = {{ MainOutput1 = InstanceOutput {{ SourceOp = "{N}_Scene", Source = "Output", }}, }},\n'
             f"\t\t\tViewInfo = GroupInfo {{ Pos = {{ 0, 0 }} }},\n\t\t\tTools = ordered() {{\n" + "\n".join(inner) + "\n\t\t\t},\n\t\t},")
    out = video_data() / f"city_{args.name.lower()}.setting"
    out.write_text("{\n\tTools = ordered() {\n" + group + "\n\t},\n}\n")
    names = [f"{N}_{s}" for s in ('Dot_Ring', 'Dot', 'Dot_Shapes', 'Dot_Render', 'Dot_Pop', 'Dot_Plane',
                                   'Box_Shape', 'Box', 'Text', 'Label', 'Pop', 'Plane', 'Scene')]
    sx, sy = to_screen(station)
    info = {'group': N, 'inner': names, 'station_detail_px': station.tolist(), 'station_world': [wx, wy],
            'side': side, 'gap': gap, 'crowded': crowded,
            'box_screen': [sx + dx - bw / 2, sy - dy - bh / 2, sx + dx + bw / 2, sy - dy + bh / 2],
            'off_by_px': float(np.hypot(*(station - want))), 'pop': p0}
    (video_data() / f"city_{args.name.lower()}.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info))


if __name__ == '__main__':
    main()
