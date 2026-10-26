# Resolve bridge

Lets Claude read the open DaVinci Resolve project while you work, on the free
Mac App Store Resolve 21 (Lua only: no Python, no Lua `io`, no external
scripting).

- `claude_bridge.lua` runs inside Resolve (Workspace > Scripts >
  claude_bridge; installed in the app container's `Fusion/Scripts/Utility`).
  It reads requests `req_NNNNNN.lua` from the mailbox folder
  (`…/DaVinci Resolve/Fusion/.claude_lua_bridge` in the container) with
  `dofile`, and answers in Fusion's preferences, `Global.ClaudeBridge.Response`
  (JSON), which Fusion saves to `Fusion.prefs`. Only the read-only operations
  in its `OPS` table run; anything else is refused.
- `claude_bridge_client.py` sends one request and prints the answer:
  `python3 claude_bridge_client.py clips '{"track": 1}'`, or `status`.
  Needs `luajit` (Homebrew) to read the preferences file.

Ops: `ping`, `info`, `projects`, `timelines`, `tracks`, `clips` (`type`,
`track`), `markers`, `media` (`depth`), `settings` (`name`); `timeline` picks
one by name or index (default: the current one). `stop` ends the bridge; it
also stops after 2 hours without requests.

Fusion: `fusion_comps`, `fusion_tools`, `fusion_export`, `read_values`
(safe Number, Point, Text and FuID inputs only; other types are reported as
refused), and `fusion_paste`, `fusion_run`, `set_keys` (edits; one undo step
each; the client backs up `Project.db` into `backups/` first). `set_keys`
takes `{tool, input, keys}` where `keys` maps frame numbers to `{value, LH?,
RH?}` handles; handles are absolute by default, or offsets with `absolute:
false`. `label` names its undo step. It returns sampled values and the largest
one-frame step.

Media pool: `media_import` takes `{paths: [...], bin?: "name"}`. It reuses
or creates that bin under the root and returns imported clip names.

Markers: `marker_add` takes `{frame, color?, name?, note?, duration?,
customData?, timeline?}`; `frame` is relative to the timeline start.
`marker_delete` takes `{frame, timeline?}` or `{customData, timeline?}`.

Rendering: `render_presets` lists presets; `render_add` takes `{preset?,
settings?}` and queues a job without starting it. `render_start` takes
`{job?}` (omitted job starts the queue), `render_status` takes `{job?}` and
returns that status plus whether rendering is active, `render_jobs` lists the
queue, and `render_delete` takes `{job}`.

Details, examples and the Project.db
format: `../skills/my-fusion-skills/references/lua-mailbox-bridge.md`.

Why this shape: probing this Resolve showed `io`, `os.remove`, `os.execute`,
`bmd.readfile` and `bmd.writefile` are all missing, while `dofile`,
`bmd.fileexists`, `bmd.wait` and Fusion's `SetPrefs`/`SavePrefs` work.

## Helper commands

`python3 bridgecli.py read <tool> [--all]` lists value inputs (Number, Point,
Text, FuID), connected sources and animation flags. `sample <tool> <input-id>
<from> <to> [--step N]` reads per-frame values and reports step/jump statistics;
`links <tool>` lists connected input/output names. `stills <frame> [...]`
captures each frame; add `--sheet out.png` for a labeled contact sheet. These
commands call `fusion_run` or the existing `still` operation. They require the
Lua bridge to be running. `--item` selects the timeline item (default `main`).

## Voice timing

`tools/voice_timing.py audio.mp3 clips.json` transcribes Arabic using
whisper.cpp's multilingual small model at `~/tools/whisper/models/ggml-small.bin`.
The JSON input is the audio track's clip list (`start`, `end`, `sourceStart`,
`sourceEnd`, all in frames). It writes word timing JSON and CSV in timeline
frames at 24 fps; use `--json`, `--csv`, or `--model` to choose paths.
