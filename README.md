# resolve-bridge

Tools for building map animations in **free DaVinci Resolve 21 (App Store, Lua only)** with Claude.

- `bridge/`: the Lua mailbox bridge that runs inside Resolve (Workspace ▸ Scripts ▸ claude_bridge),
  its Python client, `bridgecli.py` helper commands (read, sample, links, stills --sheet), offline
  tests (`luajit bridge_test.lua claude_bridge.lua`), window snapshots, voice-over word timing.
- `mcp/`: FastMCP stdio server exposing the bridge operations as typed tools; see [mcp/README.md](mcp/README.md).
- `frames/`: local keyframe questions and editable per-video frame list; see [frames/README.md](frames/README.md).
- `generators/`: route cleanup and the generators for stroked tracks, city labels, trains and camera moves.
- `kit/`: one config per video drives all generators (`kit/build.py <config> <outdir>`).
- `docs/`: notes.

Per-video data (route paths, configs, generated .setting files) lives with the video's media, e.g.
`~/edit-projects/project2/shorts/gulf_trains_lines/kit/`. Map packages come from the davinvi-resolve map app.

Private repository.
