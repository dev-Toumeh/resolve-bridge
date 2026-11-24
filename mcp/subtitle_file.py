"""Strict SRT reader for frame-accurate Text+ overlays."""

import re
from pathlib import Path


TIMECODE = re.compile(r"^(\d{2}):(\d{2}):(\d{2}),(\d{3})$")


def _frame(value, fps):
    match = TIMECODE.fullmatch(value)
    if not match:
        raise ValueError(f"invalid SRT timecode: {value}")
    hours, minutes, seconds, millis = map(int, match.groups())
    if minutes >= 60 or seconds >= 60:
        raise ValueError(f"invalid SRT timecode: {value}")
    total_ms = ((hours * 60 + minutes) * 60 + seconds) * 1000 + millis
    return (total_ms * fps + 500) // 1000


def read_srt(path: str | Path, fps: int = 24) -> list[dict]:
    data = Path(path).read_text(encoding="utf-8-sig").strip()
    if not data:
        raise ValueError("SRT is empty")
    rows = []
    for expected, block in enumerate(re.split(r"\r?\n\s*\r?\n", data), 1):
        lines = block.splitlines()
        if len(lines) < 3 or lines[0].strip() != str(expected):
            raise ValueError(f"invalid SRT block {expected}")
        times = lines[1].split(" --> ")
        if len(times) != 2:
            raise ValueError(f"invalid SRT timing in block {expected}")
        start, end = (_frame(value, fps) for value in times)
        text = "\n".join(lines[2:]).strip()
        if not text or start >= end or (rows and start < rows[-1]["end"]):
            raise ValueError(f"invalid or overlapping SRT block {expected}")
        rows.append({"start": start, "end": end, "text": text})
    return rows
