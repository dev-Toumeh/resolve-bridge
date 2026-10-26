#!/usr/bin/env python3
"""Send one request to claude_bridge (running inside Resolve) and print the answer.

    python3 claude_bridge_client.py <op> ['{"json": "args"}'] [--timeout S]
    python3 claude_bridge_client.py status

The free App Store Resolve has only Lua, without file writing, so the bridge
answers through Fusion's preferences (Global.ClaudeBridge in Fusion.prefs),
which this reads with LuaJIT (the prefs file is a Lua table). Requests go into
the mailbox folder as req_NNNNNN.lua, numbered from the bridge's `Next`.

Ops: ping, info, projects, timelines, tracks, clips, markers, media,
settings, fusion_comps, fusion_tools, fusion_export (read); still (a PNG
of the timeline frame via the Color page, saved to snaps/ with a small JPEG);
fusion_paste, fusion_run, set_keys, media_import, marker_add, marker_delete,
render_add, render_start, render_delete (edit); stop. Exits 0 with the result as
JSON, 1 on an error answer, 2 when the bridge isn't running or doesn't answer.

In the JSON args, a string "@lua:<file>" is inserted as Lua code (for
fusion_run's "run": a `function(ctx) ... end`), and "@text:<file>" as that
file's text (for fusion_paste's "settings": a .setting). Before the first
edit in 30 minutes, the open project's Project.db is copied to backups/.
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

CONTAINER = Path.home() / "Library/Containers/com.blackmagic-design.DaVinciResolveLite/Data/Library/Application Support"
PREFS = Path(os.environ.get("CLAUDE_BRIDGE_PREFS", CONTAINER / "Fusion/Profiles/Default/Fusion.prefs"))
MAILBOX = Path(os.environ.get("CLAUDE_BRIDGE_MAILBOX", CONTAINER / "Blackmagic Design/DaVinci Resolve/Fusion/.claude_lua_bridge"))
PROJECTS = Path(os.environ.get("CLAUDE_BRIDGE_PROJECTS", CONTAINER / "Resolve Project Library/Resolve Projects/Users/guest/Projects"))
BACKUPS = Path(__file__).resolve().parent / "backups"
SNAPS = Path(__file__).resolve().parent / "snaps"
# Seconds for the bridge to pick a request up (it marks it Busy). It saves no
# beats while idle (that crashed Resolve), so a quiet bridge that says
# "running" may have died with Resolve: no pickup in time means not running.
PICKUP = 5
# Ops that change the project, and how often (s) to back it up before them.
EDIT_OPS = {"fusion_paste", "fusion_run", "set_keys", "media_import", "marker_add", "marker_delete", "render_add", "render_start", "render_delete"}
BACKUP_EVERY = 30 * 60

# Reads Global.ClaudeBridge out of Fusion.prefs and prints it as JSON.
READ_PREFS = r"""
local f = assert(io.open(os.getenv("CLAUDE_BRIDGE_PREFS"), "r")); local text = f:read("*a"); f:close()
local prefs = assert(loadstring("return " .. text))()
local b = (prefs.Global or {}).ClaudeBridge or {}
local function q(s) return s == nil and "null" or ('"' .. tostring(s):gsub('[%c"\\]', function(c)
  return ({ ['"'] = '\\"', ['\\'] = '\\\\', ['\n'] = '\\n', ['\r'] = '\\r', ['\t'] = '\\t' })[c] or string.format("\\u%04x", c:byte()) end) .. '"') end
io.write("{", '"Next":', tonumber(b.Next) or 1, ',"Beat":', tonumber(b.Beat) or 0, ',"Busy":', tonumber(b.Busy) or 0, ',"Status":', q(b.Status), ',"Response":', q(b.Response), "}")
"""


def bridge_state() -> dict:
    # The path goes in the environment: luajit would run a file argument.
    env = {**os.environ, "CLAUDE_BRIDGE_PREFS": str(PREFS)}
    out = subprocess.run(["luajit", "-e", READ_PREFS], capture_output=True, text=True, env=env)
    if out.returncode != 0:
        raise SystemExit(f"cannot read {PREFS}: {out.stderr.strip()}")
    return json.loads(out.stdout)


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
    """Moves a still out of the mailbox into snaps/ and makes a small JPEG to look at."""
    SNAPS.mkdir(exist_ok=True)
    target = SNAPS / f"{time.strftime('%Y%m%d-%H%M%S')}-{png.name}"
    shutil.move(png, target)
    preview = target.with_suffix(".jpg")
    subprocess.run(["sips", "-Z", "1600", "-s", "format", "jpeg", str(target), "--out", str(preview)],
                   capture_output=True, check=True)
    return {"path": str(target), "preview": str(preview)}


def running(state: dict) -> bool:
    return state["Status"] == "running"


def call(op: str, args: dict, timeout: float, quiet: bool = False) -> dict:
    if not quiet:
        backup(op)
    state = bridge_state()
    if not running(state):
        raise SystemExit(f"bridge not running (status {state['Status']}): "
                         "start it in Resolve with Workspace > Scripts > claude_bridge")
    n = state["Next"]
    # Requests it has answered are done: clear them (it can't delete files).
    for old in MAILBOX.glob("req_*.lua"):
        if int(old.stem[4:]) < n:
            old.unlink()
    # Written whole, then renamed in, so it never reads half a request.
    path = MAILBOX / f"req_{n:06d}.lua"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(f"return {{ op = {json.dumps(op)}, args = {lua(args)} }}\n")
    tmp.rename(path)
    start = time.time()
    picked = False
    while time.time() < start + timeout:
        state = bridge_state()
        if state["Response"]:
            answer = json.loads(state["Response"])
            if answer.get("id") == n:
                return answer
        picked = picked or state.get("Busy") == n
        if not picked and time.time() > start + PICKUP:
            path.unlink(missing_ok=True)
            raise SystemExit(f"bridge not answering (request {n} not picked up in {PICKUP} s; Resolve closed or crashed?): "
                             "start it in Resolve with Workspace > Scripts > claude_bridge")
        time.sleep(0.25)
    raise SystemExit(f"no answer to request {n} within {timeout} s")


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
        print(json.dumps({"running": running(state), "status": state["Status"], "next": state["Next"],
                          "lastAnswerAgo": round(time.time() - state["Beat"])}))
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
