# Resolve Bridge

**Edit DaVinci Resolve by asking for what you want.**

Resolve Bridge connects [Claude Code](https://claude.com/claude-code) or Codex to the project you have open in
DaVinci Resolve Studio (paid version; the normal free version doesn't support MCP). You write a request in plain
language. The assistant looks at your timeline, builds or changes the Fusion nodes, and checks the result, while you watch it happen in Resolve.

> "Add a title that says *Hello* to the Fusion composition on my timeline."

You don't need to write code to use it, and you can keep editing the result by hand: everything it makes is normal
Fusion nodes.

https://github.com/user-attachments/assets/c6f4f85e-45ad-4a0d-9c60-98752fe7efa8

## What you can ask for

| You want to | Try asking |
|---|---|
| Understand a project | "What is on this timeline, and which clips have Fusion compositions?" |
| Add something | "Add a title that fades in at frame 30." |
| Change an animation | "Make the zoom slower and end it at frame 120." |
| Find a problem | "The logo disappears halfway through. Find out why." |
| Clean up nodes | "Tidy the nodes for the lower third." |
| Check the picture | "Show me frames 0, 60 and 120 side by side." |
| Go back | "Undo that and restore the last snapshot." |

It also has tools for:

- **Animated maps:** routes, city labels, trains, counters and camera moves.
- **Arabic subtitles:** an SRT file made from Resolve's own transcription, or editable Text+ captions. Timelines must be 24 fps.
- **Sound effects:** search your own sound library, or generate new sounds with an ElevenLabs API key.

## What you need

- A **Mac**. Windows and Linux are not supported yet.
- **DaVinci Resolve Studio** (paid version; the normal free version doesn't support MCP).
- **Python 3.10 or newer**.
- **Claude Code** or **Codex**.

## Set it up

**1. Let other apps talk to Resolve.** In DaVinci Resolve, open **Preferences > System > General**, set
**External scripting using** to **Local**, and restart Resolve.

**2. Download and install the bridge.** Open Terminal and run:

```sh
git clone https://github.com/dev-Toumeh/resolve-bridge.git
cd resolve-bridge
python3 -m venv .venv
.venv/bin/pip install -r mcp/requirements.txt
```

**3. Connect your assistant.** Stay in the same folder.

For Claude Code:

```sh
claude mcp add resolve-bridge --scope user -- "$PWD/.venv/bin/python" "$PWD/mcp/server.py"
```

For Codex, add this to `~/.codex/config.toml`, with the full path to your folder:

```toml
[mcp_servers.resolve-bridge]
command = "/path/to/resolve-bridge/.venv/bin/python"
args = ["/path/to/resolve-bridge/mcp/server.py"]
```

**4. Check the connection.** Open a project in Resolve, start a new Claude Code or Codex session, and ask:

> "Is DaVinci Resolve connected? Which project is open?"

You should get the name of your project back.

## Your first edit

1. In Resolve, put a **Fusion Composition** on the timeline (Edit page > Effects > Fusion Composition).
2. Ask: *"In the Fusion composition on my timeline, add a title that says 'Resolve Bridge'."*
3. Open the Fusion page to see the new nodes. Press **Cmd+Z** there to undo the edit.

Try it on a test project or a copy first.

## Works well with

Resolve Bridge works on its own. Two companion projects add more to it:

| Project | What it adds |
|---|---|
| [Video Skills](https://github.com/dev-Toumeh/video-skills) | Step-by-step guides and templates your assistant can follow for maps, camera moves, titles, subtitles and sound. |
| [Map Generator](https://github.com/dev-Toumeh/map-davinci) | A local app that turns any country into satellite images, flags, borders and a Fusion scene ready to animate. |

To use all three, put them next to each other under these folder names, so the guides find the tools:

```text
workspace/
  resolve-bridge/   edits your open Resolve project
  skills/           tells the assistant how to do each job
  map-generator/    makes the maps
```

From inside `resolve-bridge`, run:

```sh
git clone https://github.com/dev-Toumeh/video-skills.git ../skills
git clone https://github.com/dev-Toumeh/map-davinci.git ../map-generator
```

Then follow the README in each folder to set it up.

## Keeping your work safe

- **Undo:** each edit to a composition is one undo step in Fusion.
- **Snapshots:** the bridge saves a copy of a composition before editing it, at most every 10 minutes. Ask to restore one at any time.
- **Project backups:** it also backs up projects in Resolve's default local library before edits, at most every 30 minutes.

These are a safety net, not a replacement for your own backups.

## Good to know

- Resolve has to be open, and only one assistant can use the bridge at a time.
- Some node layout tools need the Fusion page open on the composition being edited.
- Screenshots of the Resolve window need macOS **Screen Recording** permission.
- Rendering, markers and media import are not part of this bridge. A separate `davinci-resolve` MCP server covers those.

## If something doesn't work

| Problem | Try this |
|---|---|
| "Resolve Studio is not running" | Open Resolve Studio and a project, then check step 1. |
| "bridge busy" | Another session is using the bridge. Wait for it, or close it. |
| The assistant can't find the bridge | Start a new session. In Claude Code, `/mcp` shows whether it is connected. |
| It stopped working after you moved the folder | Delete the `.venv` folder and run `claude mcp remove resolve-bridge --scope user` (for Codex, update the paths in `config.toml`). Then do steps 2 and 3 again from the new place, without the `git clone` line. |

## Help and ideas

Found a bug, or want to help bring this to Windows or Linux?
[Open an issue](https://github.com/dev-Toumeh/resolve-bridge/issues).

## For developers

| Folder | What is inside |
|---|---|
| `bridge/` | Python client and the Lua code that runs inside Resolve |
| `mcp/` | The server Claude Code and Codex connect to ([tool guide](mcp/README.md)) |
| `kit/`, `generators/` | Map animation builders ([kit guide](kit/README.md)) |
| `frames/` | Local page for frame lists, and the project journal ([guide](frames/README.md)) |

Each request sends one Lua operation into Resolve through `fusion:Execute` and reads the JSON answer back through
`fusion:GetData`. No script has to be started inside Resolve.

List the tools with `.venv/bin/python mcp/server.py --list-tools`. Run the tests with
`.venv/bin/python -m pytest -q`; they need LuaJIT, but not Resolve.
