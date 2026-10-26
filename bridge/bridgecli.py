#!/usr/bin/env python3
"""Convenience commands for inspecting Fusion and collecting timeline stills."""
import argparse
import json
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import claude_bridge_client as bridge

VALUE_TYPES = {"Number", "Point", "Text", "FuID"}


def lua_quote(s):
    return json.dumps(str(s), ensure_ascii=False)


def function(body):
    return "function(ctx)\n" + body.strip() + "\nend"


def make_lua(command, args):
    if isinstance(args, dict):
        from types import SimpleNamespace
        args = SimpleNamespace(**args)
    if command == "read":
        return function(f'''local c=ctx.comp; local target=c:FindTool({lua_quote(args.tool)}); assert(target,"tool not found")
local out={{name=target:GetAttrs().TOOLS_Name, inputs={{}}}}
for _,i in pairs(target:GetInputList() or {{}}) do
 local a=i:GetAttrs() or {{}}; local typ=a.INPS_DataType
 if typ=="Number" or typ=="Point" or typ=="Text" or typ=="FuID" then
  local v=i:GetConnectedOutput(); local src=nil
  if v then local t=v:GetTool(); src=t:GetAttrs().TOOLS_Name.."."..tostring(v:GetAttrs().OUTS_ID) end
  local keys=i:GetKeyFrames(); local animated=keys and next(keys)~=nil or false
  if {str(args.all).lower()} or src or animated then
   local row={{id=a.INPS_ID, type=typ, connected=src, animated=animated}}
   if not src then row.value=target:GetInput(a.INPS_ID,ctx.comp.CurrentTime) end
   out.inputs[#out.inputs+1]=row
  end
 end
end
return out''')
    if command == "sample":
        return function(f'''local t=ctx.comp:FindTool({lua_quote(args.tool)}); assert(t,"tool not found")
local i=t:GetInput({lua_quote(args.input_id)}); assert(i,"input not found"); local rows={{}}
for f={args.start}, {args.end}, {args.step} do local v=t:GetInput({lua_quote(args.input_id)},f); assert(type(v)=="number","sample requires a Number input"); rows[#rows+1]={{frame=f,value=v}} end
return {{tool={lua_quote(args.tool)},input={lua_quote(args.input_id)},samples=rows}}''')
    if command == "links":
        return function(f'''local t=ctx.comp:FindTool({lua_quote(args.tool)}); assert(t,"tool not found"); local ins={{}}; local outs={{}}
for _,i in pairs(t:GetInputList() or {{}}) do local o=i:GetConnectedOutput(); if o then ins[#ins+1]=i:GetAttrs().INPS_ID.." <- "..o:GetTool():GetAttrs().TOOLS_Name.."."..tostring(o:GetAttrs().OUTS_ID) end end
for _,o in pairs(t:GetOutputList() or {{}}) do for _,i in pairs(o:GetConnectedInputs() or {{}}) do outs[#outs+1]=o:GetAttrs().OUTS_ID.." -> "..i:GetTool():GetAttrs().TOOLS_Name.."."..i:GetAttrs().INPS_ID end end
return {{inputs=ins,outputs=outs}}''')
    raise ValueError(f"unknown Lua command {command}")


def call_lua(code, item):
    with tempfile.NamedTemporaryFile("w", suffix=".lua", encoding="utf-8", delete=False) as f:
        f.write(code)
        path = f.name
    try:
        ans = bridge.call("fusion_run", {"run": "@lua:" + path, "item": item}, 20)
    finally:
        Path(path).unlink(missing_ok=True)
    if not ans.get("ok"):
        raise RuntimeError(ans.get("error", "bridge request failed"))
    return ans["result"]


def sheet(paths, labels, out):
    images = [Image.open(p).convert("RGB") for p in paths]
    thumb_w, thumb_h, label_h, gap = 480, 270, 36, 12
    cols = min(3, len(images)); rows = (len(images) + cols - 1) // cols
    canvas = Image.new("RGB", (cols * thumb_w + (cols + 1) * gap, rows * (thumb_h + label_h) + (rows + 1) * gap), "#20242a")
    draw = ImageDraw.Draw(canvas)
    for n, (im, label) in enumerate(zip(images, labels)):
        x = gap + (n % cols) * (thumb_w + gap); y = gap + (n // cols) * (thumb_h + label_h + gap)
        im.thumbnail((thumb_w, thumb_h))
        canvas.paste(im, (x + (thumb_w-im.width)//2, y + (thumb_h-im.height)//2))
        draw.text((x, y + thumb_h + 8), str(label), fill="white")
    canvas.save(out)


def parser():
    p = argparse.ArgumentParser(prog="bridgecli.py")
    sub = p.add_subparsers(dest="command", required=True)
    q = sub.add_parser("read"); q.add_argument("tool"); q.add_argument("--all", action="store_true"); q.add_argument("--item", default="main")
    q = sub.add_parser("sample"); q.add_argument("tool"); q.add_argument("input_id"); q.add_argument("start", type=int); q.add_argument("end", type=int); q.add_argument("--step", type=int, default=1); q.add_argument("--item", default="main")
    q = sub.add_parser("links"); q.add_argument("tool"); q.add_argument("--item", default="main")
    q = sub.add_parser("stills"); q.add_argument("frames", nargs="+", type=int); q.add_argument("--sheet", default="stills.png"); q.add_argument("--item", default="main")
    return p


def main(argv=None):
    a = parser().parse_args(argv)
    if a.command == "sample" and (a.step <= 0 or a.end < a.start):
        raise SystemExit("sample requires --step > 0 and <to> >= <from>")
    if a.command == "stills":
        paths = []
        for frame in a.frames:
            res = bridge.call("still", {"frame": frame, "item": a.item}, 60)
            if not res.get("ok"): raise RuntimeError(res.get("error", "still failed"))
            paths.append(res["result"]["path"])
        sheet(paths, a.frames, a.sheet)
        print(json.dumps({"frames": a.frames, "paths": paths, "sheet": a.sheet}, ensure_ascii=False, indent=2)); return 0
    result = call_lua(make_lua(a.command, a), a.item)
    if a.command == "sample":
        values = [r["value"] for r in result["samples"]]
        steps = [(values[i+1]-values[i]) / a.step for i in range(len(values)-1)]
        changes = [steps[i+1]-steps[i] for i in range(len(steps)-1)]
        # Sizes, not signed values: a camera moving both ways has a signed
        # median near 0, which hides how big a jump is next to normal motion.
        sizes = [abs(s) for s in steps]
        result["analysis"] = {"largest_step": max(sizes) if sizes else None,
                              "largest_step_frame": a.start + a.step * sizes.index(max(sizes)) + a.step if sizes else None,
                              "median_step": statistics.median(sizes) if sizes else None,
                              "largest_change_of_step": max(map(abs, changes)) if changes else None}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
