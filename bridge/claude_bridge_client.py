#!/usr/bin/env python3
"""Resolve Studio direct bridge client. No script needs to be started in Resolve.

Usage: claude_bridge_client.py <op> ['{"json": "args"}'] [--timeout S]
Strings @lua:<file> and @text:<file> insert code and text respectively.
Fusion edits are backed up and run in one undo step. Render, marker and media
import actions belong to the davinci-resolve MCP.
"""

import json
import os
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
EDIT_OPS = {"fusion_paste", "fusion_run", "set_keys", "subtitle_transcriptions", "subtitle_add_track", "subtitle_textplus_apply"}
BACKUP_EVERY = 30 * 60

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
    SNAPS.mkdir(parents=True, exist_ok=True)
    n = time.time_ns() // 1000 % 10**12  # exact in Lua numbers (%.14g)
    fu.SetData("ClaudeBridge.Response", None)
    fu.Execute(f"CLAUDE_BRIDGE_OUTPUT = {long_string(str(SNAPS))}\n"
               f"CLAUDE_BRIDGE_CALL = {{ id = {n}, op = {json.dumps(op)}, args = {lua(args)} }}\n"
               f"dofile({long_string(str(BRIDGE_LUA))})\n")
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


def keep_still(png: Path) -> dict:
    """Keeps an image in snaps/ and makes a JPEG preview at most 1600 pixels wide/high."""
    SNAPS.mkdir(exist_ok=True)
    target = SNAPS / f"{time.strftime('%Y%m%d-%H%M%S')}-{png.name}"
    if png.resolve() != target.resolve():
        shutil.move(png, target)
    preview = target.with_suffix(".jpg")
    subprocess.run(["sips", "-Z", "1600", "-s", "format", "jpeg", str(target), "--out", str(preview)],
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


def call(op: str, args: dict, timeout: float, quiet: bool = False) -> dict:
    if not quiet:
        backup(op)
    fu = studio()
    if fu is None:
        raise SystemExit("Resolve Studio is not running")
    if op != "still":
        return direct_call(fu, op, args, timeout)
    # Native ExportCurrentFrameAsStill needs a page with a timeline playhead: from Fusion or
    # Deliver, take it on the Color page (as before 2026-10-28) and come back.
    app = fu.GetResolve()
    page = app.GetCurrentPage()
    if page not in NO_PLAYHEAD_PAGES:
        return direct_call(fu, op, args, timeout)
    open_page(app, "color")
    try:
        return direct_call(fu, op, args, timeout)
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
        answer["result"].update(keep_still(Path(answer["result"]["path"])))
    print(json.dumps(answer.get("result") if answer["ok"] else {"error": answer["error"]}, indent=2, ensure_ascii=False))
    return 0 if answer["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
