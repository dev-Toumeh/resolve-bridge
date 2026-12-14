#!/usr/bin/env python3
"""Transcribe Arabic voice-over and map Whisper token word times to timeline frames."""
import argparse
import csv
import json
import re
import subprocess
import tempfile
from pathlib import Path

MODEL = Path.home() / "tools/whisper/models/ggml-small.bin"


def parse_time(value):
    if isinstance(value, (int, float)):
        return float(value)
    h, m, s = value.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s.replace(",", "."))


def words_from_json(data):
    """Join timestamped Whisper tokens into words, preserving each word's span."""
    out = []
    for seg in data.get("transcription", data.get("segments", [])):
        toks = seg.get("tokens") or []
        if not toks:
            text = seg.get("text", "").strip()
            stamp = seg.get("timestamps", {})
            if text and stamp.get("from") is not None and stamp.get("to") is not None:
                out.extend({"word": w, "start": parse_time(stamp["from"]), "end": parse_time(stamp["to"])}
                           for w in text.split())
            continue
        current = ""
        start = end = None
        for t in toks:
            token = re.sub(r"\[_[^]]+\]", "", t.get("text", ""))
            if not token.strip():
                continue
            ts = t.get("timestamps", {})
            st = parse_time(ts["from"]) if ts.get("from") is not None else parse_time(seg["timestamps"]["from"])
            en = parse_time(ts["to"]) if ts.get("to") is not None else parse_time(seg["timestamps"]["to"])
            # Whisper token strings commonly begin with a space for a new word.
            if current and (token[0].isspace() or token.startswith("▁")):
                out.append({"word": current.strip(), "start": start, "end": end})
                current = ""
            if not current:
                start = st
            current += token.replace("▁", " ")
            end = en
        if current:
            out.append({"word": current.strip(), "start": start, "end": end})
    return [w for w in out if w["word"]]


def matching_clips(clips, audio):
    """Require source-path identity; a basename alone can select unrelated takes."""
    source = Path(audio).expanduser().resolve()
    return [clip for clip in clips if clip.get("file") and
            Path(clip["file"]).expanduser().resolve() == source]


def map_words(words, clips, audio, fps):
    """fps = the timeline's frame rate (clip source frames are counted at that rate)."""
    clips = matching_clips(clips, audio)
    mapped = []
    for word in words:
        for clip in clips:
            ss, se = clip["sourceStart"] / fps, clip["sourceEnd"] / fps
            lo, hi = max(word["start"], ss), min(word["end"], se)
            if hi < lo or (hi == lo and word["end"] != word["start"]):
                continue
            source_duration = clip["sourceEnd"] - clip["sourceStart"]
            timeline_duration = clip["end"] - clip["start"]
            if source_duration <= 0:
                continue
            scale = timeline_duration / source_duration
            start_frame = clip["start"] + round((lo * fps - clip["sourceStart"]) * scale)
            end_frame = clip["start"] + round((hi * fps - clip["sourceStart"]) * scale)
            mapped.append({"word": word["word"], "start_frame": int(start_frame), "end_frame": int(end_frame)})
    return mapped


def transcribe(audio, model=MODEL, binary="whisper-cli"):
    with tempfile.TemporaryDirectory(prefix="voice-timing-") as td:
        prefix = Path(td) / "transcript"
        subprocess.run([binary, "-ng", "-m", str(model), "-f", str(audio), "-l", "ar", "-ojf", "-of", str(prefix), "-ml", "1", "-sow"], check=True)
        data = json.loads(prefix.with_suffix(".json").read_text(encoding="utf-8"))
    return words_from_json(data)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("audio", type=Path)
    p.add_argument("clips", type=Path, help="JSON list of timeline clip objects")
    p.add_argument("--fps", type=float, required=True, help="timeline frame rate, from the bridge info op (e.g. 24, 60)")
    p.add_argument("--out", type=Path, help="Output folder (default: audio file folder)")
    p.add_argument("--json", type=Path)
    p.add_argument("--csv", type=Path)
    p.add_argument("--model", type=Path, default=MODEL)
    p.add_argument("--whisper", default="whisper-cli")
    a = p.parse_args()
    out = (a.out or a.audio.expanduser().resolve().parent).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    a.json = a.json or out / "voice_timing.json"
    a.csv = a.csv or out / "voice_timing.csv"
    clips = json.loads(a.clips.read_text(encoding="utf-8"))
    clips = matching_clips(clips, a.audio)
    if not clips:
        p.error("no clips have a source file matching the audio path (clips JSON needs the file field)")
    result = map_words(transcribe(a.audio, a.model, a.whisper), clips, a.audio, a.fps)
    a.json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with a.csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["word", "start_frame", "end_frame"]); w.writeheader(); w.writerows(result)
    for row in result[:25]:
        print(f'{row["word"]}\t{row["start_frame"]}\t{row["end_frame"]}')


if __name__ == "__main__":
    main()
