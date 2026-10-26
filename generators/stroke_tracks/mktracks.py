#!/usr/bin/env python3
"""Builds the stroked railway tracks for gulf_trains as native Fusion shapes.

Each line is its cleaned paths (tracks/<line>_paths.json, from
smooth_paths.py) drawn three times:
  1. sleepers: rigid rectangles W wide, 0.19 W long, every 0.57 W (one filled
     sPolygon per path; the rectangles hang off a zero-area spine, so they never
     bend into wedges),
  2. rail edge: open sPolygon stroke 0.56 W, the line colour,
  3. rail centre: the same stroke 0.31 W, the colour lightened 80%.
The rail edge of a line's first path holds its colour (SAU_<Line>_Rail_Edge_1,
Red/Green/Blue); every other shape of the line follows it by expression
(sleepers darkened 45%). One sMerge stacks all sleepers, then all rail edges,
then all rail centres, so junctions merge cleanly; one sRender puts them on
SAU_Tracks_Plane, placed on the map like Map_3D_Detail (scale 2).

W is in screen pixels: 32 px on the 2160-wide frame (16 px at 1080p), turned
into map pixels with Camera3D1's scale (~2.31 screen px per detail px).

Everything is one group, SAU_Tracks, with one output (the plane, for
Merge3D1) and each line's colour published. Inside, each line is a group
(SAU_<Line>_Rail: outputs Sleepers/Edges/Centres, a Colour control), then
SAU_Tracks_Shapes, the one SAU_Tracks_Render and SAU_Tracks_Plane.
Writes tracks.setting; build.lua replaces what is in the comp.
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
# Line and its base colour (the user's live colours, 2026-10-25).
LINES = [('North', 'north', (1.0, 0.22, 0.2)),
         ('East', 'east', (0.25, 0.42, 0.35)),
         ('Haramain', 'haramain', (0.2, 0.6, 1.0)),
         ('Landbridge', 'landbridge', (0.0, 0.0, 0.709))]
DARKEN, LIGHTEN = 0.45, 0.80
# Write-on frames per line (user's timing, 2026-10-25): North draws while the
# voice-over describes it; the others draw in quickly when their section starts.
REVEAL = {'North': (200, 340), 'East': (785, 815), 'Haramain': (1179, 1209), 'Landbridge': (1458, 1500)}
RENDER_W, RENDER_H = 3840, 2160
DETAIL_W, DETAIL_H = 3840, 2160


def sleeper_polygon(p, W):
    """One closed outline: spine point, rectangle, back to the spine, next...
    then back along the spine. The spine has no area, so only the rigid
    rectangles fill."""
    seg = np.diff(p, axis=0)
    seglen = np.hypot(*seg.T)
    keep = seglen > 1e-9
    p = np.vstack([p[:1], p[1:][keep]])
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    dash, period = 0.19 * W, 0.57 * W
    at = lambda s: np.array([np.interp(s, d, p[:, 0]), np.interp(s, d, p[:, 1])])
    out, spine = [], []
    for s in np.arange(period / 2, d[-1] - dash / 2, period):
        c = at(s)
        u = at(min(d[-1], s + W / 2)) - at(max(0, s - W / 2))
        u = u / (np.hypot(*u) or 1)
        n = np.array([-u[1], u[0]])
        corners = [c + u * a * dash / 2 + n * b * W / 2 for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        out += [c] + corners + [corners[0], c]
        spine.append(c)
    return out + spine[-2:0:-1]


def polyline(points, closed):
    pts = " ".join(f"{{ Linear = true, X = {x:.7f}, Y = {y:.7f}, LX = 0, LY = 0, RX = 0, RY = 0 }},"
                   for x, y in points)
    return f"Polyline {{ Closed = {'true' if closed else 'false'}, Points = {{ {pts} }} }}"


def colour_inputs(control, mode):
    """Red/Green/Blue inputs following the line's colour control."""
    out = []
    for ch in ('Red', 'Green', 'Blue'):
        ref = f"{control}.{ch}"
        expr = {'sleeper': f"{ref} * {1 - DARKEN:g}", 'edge': ref,
                'centre': f"{ref} + (1 - {ref}) * {LIGHTEN:g}"}[mode]
        out.append(f'{ch} = Input {{ Expression = "{expr}", }},')
    return " ".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--w-screen', type=float, default=32, help='track width in screen px (2160-wide frame)')
    ap.add_argument('--screen-per-detail', type=float, default=2.31, help="Camera3D1: screen px per detail px")
    ap.add_argument('--z', type=float, default=0.00106)
    ap.add_argument('--out', type=Path, default=CONFIG_DATA / 'tracks.setting')
    args = ap.parse_args()
    W = args.w_screen / args.screen_per_detail  # detail px

    lines = [(name, key, colour, [np.array(p) for p in json.loads((TRACKS / f'{key}_paths.json').read_text())['paths']])
             for name, key, colour in LINES]
    pts = np.vstack([p for *_, paths in lines for p in paths])
    (x0, y0), (x1, y1) = pts.min(0) - 1.5 * W, pts.max(0) + 1.5 * W
    # Widen to the render's 16:9 around the centre.
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w = max(x1 - x0, (y1 - y0) * RENDER_W / RENDER_H)
    h = w * RENDER_H / RENDER_W
    x0, x1, y0, y1 = cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2
    aspect = RENDER_H / RENDER_W

    def shape_xy(q):
        # Shape space: centred, X across the width -0.5..0.5, Y up.
        return [((x - x0) / w - 0.5, (0.5 - (y - y0) / h) * aspect) for x, y in q]

    # One group per line (like saudi_north_train): its sleepers, rail edges and
    # rail centres, each merged by layer inside, out as MainOutput1..3, with
    # the line's colour published on the group. Outside, SAU_Tracks_Shapes
    # stacks every line's sleepers, then every edge, then every centre.
    tools, layers, inner = [], {'sleeper': [], 'edge': [], 'centre': []}, {}
    for name, key, colour, paths in lines:
        group = f"SAU_{name}_Rail"
        control = f"SAU_{name}_Rail_Edge_1"
        body, kinds = [], {'sleeper': [], 'edge': [], 'centre': []}
        for i, p in enumerate(paths, 1):
            sl, ed, ce = (f"SAU_{name}_Sleepers_{i}", f"SAU_{name}_Rail_Edge_{i}", f"SAU_{name}_Rail_Centre_{i}")
            body.append(f"""\t\t\t\t{sl} = sPolygon {{ NameSet = true, Inputs = {{
\t\t\t\t\tPolyline = Input {{ Value = {polyline(shape_xy(sleeper_polygon(p, W)), True)}, }},
\t\t\t\t\t{colour_inputs(control, 'sleeper')}
\t\t\t\t}}, }},""")
            if i == 1:
                ecol = " ".join(f"{ch} = Input {{ Value = {v:g}, }}," for ch, v in zip(('Red', 'Green', 'Blue'), colour))
            else:
                ecol = colour_inputs(control, 'edge')
            # CapStyle 0 = butt, JoinStyle 2 = round (checked on a still).
            body.append(f"""\t\t\t\t{ed} = sPolygon {{ NameSet = true, Inputs = {{
\t\t\t\t\tPolyline = Input {{ Value = {polyline(shape_xy(p), False)}, }},
\t\t\t\t\tSolid = Input {{ Value = 0, }}, BorderWidth = Input {{ Value = {0.56 * W / w:.8f}, }},
\t\t\t\t\tCapStyle = Input {{ Value = 0, }}, JoinStyle = Input {{ Value = 2, }},
\t\t\t\t\tWriteLength = Input {{ SourceOp = "SAU_{name}_Reveal_{i}_Length", Source = "Value", }},
\t\t\t\t\t{ecol}
\t\t\t\t}}, }},""")
            # The centre is an instance of the edge (same path), with its own
            # width and colour.
            body.append(f"""\t\t\t\t{ce} = sPolygon {{ NameSet = true, SourceOp = "{ed}", Inputs = {{
\t\t\t\t\tBorderWidth = Input {{ Value = {0.31 * W / w:.8f}, }},
\t\t\t\t\t{colour_inputs(control, 'centre')}
\t\t\t\t}}, }},""")
            kinds['sleeper'].append(sl)
            kinds['edge'].append(ed)
            kinds['centre'].append(ce)
        merges = {'sleeper': f"SAU_{name}_Sleepers", 'edge': f"SAU_{name}_Rail_Edges", 'centre': f"SAU_{name}_Rail_Centres"}
        for kind, m in merges.items():
            ins = " ".join(f'Input{j} = Input {{ SourceOp = "{n}", Source = "Output", }},' for j, n in enumerate(kinds[kind], 1))
            body.append(f"\t\t\t\t{m} = sMerge {{ NameSet = true, Inputs = {{ {ins} }}, }},")
        # Write-on: each rail edge's Length is keyed (its centre, an instance,
        # follows); the sleepers are cut by a wider copy of the same growing
        # stroke (sBoolean Intersection), so they appear with the rails.
        t0, t1 = REVEAL[name]
        frames = np.arange(t0, t1 + 1)
        ease = lambda u: u * u * (3 - 2 * u)
        arcs = [np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))] for p in paths]
        L0 = arcs[0][-1]
        head = L0 * ease((frames - t0) / (t1 - t0))
        reveals = []
        for i, p in enumerate(paths, 1):
            if i == 1:
                length = head / L0
            else:
                d = np.hypot(*(paths[0] - p[0]).T)
                if d.min() < 1:  # a branch leaving the main path: starts when the head gets there
                    sj = arcs[0][int(d.argmin())]
                    length = np.clip((head - sj) / arcs[i - 1][-1], 0, 1)
                else:  # its own route: drawn over the same frames
                    length = ease((frames - t0) / (t1 - t0))
            length[-1] = 1.0
            # Two keys with flat handles at 1/3: the same smoothstep ease, and easy
            # for the user to retime (user, 2026-10-26: per-frame keys were noise).
            # A branch's keys sit where its own length leaves 0 and reaches 1.
            moving = np.nonzero((length > 0) & (length < 1))[0]
            fa = frames[max(moving[0] - 1, 0)] if len(moving) else t0
            fb = frames[min(moving[-1] + 1, len(frames) - 1)] if len(moving) else t1
            h = (fb - fa) / 3
            k = (f"[{fa}] = {{ 0, RH = {{ {fa + h:.4f}, 0 }}, Flags = {{ Linear = false }} }}, "
                 f"[{fb}] = {{ 1, LH = {{ {fb - h:.4f}, 1 }}, Flags = {{ Linear = false }} }}")
            body.append(f"\t\t\t\tSAU_{name}_Reveal_{i}_Length = BezierSpline {{ SplineColor = {{ Red = 220, Green = 220, Blue = 220 }}, KeyFrames = {{ {k} }}, }},")
            body.append(f"""\t\t\t\tSAU_{name}_Reveal_{i} = sPolygon {{ NameSet = true, SourceOp = "SAU_{name}_Rail_Edge_{i}", Inputs = {{
\t\t\t\t\tBorderWidth = Input {{ Value = {1.7 * W / w:.8f}, }},
\t\t\t\t}}, }},""")
            reveals.append(f"SAU_{name}_Reveal_{i}")
        ins = " ".join(f'Input{j} = Input {{ SourceOp = "{n}", Source = "Output", }},' for j, n in enumerate(reveals, 1))
        body.append(f"\t\t\t\tSAU_{name}_Reveal = sMerge {{ NameSet = true, Inputs = {{ {ins} }}, }},")
        body.append(f"""\t\t\t\tSAU_{name}_Sleepers_Shown = sBoolean {{ NameSet = true, Inputs = {{
\t\t\t\t\tInput1 = Input {{ SourceOp = "SAU_{name}_Sleepers", Source = "Output", }},
\t\t\t\t\tInput2 = Input {{ SourceOp = "SAU_{name}_Reveal", Source = "Output", }},
\t\t\t\t\t{colour_inputs(control, 'sleeper')}
\t\t\t\t}}, }},""")
        merges['sleeper'] = f"SAU_{name}_Sleepers_Shown"
        pub = " ".join(f'Input{j} = InstanceInput {{ SourceOp = "{control}", Source = "{ch}", Name = "Colour", ControlGroup = 1, Default = {v:g}, }},'
                       for j, (ch, v) in enumerate(zip(('Red', 'Green', 'Blue'), colour), 1))
        outs = " ".join(f'MainOutput{j} = InstanceOutput {{ SourceOp = "{merges[k]}", Source = "Output", Name = "{label}", }},'
                        for j, (k, label) in enumerate((('sleeper', 'Sleepers'), ('edge', 'Edges'), ('centre', 'Centres')), 1))
        tools.append(f"""\t\t{group} = GroupOperator {{ NameSet = true,
\t\t\tInputs = ordered() {{ {pub} }},
\t\t\tOutputs = {{ {outs} }},
\t\t\tViewInfo = GroupInfo {{ Pos = {{ 0, 0 }} }},
\t\t\tTools = ordered() {{
""" + "\n".join(body) + "\n\t\t\t},\n\t\t},")
        for j, kind in enumerate(('sleeper', 'edge', 'centre'), 1):
            layers[kind].append((group, f"MainOutput{j}"))
        inner[group] = {'paths': len(paths), 'merges': list(merges.values()), 'control': control}
    # Its inputs (each line group's layer merges, sleepers then edges then
    # centres) are linked by build.lua: pasted links to a group's outputs don't survive.
    order = layers['sleeper'] + layers['edge'] + layers['centre']
    tools.append(f"""\t\tSAU_Tracks_Shapes = sMerge {{ NameSet = true, Inputs = {{ }}, }},
\t\tSAU_Tracks_Render = sRender {{ NameSet = true, Inputs = {{
\t\t\tGlobalOut = Input {{ Value = 3478, }}, Width = Input {{ Value = {RENDER_W}, }}, Height = Input {{ Value = {RENDER_H}, }},
\t\t\tUseFrameFormatSettings = Input {{ Value = 0, }},
\t\t\tInput = Input {{ SourceOp = "SAU_Tracks_Shapes", Source = "Output", }},
\t\t}}, }},""")
    # Plane on the map's scale (Map_3D_Detail: scale 2 over the 3840x2160 detail frame).
    s = 2 * w / DETAIL_W
    tx = ((x0 + x1) / 2 / DETAIL_W - 0.5) * 2
    ty = (0.5 - (y0 + y1) / 2 / DETAIL_H) * 1.125
    tools.append(f"""\t\tSAU_Tracks_Plane = ImagePlane3D {{ NameSet = true, Inputs = {{
\t\t\t["Transform3DOp.Translate.X"] = Input {{ Value = {tx:.10f}, }},
\t\t\t["Transform3DOp.Translate.Y"] = Input {{ Value = {ty:.10f}, }},
\t\t\t["Transform3DOp.Translate.Z"] = Input {{ Value = {args.z:g}, }},
\t\t\t["Transform3DOp.Scale.X"] = Input {{ Value = {s:.10f}, }},
\t\t\t["Transform3DOp.Scale.Y"] = Input {{ Value = {s:.10f}, }},
\t\t\t["Transform3DOp.Scale.Z"] = Input {{ Value = {s:.10f}, }},
\t\t\t["SurfacePlaneInputs.ObjectID.ObjectID"] = Input {{ Value = 14, }},
\t\t\t["MtlStdInputs.MaterialID"] = Input {{ Value = 14, }},
\t\t\t["MtlStdInputs.UseTwoSidedLighting"] = Input {{ Value = 1, }},
\t\t\tMaterialInput = Input {{ SourceOp = "SAU_Tracks_Render", Source = "Output", }},
\t\t}}, }},""")
    # Everything in one group, SAU_Tracks: one output (the plane, for Merge3D1),
    # and each line's colour published from its line group.
    pub = []
    for name, key, colour, paths in lines:
        for ch, v in zip(('Red', 'Green', 'Blue'), colour):
            pub.append(f'Input{len(pub) + 1} = InstanceInput {{ SourceOp = "SAU_{name}_Rail", Source = "Input{len(pub) % 3 + 1}", '
                       f'Name = "{name} Colour", ControlGroup = {len(pub) // 3 + 1}, Default = {v:g}, }},')
    inside = "\n".join("\t" + line for t in tools for line in t.split("\n"))
    group = (f"\t\tSAU_Tracks = GroupOperator {{ NameSet = true,\n\t\t\tInputs = ordered() {{ {' '.join(pub)} }},\n"
             f'\t\t\tOutputs = {{ MainOutput1 = InstanceOutput {{ SourceOp = "SAU_Tracks_Plane", Source = "Output", }}, }},\n'
             f"\t\t\tViewInfo = GroupInfo {{ Pos = {{ 0, 0 }} }},\n\t\t\tTools = ordered() {{\n{inside}\n\t\t\t}},\n\t\t}},")
    args.out.write_text("{\n\tTools = ordered() {\n" + group + "\n\t},\n}\n")
    meta = {'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1, 'k': RENDER_W / w, 'W_detail_px': W,
            'scale': s, 'tx': tx, 'ty': ty, 'rows': {name: len(paths) for name, _, _, paths in lines},
            'merge_order': [f"{g}.{o}" for g, o in order], 'groups': inner}
    (video_data() / 'tracks.json').write_text(json.dumps(meta, indent=1))
    print(json.dumps({k: v for k, v in meta.items() if k != 'merge_order'}))


if __name__ == '__main__':
    main()
