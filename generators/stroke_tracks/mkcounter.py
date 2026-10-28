#!/usr/bin/env python3
"""On-screen distance counter, e.g. "2,750 كم" for a rail network (the Kuwait oil counter's style).

The number counts from 0 to VALUE between START and END with a smooth ease (Text+ expression, so it
always lands exactly on VALUE), followed by the unit. It fades in 6 frames before START and fades out
from OUT. Open Sans Bold digits and Damascus Bold Arabic, white, soft shadow; a full-frame 2160x3840 overlay.

    mkcounter.py SAU_North 2750 --start 280 --end 316 --out 380 [--unit كم] [--center 0.6 0.86]

Writes <out-dir>/counter_<name>.setting with group <NAME>_Counter (output: <NAME>_Counter_Fade).
Live: Counters_Over (a Merge between Vector_Layers and MediaOut1) takes it as Foreground.
Both Text+ nodes and their Merge belong inside the group to avoid a dependency loop
through an external tool. Separate fonts prevent missing Arabic or digit glyphs.
"""
import argparse
from pathlib import Path

KIT = Path.home() / 'edit-projects/project2/shorts/gulf_trains_lines/kit'


def number_expression(value, start, end):
    p = f'min(1, max(0, (time - {start}) / {end - start}))'
    n = f'floor({value} * ({p})^2 * (3 - 2 * ({p})) + 0.5)'
    # thousands separator only from 1,000 up ("519", not "0,519")
    return (f'{n} >= 1000 and string.format("%d,%03d", floor({n} / 1000), {n} % 1000)'
            f' or string.format("%d", {n})')


def build(name, value, start, end, out, unit='كم', center=(0.6, 0.86), size=0.16, w=2160, h=3840):
    g = f'{name}_Counter'
    expr = f'Text(({number_expression(value, start, end)}))'
    unit = unit.replace('\\', '\\\\').replace(chr(34), '\\' + chr(34))
    expr = expr.replace('"', '\\"')
    fade = {start - 6: 0, start: 1, out: 1, out + 6: 0}
    keys = ', '.join(f'[{f}] = {{ {v} }}' for f, v in sorted(fade.items()))
    return f'''{{ Tools = ordered() {{
{g} = GroupOperator {{ NameSet = true,
\tOutputs = {{ MainOutput1 = InstanceOutput {{ SourceOp = "{g}_Fade", Source = "Output", }}, }},
\tViewInfo = GroupInfo {{ Pos = {{ 0, 0 }} }},
\tTools = ordered() {{
{g}_Text = TextPlus {{ NameSet = true, Inputs = {{
\tWidth = Input {{ Value = {w}, }}, Height = Input {{ Value = {h}, }}, UseFrameFormatSettings = Input {{ Value = 0, }},
\tCenter = Input {{ Value = {{ {center[0]}, {center[1]} }}, }},
\tSize = Input {{ Value = {size}, }},
\tFont = Input {{ Value = "Open Sans", }}, Style = Input {{ Value = "Bold", }},
\tStyledText = Input {{ Expression = "{expr}", }},
}}, ViewInfo = OperatorInfo {{ Pos = {{ 0, 0 }} }}, }},
{g}_Unit = TextPlus {{ NameSet = true, Inputs = {{
\tWidth = Input {{ Value = {w}, }}, Height = Input {{ Value = {h}, }}, UseFrameFormatSettings = Input {{ Value = 0, }},
\tCenter = Input {{ Value = {{ 0.27, {center[1]} }}, }},
\tSize = Input {{ Value = {size}, }},
\tFont = Input {{ Value = "Damascus", }}, Style = Input {{ Value = "Bold", }},
\tStyledText = Input {{ Value = "{unit}", }},
}}, ViewInfo = OperatorInfo {{ Pos = {{ 0, 33 }} }}, }},
{g}_Both = Merge {{ NameSet = true, Inputs = {{
\tBackground = Input {{ SourceOp = "{g}_Text", Source = "Output", }},
\tForeground = Input {{ SourceOp = "{g}_Unit", Source = "Output", }},
\tPerformDepthMerge = Input {{ Value = 0, }},
}}, ViewInfo = OperatorInfo {{ Pos = {{ 110, 0 }} }}, }},
{g}_Shadow = Shadow {{ NameSet = true, Inputs = {{
\tSoftness = Input {{ Value = 0.0094, }},
\tInput = Input {{ SourceOp = "{g}_Both", Source = "Output", }},
}}, ViewInfo = OperatorInfo {{ Pos = {{ 220, 0 }} }}, }},
{g}_Clear = Background {{ NameSet = true, Inputs = {{
\tWidth = Input {{ Value = {w}, }}, Height = Input {{ Value = {h}, }}, UseFrameFormatSettings = Input {{ Value = 0, }}, TopLeftAlpha = Input {{ Value = 0, }},
}}, ViewInfo = OperatorInfo {{ Pos = {{ 220, 33 }} }}, }},
{g}_Visibility = BezierSpline {{ KeyFrames = {{ {keys} }} }},
{g}_Fade = Merge {{ NameSet = true, Inputs = {{
\tBackground = Input {{ SourceOp = "{g}_Clear", Source = "Output", }},
\tForeground = Input {{ SourceOp = "{g}_Shadow", Source = "Output", }},
\tBlend = Input {{ SourceOp = "{g}_Visibility", Source = "Value", }},
}}, ViewInfo = OperatorInfo {{ Pos = {{ 330, 33 }} }}, }},
\t}},
}},
}} }}
'''


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('name')
    ap.add_argument('value', type=int)
    ap.add_argument('--start', type=int, required=True)
    ap.add_argument('--end', type=int, required=True)
    ap.add_argument('--out', type=int, required=True, help='frame the fade-out starts')
    ap.add_argument('--unit', default='كم')
    ap.add_argument('--center', type=float, nargs=2, default=(0.6, 0.86))
    ap.add_argument('--out-dir', type=Path, default=KIT)
    a = ap.parse_args()
    if not a.start < a.end < a.out:
        raise SystemExit('need start < end < out')
    path = a.out_dir / f'counter_{a.name.lower()}.setting'
    path.write_text(build(a.name, a.value, a.start, a.end, a.out, a.unit, tuple(a.center)))
    print(path)


if __name__ == '__main__':
    main()
