# Handoff 2026-12-14: root README + intro demo video

Discussion only so far: **no README edits and no code changes were made.** Delete this
file before the repo goes public (it is a working note).

## Where things are

- Branch `wip-2026-12-14-readme-handoff` (not merged into `main`).
  - Commit 1: pending bridge work that had been left uncommitted on `main`.
  - Commit 2: this file.
- Offline tests: 269 pass, **3 fail** (from that pending work, not investigated):
  `test_lua_skills_fixes`, `test_python_flattens_args_before_guard_and_keeps_legacy`
  (both `bridge/tests/test_skills_fixes.py`), `test_nested_fusion_run_target_is_snapshotted`
  (`bridge/tests/test_snapshots.py`). Fix before publishing.
- Untracked and left out: `.playwright-mcp/` logs.

## Decisions made

1. Keep the name **Resolve Bridge**. Edit only the root `README.md` in this pass.
2. Audience: video editors who use DaVinci Resolve and may not code, plus possible contributors.
3. **Document macOS only for now.** Say Windows and Linux versions come later, and invite
   people to open issues if they want to help.
4. Order of the README: plain explanation of the repo first, then the intro video spot.
5. The demo is a short ad-style motion graphic, **~30 s (max 40 s)**, with music.
6. Recommended: build the video in **Fusion through the bridge** from real screen recordings,
   end card "Edited with Resolve Bridge" (the ad is its own proof). Not decided yet.

## Open questions (answer these first)

1. Repo is **private**: outsiders can't see it or open issues. Make it public before the
   announcement, or invite specific people? Decides the README's "open an issue" wording.
2. Beats 5-6 of the video (cutting an interview, adding music/SFX) use the **separate
   `davinci-resolve` MCP**, not the bridge. Either drop them (video ~20 s, bridge only) or keep
   them and name both tools on the end card.
3. Make the video in Fusion via the bridge (recommended) or as code in Remotion (like the
   reference list below)?
4. Who records the screen: you (QuickTime/OBS) while Claude works, or Claude tries macOS
   `screencapture -v` from the terminal (untested)?
5. Interview clip for the cut beat: free Pexels/Pixabay clip, or one you bring.
6. Check that the Epidemic Sound subscription covers an ad on GitHub/YouTube/X.
7. Open Windows/Linux issues (one each, listing the spots below) so the README can link to them?

## README plan (adjusted from the original brief)

- Open in plain English: Resolve Bridge lets Claude and Codex inspect and change Fusion
  compositions in **DaVinci Resolve Studio** on **macOS**. Not limited to maps; animated maps are
  one use case with ready-made tools (routes, city labels, trains, counters, camera moves in
  `kit/` and `generators/`).
- Directly below: the video spot. No video exists yet, so an HTML comment with the shot list
  (invisible on GitHub). Replace with a clickable preview once the video is real.
- "Also does": project/timeline/media-pool inspection, stills (`still`, `stills`), window
  screenshots (`snap`, needs Screen Recording permission), Arabic subtitles (SRT file + Text+
  overlay + empty subtitle track, not native subtitle clips), sound effects (`sfx_find`,
  `sfx_generate` via ElevenLabs), Fusion snapshots and rollback.
- Keep the line: render queue, markers and media import are in the separate
  **`davinci-resolve` MCP**.
- Requirements (verified in code): DaVinci Resolve **Studio**, macOS, Preferences > System >
  General > External scripting = Local, Python 3 venv with `mcp/requirements.txt`
  (`mcp`, `pytest`, `Pillow`); LuaJIT only for the offline tests.
- Setup steps must be **general**: `mcp/README.md` uses `/Users/naseemtoumeh/...` paths.
  Generic version: clone, `python3 -m venv .venv`, `.venv/bin/pip install -r mcp/requirements.txt`,
  `claude mcp add resolve-bridge --scope user -- "$PWD/.venv/bin/python" "$PWD/mcp/server.py"`,
  Codex `config.toml` with placeholder paths.
- First example: put a Fusion Composition on the timeline, ask "In the Fusion composition on my
  timeline, add a title that says 'Resolve Bridge'" (uses `fusion_place_paste`).
- Limits worth stating: one request at a time (lock), some layout tools need the Fusion page open
  on that comp, `node_still` removed (use `still`/`snap`).
- Keep a short "For developers" section at the end: folder map (`bridge/`, `mcp/`, `frames/`,
  `generators/`, `kit/`), how a call works (`fusion:Execute` → `fusion:GetData`), tests
  (`./.venv/bin/python -m pytest -q`, `CLAUDE_BRIDGE_FAKE=1`). Today this is only in the root README.
- Link `mcp/README.md` for install, configuration and deeper details. Check relative links,
  review the diff.

## Windows / Linux: what would need to change (for the issues)

The approach itself (Resolve scripting API + Lua via `fusion:Execute`) works on all three
systems; graphics cards are Resolve's concern, not the bridge's.

| Spot | File | Windows | Linux |
|---|---|---|---|
| Scripting paths | `bridge/claude_bridge_client.py:22-25`, `kit/captions.py:139` | can't connect | can't connect |
| Request lock (`fcntl`) | `mcp/safety.py`, test in `mcp/tests/test_server.py` | server won't start | works |
| `snap` screenshot | `bridge/snap_window.sh` (`screencapture` + Swift helper) | no | no |
| Project.db backup path | `PROJECTS` in the client (override `CLAUDE_BRIDGE_PROJECTS`) | wrong path | wrong path |
| Crash check | `bridge/crash_check.py` (macOS log folder) | no | no |
| Frames notification | `frames/frames_server.py` (`osascript`, already in try/except) | silent | silent |
| Setup docs | `.venv/bin/python`, personal paths | `.venv\Scripts\python.exe` | paths differ |

Blackmagic's documented defaults: Windows API `%PROGRAMDATA%\Blackmagic Design\DaVinci
Resolve\Support\Developer\Scripting`, lib `C:\Program Files\Blackmagic Design\DaVinci
Resolve\fusionscript.dll`; Linux API `/opt/resolve/Developer/Scripting`, lib
`/opt/resolve/libs/Fusion/fusionscript.so`.
Testing: offline tests on all systems via GitHub Actions (free Windows/Linux runners) or your
Linux server; live Resolve can't run in Docker. Linux live check needs the server to have an
NVIDIA/AMD GPU and a desktop. Linux = small job, Windows = medium, `snap` per OS = biggest piece.

## Demo video plan (~30 s)

Each beat: **type** (short prompt, keyboard SFX per letter) → **work** (graph/timeline changing,
recording sped up 4-10x) → **result**. No pauses between beats.

| Time | Shot | Tool |
|---|---|---|
| 0-3 s | Title "Resolve Bridge" animates in, music starts | Fusion, Epidemic Sound |
| 3-4 s | Zoom out to the Resolve window | recording |
| 4-10 s | "Add a map of Germany to the background" → nodes grow → Esri map fades in | bridge + map generator |
| 10-15 s | "Add a German subtitle: Hallo from Resolve Bridge" → Text+ appears | bridge (SRT → Text+; built for Arabic, test German first) |
| 15-21 s | Edit page: "Cut the pauses from this interview" → cuts → playback | separate `davinci-resolve` MCP |
| 21-26 s | "Add music and a sound effect" → audio lands → plays | mostly separate MCP |
| 26-30 s | End card: Resolve Bridge + repo link | Fusion |

The typed request appears in a chat panel next to Resolve (not inside Resolve).

Style reference: https://github.com/yihui-dev/awesome-opus5-5-videos, entry "SaaS Launch Video
Animation" (@Screeendev): 15-30 s, zooms, cursor, typing, app interaction. Those videos are made
as code (Remotion/HTML), not in an editor.

## Next steps

1. Answer the open questions above.
2. Write the root README (Mac only, video spot as HTML comment), check links, review the diff.
3. Fix the 3 failing tests, then merge the branch.
4. Plan and record the demo; replace the HTML comment with a real preview.
