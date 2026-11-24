#!/usr/bin/env python3
"""Arabic captions from A1 source transcriptions; no timeline auto-transcription.

Run with Resolve Studio open. --dry-run prints only the caption table (missing
source transcriptions are still generated). --import writes the SRT and reports
manual placement: the public AppendToTimeline API cannot target subtitle tracks.
"""
import argparse
from dataclasses import dataclass
import importlib
import os
from pathlib import Path
import re
import sys
import time

CONFIG = {
    "fixes": {"القويفات": "الغويفات"},
    "max_chars": 25,
    "pause_seconds": 0.4,
    "min_frames": 24,
    "tail_frames": 12,
    "output": Path.home() / "edit-projects/project2/shorts/gulf_trains_lines/captions/gulf_trains_ar.srt",
}


@dataclass(frozen=True)
class Word:
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Caption:
    start: int
    end: int
    text: str


def source_frames(tc, fps=24):
    """Convert non-drop-frame source timecode to integer frames."""
    parts = [int(v) for v in tc.split(":")]
    if len(parts) != 4:
        raise ValueError(f"Invalid timecode: {tc}")
    h, m, s, f = parts
    if h < 0 or not 0 <= m < 60 or not 0 <= s < 60 or not 0 <= f < fps:
        raise ValueError(f"Invalid timecode: {tc}")
    return ((h * 60 + m) * 60 + s) * fps + f


def fix_text(text, fixes=None):
    fixes = CONFIG["fixes"] if fixes is None else fixes
    # Match whole words, including when adjacent to Arabic punctuation.
    for old, new in fixes.items():
        text = re.sub(r"(?<!\w)" + re.escape(old) + r"(?!\w)", lambda _: new, text)
    return " ".join(text.split())


def timeline_words(transcription, item_start, left_offset, item_end, timeline_start, fps=24, fixes=None):
    """Retain words whose starts fall inside this edited source range."""
    shift = round(item_start - left_offset)
    result = []
    for segment in transcription.get("segments", []):
        for word in segment.get("words", []):
            text = fix_text(word["text"], fixes)
            if not text or text == "(... )" or text == "(...)":
                continue
            start = shift + source_frames(word["start"], fps)
            end = shift + source_frames(word["end"], fps)
            if item_start <= start < item_end:
                result.append(Word(start - timeline_start,
                                   min(end, round(item_end)) - timeline_start, text))
    return result


def build_captions(words, fps=24, max_chars=None):
    """Partition at word boundaries, favoring sentence ends and >0.4s pauses.

    Dynamic programming ensures consecutive caption starts are >=24 frames
    apart without overlaps or shifted word starts. Impossible constraints raise
    an error instead of silently dropping words or splitting them.
    """
    max_chars = CONFIG["max_chars"] if max_chars is None else max_chars
    words = sorted(words, key=lambda w: w.start)
    n = len(words)
    costs = [float("inf")] * (n + 1)
    choices = [None] * n
    costs[n] = 0
    for i in range(n - 1, -1, -1):
        line = ""
        for j in range(i, n):
            line = (line + " " + words[j].text).strip()
            if len(line) > max_chars:
                break
            if j + 1 < n and words[j + 1].start - words[i].start < CONFIG["min_frames"]:
                continue
            # The end of the text is no choice (every split has it): only inner breaks earn the reward.
            boundary = j + 1 < n and (
                        words[j + 1].start - words[j].end > CONFIG["pause_seconds"] * fps or
                        bool(re.search(r"[.!?؟؛…][\"'»)]*$", words[j].text)))
            # Prefer full lines, but reward a natural boundary over a few extra characters.
            cost = costs[j + 1] + 1 + ((max_chars - len(line)) / max_chars) ** 2
            if boundary:
                cost -= 2.0  # beats one extra caption (1) plus a short-line penalty (<1): pauses and sentence ends win
            if cost < costs[i]:
                costs[i], choices[i] = cost, j + 1
    if n and choices[0] is None:
        raise ValueError("Cannot meet 25-character / 24-frame limits without splitting or losing words")
    groups = []
    i = 0
    while i < n:
        end = choices[i]
        groups.append(words[i:end])
        i = end
    return [Caption(group[0].start,
                    groups[k + 1][0].start if k + 1 < len(groups) else
                    max(group[-1].end + CONFIG["tail_frames"], group[0].start + CONFIG["min_frames"]),
                    " ".join(w.text for w in group))
            for k, group in enumerate(groups)]


def srt_time(frame, fps=24):
    if frame < 0:
        raise ValueError("Negative caption time")
    ms = (frame * 1000 + fps // 2) // fps
    seconds, ms = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{ms:03}"


def srt_text(captions, fps=24):
    return "".join(f"{i}\n{srt_time(c.start, fps)} --> {srt_time(c.end, fps)}\n{c.text}\n\n"
                   for i, c in enumerate(captions, 1))


def connect():
    api = os.environ.setdefault("RESOLVE_SCRIPT_API", "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting")
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so")
    sys.path.insert(0, str(Path(api) / "Modules"))
    resolve = importlib.import_module("DaVinciResolveScript").scriptapp("Resolve")
    if not resolve:
        raise RuntimeError("Resolve Studio external scripting is unavailable")
    project = resolve.GetProjectManager().GetCurrentProject()
    if not project or not project.GetCurrentTimeline():
        raise RuntimeError("Open a project and timeline first")
    return project.GetCurrentTimeline()


def collect_words(timeline):
    rate = float(timeline.GetSetting("timelineFrameRate"))
    if rate != 24:
        raise ValueError(f"This script requires the specified 24 fps timeline, got {rate}")
    fps = int(rate)
    timeline_start = timeline.GetStartFrame()
    items = timeline.GetItemListInTrack("audio", 1) or []
    cache = {}
    words = []
    for item in items:
        media = item.GetMediaPoolItem()
        if media is None:
            raise RuntimeError(f"No source media for {item.GetName()}")
        key = media.GetMediaId()
        if key not in cache:
            transcript = media.GetTranscription() or {}
            if not transcript.get("segments"):
                print(f"Transcribing {item.GetName()}", file=sys.stderr, flush=True)
                if not media.TranscribeAudio():
                    raise RuntimeError(f"TranscribeAudio failed: {item.GetName()}")
                deadline = time.monotonic() + 1800
                while not transcript.get("segments"):
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"Transcription timeout: {item.GetName()}")
                    time.sleep(1)
                    transcript = media.GetTranscription() or {}
            if not any(s.get("words") for s in transcript["segments"]):
                raise ValueError(f"Transcription has no word timings: {item.GetName()}")
            cache[key] = transcript
        words.extend(timeline_words(cache[key], item.GetStart(), item.GetLeftOffset(),
                                    item.GetEnd(), timeline_start, fps))
    if not words:
        raise ValueError("No transcribed A1 words in the timeline")
    return words, fps


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--import", dest="import_srt", action="store_true")
    args = parser.parse_args(argv)
    timeline = connect()
    words, fps = collect_words(timeline)
    captions = build_captions(words, fps)
    if args.dry_run:
        for i, c in enumerate(captions, 1):
            print(f"{i:3}  {srt_time(c.start, fps)} --> {srt_time(c.end, fps)}  {c.text}")
        return 0
    output = CONFIG["output"]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(srt_text(captions, fps), encoding="utf-8")
    print(f"Wrote {len(captions)} captions: {output}")
    if args.import_srt:
        print("Manual import required: AppendToTimeline documents only video/audio targets; "
              "there is no public SRT-to-subtitle-track placement API. Drag the SRT onto "
              "a NEW subtitle track at the timeline start (01:00:00:00).")
        tracks = timeline.GetTrackCount("subtitle")
        count = sum(len(timeline.GetItemListInTrack("subtitle", i) or []) for i in range(1, tracks + 1))
        print(f"Subtitle tracks: {tracks}; timeline captions: {count}; SRT captions: {len(captions)}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
