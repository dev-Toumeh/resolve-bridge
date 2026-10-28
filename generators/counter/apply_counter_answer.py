#!/usr/bin/env python3
"""Apply a counter placement answer from the frames page to the live counter group.

The card (frames/labels.py ask, one entry with "counter": {"end": F}) gives, per counter group:
offset_px (box centre, page px), appear (count starts), count_end, fade {on, frame}.
Move X/Y = station + rot(roll) . (offset_px - offset0) . scale / 1000, the page's own maths
(offset0 = the box offset the card started from, i.e. where the counter was). Keys:
  ScrollY  -1.42 @ appear -> 2.42 @ count_end   (13-line column; flat handles at 1/3)
  FadeImgGain        0 @ appear-6, 1 @ appear, 1 @ fade, 0 @ fade+6   (Shadow: 0.65)
  GateBackgroundForeground 0 @ appear-7, 1 @ appear-6, 1 @ fade+6, 0 @ fade+7
Fade off keeps the counter on to the end of the comp's render range.

usage: apply_counter_answer.py <card.json> <request id> [--dry-run]
  card.json: the data posted with labels.py ask (frame, roll, labels[{group, station, scale, offset}])
"""
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLIENT = ROOT / "bridge/claude_bridge_client.py"
LUA = Path(__file__).with_name("apply_counter_answer.lua")


def move_to(station, roll, scale, offset, offset0):
    dx, dy = ((offset[i] - offset0[i]) * scale / 1000 for i in range(2))
    a = math.radians(roll)
    return [station[0] + math.cos(a) * dx - math.sin(a) * dy, station[1] + math.sin(a) * dx + math.cos(a) * dy]


def plan(card, answer):
    out = []
    for entry in card["labels"]:
        a = answer[entry["group"]]
        fade = a["fade"]["frame"] if a["fade"]["on"] else None
        out.append({"group": entry["group"],
                    "move": move_to(entry["station"], card["roll"], entry["scale"], a["offset_px"], entry["offset"]),
                    "appear": a["appear"], "count_end": a.get("count_end", entry.get("counter", {}).get("end")),
                    "fade": fade})
    return out


def main(argv):
    card = json.loads(Path(argv[1]).read_text())
    got = subprocess.run([str(ROOT / ".venv/bin/python"), str(ROOT / "frames/labels.py"), "get", argv[2]],
                         capture_output=True, text=True, check=True).stdout
    answer = json.loads(got)
    if answer is None:
        raise SystemExit("no answer yet")
    steps = plan(card, answer)
    print(json.dumps(steps, ensure_ascii=False))
    if "--dry-run" in argv:
        return
    args = {"item": "main", "label": "Claude: place counter from the frames page", "run": f"@lua:{LUA}", "counters": steps}
    subprocess.run([sys.executable, str(CLIENT), "fusion_run", json.dumps(args, ensure_ascii=False), "--timeout", "60"], check=True)


if __name__ == "__main__":
    main(sys.argv)
