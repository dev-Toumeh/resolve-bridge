# Frames page
Local question queue and editable frame list; per-video data stays beside the media.
Start: `python3 frames/frames_server.py` (binds only to `127.0.0.1:1745`).
Use `--port`/`--data` or `FRAMES_PORT`/`FRAMES_DATA`; `FRAMES_OPEN=1` opens on new requests.
Default data: gulf_trains `kit/frames.json`.
`GET /api/state` returns the complete data file.
`POST /api/requests` creates `{title,fields:[{key,label,suggested?,section?}]}`.
`POST /api/requests/<id>/answer` accepts `{values:{key:frame}}`; `/used` marks it used.
`POST /api/frames` upserts `{id,section?,what?,frame,note?}` or deletes with `{id,delete:true}`.
CLI: `frames.py ask "Title" key=label[:suggested] ...`, `wait <id> [--timeout S]`, `used <id>`.
CLI: `frames.py get [section]` prints the matching frames and open requests as JSON.
Seed once with `frames.py seed frames/seed_gulf_trains.json`.
MCP tools: `frames_ask` posts a nonblocking question; `frames_get` reads frames and open requests.

## Label cards (files only)

Run with the repo venv (Pillow is required):
`./.venv/bin/python frames/labels.py ask --data frames/tests/data/label_read_sample.json --title "Place cities"`.
`labels.py get <id>` prints the answer object (or `null` while unanswered).
Use `--port N --store /path/to/test.json` before the subcommand, or
`FRAMES_PORT` / `FRAMES_DATA`, for an isolated server. The CLI prints the new id;
map PNGs are saved in the gulf_trains kit's `labels/<id>.png`.

The input is a bridge read `{frame,roll,labels:[...]}`. Optional `other_cities`
contains world `[x,y]` points or `{station:[x,y]}` objects. Track paths are read
from `kit/tracks/*_paths.json`. No live Resolve calls are made.
`POST /api/requests` accepts `kind:"labels"`, `id`, `title`, `frame`, `roll`,
`crop`, and `labels`; `GET /api/labels/<id>/map.png` serves its map.
The normal `/api/requests/<id>/answer` route accepts `{values:{group:{offset_px,
appear,fade:{on,frame},leader}}}`; `/used` retains the existing status workflow.

The map is rotated by negative camera roll. `crop.center` is in world coordinates;
`width` and `height` are world distances in the rotated screen axes, and
`world_bounds` encloses that viewport in world coordinates. Boxes and rings use
label-canvas size × scale / 1000 with no rotation. The displayed box center is
`offset + shift.pop_center + shift.box_translate`; answers contain the offset
before those fixed shifts. Drag or use arrows (1 px, Shift 10 px), reset to the
read position, and set appearance, fade, and leader per city before Send.
Offsets are clamped strictly inside ±500 x ±300 px. Fade-off answers have a null
frame. Appearance is the 1.15 peak; fade detection includes an overshoot before
falling below 1. Polling preserves drafts and skips redraws while an input or
box is focused, during a drag, or when server data is unchanged.

## Journal
Read finished work before building: open `http://127.0.0.1:1745/journal` (also linked from Frames).
Storage is separate: `~/edit-projects/davinvi-resolve/naseem-local/journal.json`; server override: `--journal PATH` or `FRAMES_JOURNAL`.
`GET /api/journal?q=TEXT` searches task/more/link; `&format=text` returns newest-first lines.
`POST /api/journal` adds `{who,project,task,link,more?}` (optional id/date); `{id,delete:true}` deletes.
CLI: `python3 frames/journal.py add --who claude --project workspace --task "Finished job" --link "path" [--more "notes"]`.
CLI: `python3 frames/journal.py list [--q TEXT] [--text]`; `FRAMES_PORT` selects the server.
MCP: call `journal_get(q?)` before starting work and `journal_add(who,project,task,link,more?)` when finished.

Tags: add `--tags a,b` (or `#words` in task/more); filter with `list --tag x`, API `?tag=x` (repeat for all), or MCP `journal_get(q?, tag?)` / `journal_add(..., tags?)`; `/api/journal/tags` lists counts.
Tags: lowercase; a broad tag plus a precise one next to it (`bridge` + `bridge_run`, `bridge` + `bridge_mcp`, `fusion` + `fusion_groups`), and `skill`/`tool` or a project like `gulf_trains`. Edit an entry by POSTing it with its `id` and `"update": true`.

The shared `/header.js` header identifies the video (`video` in the data JSON, or its folder name).
The journal polls `/api/journal/version` every five seconds while visible and refreshes only on changes.
`/sounds` browses the indexed library, previews audio with byte ranges, edits the project's
`sfx_cues.json`, and suggests one cue per frame event. Select a cue before choosing **Add to cue**.
Library APIs: `GET /api/sfx?q=&category=&min=&max=`, `/api/sfx/audio?path=<relative>`,
`POST /api/sfx/reindex`, `GET/POST /api/sfx/cues` (single cue, `{"cues": [...]}`, or `{"suggest":true}`).
Cue deletes use `{"id":"...","delete":true}`. Suggestions preserve existing `cue.<frame id>` rows.

`POST /api/sfx/generate` accepts `prompt`, optional `seconds` (omit for auto), `influence` (0–1),
`takes` (1–4), and `loop`. It uses `kit/sfx_generate.py`, also runnable as a CLI:
`./.venv/bin/python kit/sfx_generate.py "short airy whoosh" --seconds 0.6 --takes 3`.
Set `ELEVENLABS_API_KEY` or put it in `~/.config/elevenlabs/.env`. Keys stay on the server.
Outputs go under `generated/<project>/` and are reindexed by the HTTP and MCP tools.
`FRAMES_SFX_LIB` overrides the library; `FRAMES_SFX_LOG` overrides the generation JSONL log;
`ELEVENLABS_API_URL` overrides the HTTP endpoint for offline tests. The default log is
`~/edit-projects/davinvi-resolve/naseem-local/sfx_generations.jsonl`.
