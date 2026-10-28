#!/bin/bash
# SessionStart hook: the newest project-journal lines, so an agent sees what already exists.
# Reads the frames server; falls back to the journal file when the server is down.
echo "PROJECT JOURNAL (newest 30). Before building anything new, search it: curl -s 'http://127.0.0.1:1745/api/journal?q=WORD&format=text' (or MCP journal_get). Add a line when you finish a job (MCP journal_add / frames/journal.py add)."
out=$(curl -s --max-time 2 'http://127.0.0.1:1745/api/journal?format=text')
if [ -n "$out" ] && [ "${out#\{}" = "$out" ]; then
  printf '%s\n' "$out" | head -30
else
  python3 - <<'PY'
import json, pathlib
p = pathlib.Path.home() / "edit-projects/davinvi-resolve/naseem-local/journal.json"
data = json.loads(p.read_text()) if p.exists() else []
items = data.get("entries", data) if isinstance(data, dict) else data
for e in sorted(items, key=lambda e: e.get("date", ""), reverse=True)[:30]:
    print(f"{e.get('date')} {e.get('who')}: {e.get('task')} -> {e.get('link')}")
PY
fi
