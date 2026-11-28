# Resolve Studio bridge

See [the MCP guide](../mcp/README.md) for the Studio-only direct transport and tool reference.
The Python client sends one Lua operation through `fusion:Execute` and reads its in-memory
answer through `fusion:GetData`. No script startup or preferences transport is needed.

`still` uses Resolve's native `ExportCurrentFrameAsStill` to export timeline images. When Resolve
is on Fusion or Deliver, the client switches to Color for the export and returns to the original
page. `stills` builds a labelled contact sheet. `snap` captures the Resolve window and restores an
optional page switch. The client opens a new Resolve connection for each request. `node_still` was
removed on 2026-10-29 because its temporary Saver renders preceded a Resolve crash on quit; use
`snap` or `still`.
Render queue, markers and media import are provided by the `davinci-resolve` MCP.

`bridgecli.py` provides `read`, `sample`, `links`, and `stills --sheet` helpers.
Fusion edits use one undo step and the client backs up `Project.db` before edits.

## Voice timing

`tools/voice_timing.py audio.mp3 clips.json` transcribes Arabic using
whisper.cpp's multilingual small model at `~/tools/whisper/models/ggml-small.bin`.
The JSON input is the audio track's clip list (`start`, `end`, `sourceStart`,
`sourceEnd`, all in frames). It writes word timing JSON and CSV in timeline
frames at 24 fps; use `--json`, `--csv`, or `--model` to choose paths.
