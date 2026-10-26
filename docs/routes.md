# Codex bridge: Claude hands jobs to Codex

Claude Code (or anyone) can give a self-contained job to Codex, to spend
Codex's budget instead of Claude's on heavy generation work (images, data,
scripts). It is just the Codex CLI run non-interactively:

    ./ask_codex.sh <task.md> [extra `codex exec` options]

- Codex works in the project workspace, may also write in
  `~/edit-projects/project2/shorts`, has network on, sandbox `workspace-write`.
- Each run is kept in `tasks/<time>-<name>/`: `task.md` (what was asked),
  `answer.md` (Codex's final message), `log.txt` (everything it printed).
- Shared inputs go in `inputs/`, Codex's outputs in `out/` (and final media
  in the shorts folder).

Writing a task: say what to make, where to save it, the exact numbers it
must match (frames, sizes, coordinates), what not to touch (Resolve and
`~/Library` stay Claude's, through `bridge/`), and what to report.
Claude then checks the result and does the Resolve part.

Example: `east_track_task.md` (the Saudi East railway PNG for gulf_trains).
