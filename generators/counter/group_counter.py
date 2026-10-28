"""Wrap one counter's loose nodes (<prefix>_*) from an exported .comp into one group
<prefix>, as a .setting for comp:Paste. Links to nodes outside the counter are dropped
from the text, and the nodes are laid out on the user's grid (LAYOUT). The group has one output, the 3D board (_Move), which group_counter.lua
plugs into the country's Merge3D like the cities and trains; the board's Translate X/Y
and Scale are published.

usage: group_counter.py <export.comp> <prefix> [<prefix> ...] > counters.setting
"""
import re
import sys


def blocks(text, prefix):
    """{name: block text} for every top-level tool whose name starts with prefix + '_'."""
    out = {}
    for m in re.finditer(r"^\t\t(" + re.escape(prefix) + r"_\w+) = \w+ \{\n", text, re.M):
        end = text.index("\n\t\t},\n", m.start())  # the tool's own closing brace
        out[m.group(1)] = text[m.start():end + 5]
    return out


def drop_outside_links(block, names):
    """Remove Inputs whose SourceOp is a node outside the counter."""
    def keep(m):
        return m.group(0) if m.group(2) in names else ""
    return re.sub(r"\t{4}([\w.\[\]\"]+) = Input \{\n\t{5}SourceOp = \"(\w+)\",\n\t{5}Source = \"\w+\",\n\t{4}\},?\n",
                  keep, block)


# The user's layout (their ARE_Counter, 2026-10-28): a grid right beside the group's own position,
# so the nodes are in view when the group is opened. (column, row) per node; columns 110 apart
# from x - 660, rows 33 apart from y - 16. FadeImg/ShadowFadeImg get their own column (in the
# user's group they sat exactly on TextShadow/Blur).
LAYOUT = {"Window": (0, -1), "Empty": (1, -1), "Numbers": (0, 0), "Unit": (0, 1), "Join": (1, 0),
          "Gate": (2, 0), "TextShadow": (3, 0), "Blur": (3, 1), "FadeImg": (4, 0), "ShadowFadeImg": (4, 1),
          "Plane": (5, 0), "ShadowPlane": (5, 1), "Move": (6, 0.8)}
SIZE = "{ 725.174, 166.779, 354.008, 85.7467 }"  # the user's open-group size


def layout(g, prefix, gx, gy):
    """Lay a group's nodes out on LAYOUT around (gx, gy) and centre the group's view on them."""
    xs, ys = [], []
    for name, (c, r) in LAYOUT.items():
        x, y = gx - 660 + 110 * c, gy - 16 + 33 * r
        m = re.search(r"\n(\t+)" + prefix + "_" + name + r" = \w+ \{", g)
        if not m:
            continue
        end = re.compile(r"\n" + m.group(1) + r"\}").search(g, m.end())  # the node's own closing brace
        part = re.sub(r"Pos = \{ [-\d.e]+, [-\d.e]+ \}", f"Pos = {{ {x:.2f}, {y:.2f} }}", g[m.start():end.start()], count=1)
        g = g[:m.start()] + part + g[end.start():]
        xs.append(x), ys.append(y)
    g = re.sub(r"(ViewInfo = GroupInfo \{.*?)Size = \{[^}]*\}", r"\1Size = " + SIZE, g, count=1, flags=re.S)
    return re.sub(r"(ViewInfo = GroupInfo \{.*?)Offset = \{[^}]*\}",
                  r"\1Offset = { %.1f, %.1f }" % (-(min(xs) + max(xs)) / 2, -(min(ys) + max(ys)) / 2), g, count=1, flags=re.S)


def group(text, prefix):
    tools = blocks(text, prefix)
    names = set(tools)
    pos = {n: tuple(map(float, re.search(r"Pos = \{ ([-\d.e]+), ([-\d.e]+) \}", b).groups()))
           for n, b in tools.items() if "Pos = {" in b}
    gx, gy = pos[prefix + "_Move"]
    move = tools[prefix + "_Move"]
    def val(key, default):
        m = re.search(r"\[\"" + re.escape(key) + r"\"\] = Input \{ Value = ([-\d.e]+)", move)
        return m.group(1) if m else default
    inner = "".join("\t" + line if line else line
                    for b in tools.values()
                    for line in drop_outside_links(b, names).splitlines(True))
    out = f"""\t\t{prefix} = GroupOperator {{
\t\t\tNameSet = true,
\t\t\tInputs = ordered() {{
\t\t\t\tInput1 = InstanceInput {{ SourceOp = "{prefix}_Move", Source = "Transform3DOp.Translate.X", Name = "Move X", Default = {val("Transform3DOp.Translate.X", 0)}, }},
\t\t\t\tInput2 = InstanceInput {{ SourceOp = "{prefix}_Move", Source = "Transform3DOp.Translate.Y", Name = "Move Y", Default = {val("Transform3DOp.Translate.Y", 0)}, }},
\t\t\t\tInput3 = InstanceInput {{ SourceOp = "{prefix}_Move", Source = "Transform3DOp.Scale.X", Name = "Size", Default = {val("Transform3DOp.Scale.X", 1)}, }},
\t\t\t}},
\t\t\tOutputs = {{
\t\t\t\tMainOutput1 = InstanceOutput {{ SourceOp = "{prefix}_Move", Source = "Output", }},
\t\t\t}},
\t\t\tViewInfo = GroupInfo {{
\t\t\t\tPos = {{ {gx}, {gy} }},
\t\t\t\tFlags = {{ AllowPan = false, AutoSnap = true, RemoveRouters = true }},
\t\t\t\tSize = {SIZE},
\t\t\t\tDirection = "Horizontal",
\t\t\t\tPipeStyle = "Direct",
\t\t\t\tScale = 1,
\t\t\t\tOffset = {{ 0, 0 }}
\t\t\t}},
\t\t\tTools = ordered() {{
{inner}\t\t\t}},
\t\t}},
"""
    return layout(out, prefix, gx, gy), len(tools)


if __name__ == "__main__":
    text = open(sys.argv[1]).read()
    parts = [group(text, p) for p in sys.argv[2:]]
    for p, (_, n) in zip(sys.argv[2:], parts):
        print(f"{p}: {n} nodes", file=sys.stderr)
    print("{\n\tTools = ordered() {\n" + "".join(t for t, _ in parts) + "\t},\n}")
