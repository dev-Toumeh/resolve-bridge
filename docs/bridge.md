# Resolve Studio bridge

See [the MCP guide](../mcp/README.md) for the Studio-only direct transport and tool reference.
The Python client sends one Lua operation through `fusion:Execute` and reads its in-memory
answer through `fusion:GetData`. No script startup or preferences transport is needed.

`still` and `stills` export timeline images without changing the page. `snap` captures the
Resolve window and restores an optional page switch. `node_still` renders one 2D Fusion
output using a temporary Saver, removes it in one undo block, and returns image dimensions.
Render queue, markers and media import are provided by the `davinci-resolve` MCP.

`bridgecli.py` provides `read`, `sample`, `links`, and `stills --sheet` helpers.
Fusion edits use one undo step and the client backs up `Project.db` before edits.

## Voice timing

`tools/voice_timing.py audio.mp3 clips.json` transcribes Arabic using
whisper.cpp's multilingual small model at `~/tools/whisper/models/ggml-small.bin`.
The JSON input is the audio track's clip list (`start`, `end`, `sourceStart`,
`sourceEnd`, all in frames). It writes word timing JSON and CSV in timeline
frames at 24 fps; use `--json`, `--csv`, or `--model` to choose paths.
