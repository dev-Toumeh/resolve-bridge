#!/usr/bin/env python3
"""Counter: a number that scrolls up to its value on the map, the user's Kuwait way.

Like the user's Kuwait oil counter (project "الكويت", group `kuait_oil_state`): one Text+ holds a
column of round numbers (0, 250, 500 ... 2,750) and scrolls behind a mask, a unit beside it, a
soft shadow, on a plane in the 3D scene. Plain keyframes only, no expressions: the scroll (2 keys,
ScrollY), the fade (4 keys, Fade and ShadowFade) and the gate (GateMix).

It floats: its plane sits FLOAT above the map, and a second plane lies on the map with a blurred
black copy (the shadow), shifted down-right, so parallax shows the gap.

10 nodes: Numbers (Text+, masked by Window) + Unit -> Join -> Gate (Dissolve with Empty: outside
its frames nothing is built) -> TextShadow -> Plane; Gate -> Blur -> ShadowPlane (black).

Both planes go into the shared Counters_Scene (Merge3D with the map camera) -> Counters_Render
-> Counters_Over (Merge over the map render). Not into the map scene: there the soft shadow cuts
holes in the flag planes (the map renderer is Z-buffer only).

    counter.py SAU_North --value 2750 --start 280 --end 316 --out 380 --pos -0.321 0.147 [--unit كم] [--step 250]
"""
import argparse
import math
from pathlib import Path

KIT = Path.home() / 'edit-projects/project2/shorts/gulf_trains_lines/kit'
W, H = 1200, 600            # counter canvas
SIZE = 0.2                  # Text+ size of the numbers
PITCH = 0.8 * SIZE * W / H  # line spacing in canvas heights (measured: 192 px of 600 at size 0.2)
FLOAT = 0.04                # counter height above the map
SHADOW_Z = 0.0022           # shadow plane: above flags (0.00101) and tracks (0.002)


def nice_step(value, lines=12):
    mag = 10 ** math.floor(math.log10(value / lines))
    return min((m * mag for m in (1, 2, 2.5, 5, 10)), key=lambda s: abs(value / s - lines))


def column(value, step):
    vals = [round(i * step, 6) for i in range(int(value // step) + 1)]
    if vals[-1] != value:
        vals.append(value)
    return [f'{v:,.0f}' if float(v).is_integer() else f'{v:,}' for v in vals]


def keys(points, smooth=True):
    """Flat handles a third of the way to the neighbours (absolute, as .setting text takes them)."""
    out = []
    for i, (f, v) in enumerate(points):
        h = [f'{tag} = {{ {f + (points[j][0] - f) / 3:.6g}, {v:g} }}'
             for tag, j in (('LH', i - 1), ('RH', i + 1)) if 0 <= j < len(points)]
        out.append(f'[{f}] = {{ {v:g}, ' + ', '.join(h) + ('' if smooth else ', Flags = { Linear = true }') + ' }')
    return 'KeyFrames = { ' + ', '.join(out) + ' }'


def build(a):
    g = f'{a.name}_Counter'
    lines = column(a.value, a.step or nice_step(a.value))
    n = len(lines)
    centre = lambda k: 0.5 + (k - (n - 1) / 2) * PITCH  # Center.Y showing line k in the window
    fade = [(a.start - 6, 0), (a.start, 1), (a.out, 1), (a.out + 6, 0)]
    tools, mods = [], []

    def tool(name, kind, body, x, y):
        tools.append(f'{g}_{name} = {kind} {{ NameSet = true, Inputs = {{ {body} }}, '
                     f'ViewInfo = OperatorInfo {{ Pos = {{ {x * 110}, {y * 33} }} }}, }},')

    def spline(name, pts, smooth=True):
        mods.append(f'{g}_{name} = BezierSpline {{ NameSet = true, {keys(pts, smooth)} }},')
        return f'SourceOp = "{g}_{name}", Source = "Value",'

    canvas = f'Width = Input {{ Value = {W}, }}, Height = Input {{ Value = {H}, }}, UseFrameFormatSettings = Input {{ Value = 0, }},'
    mods.append(f'{g}_Scroll = XYPath {{ NameSet = true, DrawMode = "ModifyOnly", Inputs = {{ X = Input {{ Value = 0.62, }}, '
                f'Y = Input {{ {spline("ScrollY", [(a.start, centre(0)), (a.end, centre(n - 1))])} }}, }}, }},')
    column_text = '\\n'.join(lines)  # one number per line, as Text+ setting text writes it
    tool('Numbers', 'TextPlus', f'{canvas} StyledText = Input {{ Value = "{column_text}", }},'
        f' Font = Input {{ Value = "Open Sans", }}, Style = Input {{ Value = "Bold", }}, Size = Input {{ Value = {SIZE}, }}, '
        f'Center = Input {{ SourceOp = "{g}_Scroll", Source = "Value", }}, EffectMask = Input {{ SourceOp = "{g}_Window", Source = "Mask", }},', 0, 0)
    # mask sizes are fractions of the canvas width: about one line tall, soft top and bottom
    tool('Window', 'RectangleMask', f'MaskWidth = Input {{ Value = {W}, }}, MaskHeight = Input {{ Value = {H}, }}, '
         f'UseFrameFormatSettings = Input {{ Value = 0, }}, Center = Input {{ Value = {{ 0.5, 0.5 }}, }}, '
         f'Width = Input {{ Value = 1.2, }}, Height = Input {{ Value = {0.36 * H / W:g}, }}, SoftEdge = Input {{ Value = {0.04 * H / W:g}, }},', 0, -2)
    tool('Unit', 'TextPlus', f'{canvas} StyledText = Input {{ Value = "{a.unit}", }}, Font = Input {{ Value = "Damascus", }}, '
         f'Style = Input {{ Value = "Bold", }}, Size = Input {{ Value = 0.17, }}, Center = Input {{ Value = {{ 0.24, 0.5 }}, }},', 0, 2)
    tool('Join', 'Merge', f'Background = Input {{ SourceOp = "{g}_Numbers", Source = "Output", }}, '
         f'Foreground = Input {{ SourceOp = "{g}_Unit", Source = "Output", }},', 1, 0)
    tool('Empty', 'Background', 'Width = Input { Value = 16, }, Height = Input { Value = 8, }, '
         'UseFrameFormatSettings = Input { Value = 0, }, TopLeftAlpha = Input { Value = 0, },', 1, -2)
    gate = [(a.start - 7, 0), (a.start - 6, 1), (a.out + 6, 1), (a.out + 7, 0)]
    tool('Gate', 'Dissolve', f'Mix = Input {{ {spline("GateMix", gate, smooth=False)} }}, '
         f'Background = Input {{ SourceOp = "{g}_Empty", Source = "Output", }}, '
         f'Foreground = Input {{ SourceOp = "{g}_Join", Source = "Output", }},', 2, 0)
    tool('TextShadow', 'Shadow', f'Softness = Input {{ Value = 0.006, }}, Alpha = Input {{ Value = 0.6, }}, '
         f'Input = Input {{ SourceOp = "{g}_Gate", Source = "Output", }},', 3, 0)
    tool('Blur', 'Blur', f'XBlurSize = Input {{ Value = 26, }}, Input = Input {{ SourceOp = "{g}_Gate", Source = "Output", }},', 3, 2)
    x, y = a.pos
    common = f'["Transform3DOp.Scale.X"] = Input {{ Value = {a.scale:g}, }}, ["Transform3DOp.ScaleLock"] = Input {{ Value = 1, }},'
    tool('Plane', 'ImagePlane3D', f'{common} ["Transform3DOp.Translate.X"] = Input {{ Value = {x:g}, }}, '
         f'["Transform3DOp.Translate.Y"] = Input {{ Value = {y:g}, }}, ["Transform3DOp.Translate.Z"] = Input {{ Value = {FLOAT:g}, }}, '
         f'["MtlStdInputs.Diffuse.Opacity"] = Input {{ {spline("Fade", fade)} }}, '
         f'MaterialInput = Input {{ SourceOp = "{g}_TextShadow", Source = "Output", }},', 4, 0)
    # the shadow lies on the map, pushed down-right by the float height; black via the diffuse colour
    tool('ShadowPlane', 'ImagePlane3D', f'{common} ["Transform3DOp.Translate.X"] = Input {{ Value = {x + 0.5 * FLOAT:g}, }}, '
         f'["Transform3DOp.Translate.Y"] = Input {{ Value = {y - 0.6 * FLOAT:g}, }}, ["Transform3DOp.Translate.Z"] = Input {{ Value = {SHADOW_Z:g}, }}, '
         '["MtlStdInputs.Diffuse.Color.Red"] = Input { Value = 0, }, ["MtlStdInputs.Diffuse.Color.Green"] = Input { Value = 0, }, '
         '["MtlStdInputs.Diffuse.Color.Blue"] = Input { Value = 0, }, '
         f'["MtlStdInputs.Diffuse.Opacity"] = Input {{ {spline("ShadowFade", [(f, v * 0.65) for f, v in fade])} }}, '
         f'MaterialInput = Input {{ SourceOp = "{g}_Blur", Source = "Output", }},', 4, 2)
    return (f'{{ Tools = ordered() {{\n{g} = GroupOperator {{ NameSet = true,\n'
            f'\tOutputs = {{ MainOutput1 = InstanceOutput {{ SourceOp = "{g}_Plane", Source = "Output", }}, '
            f'Output2 = InstanceOutput {{ SourceOp = "{g}_ShadowPlane", Source = "Output", }}, }},\n'
            f'\tViewInfo = GroupInfo {{ Pos = {{ 0, 0 }} }},\n\tTools = ordered() {{\n'
            + '\n'.join(tools + mods) + '\n\t},\n}\n} }\n'), lines


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('name')
    ap.add_argument('--value', type=float, required=True)
    ap.add_argument('--start', type=int, required=True, help='scroll starts (fade in 6 frames before)')
    ap.add_argument('--end', type=int, required=True, help='scroll lands on the value')
    ap.add_argument('--out', type=int, required=True, help='fade-out start frame')
    ap.add_argument('--unit', default='كم')
    ap.add_argument('--step', type=float, help='spacing of the numbers in the column (default: about 12 lines)')
    ap.add_argument('--pos', type=float, nargs=2, default=(0, 0), metavar=('X', 'Y'))
    ap.add_argument('--scale', type=float, default=0.25)
    ap.add_argument('--dest', type=Path, default=KIT)
    a = ap.parse_args()
    text, lines = build(a)
    path = a.dest / f'counter_{a.name}.setting'
    path.write_text(text, encoding='utf-8')
    print(path)
    print(' '.join(lines))


if __name__ == '__main__':
    main()
