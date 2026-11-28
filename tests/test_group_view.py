"""Opened groups must show all their nodes (user, 2026-11-27: "I don't want to see this issue later").

Panel rule (layout.group_panel), verified on two groups that open correctly in Fusion: relative to the group node the
panel spans x -left inset .. width - left inset, y -top inset .. height - top inset; inner nodes show at pos + Offset.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bridge"))
import layout

FIX = Path(__file__).parent / "fixtures"


def group_issues(comp):
    return [i for i in layout.check(comp) if i.startswith("group")]


@pytest.mark.parametrize("name", ["good_group_moving_icons.setting", "good_group_app_gcc.setting"])
def test_known_good_groups_pass(name):
    comp = layout.parse((FIX / name).read_text(errors="replace"))
    assert any(t.get("group") for t in comp.values())
    assert group_issues(comp) == []


@pytest.mark.parametrize("group", ["S1_Legend", "S2_Straits", "S2_Fleets", "S1_Flag", "S1_Bases"])
def test_rebuilt_groups_show_all_nodes(group):
    text = (FIX / "export_layout_check.comp").read_text(errors="replace")
    rebuilt = layout.parse(layout.group_text(text, group))
    assert rebuilt[group]["group"]["inset"] is not None
    assert group_issues(rebuilt) == []


def test_centred_offset_is_caught():
    """The old wrong formula (Offset = -centre in y, top inset 33) leaves the upper nodes above the panel."""
    gi = {"size": (660.0, 495.0), "inset": (330.0, 33.0), "offset": (0.0, 0.0), "scale": 1.0}
    comp = {"G": {"type": "GroupOperator", "parent": None, "pos": (0, 0), "links": set(), "inputs": [],
                  "published": set(), "group": gi}}
    for i, y in enumerate((-200.0, 0.0, 200.0)):
        comp[f"n{i}"] = {"type": "Loader", "parent": "G", "pos": (0.0, y), "links": set(), "inputs": [], "published": set()}
    assert any("misses" in i for i in group_issues(comp))


MAX_W = 6 * 1.5 * 110 + 110   # 6 columns at 1.5 node widths, plus one node


@pytest.mark.parametrize("group", ["S1_Legend", "S2_Straits", "S2_Fleets", "S1_Flag", "S1_Bases"])
def test_no_wide_groups(group):
    """User, 2026-11-27: no wide stacks. Long chains flow down (spine in one column, feeders beside it)."""
    text = (FIX / "export_layout_check.comp").read_text(errors="replace")
    c = layout.parse(layout.group_text(text, group))
    xs = [t["pos"][0] for t in c.values() if t["parent"] == group and "pos" in t]
    assert max(xs) - min(xs) + 110 <= MAX_W, (group, max(xs) - min(xs))
    inner = {n: t for n, t in c.items() if t["parent"] == group and "pos" in t}
    e = [(a, b) for a, b in layout.edges(c) if a in inner and b in inner]
    assert layout.crossings({n: t["pos"] for n, t in inner.items()}, e) <= 1


def test_no_wide_stacks_in_comp():
    c = layout.parse((FIX / "export_layout_check.comp").read_text(errors="replace"))
    top = {n: t for n, t in c.items() if t["parent"] is None and "pos" in t}
    for prefix in ("S1Fa_", "Borders_", "Paper_"):
        sub = {n: t for n, t in top.items() if n.startswith(prefix)}
        pos = layout.layer(sub, layout.edges(c))
        xs = [p[0] for p in pos.values()]
        assert max(xs) - min(xs) + 110 <= MAX_W, prefix


def test_stack_group_plan():
    """fusion_stack(group=True): one fitted, crossing-free group with every member inside and outside wires kept."""
    text = (FIX / "export_layout_arranged.comp").read_text(errors="replace")
    plan = layout.stack_plan(text, "S1Fa_Merge3D", group=True, name="S1_Factories")
    s = plan["settings"]
    assert s.count("{") == s.count("}")
    c = layout.parse(s)
    inner = {n: t for n, t in c.items() if t["parent"] == "S1_Factories"}
    assert set(plan["members"]) <= set(inner)
    placed = {n: t for n, t in inner.items() if "pos" in t}
    e = [(a, b) for a, b in layout.edges(c) if a in placed and b in placed]
    assert layout.crossings({n: t["pos"] for n, t in placed.items()}, e) == 0
    assert group_issues(c) == []
    assert ("Map_3D_Scene", "SceneInput15", "S1Fa_Merge3D") in plan["wires"]


def test_mirrored_group_faces_the_lane():
    """A group right of the lane flows right-to-left: its output node ends up left of its other nodes."""
    text = (FIX / "export_layout_check.comp").read_text(errors="replace")
    out = layout.group_output(text, "S2_Straits")
    left = layout.parse(layout.group_text(text, "S2_Straits", mirror=False))
    right = layout.parse(layout.group_text(text, "S2_Straits", mirror=True))
    assert not layout.group_flows_left(left, "S2_Straits", out)
    assert layout.group_flows_left(right, "S2_Straits", out)
    assert group_issues(right) == []


def test_group_flow_both_axes():
    text = (FIX / "export_layout_check.comp").read_text(errors="replace")
    out = layout.group_output(text, "S2_Straits")
    assert layout.group_flow(layout.parse(layout.group_text(text, "S2_Straits")), "S2_Straits", out) == ("x", 1)
    assert layout.group_flow(layout.parse(layout.group_text(text, "S2_Straits", mirror=True)), "S2_Straits", out) == ("x", -1)



def test_port_nodes_sit_next_to_the_ports():
    """User, 2026-11-27: the node right after a group's input and the one right before its output are the closest
    nodes to the ports, which sit on the group node at the top of the panel."""
    text = (FIX / "export_layout_check.comp").read_text(errors="replace")
    c = layout.parse(layout.group_text(text, "S1_Legend"))
    ys = [t["pos"][1] for t in c.values() if t["parent"] == "S1_Legend" and "pos" in t]
    assert c["S1L_Shadow"]["pos"][1] == min(ys)            # receives the outside input
    assert c["S1L_Merge"]["pos"][1] <= min(ys) + 2 * 33     # gives the output
    inner = {n: t for n, t in c.items() if t["parent"] == "S1_Legend" and "pos" in t}
    e = [(a, b) for a, b in layout.edges(c) if a in inner and b in inner]
    assert layout.crossings({n: t["pos"] for n, t in inner.items()}, e) == 0


def test_far_section_is_a_layout_fault():
    """2026-11-27 live test: a new group was wired into the scene but left 10 nodes away. That must be refused,
    while stacks sitting in their columns (4 across, further down) pass."""
    c = layout.parse((FIX / "export_far_group.comp").read_text(errors="replace"))
    far = [i for i in layout.check(c) if i.startswith("far")]
    assert len(far) == 1 and "TEST_Washington" in far[0]
