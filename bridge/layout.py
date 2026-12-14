"""Pure Python Fusion flow layout. Coordinates are file units (110 x 33 per node)."""
from pathlib import Path
import math
import re
import sys

NODE_W, NODE_H = 110.0, 33.0


def match_brace(text, i):
    """Index just past the '}' matching the '{' at text[i]; skips strings."""
    depth, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            i += 1
            while i < n and text[i] != '"':
                i += 2 if text[i] == "\\" else 1
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("unbalanced braces")


ENTRY = re.compile(r'\s*(?:\["?)?([A-Za-z_][\w]*)(?:"?\])?\s*=\s*([A-Za-z_][\w]*)\s*\{')


def tools_in(text, start, end, parent, out):
    """Parse `Name = Type { ... },` entries of a Tools table between start and end."""
    i = start
    while i < end:
        m = ENTRY.match(text, i, end)
        if not m:
            i += 1
            continue
        name, typ = m.group(1), m.group(2)
        b0 = m.end() - 1
        b1 = match_brace(text, b0)
        block = text[b0:b1]
        inner = re.search(r"\bTools\s*=\s*(?:ordered\(\)\s*)?\{", block)
        own = block
        if inner:
            t0 = b0 + inner.end() - 1
            t1 = match_brace(text, t0)
            own = text[b0:t0] + text[t1:b1]
            tools_in(text, t0 + 1, t1 - 1, name, out)
        pos = re.search(r"ViewInfo\s*=\s*(OperatorInfo|GroupInfo)\s*\{[^{}]*?Pos\s*=\s*\{\s*([-+\d.eE]+)\s*,\s*([-+\d.eE]+)", own)
        info = {"type": typ, "parent": parent, "links": set(re.findall(r'SourceOp\s*=\s*"([^"]+)"', own)),
                "inputs": [(a or b, src) for a, b, src in re.findall(r'(?:\["([^"]+)"\]|(\w+))\s*=\s*Input\s*\{\s*SourceOp\s*=\s*"([^"]+)"', own)],
                "published": set(re.findall(r'InstanceInput\s*\{\s*SourceOp\s*=\s*"([^"]+)",\s*Source\s*=\s*"([^"]+)"', own))}
        if pos:
            info["pos"] = (float(pos.group(2)), float(pos.group(3)))
        if inner:
            gi = re.search(r"ViewInfo\s*=\s*GroupInfo\s*\{", own)
            if gi:
                gtext = own[gi.end() - 1:match_brace(own, gi.end() - 1)]
                size = re.search(r"Size\s*=\s*\{\s*([-+\d.eE]+)\s*,\s*([-+\d.eE]+)(?:\s*,\s*([-+\d.eE]+)\s*,\s*([-+\d.eE]+))?", gtext)
                off = re.search(r"Offset\s*=\s*\{\s*([-+\d.eE]+)\s*,\s*([-+\d.eE]+)", gtext)
                scale = re.search(r"Scale\s*=\s*([-+\d.eE]+)", gtext)
                info["group"] = {
                    "size": (float(size.group(1)), float(size.group(2))) if size else None,
                    # Size = {w, h, left inset, top inset}: where the group node sits inside its opened panel
                    "inset": (float(size.group(3)), float(size.group(4))) if size and size.group(3) else None,
                    "offset": (float(off.group(1)), float(off.group(2))) if off else (0.0, 0.0),
                    "scale": float(scale.group(1)) if scale else 1.0,
                    # collapsed groups are one node on screen; only an expanded group shows its frame
                    "expanded": bool(re.search(r"Expanded\s*=\s*true", gtext)),
                }
        info["span"] = (m.start(), b1)
        info["body_start"] = b0
        out[name] = info
        i = b1


def parse(text):
    out = {}
    top = re.search(r"\bTools\s*=\s*(?:ordered\(\)\s*)?\{", text)
    if not top:
        raise SystemExit("no Tools table found")
    t0 = top.end() - 1
    tools_in(text, t0 + 1, match_brace(text, t0) - 1, None, out)
    return out



FAR_TOP = 4.5 * NODE_W   # top-level nodes and sections sit within 4 node widths (sideways) of what they connect to
FAR_ROWS = 20 * NODE_H   # ... and within 20 rows up or down


MAX_GROUP_NODES = 35    # nodes inside one group, nested groups included, animation curves not (user, 2026-12-01:
                        # a dotted line came as 131 + 146 nodes in two groups; "more than 35 is unacceptable").
                        # Over it only with big_group_reason: a written reason why there is no other way (logged).
MIN_REASON = 20         # characters: a real sentence, not "ok"
BIG_GROUP_LOG = Path(__file__).resolve().parent / "big_groups.log"


def group_sizes(comp):
    """{group: number of nodes inside it at any depth}; curves and modifiers (no position) don't count."""
    out = {n: 0 for n, t in comp.items() if "group" in t}
    for n, t in comp.items():
        if "pos" not in t:
            continue
        p = t.get("parent")
        while p is not None and p in out:
            out[p] += 1
            p = comp[p].get("parent")
    return out


COUNTRY_GROUP = re.compile(r"^(?:[A-Z]{3}|EU)_Flag$")   # a country stack from the map app (ESP_Flag, SYR_Flag, USA_Flag)


def is_country_group(name, comp):
    """A map-app country stack, or a group inside one: exempt from rule 10. A country's shapes grow with its islands
    (Spain 48 nodes), and its stack must match the export (user, 2026-12-02: "when this group has this pattern then it
    should be allowed")."""
    seen = set()
    while name and name not in seen:
        if COUNTRY_GROUP.match(name):
            return True
        seen.add(name); name = comp.get(name, {}).get("parent")
    return False


def too_big_groups(comp, limit=MAX_GROUP_NODES, reason=None, what="paste", item=""):
    """Rule 10 (layout-rules.md). Returns None when every group fits, or when the caller gave a real reason
    (`big_group_reason`): then the override is logged to bridge/big_groups.log. Otherwise returns the refusal."""
    big = sorted(((c, g) for g, c in group_sizes(comp).items() if c > limit and not is_country_group(g, comp)), reverse=True)
    if not big:
        return None
    names = ", ".join(f"{g} has {c} nodes" for c, g in big)
    if reason and len(reason.strip()) >= MIN_REASON:
        import datetime
        with open(BIG_GROUP_LOG, "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M} {what} {item}: {names} | reason: {reason.strip()}\n")
        return None
    return (f"{what} refused: {names}; a group may hold at most {limit} nodes (skills/resolve-bridge/references/"
            f"layout-rules.md, rule 10). Nothing was changed. A group that big is slow to play and impossible to read: "
            f"build the element with fewer nodes (use a node's own features, e.g. Text+ shading for a shadow instead of "
            f"a chain of nodes; fewer, bigger pieces), or make it two separate elements. Only when there is truly no "
            f"other way: pass big_group_reason=\"<why, at least {MIN_REASON} characters>\" (it is logged).")


def check(comp, prefix="", far=3 * NODE_W):
    want = lambda n: n.startswith(prefix)
    placed = {n: t for n, t in comp.items() if "pos" in t}
    issues = []

    # neighbours: links in both directions, seen at the same level (a link into a group's inside counts as a link to
    # the group itself; 2026-11-27: a test agent's group sat 10 nodes from the scene and nothing noticed)
    def at_level(s, parent):
        while s in comp and comp[s]["parent"] != parent and comp[s]["parent"] is not None:
            s = comp[s]["parent"]
        return s if s in placed and placed[s]["parent"] == parent else None
    nb = {n: set() for n in placed}
    for n, t in placed.items():
        for s in t["links"]:
            v = at_level(s, t["parent"])
            if v and v != n:
                nb[n].add(v)
                nb[v].add(n)

    levels = {}
    for n, t in placed.items():
        levels.setdefault(t["parent"], []).append(n)

    for parent, names in levels.items():
        names.sort(key=lambda n: placed[n]["pos"])
        for a_i, a in enumerate(names):
            ax, ay = placed[a]["pos"]
            for b in names[a_i + 1:]:
                bx, by = placed[b]["pos"]
                if bx - ax >= NODE_W:
                    break
                if abs(by - ay) < NODE_H and (want(a) or want(b)):
                    issues.append(f"stacked  {a} and {b} at ({ax:.0f}, {ay:.0f})" + (f" in group {parent}" if parent else ""))
        for n in names:
            if not want(n) or not nb[n]:
                continue
            x, y = placed[n]["pos"]
            d = min(math.hypot(placed[m]["pos"][0] - x, placed[m]["pos"][1] - y) for m in nb[n])
            near = min(nb[n], key=lambda m: math.hypot(placed[m]["pos"][0] - x, placed[m]["pos"][1] - y))
            if parent is None:
                # top level: sections sit in the columns beside the lane (sideways <= 4.5 nodes) and stacks may run down
                # a column (<= 20 rows); beyond that it's a layout fault (blocking)
                dx = min(abs(placed[m]["pos"][0] - x) for m in nb[n]); dy = min(abs(placed[m]["pos"][1] - y) for m in nb[n])
                if dx > FAR_TOP or dy > FAR_ROWS:
                    issues.append(f"far      {n} is {dx / NODE_W:.0f} node widths across / {dy / NODE_H:.0f} rows from its nearest link {near}")
            elif d > far:
                issues.append(f"stray    {n} is {d / NODE_W:.0f} node widths from its nearest link {near}")

    for n, t in placed.items():
        if not t["parent"] or not want(n):
            continue
        published = comp.get(t["parent"], {}).get("published", set())
        for inp, src in sorted(t["inputs"]):
            if src in placed and placed[src]["parent"] != t["parent"] and src != t["parent"] and (n, inp) not in published:
                issues.append(f"hidden   {src} -> {n}.{inp} enters group {t['parent']} without a group input")

    # opened group frames (Size hangs below the group node) against every other top-level item
    def rect(n):
        x, y = placed[n]["pos"]
        g = placed[n].get("group")
        if g and g.get("size") and g.get("expanded"):
            w, h = g["size"]
            return (x - w / 2, y - NODE_H / 2, x + w / 2, y + NODE_H / 2 + h)
        return (x - NODE_W / 2, y - NODE_H / 2, x + NODE_W / 2, y + NODE_H / 2)
    tops = [n for n in placed if placed[n]["parent"] is None]
    framed = []   # open group frames overlap other nodes while open; that is how Fusion shows them, not a layout fault
    for g in framed:
        a = rect(g)
        for n in tops:
            if n == g or (n in framed and n < g):
                continue
            b = rect(n)
            if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] and (want(g) or want(n)):
                issues.append(f"covered  opened group {g} covers {n}")

    for g, t in comp.items():
        gi = t.get("group")
        if not gi or not gi["size"] or not want(g):
            continue
        inner = levels.get(g, [])
        if not inner:
            continue
        ox, oy = gi["offset"]
        s = gi["scale"] or 1.0
        px0, py0, px1, py1 = group_panel(gi)
        outside = [n for n in inner
                   if (placed[n]["pos"][0] + ox) * s - NODE_W / 2 < px0 - 1 or (placed[n]["pos"][0] + ox) * s + NODE_W / 2 > px1 + 1
                   or (placed[n]["pos"][1] + oy) * s - NODE_H / 2 < py0 - 1 or (placed[n]["pos"][1] + oy) * s + NODE_H / 2 > py1 + 1]
        if outside:
            xs = [placed[n]["pos"][0] for n in inner]
            ys = [placed[n]["pos"][1] for n in inner]
            what = "opens EMPTY" if len(outside) == len(inner) else f"misses {len(outside)} of {len(inner)} nodes"
            size, off = group_view_for([(x - NODE_W / 2, y - NODE_H / 2, x + NODE_W / 2, y + NODE_H / 2) for x, y in zip(xs, ys)])
            issues.append(f"group    {g} {what}: rebuild its view (layout.group_text): Size = {{ {', '.join(f'{v:.1f}' for v in size)} }},"
                          f" Offset = {{ {off[0]:.1f}, {off[1]:.1f} }}")

    return issues


def edges(comp):
    """(source, consumer) edges, including published group inputs."""
    result = {(s, n) for n, t in comp.items() for s in t['links'] if s in comp}
    for g, t in comp.items():
        for inner, inp in t['published']:
            for field, src in comp.get(inner, {}).get('inputs', []):
                if field == inp and src in comp and comp[src]['parent'] != g:
                    result.add((src, g))
    return sorted(result)


def group_panel(gi):
    """The opened panel of a group, relative to the group node, in the same units as inner node positions after
    adding Offset: x from -left inset to width - left inset, y from -top inset to height - top inset.
    Verified 2026-11-27 on two groups that open correctly (skills/fusion/assets/moving-icons.setting and the map app's
    GCC_Border_Highlight_Group). Without insets Fusion uses the node centred on top: left = w/2, top = 24.24."""
    w, h = gi['size']
    l, t = gi.get('inset') or (w/2, 24.2424)
    return (-l, -t, w-l, h-t)


def group_view_for(rects):
    """Size and Offset so an opened group shows all its nodes (rects = inner node rectangles) with a margin."""
    x0 = min(r[0] for r in rects); y0 = min(r[1] for r in rects)
    x1 = max(r[2] for r in rects); y1 = max(r[3] for r in rects)
    # snug: the panel covers only the nodes plus half a node on each side (user, 2026-11-27: "it should cover only
    # the area where we have nodes")
    w, h = x1-x0+NODE_W, y1-y0+NODE_H
    l, t = w/2, NODE_H
    ox = -(x0+x1)/2                 # centred left/right on the group node
    oy = -t+NODE_H/2-y0            # top row half a node below the panel's top edge
    return (w, h, l, t), (ox, oy)


STACK_GAP_Y = 3*NODE_H   # vertical gap between stacks on one side


def footprint(tool):
    # a group always counts as one node: opening it is temporary, and the layout must not depend on which groups the
    # user happens to have open (2026-11-27: open S1_Legend pushed MediaOut1 38 rows down)
    w, h = NODE_W, 0
    return max(NODE_W, w), NODE_H + h


def rect(tool, pos=None):
    x, y = pos if pos is not None else tool['pos']
    w, h = footprint(tool)
    return x-w/2, y-NODE_H/2, x+w/2, y-NODE_H/2+h


def overlaps(a, b):
    return a[0] < b[2]-1e-7 and b[0] < a[2]-1e-7 and a[1] < b[3]-1e-7 and b[1] < a[3]-1e-7


def bounds(nodes, positions):
    rs = [rect(nodes[n], p) for n, p in positions.items()]
    return (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))


def crossings(positions, links):
    """Count proper straight-line intersections; shared endpoints do not cross."""
    es = [(s, d) for s, d in links if s in positions and d in positions and s != d]
    def orient(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    count = 0
    for i, (s, d) in enumerate(es):
        for u, v in es[i+1:]:
            if len({s, d, u, v}) < 4:
                continue
            a,b,c,e = (positions[n] for n in (s,d,u,v))
            count += orient(a,b,c)*orient(a,b,e) < -1e-7 and orient(c,e,a)*orient(c,e,b) < -1e-7
    return count


def layer(nodes, links, entries=None):
    """Compact layered DAG layout, with eight alternating barycenter sweeps.

    Cyclic input is rejected explicitly rather than hanging or moving wiring.
    Mapping input carries group footprints; an iterable of names uses normal nodes.
    """
    links = list(links)
    if not isinstance(nodes, dict):
        nodes = {n: {} for n in nodes}
    if not nodes:
        return {}
    ins = {n: set() for n in nodes}; outs = {n: set() for n in nodes}
    for s,d in links:
        if s in nodes and d in nodes and s != d:
            ins[d].add(s); outs[s].add(d)
    depth = {}; pending = set(nodes)
    while pending:
        ready = sorted(n for n in pending if ins[n] <= depth.keys())
        if not ready:
            raise ValueError('cyclic flow graph cannot be layered')
        for n in ready:
            depth[n] = 1 + max((depth[s] for s in ins[n]), default=-1)
            pending.remove(n)
    for n in sorted(nodes, key=lambda n: depth[n], reverse=True):
        if outs[n]:
            depth[n] = min(depth[d] for d in outs[n])-1
    cols = [sorted(n for n in nodes if depth[n] == d) for d in sorted(set(depth.values()))]
    # A long chain (many columns, few nodes each) flows DOWN instead: each column becomes a row, so the spine runs
    # top to bottom and every feeder sits on the same row as what it feeds (user, 2026-11-27: S1_Legend was one
    # 2365-wide row with long links).
    MAX_COLUMNS = 6   # never wider than this (user, 2026-11-27: "I don't want to see wide stacks anymore")
    vertical = len(cols) > MAX_COLUMNS

    def spine_layout():
        """Main chain straight down in one column; every other node on the row of the node it feeds, to its left."""
        # the spine follows the LONGEST chain of inputs (not the pulled-in depth, which puts feeders level with it)
        chain = {}
        def length(n):
            if n not in chain:
                chain[n] = 1 + max((length(m) for m in ins[n]), default=0)
            return chain[n]
        sinks = [n for n in nodes if not outs[n]] or list(nodes)
        n = max(sinks, key=lambda n: (length(n), n))
        spine = []
        while n is not None:
            spine.append(n)
            n = max(ins[n], key=lambda m: (length(m), m), default=None)
        spine.reverse()
        pos = {}; y = 0.
        for n in spine:
            pos[n] = (0., y)
            y += footprint(nodes[n])[1]+NODE_H
        step = 1.5*NODE_W
        taken = {}
        for n in sorted((m for m in nodes if m not in pos), key=lambda m: -length(m) if False else -depth[m]):
            targets = [d for d in outs[n] if d in pos]
            if not targets:
                continue
            d = min(targets, key=lambda d: pos[d][1])
            row = pos[d][1]; x = pos[d][0]-step
            while (x, row) in taken.values() or any(abs(px-x) < 1 and abs(py-row) < 1 for px, py in pos.values()):
                x -= step
            pos[n] = (x, row); taken[n] = (x, row)
        # anything still unplaced (feeds nothing placed): its own rows below
        for n in nodes:
            if n not in pos:
                pos[n] = (-step, y); y += NODE_H*2
        return pos

    def entry_layout():
        """The path an outside input takes (entry -> output) is the main column, on the right; everything else is laid
        out on its own to the left, its last node on the row where it feeds the main column. The input wire then runs
        down an empty column (user, 2026-11-27: S1_Legend's input wire crossed the whole group)."""
        e = sorted(entries & set(nodes))[0]
        main = [e]
        while outs[main[-1]]:
            main.append(max(outs[main[-1]], key=lambda d: (depth[d], d)))
        rest = {n: nodes[n] for n in nodes if n not in main}
        if not rest:
            return {n: (0., i*2*NODE_H) for i, n in enumerate(main)}
        # a group's input arrives at the TOP of its panel and its output leaves at the bottom: the entry path starts
        # on the top row, and everything feeding it flows UP to meet it there (user, 2026-11-27: up and down too)
        rpos = layer(rest, links)
        rpos = {n: (x, -y) for n, (x, y) in rpos.items()}
        feeders = [n for n in rest if main[0] in outs[n]] or list(rest)
        y0 = min(rpos[n][1] for n in feeders)
        x_main = max(x for x, _ in rpos.values()) + 1.5*NODE_W
        pos = dict(rpos)
        bottom = max(y for _, y in rpos.values())
        for i, n in enumerate(main):
            pos[n] = (x_main, y0 + i*2*NODE_H)
        # the group's input and output ports sit on the group node, at the TOP of the panel: the node right after the
        # input and the node right before the output are the closest nodes to them (user, 2026-11-27)
        top = min(y for _, y in pos.values())
        return {n: (x, y - top) for n, (x, y) in pos.items()}

    def positions():
        if vertical and entries and entries & set(nodes):
            return entry_layout()
        if vertical:
            return spine_layout()
        pos = {}; x = 0.; previous = 0.
        for i, col in enumerate(cols):
            w = max(footprint(nodes[n])[0] for n in col)
            if i:
                x += previous/2+w/2+NODE_W/2
            y = 0.
            for n in col:
                pos[n] = (x,y)
                y += footprint(nodes[n])[1]+NODE_H
            previous = w
        return pos
    best = positions(); score = crossings(best, links)
    for sweep in range(8):
        forward = sweep % 2 == 0
        order = range(1,len(cols)) if forward else range(len(cols)-2,-1,-1)
        for i in order:
            neighbour = cols[i-1 if forward else i+1]
            ranks = {n:j for j,n in enumerate(neighbour)}
            old = {n:j for j,n in enumerate(cols[i])}
            def bary(n):
                ns = (ins[n] if forward else outs[n]) & ranks.keys()
                return sum(ranks[m] for m in ns)/len(ns) if ns else old[n]
            cols[i].sort(key=lambda n: (bary(n), old[n]))
        p = positions(); c = crossings(p, links)
        if c <= score:
            best, score = p, c
    # final pass, from the output column backwards: every node is ordered by where its consumer sits, then by the
    # consumer's input port (input 1 on top), so wires neither cross between columns nor enter a later port above
    # an earlier one (user, 2026-11-27: "the 4th node is wired to the last input")
    row = {}
    for col in reversed(cols):
        old = {n: best[n][1] for n in col}
        def key(n):
            keys = []
            for d in outs[n]:
                if d in row:
                    pnum = 0
                    for field, src in nodes.get(d, {}).get('inputs', []):
                        if src == n:
                            m = re.search(r'(\d+)$', field)
                            pnum = int(m.group(1)) if m else 0
                            break
                    keys.append((row[d], pnum))
            return min(keys) if keys else (float('inf'), old[n])
        col.sort(key=lambda n: (key(n), old[n]))
        row.update({n: i for i, n in enumerate(col)})
    ported = positions()
    # port order is a tie-breaker, never at the cost of crossings (shared loaders, e.g. S2_Straits, would tangle)
    if not vertical and crossings(ported, links) > score:
        return best
    return ported


def place_new(comp, new_nodes):
    """Place a new top-level block near its external connections; never move comp."""
    if set(comp) & set(new_nodes):
        raise ValueError('pasted names already exist: '+', '.join(sorted(set(comp)&set(new_nodes))))
    pos = layer(new_nodes, edges(new_nodes))
    if not pos:
        return {}
    existing = {n:t for n,t in comp.items() if t['parent'] is None and 'pos' in t}
    everything = dict(comp, **new_nodes)
    def top_of(n):   # a wire from/to a node inside a group counts as the group's (2026-12-02: ESP_Flag's output is
        seen = set()  # its inner ESPF_Scene, so the pasted group was placed as if connected to nothing)
        while everything.get(n, {}).get('parent') and n not in seen:
            seen.add(n); n = everything[n]['parent']
        return n
    all_edges = {(top_of(s), top_of(d)) for s, d in edges(everything)}
    all_edges |= {(top_of(s), top_of(d)) for d, t in everything.items() for s in t.get('links', ()) if s in everything}
    consumers = sorted({d for s,d in all_edges if s in new_nodes and d in existing})
    sources = sorted({s for s,d in all_edges if d in new_nodes and s in existing})
    b = bounds(new_nodes, pos)
    anchors = consumers or sources
    if anchors:
        target = bounds(existing, {n:existing[n]['pos'] for n in anchors})
        dx = target[0]-NODE_W/2-b[2] if consumers else target[2]+NODE_W/2-b[0]
        dy = sum(existing[n]['pos'][1] for n in anchors)/len(anchors) - (b[1]+NODE_H/2)
    else:
        dx = (max((rect(t)[2] for t in existing.values()), default=0)+NODE_W/2)-b[0]
        dy = -b[1]
    # A nearest free axis-aligned translation occurs at the preferred anchor
    # or at an obstacle boundary. Search both axes, retaining the anchor side.
    xshifts, yshifts = {0.}, {0.}
    obstacles = [rect(t) for t in existing.values()]
    for r in obstacles:
        xshifts.update((r[0]-NODE_W/2-b[2]-dx, r[2]+NODE_W/2-b[0]-dx))
        yshifts.update((r[1]-NODE_H-b[3]-dy, r[3]+NODE_H-b[1]-dy))
    candidates = [(sx,sy) for sx in xshifts for sy in yshifts
                  if (not consumers or sx<=0) and (not sources or consumers or sx>=0)]
    for sx,sy in sorted(candidates, key=lambda p:(p[0]**2+p[1]**2,abs(p[0]),p[1],p[0])):
        block = (b[0]+dx+sx,b[1]+dy+sy,b[2]+dx+sx,b[3]+dy+sy)
        if not any(overlaps(block,r) for r in obstacles):
            return {n:(x+dx+sx,y+dy+sy) for n,(x,y) in pos.items()}
    raise ValueError('cannot place pasted block')


def arrange(comp, lane=None, stacks=None):
    """Arrange top-level nodes. Unspecified nodes are automatically one final stack.

    Stacks may be a mapping of labels to names/prefixes or a list of (label,members).
    Stack gaps are measured between actual frames: 2 widths, lane gap 3 widths.
    """
    top = {n:t for n,t in comp.items() if t['parent'] is None and 'pos' in t}
    lane = [n for n in (lane or []) if n in top]
    groups = []; used = set(lane)
    for _, members in (stacks.items() if isinstance(stacks,dict) else stacks or []):
        names = [n for n in top if n not in used and any(n==p or (p.endswith('_') and n.startswith(p)) for p in members)]
        if names:
            groups.append(names); used.update(names)
    rest = [n for n in top if n not in used]
    if rest:
        groups.append(rest)
    if not lane:
        return layer(top, edges(comp))
    # the lane runs DOWN the middle (scene, renderer, post nodes, output), like the map app, so stacks on both
    # sides can feed the scene without crossing the output chain; the camera sits above the scene
    anchor = top[lane[0]]['pos']; moves = {}; y = anchor[1]
    for n in lane:
        if top[n]['type'] == 'Camera3D':
            continue
        h = footprint(top[n])[1]
        moves[n] = (anchor[0], y)
        y += h+2*NODE_H
    for n in lane:
        if top[n]['type'] == 'Camera3D':
            moves[n] = (anchor[0],anchor[1]-3*NODE_H)
    lb = bounds(top,moves); next_y = [lb[1],lb[1]]; midpoint = (len(groups)+1)//2; sides = {}
    for i,names in enumerate(groups):
        subset = {n:top[n] for n in names}; rel = layer(subset,edges(comp))
        side = int(i>=midpoint)
        if side:
            rel = {n:(-x,y) for n,(x,y) in rel.items()}
        b = bounds(subset,rel)
        dx = lb[0]-3*NODE_W-b[2] if not side else lb[2]+3*NODE_W-b[0]
        dy = next_y[side]-b[1]
        moves.update({n:(x+dx,y+dy) for n,(x,y) in rel.items()})
        sides.setdefault(side, []).extend(names)
        next_y[side] += b[3]-b[1]+STACK_GAP_Y
    # centre each side's column of stacks on the lane, so wires into the scene stay short
    for side, names in sides.items():
        ys = [moves[n][1] for n in names]
        shift = anchor[1]-(min(ys)+max(ys))/2
        for n in names:
            moves[n] = (moves[n][0], moves[n][1]+shift)
    return moves


def rewrite_positions(text, positions):
    """Edit only each named tool's own ViewInfo, using parser byte spans."""
    comp = parse(text); changes = []
    for n,(x,y) in positions.items():
        t = comp[n]; start,end = t['body_start'],t['span'][1]
        # Exclude child Tools tables, so a group's child ViewInfo cannot match.
        block = text[start:end]; inner = re.search(r'\bTools\s*=\s*(?:ordered\(\)\s*)?\{',block)
        excluded = (inner.end()-1,match_brace(block,inner.end()-1)) if inner else (-1,-1)
        views = list(re.finditer(r'ViewInfo\s*=\s*(?:OperatorInfo|GroupInfo)\s*\{',block))
        view = next((v for v in views if not excluded[0] <= v.start() < excluded[1]),None)
        if view:
            a = start+view.end()-1; z = match_brace(text,a)
            v = re.sub(r'\bPos\s*=\s*\{[^}]*\}',f'Pos = {{ {x:g}, {y:g} }}',text[a:z],count=1)
            changes.append((a,z,v))
        else:
            changes.append((end-1,end-1,f'\nViewInfo = OperatorInfo {{ Pos = {{ {x:g}, {y:g} }} }},\n'))
    for a,z,v in sorted(changes,reverse=True):
        text = text[:a]+v+text[z:]
    return text


def group_text(comp_text, group, outside_inputs=None, mirror=False, flip=False, *, preserve_positions=False):
    """Return a setting containing one rebuilt group; preserve all existing wires.

    outside_inputs is an optional iterable of (inner node, input ID, outside source).
    Incoming wires are also discovered automatically. InstanceInputs publish the
    existing wire; its SourceOp and output ID remain untouched on the inner node.
    Preserve positions to fit the panel around an existing layout.
    """
    comp = parse(comp_text); g = comp[group]
    start,end = g['span']; block = comp_text[start:end].lstrip(' \t\r\n,')
    text = '{ Tools = ordered() { '+block+' } }'
    inner = {n:t for n,t in comp.items() if t['parent']==group and 'pos' in t}
    if preserve_positions:
        inside = {n for n, t in comp.items() if start <= t['span'][0] < end}
        pos = {n: t['pos'] for n, t in inner.items()}
    else:
        inside = {n for n, t in comp.items() if t['parent'] == group} | {group}
        entry = {n for n,t in inner.items() for _,s in t['inputs'] if s not in inside}
        pos = layer(inner,edges(comp),entries=entry)
    if mirror:   # flows right-to-left: the output node faces something on its left
        pos = {n:(-x,y) for n,(x,y) in pos.items()}
    if flip:     # flows bottom-to-top: the output node faces something above it
        pos = {n:(x,-y) for n,(x,y) in pos.items()}
    if not preserve_positions or mirror or flip:
        text = rewrite_positions(text,pos)
    b = bounds(inner,pos) if pos else (-NODE_W/2,-NODE_H/2,NODE_W/2,NODE_H/2)
    (w,h,l_in,t_in),(ox,oy) = group_view_for([b])
    current = parse(text); gt = current[group]; a,z = gt['body_start'],gt['span'][1]
    body = text[a:z]
    # Locate the group's own view outside the nested Tools table.
    ti = re.search(r'\bTools\s*=\s*(?:ordered\(\)\s*)?\{',body)
    ts,te = (ti.end()-1,match_brace(body,ti.end()-1)) if ti else (-1,-1)
    view = next((m for m in re.finditer(r'ViewInfo\s*=\s*GroupInfo\s*\{',body) if not ts<=m.start()<te),None)
    gx,gy = g.get('pos',(0,0))
    v = f'ViewInfo = GroupInfo {{ Pos = {{ {gx:g}, {gy:g} }}, Size = {{ {w:g}, {h:g}, {l_in:g}, {t_in:g} }}, Scale = 1, Offset = {{ {ox:g}, {oy:g} }} }}'
    if view:
        ve = match_brace(body,view.end()-1)
        body = body[:view.start()]+v+body[ve:]
    else:
        body = body[:-1]+', '+v+' }'
    incoming = {(n,i) for n,t in inner.items() for i,s in t['inputs'] if s not in inside}
    incoming.update((n,i) for n,i,_ in outside_inputs or [])
    missing = sorted(incoming-g['published'])
    # Only the group's own Inputs table, outside Tools, is eligible.
    ti = re.search(r'\bTools\s*=\s*(?:ordered\(\)\s*)?\{',body)
    ts,te = (ti.end()-1,match_brace(body,ti.end()-1)) if ti else (-1,-1)
    im = next((m for m in re.finditer(r'\bInputs\s*=\s*\{',body) if not ts<=m.start()<te),None)
    existing = body[im.end():match_brace(body,im.end()-1)-1] if im else ''
    ids = set(re.findall(r'\b(\w+)\s*=',existing)); decl=[]; idx=1
    for n,i in missing:
        while f'Input{idx}' in ids:
            idx+=1
        decl.append(f'Input{idx} = InstanceInput {{ SourceOp = "{n}", Source = "{i}", }},')
        ids.add(f'Input{idx}')
    if decl:
        if im:
            end_inputs = match_brace(body,im.end()-1)-1
            body = body[:end_inputs]+('\n' if not existing.strip() or existing.rstrip().endswith(',') else ',\n')+'\n'.join(decl)+body[end_inputs:]
        else:
            body = body[:1]+'\nInputs = { '+ ' '.join(decl)+' },\n'+body[1:]
    return text[:a]+body+text[z:]


# ---- stack(): one call for "a merge and everything that feeds it" (user, 2026-11-27) ----

def stack_members(comp, merge):
    """The merge plus every node that feeds it and feeds nothing outside the set (curves and paths included)."""
    parent = comp[merge]['parent']
    up, todo = {merge}, [merge]
    while todo:
        n = todo.pop()
        for s in comp[n]['links']:
            if s in comp and comp[s]['parent'] == parent and s not in up:
                up.add(s); todo.append(s)
    consumers = {n: {m for m, t in comp.items() if n in t['links']} for n in up}
    changed = True
    while changed:   # drop anything that also feeds outside the set (it belongs to someone else)
        changed = False
        for n in list(up):
            if n != merge and not consumers[n] <= up:
                up.discard(n); changed = True
    return up


def stack_plan(text, merge, group=False, name=None):
    """Plan a stack. group=False: positions (grid units) that keep the merge where it is.
    group=True: a .setting with one group (merge = its output, a group input per outside wire, fitted panel),
    the names to delete and the wires to restore."""
    comp = parse(text)
    members = stack_members(comp, merge)
    placed = {n: comp[n] for n in members if 'pos' in comp[n]}
    rel = layer(placed, edges(comp))
    mx, my = comp[merge]['pos']; rx, ry = rel[merge]
    if not group:
        return {'positions': {n: ((x - rx + mx - NODE_W/2)/NODE_W, (y - ry + my - NODE_H/2)/NODE_H)
                              for n, (x, y) in rel.items()}, 'members': sorted(members)}
    name = name or merge.split('_')[0] + '_Group'
    if name in comp:
        raise ValueError(f'a tool named {name} already exists')
    wires_out = [(m, inp, src) for m, t in comp.items() if m not in members for inp, src in t['inputs'] if src in members]
    wires_in = [(n, inp, src) for n in sorted(members) for inp, src in comp[n]['inputs']
                if src not in members and src in comp]
    blocks = [text[comp[n]['span'][0]:comp[n]['span'][1]].strip().rstrip(',') for n in sorted(members)]
    inner = "{\n\tTools = ordered() {\n" + ",\n".join(blocks) + "\n\t},\n}\n"
    inner = rewrite_positions(inner, rel)
    b0 = inner.index('ordered() {') + len('ordered() {') - 1
    body = inner[b0 + 1:match_brace(inner, b0) - 1].rstrip()
    (w, h, l, t), (ox, oy) = group_view_for([rect(placed[n], p) for n, p in rel.items()])
    ins = ",\n".join(f'\t\t\t\tInput{i + 1} = InstanceInput {{ SourceOp = "{n}", Source = "{inp}", }}'
                     for i, (n, inp, _) in enumerate(wires_in))
    settings = (
        "{\n\tTools = ordered() {\n"
        f"\t\t{name} = GroupOperator {{\n"
        + (f"\t\t\tInputs = ordered() {{\n{ins}\n\t\t\t}},\n" if wires_in else "")
        + f'\t\t\tOutputs = {{ Output1 = InstanceOutput {{ SourceOp = "{merge}", Source = "Output", }} }},\n'
        f"\t\t\tViewInfo = GroupInfo {{ Pos = {{ {mx:g}, {my:g} }}, Size = {{ {w:g}, {h:g}, {l:g}, {t:g} }}, "
        f"Direction = \"Horizontal\", PipeStyle = \"Direct\", Scale = 1, Offset = {{ {ox:g}, {oy:g} }} }},\n"
        f"\t\t\tTools = ordered() {{\n{body}\n\t\t\t}},\n\t\t}},\n\t}},\n}}\n")
    return {'settings': settings, 'group': name, 'delete': sorted(members),
            'wires': wires_out + wires_in, 'members': sorted(members), 'expect': [name] + sorted(placed)}


def group_output(comp_text, group):
    """The inner node a group exposes as its main output (InstanceOutput SourceOp), or None."""
    comp = parse(comp_text); a, z = comp[group]['span']
    m = re.search(r'InstanceOutput\s*\{\s*SourceOp\s*=\s*"([^"]+)"', comp_text[a:z])
    return m.group(1) if m else None


def group_flows_left(comp, group, out_node):
    """True when the group's inside flows right-to-left (its output node is left of the other inner nodes)."""
    xs = [t['pos'][0] for n, t in comp.items() if t['parent'] == group and 'pos' in t and n != out_node]
    if not xs or out_node not in comp or 'pos' not in comp[out_node]:
        return False
    return comp[out_node]['pos'][0] < sum(xs) / len(xs)


def group_flow(comp, group, out_node):
    """(axis, sign) of a group's inner flow. Horizontal when the output node stands alone in the first or last column,
    vertical when it stands alone in the first or last row (a spine); sign +1 = output at the right/bottom end."""
    pts = {n: t['pos'] for n, t in comp.items() if t['parent'] == group and 'pos' in t}
    if out_node not in pts or len(pts) < 2:
        return None
    ox, oy = pts[out_node]
    xs = [p[0] for p in pts.values()]; ys = [p[1] for p in pts.values()]
    alone_x = sum(1 for p in pts.values() if abs(p[0] - ox) < 1) == 1
    alone_y = sum(1 for p in pts.values() if abs(p[1] - oy) < 1) == 1
    if alone_x and ox in (max(xs), min(xs)):
        return ('x', 1 if ox == max(xs) else -1)
    if alone_y and oy in (max(ys), min(ys)):
        return ('y', 1 if oy == max(ys) else -1)
    ax = ox - sum(xs) / len(xs); ay = oy - sum(ys) / len(ys)
    return ('x', 1 if ax >= 0 else -1) if abs(ax) >= abs(ay) else ('y', 1 if ay >= 0 else -1)
