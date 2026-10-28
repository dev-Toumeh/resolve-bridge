# Resolve bridge MCP server

This FastMCP stdio server exposes the Lua mailbox bridge to Claude Code and Codex. It wraps the existing `bridge/claude_bridge_client.py` and `bridge/bridgecli.py`; Resolve must already be running the existing `claude_bridge.lua` script for live calls.

Install the runtime and test dependencies from the repository root:

```sh
.venv/bin/pip install -r mcp/requirements.txt
```

Run offline tests with `.venv/bin/python -m pytest mcp/tests -q`. Inspect the registered tool names and arguments with `.venv/bin/python mcp/server.py --list-tools`.

Tools cover bridge status, project and timeline inspection, marker/media edits, Fusion inspection and edits, still export/contact sheets, render queue actions, and the local frames page. `frames_ask(title, fields)` posts a nonblocking keyframe question; `frames_get(section)` reads frames and open requests. `sample` and `links` use the existing `bridgecli` Lua builders. `fusion_run.run` accepts Lua function code or a path to a Lua file; `fusion_paste.settings` accepts .setting text or a path. Exported stills are moved into `bridge/snaps/`; contact sheets are written to the requested `sheet` path.

`fusion_run` merges its optional `args` into `ctx.args` and runs as one undo step. `fusion_paste` also runs as one undo step; reconnect links to tools outside the pasted group with `fusion_run`. `set_keys` accepts `{frame: {value, LH: [frame,value], RH: [frame,value]}}`, with absolute handles converted for Resolve. `sample` returns a largest-jump check. Results from `fusion_export`, `fusion_tools`, `links`, and `sample` are capped near 20,000 characters; a capped reply reports the omitted count and asks the caller to narrow the request.

Edits use the client's normal `Project.db` backup policy and edit-operation set. A process lock serializes mailbox access. `render_start` requires `confirm=true`, and `render_add` requires `settings.TargetDir`. Read-value safety remains enforced by the Lua bridge, which only reads Number, Point, Text, and FuID inputs.

The bridge client supports these test/deployment overrides, without changing its defaults:

- `CLAUDE_BRIDGE_PREFS`: Fusion.prefs path
- `CLAUDE_BRIDGE_MAILBOX`: bridge mailbox directory
- `CLAUDE_BRIDGE_PROJECTS`: Resolve projects directory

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
