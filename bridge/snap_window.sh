#!/bin/bash
# Screenshot of the DaVinci Resolve window only (not the whole screen), even when it is
# behind other windows (not when minimized). Needs Screen Recording permission for the
# terminal app (iTerm2). Usage: snap_window.sh [out.png]  (default: snaps/<time>.png)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-"$here/snaps/$(date +%Y%m%d-%H%M%S).png"}
mkdir -p "$(dirname "$out")"
id=$("$here/tools/resolve_window") || { echo "Resolve window not found (is Resolve open?)" >&2; exit 1; }
screencapture -x -o -l "$id" "$out"
echo "$out"
