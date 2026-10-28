"""Move a counter's fades off the planes' Diffuse.Opacity onto the images' alpha.

A plane at opacity < 1 still blocks what is drawn after it: the counter's shadow punched
holes through the UAE flag, showing the raw satellite (2026-10-28; my-fusion-skills rule
"Fade a 3D plane by its image's alpha"). For <prefix>_Plane and <prefix>_ShadowPlane this
puts a BrightnessContrast (Alpha on, Gain driven by the plane's old opacity spline) between
the image and the plane and drops the plane's opacity link (back to 1).

usage: fade_fix.py <export.comp> <out.setting> <prefix>...
  a grouped prefix (<prefix> = GroupOperator in the export) is fixed inside its group; a loose
  one is fixed, then grouped with group_counter.py.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import group_counter  # noqa: E402


def fix(text, prefix):
    for plane, bc in (("Plane", "FadeImg"), ("ShadowPlane", "ShadowFadeImg")):
        name = f"{prefix}_{plane}"
        m = re.search(r"^(\t+)" + name + r" = ImagePlane3D \{\n", text, re.M)
        ind = m.group(1)
        close = re.compile(r"\n" + ind + r"\},?\n").search(text, m.start())  # the last tool has no comma
        end = close.end()
        block = text[m.start():end]
        if not block.endswith("},\n"):
            block = block[:-2] + "},\n"
        src = re.search(r"MaterialInput = Input \{\n\t+SourceOp = \"(\w+)\"", block).group(1)
        op = re.search(r"(\t+)\[\"MtlStdInputs\.Diffuse\.Opacity\"\] = Input \{\n\t+SourceOp = \"(\w+)\",\n\t+Source = \"Value\",\n\t+\},?\n", block)
        if not op:
            raise SystemExit(f"{name}: opacity is not keyed, nothing to move")
        x, y = map(float, re.search(r"Pos = \{ ([-\d.e]+), ([-\d.e]+) \}", block).groups())
        block = block.replace(op.group(0), "")
        block = re.sub(r"(MaterialInput = Input \{\n\t+SourceOp = )\"\w+\"", r'\1"' + f"{prefix}_{bc}" + '"', block)
        i2, i3 = ind + "\t", ind + "\t\t"
        new = (f"{ind}{prefix}_{bc} = BrightnessContrast {{\n"
               f"{i2}Inputs = {{\n"
               f"{i3}Alpha = Input {{ Value = 1, }},\n"
               f"{i3}Gain = Input {{ SourceOp = \"{op.group(2)}\", Source = \"Value\", }},\n"
               f"{i3}Input = Input {{ SourceOp = \"{src}\", Source = \"Output\", }},\n"
               f"{i2}}},\n"
               f"{i2}ViewInfo = OperatorInfo {{ Pos = {{ {x - 110:.2f}, {y:.2f} }} }},\n"
               f"{ind}}},\n")
        text = text[:m.start()] + new + block + text[end:]
    return text


def group_block(text, prefix):
    m = re.search(r"^\t\t" + prefix + r" = GroupOperator \{\n", text, re.M)
    if not m:
        return None
    end = re.compile(r"\n\t\t\},?\n").search(text, m.start()).end()
    g = text[m.start():end]
    return g if g.endswith("},\n") else g[:-2] + "},\n"


if __name__ == "__main__":
    text = Path(sys.argv[1]).read_text()
    out = []
    for p in sys.argv[3:]:
        g = group_block(text, p)
        if g:
            out.append(fix(g, p))
        else:
            out.append(group_counter.group(fix(text, p), p)[0])
        print(p, "grouped" if g else "loose -> grouped", file=sys.stderr)
    Path(sys.argv[2]).write_text("{\n\tTools = ordered() {\n" + "".join(out) + "\t},\n}\n")
