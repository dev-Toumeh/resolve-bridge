#!/usr/bin/env python3
"""Resolve Studio direct bridge client. No script needs to be started in Resolve.

Usage: claude_bridge_client.py <op> ['{"json": "args"}'] [--timeout S]
Strings @lua:<file> and @text:<file> insert code and text respectively.
Fusion edits are backed up and run in one undo step. Render, marker and media
import actions belong to the davinci-resolve MCP.
"""

import glob
import hashlib
from contextvars import ContextVar
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

STUDIO_API = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
STUDIO_LIB = "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so"
STUDIO_SUPPORT = Path.home() / "Library/Application Support/Blackmagic Design/DaVinci Resolve"
PROJECTS = Path(os.environ.get("CLAUDE_BRIDGE_PROJECTS", STUDIO_SUPPORT / "Resolve Project Library/Resolve Projects/Users/guest/Projects"))
BRIDGE_LUA = Path(__file__).resolve().parent / "claude_bridge.lua"
BACKUPS = Path(__file__).resolve().parent / "backups"
SNAPS = Path(__file__).resolve().parent / "snaps"
EDIT_OPS = {"pack_section_edit", "timeline_set_enabled", "fusion_stack", "fusion_delete", "fusion_set_positions", "fusion_paste", "fusion_run", "set_keys", "subtitle_transcriptions", "subtitle_add_track", "subtitle_textplus_apply"}
BACKUP_EVERY = 30 * 60
SNAPSHOTS = Path(__file__).resolve().parent / "snapshots"
SNAPSHOT_OPS = {"fusion_run", "set_keys", "fusion_delete", "fusion_place_paste", "fusion_tidy", "fusion_stack"}
SNAPSHOT_EVERY = 10 * 60
_snapshot_depth = ContextVar("snapshot_depth", default=0)


def automatic_snapshot(op, args, timeout):
    """Persist the throttle across CLI processes; failed attempts never block edits."""
    try:
        info = call("info", {}, timeout, quiet=True)
        if not info.get("ok"):
            raise RuntimeError(info.get("error", "cannot identify snapshot context"))
        context = info["result"]
        timeline = args.get("timeline") or context["timeline"]["name"]
        if isinstance(timeline, int):
            timelines = call("timelines", {}, timeout, quiet=True)
            if not timelines.get("ok"):
                raise RuntimeError(timelines.get("error", "cannot identify timeline"))
            timeline = next(row["name"] for row in timelines["result"] if row["index"] == timeline)
        key = [context["project"], timeline, args["item"]]
        digest = hashlib.sha256(json.dumps(key).encode()).hexdigest()
        SNAPSHOTS.mkdir(parents=True, exist_ok=True)
        stamp = SNAPSHOTS / (".automatic-" + digest + ".json")
        now = time.time()
        try:
            recent = json.loads(stamp.read_text())
        except (OSError, ValueError):
            recent = {}
        if "time" in recent and 0 <= now - recent["time"] < SNAPSHOT_EVERY:
            return recent.get("warning")
        # Record attempts too, so an unavailable exporter is not hammered on every edit.
        stamp.write_text(json.dumps({"time": now}))
        warning = None
        try:
            target = {k: args[k] for k in ("item", "timeline", "type", "track") if args.get(k) is not None}
            if not target.get("timeline"):
                target["timeline"] = timeline
            answer = call("fusion_snapshot", dict(target, label=op), timeout, quiet=True)
            if not answer.get("ok"):
                warning = answer.get("error", "snapshot failed")
        except (Exception, SystemExit) as exc:
            warning = str(exc)
        stamp.write_text(json.dumps({"time": now, "warning": warning}))
        return warning
    except (Exception, SystemExit) as exc:
        return str(exc)

def studio(fresh: bool = True):
    """A new Studio Fusion object per request, never cached: a connection held for hours
    while nodes were deleted crashed Resolve on quit (RemoteApp::Cleanup, 2026-10-29).
    Callers keep it in a local, so it is released when the request ends.
    Tests explicitly disable live connections."""
    if os.environ.get("CLAUDE_BRIDGE_FAKE") == "1":
        return None
    os.environ.setdefault("RESOLVE_SCRIPT_API", STUDIO_API)
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", STUDIO_LIB)
    modules = os.environ["RESOLVE_SCRIPT_API"] + "/Modules"
    if modules not in sys.path:
        sys.path.append(modules)
    try:
        import DaVinciResolveScript
        app = DaVinciResolveScript.scriptapp("Resolve")
        return app and app.Fusion()
    except Exception:
        return None


def direct_call(fu, op: str, args: dict, timeout: float) -> dict:
    """Runs exactly one Lua operation in Studio and reads its in-memory answer."""
    guard_native_changes(op, args)
    SNAPS.mkdir(parents=True, exist_ok=True)
    n = time.time_ns() // 1000 % 10**12  # exact in Lua numbers (%.14g)
    fu.SetData("ClaudeBridge.Response", None)
    payload = (f"CLAUDE_BRIDGE_OUTPUT = {long_string(str(SNAPS))}\n"
               f"CLAUDE_BRIDGE_CALL = {{ id = {n}, op = {json.dumps(op)}, args = {lua(args)} }}\n"
               f"dofile({long_string(str(BRIDGE_LUA))})\n")
    # Compile the request inside Studio first: a syntax error (e.g. fusion_run code that is not one
    # function(ctx) ... end) used to make Execute fail silently, so the caller waited the whole
    # timeout (300 s) while holding the bridge lock, and every later call looked broken too.
    fu.Execute("local id = " + str(n) + "\n"
               "local function fail(kind, e)\n"
               "  local m = tostring(e):gsub('\\\\', '/'):gsub('\"', \"'\"):gsub('%c', ' ')\n"
               "  fu:SetData('ClaudeBridge.Response', '{\"id\": ' .. id .. ', \"ok\": false, \"error\": \"' .. kind .. ': ' .. m .. '\"}')\n"
               "end\n"
               "local f, err = loadstring(" + long_string(payload) + ")\n"
               "if not f then fail('Lua syntax error in the request', err) else\n"
               "  local ok, e = pcall(f)\n"
               "  if not ok then fail('Lua error outside the op', e) end\n"
               "end\n")
    start = time.time()
    while time.time() < start + timeout:
        raw = fu.GetData("ClaudeBridge.Response")
        if raw:
            answer = json.loads(raw)
            if answer.get("id") == n:
                return answer
        time.sleep(0.1)
    raise SystemExit(f"no answer from Studio to {op} within {timeout} s")


def bridge_state() -> dict:
    fu = studio()
    if fu is None:
        return {"running": False, "product": None, "version": None}
    answer = direct_call(fu, "info", {}, 20)
    if not answer.get("ok"):
        raise SystemExit(answer.get("error", "Studio info failed"))
    result = answer["result"]
    return {"running": True, "product": result["product"], "version": result["version"]}


def long_string(text: str) -> str:
    """Text as a Lua long string, taken verbatim (Lua 5.1 has no \\u escapes)."""
    level = 0
    while f"]{'=' * level}]" in text:
        level += 1
    eq = "=" * level
    # A newline right after the opening bracket would be dropped: keep one.
    return f"[{eq}[\n{text}]{eq}]"


def lua(value) -> str:
    """A JSON value as a Lua literal; "@lua:" and "@text:" strings read files."""
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        if value.startswith("@lua:"):
            return "(" + Path(value[5:]).expanduser().read_text() + ")"
        if value.startswith("@text:"):
            return long_string(Path(value[6:]).expanduser().read_text())
        return long_string(value)
    if isinstance(value, list):
        return "{" + ", ".join(lua(v) for v in value) + "}"
    if isinstance(value, dict):
        return "{" + ", ".join(f"[{json.dumps(str(k))}] = {lua(v)}" for k, v in value.items()) + "}"
    raise TypeError(f"cannot send {type(value).__name__}")


def backup(op: str) -> None:
    """Before an edit: a copy of the open project's database, at most every
    BACKUP_EVERY s (Project.db holds Resolve's last saved state)."""
    if op not in EDIT_OPS:
        return
    BACKUPS.mkdir(exist_ok=True)
    recent = [b for b in BACKUPS.glob("*.db") if time.time() - b.stat().st_mtime < BACKUP_EVERY]
    if recent:
        return
    name = call("info", {}, 20, quiet=True)["result"]["project"]
    source = PROJECTS / name / "Project.db"
    target = BACKUPS / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}.db"
    # copyfile, not copy2: the copy's own time is what the 30-minute check reads.
    shutil.copyfile(source, target)
    print(f"backed up {source.name} of {name} to {target}", file=sys.stderr)
    prune_backups(name)


BACKUP_KEEP = 10   # newest copies kept per project (2026-11-27: 108 copies had piled up, 426 MB)


def prune_backups(name, keep=BACKUP_KEEP):
    """Keep only the newest `keep` backups of one project; delete the older ones."""
    copies = sorted(BACKUPS.glob(f"{glob.escape(name)}-*.db"), key=lambda b: b.stat().st_mtime, reverse=True)
    for old in copies[keep:]:
        old.unlink()
    return len(copies[keep:])


# An image costs about width x height / 750 tokens and is re-read every turn: 1600 px ~1900, 1200 px ~1100 (vertical).
PREVIEW_MAX = 1200


def keep_still(png: Path, max_dimension: int = PREVIEW_MAX) -> dict:
    """Keeps an image in snaps/ and makes a JPEG preview at most PREVIEW_MAX pixels wide/high."""
    SNAPS.mkdir(exist_ok=True)
    target = SNAPS / f"{time.strftime('%Y%m%d-%H%M%S')}-{png.name}"
    if png.resolve() != target.resolve():
        shutil.move(png, target)
    preview = target.with_suffix(".jpg")
    subprocess.run(["sips", "-Z", str(max_dimension or PREVIEW_MAX), "-s", "format", "jpeg", str(target), "--out", str(preview)],
                   capture_output=True, check=True)
    return {"path": str(target), "preview": str(preview)}


def running(state: dict) -> bool:
    return state["running"]


# Pages where Resolve won't read or move the timeline playhead ("cannot read current playhead").
NO_PLAYHEAD_PAGES = {"fusion", "deliver"}


def open_page(app, name: str) -> None:
    """Open a page and wait until it is really showing: OpenPage returns before the switch,
    and a late switch undid a restore (2026-10-28)."""
    if not app.OpenPage(name):
        raise RuntimeError(f"Resolve refused page {name}")
    end = time.time() + 3
    while app.GetCurrentPage() != name and time.time() < end:
        time.sleep(0.1)
    time.sleep(0.4)


def as_function(code: str) -> str:
    """fusion_run needs one `function(ctx) ... end`. Plain statements are wrapped in one,
    with `comp` set to the target comp and `args` to the extra values (2026-12-02: Claude and Codex both
    wrote `args.x` and got "attempt to index global 'args'"), instead of failing."""
    body = "\n".join(l for l in code.splitlines() if not l.lstrip().startswith("--")).strip()
    if body.startswith("function"):
        return code
    return "function(ctx)\nlocal comp = ctx.comp\nlocal args = ctx.args\n" + code + "\nend"


RUN_RESERVED = {"run", "item", "comp", "label", "type", "track", "timeline", "allow_native"}


def check_run_args(extra):
    """fusion_run's extra values are merged into the call's own arguments, so a key like `comp` silently picked
    the comp (2026-12-02: args={"comp": "<file>.comp"} gave "timeline item has no composition <file>")."""
    if not isinstance(extra, dict):
        raise ValueError("fusion_run args must be a dict")
    clash = sorted(set(extra) & RUN_RESERVED)
    if clash:
        raise ValueError(f"fusion_run args: {', '.join(clash)} is reserved for fusion_run itself (it selects the "
                         f"comp/clip/timeline); rename it, e.g. 'path' instead of 'comp'")
    return extra


def guard_native_changes(op, args):
    """Inspect source before serialization/Studio access, including @lua files.

    Deliberately conservative text guard, not a Lua security sandbox. Internal
    callers may explicitly opt out; allow_native is not a public MCP parameter.
    """
    if op != "fusion_run":
        return
    if args.get("allow_native") is True:
        # only the bridge's own scripts may use native node calls (2026-11-27: any agent could set the flag)
        run = args.get("run", "")
        # only the bridge's own engine scripts (moved here from the skill's assets on 2026-11-27)
        engine = {Path(__file__).resolve().parent / n for n in ENGINE_SCRIPTS}
        if isinstance(run, str) and run.startswith("@lua:") and Path(run[5:]).expanduser().resolve() in engine:
            return
    code = args.get("run", "")
    if isinstance(code, str):
        if code.startswith("@lua:"):
            code = Path(code[5:]).expanduser().read_text(encoding="utf-8")
        if re.search(r"\b(?:Paste|AddTool|Delete|DeleteTool|SetPos)\s*\(|\bcomp\s*:\s*Paste\b", code):
            raise ValueError("native node changes are blocked: use fusion_place_paste / fusion_delete / "
                             "fusion_tidy / fusion_stack (rules: skills/resolve-bridge/references/layout-rules.md)")


IMAGE_OUTPUT = r"(?:FindMainOutput\s*\([^)]*\)|\.Output\b|FindOutput\s*\(\s*['\"]Output['\"]\s*\))"


def guard_image_reads(op, args):
    """Refuse scripted reads of a node's image/3D output. 2026-12-02: `FindMainOutput(1):GetValue(f)` on a
    graph with broken Loaders crashed Resolve 21.2 (signal 11 in DoMaskTransform); `GetValue(t):Save()` crashed
    it before. Number outputs (FindOutput("Position")) and input reads stay allowed. Check pictures with
    still / stills (frame export) instead."""
    if op != "fusion_run":
        return
    code = args.get("run", "")
    if not isinstance(code, str):
        return
    if code.startswith("@lua:"):
        code = Path(code[5:]).expanduser().read_text(encoding="utf-8")
    elif "\n" not in code and code.endswith(".lua") and Path(code).expanduser().is_file():
        code = Path(code).expanduser().read_text(encoding="utf-8")
    names = set(re.findall(r"\b(\w+)\s*=\s*[\w.:]*" + IMAGE_OUTPUT, code))
    direct = re.search(IMAGE_OUTPUT + r"\s*:\s*GetValue\s*\(", code)
    via = next((n for n in names if re.search(r"\b" + re.escape(n) + r"\s*:\s*GetValue\s*\(", code)), None)
    if direct or via or re.search(r"GetValue\s*\([^)]*\)\s*:\s*Save\s*\(", code):
        raise ValueError("reading a node's image output (Output:GetValue) is blocked: it crashes Resolve when a "
                         "Loader is broken (2026-12-02). Check the picture with still / stills, and wiring with links "
                         "(skills/resolve-bridge/references/freezes-and-crashes.md)")


IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".exr", ".dpx", ".tga", ".bmp", ".webp", ".psd"}


def bad_loader_files(text):
    """Loader files in comp/setting text that Fusion can't load: a missing file, or a lone still whose name ends
    in digits (Fusion reads them as a frame number and looks for e.g. Basins_b7d363b0000000000000000.png,
    2026-12-02). A real numbered sequence (two or more files with the same prefix) is fine."""
    bad = []
    for name in sorted(set(re.findall(r'\bFilename\s*=\s*"([^"]+)"', text))):
        path = Path(name).expanduser()
        if not path.is_absolute():
            bad.append(f"{name} (relative: Resolve can't open it; use an absolute path)")
            continue
        if not path.exists():
            bad.append(f"{name} (missing)")
            continue
        m = re.match(r"(.*?)(\d+)$", path.stem)
        if m and path.suffix.lower() in IMAGE_EXT:
            frames = [p for p in path.parent.iterdir()
                      if p.suffix.lower() == path.suffix.lower() and re.fullmatch(re.escape(m.group(1)) + r"\d+", p.stem)]
            if len(frames) < 2:
                bad.append(f"{name} (a still ending in digits: Fusion reads it as a frame number; end the name in _still)")
    return bad


def guard_loader_files(op, args):
    """Refuse pastes and comp imports whose Loaders would fail: rendering a graph with a failing Loader is
    what crashed Resolve on 2026-12-02."""
    texts = []
    if op in {"fusion_place_paste", "fusion_paste"} and isinstance(args.get("settings"), str):
        s = args["settings"]
        if s.startswith("@text:"):
            s = Path(s[6:]).expanduser().read_text(encoding="utf-8")
        elif "{" not in s:
            s = Path(s).expanduser().read_text(encoding="utf-8")
        texts.append(s)
    if op == "fusion_run":   # ImportFusionComp(ctx.args.path): check every .comp/.setting file handed to the run
        for v in list(args.values()) + list((args.get("args") or {}).values()):
            if isinstance(v, str) and v.endswith((".comp", ".setting")) and Path(v).expanduser().is_file():
                texts.append(Path(v).expanduser().read_text(encoding="utf-8", errors="replace"))
    bad = [b for t in texts for b in bad_loader_files(t)]
    if bad:
        raise ValueError("Loader files Fusion can't load (nothing was changed): " + "; ".join(bad))


def call(op: str, args: dict, timeout: float, quiet: bool = False) -> dict:
    # One guard around all paths, including Python layout wrappers and their nested calls.
    target = args
    if op == "fusion_run":
        extra = check_run_args(args.get("args", {}))
        target = {**args, **extra}
    guard_native_changes(op, target)
    guard_image_reads(op, target)
    guard_loader_files(op, target)
    outer = _snapshot_depth.get() == 0
    token = _snapshot_depth.set(_snapshot_depth.get() + 1)
    try:
        warning = automatic_snapshot(op, target, timeout) if outer and not quiet and op in SNAPSHOT_OPS and target.get("item") is not None else None
        answer = _call_without_snapshot(op, args, timeout, quiet)
        if warning:
            answer["snapshot_warning"] = warning
            if isinstance(answer.get("result"), dict):
                answer["result"]["snapshot_warning"] = warning
        return answer
    finally:
        _snapshot_depth.reset(token)


def _call_without_snapshot(op: str, args: dict, timeout: float, quiet: bool = False) -> dict:
    if op == "fusion_run":
        extra = check_run_args(args.get("args", {}))
        # Match MCP precedence, while preserving the original nested mapping.
        args = {**args, **extra, "args": extra}
    guard_native_changes(op, args)
    if op in {"fusion_place_paste", "fusion_tidy"}:
        return {"ok": True, "result": layout_call(op, args, timeout)}
    if op == "fusion_stack":
        return {"ok": True, "result": _fusion_stack(args["item"], args["merge"], bool(args.get("group")), args.get("name"), args.get("big_group_reason"))}
    if op == "pack_section":
        return {"ok": True, "result": pack_section(**args)}
    if op == "timeline_focus":
        return {"ok": True, "result": timeline_focus(args["keep"])}
    if op == "timeline_unfocus":
        return {"ok": True, "result": timeline_unfocus()}
    if not quiet:
        backup(op)
    if op == "fusion_run" and isinstance(args.get("run"), str) and not args["run"].startswith("@lua:") \
            and not Path(args["run"]).expanduser().is_file():
        # inline code on the Python path goes through a file, like the MCP server does (2026-11-27: connect= crashed)
        SNAPS.mkdir(parents=True, exist_ok=True)
        tmp = SNAPS / f"inline_{time.time_ns()}.lua"
        tmp.write_text(args["run"])
        args = dict(args, run="@lua:" + str(tmp))
    if op == "fusion_run" and isinstance(args.get("run"), str):
        run = args["run"]
        code = Path(run[5:]).expanduser().read_text() if run.startswith("@lua:") else None
        if code is not None:
            wrapped = as_function(code)
            if wrapped is not code:
                tmp = SNAPS / f"run_{time.time_ns()}.lua"
                SNAPS.mkdir(parents=True, exist_ok=True)
                tmp.write_text(wrapped)
                args = dict(args, run="@lua:" + str(tmp))
    fu = studio()
    if fu is None:
        raise SystemExit("Resolve Studio is not running")
    if op not in {"still", "pack_section_edit"}:
        return direct_call(fu, op, args, timeout)
    if op == "still":
        size = args.get("max_dimension")
        if size is not None and (isinstance(size, bool) or not isinstance(size, int) or size < 0):
            raise ValueError("max_dimension must be a nonnegative integer (0 keeps full size)")
        roi = args.get("roi")
        if roi is not None and (not isinstance(roi, (list, tuple)) or len(roi) != 4 or
                any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1 for v in roi) or
                roi[2] <= 0 or roi[3] <= 0 or roi[0] + roi[2] > 1 or roi[1] + roi[3] > 1):
            raise ValueError("roi must be [x, y, w, h] fractions inside the frame")
        if not args.get("_legacy"):
            answer = direct_call(fu, op, args, timeout)
            if not answer.get("ok") or not answer.get("result", {}).get("legacyRequired"):
                return answer
            args = dict(args, _legacy=True)
    def legacy_call(fu, op, data, timeout):
        answer = direct_call(fu, op, data, timeout)
        if op == "still" and answer.get("ok") and (data.get("roi") or data.get("max_dimension")):
            from PIL import Image
            path = Path(answer["result"]["path"])
            with Image.open(path) as image:
                image.load()
                if data.get("roi"):
                    x, y, w, h = data["roi"]
                    width, height = image.size
                    image = image.crop((round(x*width), round(y*height), round((x+w)*width), round((y+h)*height)))
                if data.get("max_dimension"):
                    image.thumbnail((data["max_dimension"], data["max_dimension"]), Image.Resampling.LANCZOS)
                image.save(path)
        return answer

    if args.get("timeline") is not None:
        # Timeline selection finishes asynchronously in the UI. Wait outside Lua
        # before querying track state or seeking/exporting. Track-state APIs can
        # read the current timeline even on a different timeline object. An immediate seek can be overwritten by
        # the timeline's saved playhead while ExportCurrentFrameAsStill runs.
        app = fu.GetResolve()
        project = app.GetProjectManager().GetCurrentProject()
        previous = project.GetCurrentTimeline()
        target = next((project.GetTimelineByIndex(i) for i in range(1, project.GetTimelineCount() + 1)
                       if project.GetTimelineByIndex(i).GetName() == args["timeline"]), None)
        if target is None:
            raise ValueError(f"no timeline named {args['timeline']}")
        page = app.GetCurrentPage()
        try:
            if not project.SetCurrentTimeline(target):
                raise RuntimeError("cannot select requested timeline")
            time.sleep(0.6)
            if page in NO_PLAYHEAD_PAGES:
                open_page(app, "color")
            return legacy_call(fu, op, {k: v for k, v in args.items() if k != "timeline" or op != "still"}, timeout)
        finally:
            if not project.SetCurrentTimeline(previous):
                raise RuntimeError("cannot restore timeline after request")
            time.sleep(0.6)
            if page in NO_PLAYHEAD_PAGES:
                open_page(app, page)
    # Native ExportCurrentFrameAsStill needs a page with a timeline playhead: from Fusion or
    # Deliver, take it on the Color page (as before 2026-10-28) and come back.
    app = fu.GetResolve()
    page = app.GetCurrentPage()
    if page not in NO_PLAYHEAD_PAGES:
        return legacy_call(fu, op, args, timeout)
    open_page(app, "color")
    try:
        return legacy_call(fu, op, args, timeout)
    finally:
        open_page(app, page)


def snap(page: str = "") -> dict:
    """Capture Resolve's window, optionally on another page, then restore the page."""
    fu = studio()
    if fu is None:
        raise SystemExit("Resolve Studio is not running")
    app = fu.GetResolve()
    previous = app.GetCurrentPage()
    SNAPS.mkdir(parents=True, exist_ok=True)
    path = SNAPS / f"snap-{time.time_ns()}.png"
    try:
        if page and page != previous:
            open_page(app, page)
        subprocess.run([str(BRIDGE_LUA.with_name("snap_window.sh")), str(path)],
                       capture_output=True, text=True, check=True)
        return keep_still(path)
    finally:
        if page and page != previous:
            open_page(app, previous)


ENGINE_SCRIPTS = ("swap_groups.lua", "replace_nodes.lua", "pack_section.lua")   # may use native node calls

BLOCKING = ("stacked", "hidden", "group", "far")   # layout faults a change may never introduce


def layout_faults(issues):
    return {i for i in issues if i.split()[0] in BLOCKING}


def refuse_new_faults(before, after, what):
    """The comp must stay organized: refuse a change that adds overlaps, hidden wires or groups hiding nodes."""
    new = sorted(layout_faults(after) - layout_faults(before))
    if new:
        raise RuntimeError(f"{what} refused: it breaks the layout rules (skills/resolve-bridge/references/layout-rules.md). "
                           f"Undo it (Cmd+Z in Fusion) or run fusion_tidy. Problems: " + "; ".join(new[:6]))


LAYOUT_PLANS = Path(__file__).resolve().parent / "layouts"


def layout_plan(item, lane=None, stacks=None):
    """A comp's layout plan (its lane and stacks), saved the first time fusion_tidy is given one, so every later
    wrapper call follows the same plan without being told (2026-11-27)."""
    path = LAYOUT_PLANS / (re.sub(r"[^\w.-]+", "_", item) + ".json")
    if lane or stacks:
        LAYOUT_PLANS.mkdir(exist_ok=True)
        old = json.loads(path.read_text()) if path.exists() else {}
        plan = {"lane": lane or old.get("lane"), "stacks": stacks or old.get("stacks") or {}}
        path.write_text(json.dumps(plan, indent=1))
        return plan
    return json.loads(path.read_text()) if path.exists() else None


def retidy(item, new_names=(), timeout=60):
    """Re-arrange a comp by its saved plan; new top-level names become their own stacks."""
    plan = layout_plan(item)
    if not plan:
        return None
    stacks = dict(plan["stacks"])
    covered = {p for members in stacks.values() for p in members}
    for n in new_names:
        if not any(n == p or (p.endswith("_") and n.startswith(p)) for p in covered):
            stacks[n] = [n]
    layout_plan(item, plan["lane"], stacks)
    try:
        from . import layout
    except ImportError:
        import layout
    path = call("fusion_export", {"item": item, "name": "retidy_" + str(time.time_ns())}, timeout)["result"]["path"]
    comp = layout.parse(Path(path).read_text(encoding="utf-8"))
    names = [n for n, t in comp.items() if t["parent"] is None and "pos" in t]
    return layout_call("fusion_tidy", {"item": item, "names": names, "lane": plan["lane"], "stacks": stacks}, timeout)


def layout_call(op, args, timeout=60):
    """Export/plan/one mutation/export. Called under the MCP bridge lock.

    Existing groups are moved only at top level. Rebuilding their internals or
    publishing new ports requires a manual group_text + re-paste/reconnect step.
    """
    try:
        from . import layout
    except ImportError:
        import layout

    def request(name, data):
        answer = call(name, data, timeout)
        if not answer.get("ok"):
            raise RuntimeError(answer.get("error", name + " failed"))
        return answer["result"]

    target = {"item": args["item"]}
    def exported():
        result = request("fusion_export", dict(target, name="layout_" + str(time.time_ns())))
        return layout.parse(Path(result["path"]).read_text(encoding="utf-8"))

    comp = exported()
    before = layout.check(comp)
    if op == "fusion_place_paste":
        settings = args["settings"]
        if settings.startswith("@text:"):
            settings = Path(settings[6:]).expanduser().read_text(encoding="utf-8")
        elif "{" not in settings:
            settings = Path(settings).expanduser().read_text(encoding="utf-8")
        incoming = layout.parse(settings)
        too_big = layout.too_big_groups(incoming, reason=args.get("big_group_reason"), item=args["item"])   # rule 10
        if too_big:
            raise ValueError(too_big)
        duplicates = set(comp) & set(incoming)
        if duplicates:
            raise ValueError("pasted names already exist: " + ", ".join(sorted(duplicates)))
        # Rebuild deepest groups first and splice their complete tool declaration.
        groups = [n for n,t in incoming.items() if "group" in t]
        def depth(n):
            parent = incoming[n]["parent"]
            return 0 if parent is None else 1 + depth(parent)
        for g in sorted(groups, key=depth, reverse=True):
            rebuilt = layout.group_text(settings, g, [])
            rebuilt_comp = layout.parse(rebuilt)
            a,b = rebuilt_comp[g]["span"]
            old = layout.parse(settings)[g]
            c,d = old["span"]
            settings = settings[:c]+rebuilt[a:b]+settings[d:]
        incoming = layout.parse(settings)
        top = {n:t for n,t in incoming.items() if t["parent"] is None}
        # Include outside wires entering published group ports for placement.
        for n,t in top.items():
            t["links"] = set(t["links"])
            for inner, field in t["published"]:
                t["links"].update(src for inp,src in incoming[inner]["inputs"] if inp==field and src not in incoming)
        positions = layout.place_new(comp, top)
        settings = layout.rewrite_positions(settings, positions)
        if not args.get("connect"):   # with connect=, the comp is re-tidied right after; the final check decides
            sim = dict(comp); sim.update(layout.parse(settings))
            refuse_new_faults(before, layout.check(sim), "paste (nothing was pasted)")
        result = request("fusion_paste", dict(target, settings=settings, label=args.get("label") or "Claude: place paste"))
        after = exported()
        missing = sorted(n for n in set(incoming)-set(after) if "pos" in incoming[n])   # curves may be renamed
        if missing:
            raise RuntimeError("paste incomplete: " + ", ".join(missing) + "; most often a group is open in Fusion's node editor (show the top level, paste again); else another clip on a higher track owns the Fusion page")
        pasted_top = [n for n, t in incoming.items() if t["parent"] is None and "pos" in t]
        # Fusion pastes into the group that is open in the node editor (2026-12-02: ESP_Flag landed inside
        # SAU_Border_Highlight_Group): take it out again and say so
        nested = [n for n in pasted_top if after.get(n, {}).get("parent")]
        if nested:
            request("fusion_delete", dict(target, names=nested, label="Claude: remove paste that landed in a group"))
            raise RuntimeError("paste landed inside group " + str(after[nested[0]]["parent"]) + " (it is open in Fusion's "
                               "node editor) and was removed again: show the comp's top level and paste again")
        # wire while pasting ("Consumer.Input=Source"); then place ONLY the pasted nodes next to what they feed.
        # Existing nodes never move on a paste (2026-12-02: re-tidying the whole comp scrambled the map app's
        # SAU stack; user: "every time you are adding new components ... it's gonna make things messy").
        wired = []
        for spec in args.get("connect") or []:
            dst_in, src = spec.split("=", 1)
            dst, inp = dst_in.split(".", 1)
            code = ('function(ctx) local d, s = ctx.comp:FindTool(%s), ctx.comp:FindTool(%s) '
                    'if not (d and s) then error("connect: missing tool") end '
                    'return { ok = d:ConnectInput(%s, s) } end') % (json.dumps(dst), json.dumps(src), json.dumps(inp))
            request("fusion_run", dict(target, run=code, label="Claude: connect " + spec))
            wired.append(spec)
        pasted = sorted(set(after) - set(comp))
        tidied = False
        if wired:
            after = exported()
            new_top = {n: after[n] for n in pasted_top if n in after}
            stationary = {n: t for n, t in after.items() if n not in new_top}
            moved = layout.place_new(stationary, new_top)
            simulated = {n: dict(t, pos=moved.get(n, t.get("pos"))) if "pos" in t else t for n, t in after.items()}
            if moved and not (layout_faults(layout.check(simulated)) - layout_faults(before)):
                request("fusion_set_positions", dict(target, label="Claude: place pasted nodes",
                                                     positions={n: [(x-55)/110, (y-16.5)/33] for n, (x, y) in moved.items()}))
                after = exported(); positions = moved; tidied = True
        issues = layout.check(after)
        try:
            refuse_new_faults(before, issues, "paste")
        except RuntimeError as exc:
            rule = str(exc).replace("Undo it (Cmd+Z in Fusion) or run fusion_tidy. ", "")
            raise RuntimeError("pasted (existing nodes untouched), but the new nodes break a layout rule: " + rule
                               + "; pasted: " + ", ".join(pasted)) from exc
        return {"pasted": result.get("pasted", True), "positions": positions, "connected": wired,
                "tidied": tidied, "issues": issues}
    if op == "fusion_tidy":
        plan = layout_plan(args["item"], args.get("lane"), args.get("stacks")) if (args.get("lane") or args.get("stacks")) \
            else layout_plan(args["item"])
        if plan and not args.get("lane"):
            args = dict(args, lane=plan["lane"], stacks=plan["stacks"])
        if plan:   # with a plan, tidy the whole comp: a partial tidy can't respect the lane (2026-11-27 re-test)
            args = dict(args, names=[n for n, t in comp.items() if t["parent"] is None and "pos" in t], prefix=None)
    names, prefix = args.get("names"), args.get("prefix")
    if bool(names) == bool(prefix):
        raise ValueError("provide exactly one of names or prefix")
    selected = set(names or [n for n in comp if n.startswith(prefix)])
    missing = selected-set(comp)
    if missing:
        raise ValueError("unknown nodes: " + ", ".join(sorted(missing)))
    if any(comp[n]["parent"] is not None for n in selected):
        raise ValueError("tidy accepts top-level nodes; re-paste groups manually")
    subset = {n:t for n,t in comp.items() if n in selected}
    if not subset:
        raise ValueError("no top-level nodes matched")
    positions = layout.arrange(subset, args.get("lane"), args.get("stacks"))
    # Without a lane the selected block stays close to its external connections.
    stationary = {n:t for n,t in comp.items() if n not in selected}
    if not args.get("lane"):
        positions = layout.place_new(stationary, subset)
    elif stationary:
        # Translate the planned lane/stacks block to the nearest clear vertical slot.
        b = layout.bounds(subset, positions)
        obstacles = [layout.rect(t) for t in stationary.values() if t["parent"] is None and "pos" in t]
        shifts = {0.}
        for r in obstacles:
            shifts.update((r[1]-layout.NODE_H-b[3],r[3]+layout.NODE_H-b[1]))
        shift = next(v for v in sorted(shifts,key=lambda v:(abs(v),v))
                     if not any(layout.overlaps((b[0],b[1]+v,b[2],b[3]+v),r) for r in obstacles))
        positions = {n:(x,y+shift) for n,(x,y) in positions.items()}
    simulated = {n: dict(t, pos=positions.get(n, t.get("pos"))) if "pos" in t else t for n, t in comp.items()}
    refuse_new_faults(before, layout.check(simulated), "tidy (nothing was moved)")
    grid = {n:[(x-55)/110,(y-16.5)/33] for n,(x,y) in positions.items()}
    request("fusion_set_positions", dict(target, positions=grid, label="Claude: tidy layout"))
    # Every group flows toward what its output feeds: left/right or up/down (user, 2026-11-27).
    flipped = []
    path = request("fusion_export", dict(target, name="tidy_dir_" + str(time.time_ns())))["path"]
    text = Path(path).read_text(encoding="utf-8"); now = layout.parse(text)
    bodies, names = [], []
    for g in selected:
        if now.get(g, {}).get("type") != "GroupOperator":
            continue
        out = layout.group_output(text, g); flow = out and layout.group_flow(now, g, out)
        consumers = [m for m, t in now.items() if t["parent"] is None and "pos" in t and m != g
                     and any(src in (g, out) for _, src in t["inputs"])]
        if not flow or not consumers:
            continue
        gx, gy = now[g]["pos"]
        cx = sum(now[m]["pos"][0] for m in consumers) / len(consumers)
        cy = sum(now[m]["pos"][1] for m in consumers) / len(consumers)
        axis, sign = flow
        want = (1 if cx >= gx else -1) if axis == "x" else (1 if cy >= gy else -1)
        if axis == "x" and sign != want:   # up/down is fixed: port nodes stay on the top row, next to the ports
            st = layout.group_text(text, g, mirror=(axis == "x" and want < 0), flip=(axis == "y" and want < 0))
            i0 = st.index(g + " = GroupOperator"); j = st.index("{", i0)
            bodies.append(st[i0:layout.match_brace(st, j)]); names.append(g)
    if names:
        lua = Path(__file__).resolve().parent / "swap_groups.lua"
        request("fusion_run", dict(target, label="Claude: groups face their output", run="@lua:" + str(lua),
                                   settings="{\n\tTools = ordered() {\n" + ",\n".join(bodies) + "\n\t},\n}\n",
                                   groups=",".join(names), allow_native=True))
        flipped = names
    issues = layout.check(exported())
    try:
        refuse_new_faults(before, issues, "tidy")
    except RuntimeError as exc:
        # a refused tidy must not leave the comp moved (2026-12-02: it did, and scrambled a map app stack)
        old = {n: comp[n]["pos"] for n in positions if "pos" in comp.get(n, {})}
        request("fusion_set_positions", dict(target, label="Claude: undo refused tidy",
                                             positions={n: [(x-55)/110, (y-16.5)/33] for n, (x, y) in old.items()}))
        raise RuntimeError(str(exc).replace("Undo it (Cmd+Z in Fusion) or run fusion_tidy. ", "Moves undone. ")) from exc
    return {"positions": positions, "flipped": flipped, "issues": issues}


def timeline_use(name):
    return call("timeline_use", {"name": name}, 30)


def keys(item, prefix=""):
    return call("keys", {"item": item, "prefix": prefix}, 30)


def fusion_place_paste(item, settings, label="Claude: place paste", big_group_reason=None):
    return call("fusion_place_paste", dict(item=item, settings=settings, label=label, big_group_reason=big_group_reason), 60)["result"]


def fusion_delete(item, names, label="Claude: delete nodes", bridge=False):
    return call("fusion_delete", dict(item=item, names=names, label=label, bridge=bridge), 60)


def fusion_tidy(item, names=None, prefix=None, lane=None, stacks=None):
    return call("fusion_tidy", dict(item=item, names=names, prefix=prefix, lane=lane, stacks=stacks), 60)["result"]


def main(argv: list[str]) -> int:
    timeout = 20.0
    if "--timeout" in argv:
        i = argv.index("--timeout")
        timeout = float(argv[i + 1])
        del argv[i:i + 2]
    if not argv:
        print(__doc__)
        return 2
    if argv[0] == "status":
        state = bridge_state()
        print(json.dumps(state))
        return 0
    args = json.loads(argv[1]) if len(argv) > 1 else {}
    try:
        answer = call(argv[0], args, timeout)
    except SystemExit as stop:
        print(stop, file=sys.stderr)
        return 2
    if argv[0] == "still" and answer["ok"]:
        answer["result"].update(keep_still(Path(answer["result"]["path"]), args.get("max_dimension", PREVIEW_MAX)))
    print(json.dumps(answer.get("result") if answer["ok"] else {"error": answer["error"]}, indent=2, ensure_ascii=False))
    return 0 if answer["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


def fusion_stack(item, merge, group=False, name=None, big_group_reason=None):
    return call("fusion_stack", dict(item=item, merge=merge, group=group, name=name, big_group_reason=big_group_reason), 60)["result"]


def _fusion_stack(item, merge, group=False, name=None, big_group_reason=None):
    """Lay out a merge and every node that feeds it; group=True packs them into one fitted group.
    You only name the merge (user's idea, 2026-11-27)."""
    try:
        from . import layout
    except ImportError:
        import layout
    path = call("fusion_export", {"item": item, "name": "stack_" + str(time.time_ns())}, 60)["result"]["path"]
    text_before = Path(path).read_text(encoding="utf-8")
    plan_before = layout_plan(item)
    before = layout.check(layout.parse(text_before))
    plan = layout.stack_plan(text_before, merge, group, name)
    if group:   # rule 10, before the group is made
        too_big = layout.too_big_groups({plan["group"]: {"group": {}}, **{m: {"pos": (0, 0), "parent": plan["group"]} for m in plan["members"]}},
                                        reason=big_group_reason, what="fusion_stack", item=item)
        if too_big:
            raise ValueError(too_big)
    if not group:
        answer = call("fusion_set_positions", {"item": item, "positions": {n: [gx, gy] for n, (gx, gy) in plan["positions"].items()},
                                               "label": "Claude: stack " + merge}, 60)
    else:
        lua = Path(__file__).resolve().parent / "replace_nodes.lua"
        answer = call("fusion_run", {"item": item, "label": "Claude: group " + plan["group"], "run": "@lua:" + str(lua),
                                     "settings": plan["settings"], "delete": ",".join(plan["delete"]),
                                     "expect": ",".join(plan["expect"]),
                                     "wires": ";".join("|".join(w) for w in plan["wires"]), "allow_native": True}, 120)
    if not answer.get("ok"):
        raise RuntimeError(answer.get("error"))
    if plan_before:
        retidy(item, [plan["group"]] if group else [])
    after = call("fusion_export", {"item": item, "name": "stack_after_" + str(time.time_ns())}, 60)["result"]["path"]
    issues = layout.check(layout.parse(Path(after).read_text(encoding="utf-8")))
    refuse_new_faults(before, issues, "fusion_stack")
    return {"members": plan["members"], "result": answer.get("result"), "issues": issues}


# ---- Edit page: focus the timeline on one section (JOBS rule "Focus the timeline") ----

def _focus_file(timeline_name):
    return LAYOUT_PLANS / ("focus_" + re.sub(r"[^\w.-]+", "_", timeline_name) + ".json")


def compare_pack_stills(before, after):
    """Compare exported PNG pixels, with a tiny tolerance for rounding noise."""
    from PIL import Image, ImageChops
    with Image.open(before) as a, Image.open(after) as b:
        if a.size != b.size:
            return {"match": False, "reason": "image dimensions changed", "before": list(a.size), "after": list(b.size),
                    "percent_differing_pixels": 100.0, "bbox": [0, 0, max(a.width, b.width), max(a.height, b.height)]}
        delta = ImageChops.difference(a.convert("RGBA"), b.convert("RGBA"))
    bands = delta.split()
    mean = sum(sum(i * count for i, count in enumerate(band.histogram())) for band in bands) / (4 * delta.width * delta.height)
    peak = bands[0]
    for band in bands[1:]:
        peak = ImageChops.lighter(peak, band)
    histogram = peak.histogram()
    maximum = max(i for i, count in enumerate(histogram) if count)
    fraction = sum(histogram[3:]) / (delta.width * delta.height)
    return {"match": mean <= 0.05 and fraction <= 0.0001,
            "mean_absolute_error": mean, "max_channel_error": maximum,
            "fraction_pixels_over_2": fraction,
            "percent_differing_pixels": 100 * sum(histogram[1:]) / (delta.width * delta.height),
            "bbox": list(peak.getbbox()) if peak.getbbox() else None}



def pack_section_summary(result, brief=False):
    """Put review essentials first; the full record stays in the manifest."""
    summary = {key: result[key] for key in ("status", "warnings", "still_comparison", "verified", "manifest", "refused")
               if key in result}
    if not brief:
        summary.update({key: value for key, value in result.items() if key not in summary})
    return summary


def pack_section(timeline, start, end, name, handles=20, brief=False):
    """Pack [start, end) in absolute timeline frames; audio stays on the parent.

    The timeline must be named explicitly (main timeline or a test copy). Every Lua
    call restores the previous current timeline, including apply/still failures.
    Missing source handles use isolated, neutral-Inspector held-frame PNGs.
    """
    if not isinstance(timeline, str) or not timeline.strip():
        raise ValueError("pack_section needs the timeline named explicitly")
    if any(type(x) is not int for x in (start, end, handles)) or start >= end or handles < 0:
        raise ValueError("start/end must be integer [start, end); handles must be a nonnegative integer")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name is required")
    request = dict(timeline=timeline, start=start, end=end, name=name, handles=handles)
    def checked(op, args, timeout=90):
        answer = call(op, args, timeout)
        if not answer.get("ok"):
            raise RuntimeError(answer.get("error", "pack_section bridge request failed"))
        return answer["result"]
    plan = checked("pack_section_edit", dict(request, action="plan"))
    if plan["status"] == "refused":
        return pack_section_summary(plan, brief)
    token = str(time.time_ns())
    SNAPS.mkdir(parents=True, exist_ok=True)
    manifest = SNAPS / f"pack_{token}.json"
    record = {"before": plan, "frames": sorted({start, (start + end - 1) // 2, end - 1})}
    def save():
        manifest.write_text(json.dumps(record, ensure_ascii=False, indent=2))
    def capture(label):
        paths = []
        for frame in record["frames"]:
            args = {"timeline": timeline, "frame": frame - plan["timelineStart"],
                    "name": f"pack_{token}_{label}_{frame}"}
            # Resolve can export the previously cached viewer frame on the first seek.
            checked("still", dict(args, name=args["name"] + "_warmup"))
            time.sleep(2)
            paths.append(checked("still", args)["path"])
        return paths
    try:
        record["before_stills"] = capture("before")
        save()
        holds = {}
        for index, clip in enumerate(plan["items"], 1):
            if not (clip.get("heldBefore", 0) or clip.get("heldAfter", 0)):
                continue
            scratch = checked("pack_section_edit", dict(request, action="prepare_hold", signature=plan["signature"], token=token, index=index), 120)
            try:
                sides = {}
                for side, frame in (("Before", scratch["start"]), ("After", scratch["start"] + scratch["duration"] - 1)):
                    if clip.get("held" + side, 0):
                        args = {"timeline": timeline, "frame": frame - plan["timelineStart"],
                                "name": f"pack_{token}_hold_{index}_{side}"}
                        checked("still", dict(args, name=args["name"] + "_warmup"))
                        time.sleep(2)
                        sides[side] = checked("still", args)["path"]
                holds[str(index)] = sides
            finally:
                checked("pack_section_edit", dict(request, action="cleanup_hold", scratch=scratch))
        record["holds"] = holds
        save()
        result = checked("pack_section_edit", dict(request, action="apply", signature=plan["signature"], token=token, holds=holds), 120)
        record["result"] = result
        save()
        record["after_stills"] = capture("after")
        comparisons = []
        for frame, before, after in zip(record["frames"], record["before_stills"], record["after_stills"]):
            comparisons.append(dict(frame=frame, before=before, after=after, **compare_pack_stills(before, after)))
        result["still_comparison"] = comparisons
        result["verified"] = all(c["match"] for c in comparisons)
        if not result["verified"]:
            result["status"] = "VISUAL MISMATCH"
            result["warnings"].append("VISUAL MISMATCH: packed picture differs from the original; inspect still_comparison immediately")
        if all(not c["enabled"] for c in plan["items"]):
            result["warnings"].append("All source clips were disabled: matching stills verify that state, not the enabled picture")
        result["after"] = checked("timeline_video_items", {"timeline": timeline})
        result["manifest"] = str(manifest)
        save()
        return pack_section_summary(result, brief)
    except BaseException as exc:
        record["error"] = str(exc)
        if "result" in record:
            record["verification_error"] = "PACKED BUT VISUAL VERIFICATION INCOMPLETE"
        save()
        raise


def timeline_focus(keep):
    """Switch off every other video clip so Resolve processes only the section(s) in `keep` (clip names), and remember
    exactly which clips were switched off. Refuses if a focus is already active (unfocus first, so nothing is lost)."""
    keep = [keep] if isinstance(keep, str) else list(keep)
    items = call("timeline_video_items", {}, 30)["result"]
    state = _focus_file(items["timeline"])
    if state.exists():
        raise RuntimeError("a focus is already active on this timeline: run timeline_unfocus first")
    names = {i["name"] for i in items["items"]}
    unknown = [k for k in keep if k not in names]
    if unknown:
        raise ValueError("no video clip named: " + ", ".join(unknown))
    off = [{"track": i["track"], "start": i["start"], "name": i["name"]} for i in items["items"]
           if i["enabled"] and i["name"] not in keep]
    answer = call("timeline_set_enabled", {"changes": [dict(o, enabled=False) for o in off]}, 60)
    if not answer.get("ok"):
        raise RuntimeError(answer.get("error"))
    LAYOUT_PLANS.mkdir(exist_ok=True)
    state.write_text(json.dumps({"keep": keep, "switched_off": off}, indent=1))
    return {"kept": keep, "switched_off": len(off), "already_off": sum(1 for i in items["items"] if not i["enabled"])}


def timeline_unfocus():
    """Switch back on exactly the clips timeline_focus switched off (clips that were already off stay off)."""
    items = call("timeline_video_items", {}, 30)["result"]
    state = _focus_file(items["timeline"])
    if not state.exists():
        return {"switched_on": 0, "note": "no focus was active"}
    off = json.loads(state.read_text())["switched_off"]
    answer = call("timeline_set_enabled", {"changes": [dict(o, enabled=True) for o in off]}, 60)
    if not answer.get("ok"):
        raise RuntimeError(answer.get("error"))
    result = answer["result"]
    if result["missing"]:
        raise RuntimeError("could not find these clips any more (moved?): " + ", ".join(result["missing"]) +
                           f"; the focus record is kept in {state}")
    state.unlink()
    return {"switched_on": result["changed"]}
