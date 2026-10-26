#!/usr/bin/env python3
"""MCP stdio server for the existing Resolve Lua mailbox bridge."""
import inspect
import json
import statistics
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bridge"))
import claude_bridge_client as bridge
import bridgecli
from mcp.server.fastmcp import FastMCP
import safety
from safety import bridge_lock, timeout_for

mcp = FastMCP("resolve-bridge")

def _call(op, args):
    if op == "render_start" and args.get("confirm") is not True:
        raise ValueError("render_start requires confirm=true")
    if op == "render_add" and not (args.get("settings") or {}).get("TargetDir"):
        raise ValueError("render_add needs settings.TargetDir")
    with bridge_lock():
        if op == "bridge_status":
            state = bridge.bridge_state()
            return {"running": bridge.running(state), "status": state["Status"], "next": state["Next"]}
        ans = bridge.call(op, args, timeout_for(op))
    if not ans.get("ok"):
        raise RuntimeError(ans.get("error", "bridge request failed"))
    return ans.get("result")

# Tool argument schemas mirror Lua op arguments. Each parameter is optional unless required.
SPECS = {
"ping": {}, "info": {}, "projects": {}, "timelines": {}, "tracks": {"timeline":str},
"clips": {"timeline":str,"type":str,"track":int}, "markers": {"timeline":str}, "media": {"depth":int}, "settings": {"name":str},
"marker_add": {"frame":int,"color":str,"name":str,"note":str,"duration":int,"customData":str,"timeline":str},
"marker_delete": {"frame":int,"customData":str,"timeline":str}, "media_import": {"paths":list,"bin":str},
"fusion_comps": {"item":str,"type":str,"track":int,"timeline":str}, "fusion_tools": {"item":str,"comp":str,"type":str,"track":int,"timeline":str},
"read_values": {"tool":str,"ids":list,"item":str,"comp":str,"type":str,"track":int,"timeline":str},
"sample": {"tool":str,"input_id":str,"start":int,"end":int,"step":int,"item":str}, "links": {"tool":str,"item":str},
"fusion_export": {"item":str,"comp":int,"name":str,"type":str,"track":int,"timeline":str},
"fusion_run": {"run":str,"args":dict,"item":str,"comp":str,"label":str,"type":str,"track":int,"timeline":str},
"fusion_paste": {"settings":str,"item":str,"comp":str,"label":str,"type":str,"track":int,"timeline":str},
"set_keys": {"tool":str,"input":str,"keys":dict,"absolute":bool,"item":str,"comp":str,"label":str},
"still": {"frame":int,"item":str,"name":str,"settle":float}, "render_presets": {}, "render_jobs": {},
"render_add": {"settings":dict,"preset":str}, "render_status": {"job":str}, "render_delete": {"job":str},
"render_start": {"job":str,"confirm":bool},
}
# What each tool does and its traps: the text Claude and Codex read when choosing a tool.
DOCS = {
"ping": "Check the bridge inside Resolve answers.",
"info": "Resolve version, open project and timeline (size, fps, start frame).",
"projects": "Projects in the current Resolve database.", "timelines": "Timelines in the open project.",
"tracks": "Tracks of a timeline.", "clips": "Clips on one track (type video/audio/subtitle, track number).",
"markers": "Timeline markers; frames count from the timeline start.", "media": "Media pool folders and clips.",
"settings": "Project settings (one by name, or all).",
"marker_add": "Add a timeline marker; frame counts from the timeline start (0 = first frame).",
"marker_delete": "Delete a marker by frame or by customData.",
"media_import": "Import files into a media pool bin (created under the root if missing).",
"fusion_comps": "Fusion compositions of a timeline item.", "fusion_tools": "Every tool in a comp with its links.",
"read_values": "Safe read of a tool's inputs: only Number/Point/Text/FuID values (others are refused: image/3D reads freeze Resolve).",
"sample": "An input's value frame by frame plus a jump check (largest one-frame step and where). Use after keying anything.",
"links": "What feeds a tool and what it feeds.",
"fusion_export": "Export the whole comp as a .comp file into the bridge mailbox.",
"fusion_run": "Run Lua `function(ctx) ... end` (code, or a .lua file path) in the comp as ONE undo step; ctx.comp and ctx.args are available. Optional args (dict) are merged into ctx.args; values like @text:<file> and @lua:<file> are expanded by the bridge client. Never GetInput image/3D inputs.",
"fusion_paste": "Paste .setting text (or a file path) as one undo step; parsed in Lua (bmd.readstring is broken in free 21.1), selection cleared first. Links to another group's outputs are dropped: reconnect with fusion_run.",
"set_keys": "Key an input: keys {frame: {value, LH:[frame,value], RH:[frame,value]}}; handles ABSOLUTE by default and converted (SetKeyFrames wants relative). Returns readback and the largest one-frame step.",
"still": "Export one timeline frame as a PNG via the Color page (restores page and playhead); saved in bridge/snaps with a JPEG preview.",
"render_presets": "Render presets.", "render_jobs": "Render queue.",
"render_add": "Add a render job (settings.TargetDir required: a folder Resolve can write to; preset optional). Does not start it.",
"render_status": "Status of a render job.", "render_delete": "Delete a render job.",
"render_start": "Start rendering; refused unless confirm=true. Only when the user asked for a render.",
}
REQUIRED = {"marker_add":{"frame"},"media_import":{"paths"},"read_values":{"tool"},"sample":{"tool","input_id","start","end"},"links":{"tool"},"fusion_run":{"run"},"set_keys":{"tool","input","keys"},"render_add":{"settings"},"render_delete":{"job"}}

def _run_lua(code, item="main"):
    """Lua function text sent as code (via a temp .lua file and "@lua:"), the way
    the bridge needs it: plain text arrives as a string and the bridge refuses it."""
    tmp=tempfile.NamedTemporaryFile("w",suffix=".lua",encoding="utf-8",delete=False)
    try:
        tmp.write(code); tmp.close()
        return _call("fusion_run", {"run":"@lua:"+tmp.name,"item":item})
    finally:
        Path(tmp.name).unlink(missing_ok=True)

def register(name, fields):
    params=[]; annotations={}
    for field, typ in fields.items():
        annotations[field] = typ
        default = inspect.Parameter.empty if field in REQUIRED.get(name,set()) else None
        params.append(inspect.Parameter(field, inspect.Parameter.KEYWORD_ONLY, default=default, annotation=typ))
    def impl(**kwargs):
        a={k:v for k,v in kwargs.items() if v is not None}
        if name == "fusion_run":
            extra = a.pop("args", {})
            if not isinstance(extra, dict): raise ValueError("fusion_run args must be a dict")
            a.update(extra)
        if name == "fusion_run":
            run=a["run"]
            candidate=Path(run).expanduser()
            if run.startswith("@lua:"):
                pass
            elif candidate.is_file():
                a["run"]="@lua:"+str(candidate)
            else:
                tmp=tempfile.NamedTemporaryFile("w",suffix=".lua",encoding="utf-8",delete=False)
                try:
                    tmp.write(run); tmp.close(); a["run"]="@lua:"+tmp.name
                    return _call(name,a)
                finally:
                    Path(tmp.name).unlink(missing_ok=True)
        if name == "fusion_paste" and isinstance(a.get("settings"),str):
            path=Path(a["settings"]).expanduser()
            if path.is_file(): a["settings"]=path.read_text(encoding="utf-8")
        if name == "sample":
            if a.get("step",1)<=0 or a["end"] < a["start"]: raise ValueError("sample requires step > 0 and end >= start")
            code=bridgecli.make_lua("sample", {"tool":a["tool"],"input_id":a["input_id"],"start":a["start"],"end":a["end"],"step":a.get("step",1)})
            result=_run_lua(code, a.get("item","main"))
            vals=[r["value"] for r in result["samples"]]; diffs=[abs(vals[i+1]-vals[i]) for i in range(len(vals)-1)]
            median=statistics.median(diffs) if diffs else 0
            result["jumpCheck"]={"largestOneFrameStep":max(diffs) if diffs else 0,"atFrame":a["start"]+diffs.index(max(diffs))+1 if diffs else None,"medianStep":median,"ratioToMedian":(max(diffs)/median if median else None) if diffs else None}
            return result
        if name == "links":
            return _run_lua(bridgecli.make_lua("links",a), a.get("item","main"))
        if name == "still":
            result=_call(name,a)
            if result.get("path"):
                result.update(bridge.keep_still(Path(result["path"])))
            return result
        return _call(name,a)
    impl.__name__=name; impl.__doc__=DOCS.get(name, f"Call the Resolve bridge {name} operation.")
    impl.__signature__=inspect.Signature(params, return_annotation=dict)
    impl.__annotations__=annotations
    mcp.tool(name=name, description=impl.__doc__)(impl)
    globals()[name] = impl

for tool_name, fields in SPECS.items(): register(tool_name,fields)

@mcp.tool()
def bridge_status() -> dict:
    """Report bridge heartbeat and request sequence."""
    return _call("bridge_status",{})

@mcp.tool()
def stills(frames: list[int], item: str="main", sheet: str="") -> dict:
    """Export several timeline frames (PNG each, via the Color page) and a labelled contact sheet (default: bridge/snaps/sheet-<time>.png)."""
    if not sheet:
        import time
        sheet=str(bridge.SNAPS / time.strftime("sheet-%Y%m%d-%H%M%S.png"))
    if not frames: raise ValueError("frames must contain at least one frame")
    paths=[]
    for frame in frames:
        res=_call("still",{"frame":frame,"item":item})
        paths.append(bridge.keep_still(Path(res["path"]))["path"])
    out=Path(sheet).expanduser().resolve(); bridgecli.sheet(paths,frames,str(out))
    return {"frames":frames,"paths":paths,"sheet":str(out)}

if __name__ == "__main__":
    if "--list-tools" in sys.argv:
        for n, fields in SPECS.items(): print(n + "(" + ", ".join(fields) + ")")
        print("bridge_status()\nstills(frames, item, sheet)")
    else: mcp.run()
