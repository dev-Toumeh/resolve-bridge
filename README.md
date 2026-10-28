# resolve-bridge

Tools for map animations in **DaVinci Resolve Studio** with Claude and Codex.

- `bridge/`: Studio-only direct Python client, Lua operations, `bridgecli.py` helpers, window screenshots and voice timing.
- `mcp/`: typed FastMCP tools; see [mcp/README.md](mcp/README.md).
- `frames/`: local frame lists, keyframe questions and project journal.
- `generators/` and `kit/`: route, label, train and camera generators.

Studio must be open with external scripting enabled. The client loads the Studio scripting API,
executes one `CLAUDE_BRIDGE_CALL` via `fusion:Execute`, and reads the JSON answer via
`fusion:GetData("ClaudeBridge.Response")`. No startup script or polling service is required.
The client sets `RESOLVE_SCRIPT_API` and `RESOLVE_SCRIPT_LIB` to the standard macOS Studio
paths and adds the API's `Modules` directory to Python's search path.

`still` exports a timeline frame from any page, verifies the seek and restores the playhead.
`stills` builds a labelled contact sheet. `snap(page="")` captures the Resolve window,
optionally opening a page and restoring the previous page afterward. `node_still(tool, frame,
item="main")` exports one 2D Fusion output through a temporary Saver in one undo block,
then removes the Saver. 3D output is refused. Images include JPEG previews up to 1600 pixels.

Render queue actions, markers and media import live in the **`davinci-resolve` MCP**.
This bridge retains media-pool inspection and Fusion operations.

Run offline checks with `./.venv/bin/python -m pytest -q`. Tests set `CLAUDE_BRIDGE_FAKE=1`
to prevent live Studio connections, and use fake Studio objects plus the real Lua dispatcher
under LuaJIT. Per-video data lives with the video's media; personal files go in `naseem-local/`.

Private repository.
