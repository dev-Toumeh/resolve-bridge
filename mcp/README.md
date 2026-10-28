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

- `still(frame, item, name)` exports the timeline image on any page, verifies the seek,
  restores the playhead, and returns a PNG path and JPEG preview.
- `stills(frames, item="main", sheet="")` exports frames and a labelled contact sheet.
- `snap(page="")` captures the Resolve window using `bridge/snap_window.sh`. An optional
  page is opened through the API; the previous page is restored even if capture fails.
  Returns `{path, preview}`. macOS Screen Recording permission is needed.
- `node_still(tool, frame, item="main")` renders one 2D Fusion output to PNG through a
  temporary Saver, deletes it inside one undo block, and returns `{path, preview, width, height}`.
  It preserves the page and comp time. 3D output returns `3D output: not supported yet`.
  If Resolve rejects `comp:Render`, the error is returned without trying another render route.

Images live in `bridge/snaps/`; JPEG previews have a maximum dimension of 1600 pixels.
Contact sheets use the requested `sheet` path. `bridge_status` reports `{running, product, version}`.

`fusion_run.run` accepts Lua function code or a Lua file path; its optional `args` are merged
into `ctx.args`. `fusion_paste.settings` accepts settings text or a file path. Both use one
undo block. `set_keys` accepts absolute handles, and `sample` returns a jump check.
`read_values` reads only Number, Point, Text and FuID inputs. Large inspection replies are
capped near 20,000 characters. A process lock serializes direct requests and screenshots.
Fusion edits retain the client's 30-minute database backup policy.
`CLAUDE_BRIDGE_PROJECTS` can override Studio's project-library directory.

## Register after review

Claude Code:

```sh
claude mcp add resolve-bridge --scope user -- ~/Projects/resolve-bridge/.venv/bin/python ~/Projects/resolve-bridge/mcp/server.py
```

Codex, add to `~/.codex/config.toml`:

```toml
[mcp_servers.resolve-bridge]
command = "/Users/naseemtoumeh/Projects/resolve-bridge/.venv/bin/python"
args = ["/Users/naseemtoumeh/Projects/resolve-bridge/mcp/server.py"]
```
