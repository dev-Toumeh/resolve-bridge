# Resolve bridge MCP server

Studio-only FastMCP stdio server wrapping `bridge/claude_bridge_client.py`.
Keep Resolve Studio open with external scripting enabled. Each request executes the Lua
operation directly via `fusion:Execute`; JSON comes back through `fusion:GetData`.
No script needs to be started from Resolve's menus.

Install dependencies with `.venv/bin/pip install -r mcp/requirements.txt`.
Run `./.venv/bin/python -m pytest -q` for offline checks, or
`.venv/bin/python mcp/server.py --list-tools` for tool names and arguments.
Tests set `CLAUDE_BRIDGE_FAKE=1` to disable live connections.

Tools cover project/timeline/media inspection, Fusion inspection and edits, screenshots,
and the local frames page and journal. Render queue, marker and media import operations
are provided by the **`davinci-resolve` MCP**.

- `still(frame, item, name)` uses Resolve's native `ExportCurrentFrameAsStill`, verifies the seek,
  restores the playhead, and returns a PNG path and JPEG preview. On Fusion or Deliver, it switches
  to Color for the export and returns to the original page.
- `stills(frames, item="main", sheet="")` exports frames and a labelled contact sheet.
- `snap(page="")` captures the Resolve window using `bridge/snap_window.sh`. An optional
  page is opened through the API; the previous page is restored even if capture fails.
  Returns `{path, preview}`. macOS Screen Recording permission is needed.
- The client opens a new Resolve connection for each request. `node_still` was removed on
  2026-10-29 because its temporary Saver renders preceded a Resolve crash on quit; use `snap` or `still`.

Images live in `bridge/snaps/`; JPEG previews have a maximum dimension of 1200 pixels (`PREVIEW_MAX`).
Long replies (dropped wires, layout issues, samples, big listings) are shortened; `full_reply` is the path of the
complete JSON in `bridge/snaps/replies/` (newest 60 kept).
Contact sheets use the requested `sheet` path. `bridge_status` reports `{running, product, version}`.

`fusion_run.run` accepts Lua function code or a Lua file path; its optional `args` are merged
into `ctx.args`. Use `fusion_place_paste` to add nodes and `fusion_delete` to remove
nodes; raw `fusion_paste` is internal and is not an MCP tool. Each edit uses one undo block. `set_keys` accepts absolute handles, and `sample` returns a jump check.
`read_values` reads only Number, Point, Text and FuID inputs. Large inspection replies are
capped near 8,000 characters. A process lock serializes direct requests and screenshots.
Fusion edits retain the client's 30-minute database backup policy.
`CLAUDE_BRIDGE_PROJECTS` can override Studio's project-library directory.

## Fusion layout wrappers

`fusion_place_paste(item, settings, label)` accepts setting text, a path, or
`@text:/path`. It exports the existing comp, fits new groups and publishes their
incoming inputs, positions the new top-level block near its connections without
moving existing tools, then pastes once and exports again. It refuses tool names
already present to prevent Fusion's automatic renaming from invalidating positions.
Returns `{pasted, positions, issues}`; positions use file units (110 x 33 per node).
Existing external wiring is preserved in the setting text; verify external links
in Resolve after the live paste as usual.

`fusion_tidy(item, names=[...])` or `fusion_tidy(item, prefix="S1Fa_")` moves only
matching top-level tools. Optional `lane=[...]` and
`stacks={"forces": ["S1Fa_"], "legend": ["S1_Legend"]}` use the central-lane
layout. Nodes omitted from stacks form a final stack. Returns positions and issues
from a fresh export. `fusion_set_positions(item, positions={"Tool": [gx, gy]})`
is the lower-level operation; file coordinates are `x=110*gx+55`, `y=33*gy+16.5`.
The Fusion page must be open on that comp for position edits. Each wrapper makes
one mutation inside one undo block; inspection exports do not create undo steps.

`fusion_delete(item, names=[...], label=..., bridge=false)` records input/output
wires through `GetConnectedOutput`, deletes the named tools (including group
children), and removes newly inserted empty Merge/Merge3D tools. Existing merges
and new connected merges are preserved. Returns `{deleted, removed_strays,
dropped_wires}`; each dropped wire names `from`, `output`, `to`, and `input`.
Consumers stay disconnected by default. With `bridge=true`, surviving consumers
are reconnected through the deleted tool's primary upstream input (or its sole
connected input when no primary input exists), following deleted chains. Cycles
and ambiguous upstreams remain disconnected; restored wires are omitted from
`dropped_wires`.

`fusion_run` rejects native Paste/AddTool/Delete calls, including Lua file input,
before reaching Resolve. Internal callers can explicitly pass `allow_native=true`
in the request (via `args` in MCP). This is a conservative source-text guard,
not a Lua security sandbox; it also rejects matching text inside comments/strings.

Existing group internals and ports require a **manual re-paste**: export, call
`bridge.layout.group_text(text, group, outside_inputs)` offline, record external
wires, remove the old group with `fusion_delete`, add it with
`fusion_place_paste`, then reconnect recorded wires with `fusion_run`. The delete
and paste are separate undo steps.
`outside_inputs` is a list of `(inner_name, input_id, outside_source)` tuples;
incoming wires are also discovered automatically. The existing tidy_groups
scripts provide the swap workflow. `fusion_tidy` never deletes or rebuilds groups.
`bridge/layout.py` is pure Python and can be used without Resolve; its coordinates
and diagnostics match the `check_layout.py` and `arrange_comp.py` CLI helpers.

## Arabic subtitles

- `subtitle_transcriptions` reads the audio track's per-source word timings. With
  `startMissing=true`, it starts **one** missing transcription; poll that source
  until words appear before starting another or changing timelines.
- `subtitles_srt(output, expected_project, expected_timeline, ...)` does this
  polling, maps source words through timeline edits, and writes a timed SRT.
  `fixes` supplies spelling corrections. An existing differing SRT is preserved
  unless `overwrite=true`, which saves a dated backup first.
- `subtitle_add_track(expectedProject, expectedTimeline, name)` adds and saves
  one empty native subtitle track, or returns the existing track. It does not
  import caption clips. Resolve's public media import and timeline append APIs
  do not accept SRT as native subtitle clips; do not report an empty track as a
  completed subtitle import.
- `subtitles_textplus_from_srt(path, expected_project, expected_timeline, item)`
  creates or updates one Text+ caption overlay in the named full-length video
  clip's Fusion comp. Edit the SRT, then call it again to update all caption text
  and timing. The video source stays connected through `Arabic_Captions_Merge` to
  `MediaOut1`; the text node is `Arabic_Captions_Text`. This is a Fusion overlay,
  not native subtitle clips.

Never remove or switch a timeline while a Resolve transcription or auto-caption
job is pending. An immediate `Inactive` status after job acceptance is not a
completion signal. `async_jobs.wait_for_job` enforces this for future async
bridge operations.

## Register after review

Claude Code:

```sh
claude mcp add resolve-bridge --scope user -- ~/edit-projects/resolve-bridge/.venv/bin/python ~/edit-projects/resolve-bridge/mcp/server.py
```

Codex, add to `~/.codex/config.toml`:

```toml
[mcp_servers.resolve-bridge]
command = "/Users/naseemtoumeh/edit-projects/resolve-bridge/.venv/bin/python"
args = ["/Users/naseemtoumeh/edit-projects/resolve-bridge/mcp/server.py"]
```

Sound tools (no Resolve connection required):
- `sfx_find(words=None, max_seconds=0, min_seconds=0)` returns at most 40 absolute paths with category, seconds and LUFS. Words may be text or a list; zero length bounds are unrestricted.
- `sfx_cues(add=None)` reads the active Frames project's cue sheet; pass a list of cue dicts to upsert (default status `proposed`), or `{id, delete:true}` to remove.
- `sfx_generate(prompt, seconds=0, takes=1, influence=0.3, loop=False)` saves and indexes new ElevenLabs takes. Zero seconds means auto; explicit durations are 0.5–22 s, takes 1–4. Uses `ELEVENLABS_API_KEY` or `~/.config/elevenlabs/.env` and never returns the key. `FRAMES_SFX_LIB`, `FRAMES_SFX_LOG`, and `ELEVENLABS_API_URL` support isolated offline testing.

After a Resolve update, run `.venv/bin/python bridge/tools/update_check.py` from the repo root: six live checks and newer API changelog sections; the version marker is saved only on success. `still` keeps the full PNG plus a 1200px preview by default; optional `max_dimension` caps both, and `roi=[x,y,w,h]` crops normalized fractions.
