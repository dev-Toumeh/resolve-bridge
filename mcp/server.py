#!/usr/bin/env python3
"""MCP stdio server for the Resolve bridge (Resolve Studio direct)."""
import inspect
import json
import statistics
import sys
import tempfile
import importlib.util
from pathlib import Path
import shutil
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bridge"))
import claude_bridge_client as bridge
import bridgecli
from mcp.server.fastmcp import FastMCP
from mcp.types import Tool as MCPTool
import safety
from safety import bridge_lock, timeout_for
from async_jobs import wait_for_job
from subtitle_file import read_srt

def _compact_schema(value):
    """Remove display-only JSON Schema fields repeated for every argument."""
    if isinstance(value, dict):
        return {key: _compact_schema(item) for key, item in value.items()
                if key not in {"title", "default"}}
    if isinstance(value, list):
        return [_compact_schema(item) for item in value]
    return value


class _CompactMCPTool(MCPTool):
    def model_dump(self, *args, **kwargs):
        kwargs.setdefault("exclude_none", True)
        return super().model_dump(*args, **kwargs)


class CompactFastMCP(FastMCP):
    async def list_tools(self):
        return [
            _CompactMCPTool(
                name=info.name,
                title=info.title,
                description=info.description,
                inputSchema=_compact_schema(info.parameters),
                outputSchema=info.output_schema,
                annotations=info.annotations,
                icons=info.icons,
                _meta=info.meta,
            )
            for info in self._tool_manager.list_tools()
        ]


mcp = CompactFastMCP("resolve-bridge")

_frames_path = Path(__file__).resolve().parents[1] / "frames" / "frames.py"
_frames_spec = importlib.util.spec_from_file_location("resolve_bridge_frames_cli", _frames_path)
frames_cli = importlib.util.module_from_spec(_frames_spec)
_frames_spec.loader.exec_module(frames_cli)

MAX_TOOL_RESULT_CHARS = 20_000
CAPPED_TOOLS = {"fusion_export", "fusion_tools", "links", "sample"}


def _cap_result(result, limit=None):
    """Bound large MCP replies while leaving ordinary structured replies intact."""
    limit = MAX_TOOL_RESULT_CHARS if limit is None else limit
    raw = json.dumps(result, ensure_ascii=False, default=str, separators=(",", ":"))
    if len(raw) <= limit:
        return result
    keep = max(0, limit - 256)
    while True:
        omitted = len(raw) - keep
        capped = {
            "truncated": True,
            "contentFormat": "JSON prefix",
            "content": raw[:keep],
            "charactersOmitted": omitted,
            "note": f"truncated, {omitted} more characters; narrow the request",
        }
        excess = len(json.dumps(capped, ensure_ascii=False)) - limit
        if excess <= 0 or keep == 0:
            return capped
        keep = max(0, keep - excess)


def _tool_result(name, result):
    return _cap_result(result) if name in CAPPED_TOOLS else result

def _call(op, args):
    try:
        with bridge_lock():
            if op == "bridge_status":
                state = bridge.bridge_state()
                return state
            ans = bridge.call(op, args, timeout_for(op))
    except SystemExit as stop:
        # The CLI client uses SystemExit for bridge-down and timeout errors. In
        # an MCP process that would close stdio and strand every later call.
        raise RuntimeError(str(stop)) from stop
    if not ans.get("ok"):
        raise RuntimeError(ans.get("error", "bridge request failed"))
    return ans.get("result")

# Tool argument schemas mirror Lua op arguments. Each parameter is optional unless required.
SPECS = {
"ping": {}, "info": {}, "projects": {}, "timelines": {}, "tracks": {"timeline":str},
"clips": {"timeline":str,"type":str,"track":int}, "media": {"depth":int}, "settings": {"name":str},
"fusion_comps": {"item":str,"type":str,"track":int,"timeline":str}, "fusion_tools": {"item":str,"comp":str,"type":str,"track":int,"timeline":str},
"read_values": {"tool":str,"ids":list,"item":str,"comp":str,"type":str,"track":int,"timeline":str},
"sample": {"tool":str,"input_id":str,"start":int,"end":int,"step":int,"item":str}, "links": {"tool":str,"item":str},
"fusion_export": {"item":str,"comp":int,"name":str,"type":str,"track":int,"timeline":str},
"fusion_run": {"run":str,"args":dict,"item":str,"comp":str,"label":str,"type":str,"track":int,"timeline":str},
"fusion_paste": {"settings":str,"item":str,"comp":str,"label":str,"type":str,"track":int,"timeline":str},
"set_keys": {"tool":str,"input":str,"keys":dict,"absolute":bool,"item":str,"comp":str,"label":str},
"subtitle_transcriptions": {"track":int,"timeline":str,"expectedProject":str,"expectedTimeline":str,"startMissing":bool},
"subtitle_add_track": {"expectedProject":str,"expectedTimeline":str,"name":str},
"subtitle_textplus_apply": {"expectedProject":str,"expectedTimeline":str,"item":str,"captions":list},
"still": {"frame":int,"item":str,"name":str},
}
# What each tool does and its traps: the text Claude and Codex read when choosing a tool.
DOCS = {
"ping": "Check the Resolve bridge.",
"info": "Resolve, project, timeline, size and fps.",
"projects": "List projects.", "timelines": "List timelines.",
"tracks": "List timeline tracks.", "clips": "List clips on a track.",
"media": "List media-pool contents.",
"settings": "Read project settings.",
"fusion_comps": "List an item's Fusion comps.", "fusion_tools": "List comp tools and links.",
"read_values": "Read Number/Point/Text/FuID only; never read image/3D inputs.",
"sample": "Sample a Number input and report its largest jump.",
"links": "List a tool's input/output links.",
"fusion_export": "Export a comp.",
"fusion_run": "Run Lua in one undo step. Never GetInput image/3D inputs.",
"fusion_paste": "Paste settings in one undo step; reconnect external links separately.",
"set_keys": "Set keys with absolute LH/RH handles; return jump check.",
"subtitle_transcriptions": "Read per-source Studio transcriptions on an audio track; startMissing starts one source. Poll until its words are ready before changing timelines.",
"subtitle_add_track": "Add and save a native subtitle track on the named current project/timeline; existing tracks are reused without changing clips.",
"subtitle_textplus_apply": "Attach or update one editable Text+ caption overlay on a full-length video clip from exact frame-timed caption rows; preserves the existing MediaOut source.",
"still": "Export one timeline frame on any page; restore playhead; return JPEG preview.",
}

REQUIRED = {"read_values":{"tool"},"sample":{"tool","input_id","start","end"},"links":{"tool"},"fusion_run":{"run"},"set_keys":{"tool","input","keys"},"subtitle_add_track":{"expectedProject","expectedTimeline"},"subtitle_textplus_apply":{"expectedProject","expectedTimeline","item","captions"}}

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
            return _tool_result(name, result)
        if name == "links":
            return _tool_result(name, _run_lua(bridgecli.make_lua("links",a), a.get("item","main")))
        if name == "still":
            result=_call(name,a)
            if result.get("path"):
                result.update(bridge.keep_still(Path(result["path"])))
            return result
        return _tool_result(name, _call(name,a))
    impl.__name__=name; impl.__doc__=DOCS.get(name, f"Call the Resolve bridge {name} operation.")
    impl.__signature__=inspect.Signature(params, return_annotation=dict)
    impl.__annotations__=annotations
    mcp.tool(name=name, description=impl.__doc__)(impl)
    globals()[name] = impl

for tool_name, fields in SPECS.items(): register(tool_name,fields)

@mcp.tool()
def subtitles_srt(output: str, expected_project: str, expected_timeline: str,
                  track: int = 1, fixes: dict[str, str] | None = None,
                  overwrite: bool = False, timeout_seconds: int = 1800) -> dict:
    """Generate an editable SRT from Studio's per-source word timings; wait for each missing transcription."""
    from kit import captions
    if track < 1 or timeout_seconds < 1:
        raise ValueError("track and timeout_seconds must be positive")
    target = Path(output).expanduser().resolve()
    args = {"track": track, "timeline": expected_timeline,
            "expectedProject": expected_project, "expectedTimeline": expected_timeline}
    state = _call("subtitle_transcriptions", dict(args, startMissing=True))
    if not state["items"]:
        raise ValueError(f"audio track {track} has no clips")
    while state["missing"]:
        media_id = state.get("startedMediaId")
        if not media_id:
            raise RuntimeError("a missing source transcription was not started")

        def read_status():
            nonlocal state
            state = _call("subtitle_transcriptions", args)
            for item in state["items"]:
                if item["mediaId"] == media_id and (item.get("transcription") or {}).get("segments"):
                    return {"JobStatus": "Complete"}
            native = state.get("status") or {}
            if native.get("JobStatus") in {"Failed", "Cancelled"}:
                return native
            return {"JobStatus": "Analyzing", "native": native}

        result = wait_for_job(read_status, timeout=timeout_seconds)
        if result["JobStatus"] != "Complete":
            raise RuntimeError(f"Resolve transcription did not complete: {result}")
        state = _call("subtitle_transcriptions", dict(args, startMissing=True))

    fps = float(state["frameRate"])
    if fps != 24:
        raise ValueError(f"caption timing currently requires 24 fps, got {fps}")
    words = []
    corrections = captions.CONFIG["fixes"] | (fixes or {})
    for item in state["items"]:
        words.extend(captions.timeline_words(item["transcription"], item["start"],
                    item["leftOffset"], item["end"], state["timelineStart"], 24, corrections))
    generated = captions.build_captions(words, 24)
    if not generated:
        raise ValueError("no timed words in the selected audio track")
    content = captions.srt_text(generated, 24)
    if target.exists():
        if target.read_text(encoding="utf-8") == content:
            return {"path": str(target), "count": len(generated), "changed": False}
        if not overwrite:
            raise FileExistsError(f"{target} differs; use overwrite=True to back up and replace it")
        backup = target.with_name(target.name + "." + time.strftime("%Y%m%d-%H%M%S") + ".bak")
        shutil.copy2(target, backup)
    else:
        backup = None
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"path": str(target), "count": len(generated), "changed": True,
            "backup": str(backup) if backup else None}


@mcp.tool()
def subtitles_textplus_from_srt(path: str, expected_project: str,
                                expected_timeline: str, item: str) -> dict:
    """Create or update the video clip's editable Text+ overlay from an SRT file."""
    rows = read_srt(path)
    return _call("subtitle_textplus_apply", {
        "expectedProject": expected_project,
        "expectedTimeline": expected_timeline,
        "item": item,
        "captions": rows,
    })

@mcp.tool()
def bridge_status() -> dict:
    """Studio running state, product and version."""
    return _call("bridge_status",{})

@mcp.tool()
def snap(page: str = "") -> dict:
    """Capture the Resolve window with JPEG preview; optionally change page and restore it."""
    try:
        with bridge_lock():
            return bridge.snap(page)
    except SystemExit as stop:
        raise RuntimeError(str(stop)) from stop

@mcp.tool()
def frames_ask(title: str, fields: list[dict]) -> dict:
    """Ask for keyframes in the local frames page."""
    frames_cli.ensure(frames_cli.port_default(), frames_cli.data_default(), frames_cli.open_default())
    return frames_cli.request(f"http://127.0.0.1:{frames_cli.port_default()}/api/requests", {"title": title, "fields": fields})

@mcp.tool()
def frames_get(section: str = "") -> dict:
    """Read saved frames and open questions."""
    frames_cli.ensure(frames_cli.port_default(), frames_cli.data_default(), frames_cli.open_default())
    state = frames_cli.request(f"http://127.0.0.1:{frames_cli.port_default()}/api/state")
    return {"frames": [row for row in state["frames"] if not section or row.get("section") == section],
            "requests": [row for row in state["requests"] if row["status"] == "open"]}

@mcp.tool()
def journal_get(q: str = "", tag: str = "") -> str:
    """Read finished project jobs before building anything; search tasks, notes and links."""
    import journal
    return journal.get(q, text=True, tag=tag or None)

@mcp.tool()
def journal_add(who: str, project: str, task: str, link: str, more: str = "", tags: list[str] | None = None) -> dict:
    """Record a finished job (who: claude/codex/user; task: one line, <=120 chars)."""
    import journal
    return journal.add(who, project, task, link, more, tags=tags)

@mcp.tool()
def sfx_find(words: list[str] | str | None = None, max_seconds: float = 0, min_seconds: float = 0) -> list[dict]:
    """Search up to 40 local sounds by words and length, without contacting Resolve."""
    import sfx
    query = ' '.join(words) if isinstance(words, list) else (words or '')
    return [dict(path=str(sfx.audio_path(e['path'])), category=e['category'], seconds=e['seconds'], lufs=e['lufs'])
            for e in sfx.search(query, minimum=min_seconds, maximum=max_seconds)[:40]]

@mcp.tool()
def sfx_cues(add: list[dict] | None = None) -> dict:
    """Read project cues or upsert cue dicts; status defaults to proposed. Use delete:true to remove."""
    frames_cli.ensure(frames_cli.port_default(), frames_cli.data_default(), frames_cli.open_default())
    return frames_cli.request(f"http://127.0.0.1:{frames_cli.port_default()}/api/sfx/cues", None if add is None else {"cues": add})

@mcp.tool()
def sfx_generate(prompt: str, seconds: float = 0, takes: int = 1, influence: float = .3, loop: bool = False) -> list[str]:
    """Generate ElevenLabs sounds into the project library; seconds=0 means auto."""
    import sfx
    from sfx_generate import generate
    data = frames_cli.frames_server.read_data(frames_cli.data_default())
    project = data.get('video') or frames_cli.data_default().parent.name
    paths = generate(prompt, seconds or None, influence, takes, loop, project)
    with frames_cli.frames_server.lock: sfx.reindex()
    return [str(p) for p in paths]

@mcp.tool()
def stills(frames: list[int], item: str="main", sheet: str="") -> dict:
    """Export frames and a labelled contact sheet."""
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
        print("bridge_status()\nsnap(page)\nstills(frames, item, sheet)\nsfx_find(words, max_seconds, min_seconds)\nsfx_cues(add)\nsfx_generate(prompt, seconds, takes, influence, loop)")
    else: mcp.run()
