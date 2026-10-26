#!/usr/bin/env python3
"""Reports Resolve crashes since the last check, from Resolve's own logs.

  python3 crash_check.py          # new crashes since the last run
  python3 crash_check.py --all    # every crash still in the logs

Resolve writes a [CRASH DUMP] block into ResolveDebug*.txt (archived as
ResolveDebug_C<n>.txt after a crash). For each one it prints the time and the
first frames of the crashing stack that name Fusion, Lua or Qt code, so a crash
can be tied to (or ruled out from) the bridge. The last time seen is kept in
.crash_seen next to this file.
"""
import re
import sys
from datetime import datetime
from pathlib import Path

LOGS = Path.home() / "Library/Containers/com.blackmagic-design.DaVinciResolveLite/Data/Library/Application Support/logs"
SEEN = Path(__file__).resolve().parent / ".crash_seen"
# Stack frames worth showing: where the crash happened, not the signal handler.
TELLING = re.compile(r"fusion|lua|Qt5|AppKit", re.I)


def crashes():
    for log in sorted(LOGS.glob("**/ResolveDebug*.txt")):
        text = log.read_text(errors="replace")
        for block in text.split("==========[CRASH DUMP]==========")[1:]:
            when = re.search(r"#TIME \w+ (\w+ +\d+ [\d:]+ \d+)", block)
            if not when:
                continue
            at = datetime.strptime(re.sub(" +", " ", when.group(1)), "%b %d %H:%M:%S %Y")
            signal = re.search(r"Signal Number = (\d+)", block)
            frames = [re.sub(r"^0x[0-9a-f]+ |\s+(?=\s)", "", l.split(None, 2)[2]).strip()[:110]
                      for l in block.splitlines() if re.match(r"\d+ ", l) and TELLING.search(l)]
            yield at, signal.group(1) if signal else "?", frames[:4], log.name


def main(argv):
    since = datetime.min
    if "--all" not in argv and SEEN.exists():
        since = datetime.fromisoformat(SEEN.read_text().strip())
    found = sorted({(at, sig, tuple(fr), name) for at, sig, fr, name in crashes() if at > since})
    for at, sig, frames, name in found:
        print(f"{at:%Y-%m-%d %H:%M:%S}  signal {sig}  ({name})")
        for f in frames:
            print("    " + f)
    if not found:
        print("no new Resolve crashes" if since > datetime.min else "no Resolve crashes in the logs")
    newest = max([at for at, *_ in found] + ([since] if since > datetime.min else []), default=None)
    if newest:
        SEEN.write_text(newest.isoformat())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
