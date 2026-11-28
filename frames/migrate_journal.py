#!/usr/bin/env python3
"""Preview a journal migration; --write backs up and atomically replaces PATH."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re
import shutil

from frames_server import normalize_project, write_data

# Every historical tag is explicit. Project names are dropped before mapping.
TAG_MAP = {
    '3d': 'fusion',
    'agent': 'skill',
    'alaska': None,
    'app': 'app',
    'app-simplify': 'app',
    'app_simplify': 'app',
    'arabic': 'subtitle',
    'arrows': 'map-element',
    'assets': 'fusion',
    'audio': 'sfx',
    'audit': 'skill',
    'bahrain': None,
    'bitrate': 'export',
    'blocked': None,
    'border': 'map-element',
    'borders': 'map-element',
    'bridge': 'bridge',
    'bridge_mcp': 'bridge',
    'bridge_paste': 'bridge',
    'bridge_python': 'bridge',
    'bridge_run': 'bridge',
    'bug': None,
    'camera': 'camera',
    'canva': 'map-element',
    'captions': 'subtitle',
    'chapter-3': None,
    'chart': 'map-element',
    'china-sv-usa': None,
    'cities': 'map-element',
    'cleanup': None,
    'close_up': 'app',
    'closeups': 'app',
    'codex': None,
    'colour': 'export',
    'compound': 'fusion',
    'counter': 'map-element',
    'country-stack': 'map-element',
    'crash': None,
    'data': 'data',
    'dead-end': None,
    'decompose': 'fusion',
    'diagnosis': None,
    'diagnostic': None,
    'diagram': 'map-element',
    'dotted-line': 'map-element',
    'drt': 'fusion',
    'east': None,
    'editable': 'fusion',
    'elevenlabs': 'sfx',
    'eu': None,
    'export': 'export',
    'fade': 'fusion',
    'failure': None,
    'ffmpeg': 'export',
    'flag': 'map-element',
    'flags': 'map-element',
    'folders': 'skill',
    'frames': 'bridge',
    'frames-page': 'bridge',
    'fusion': 'fusion',
    'fusion_groups': 'fusion',
    'gcc': None,
    'generator': 'app',
    'geometry': 'map-element',
    'git': 'skill',
    'glow': 'map-element',
    'golan': None,
    'gsa': None,
    'gulf_trains': None,
    'handles': 'fusion',
    'handoff': 'skill',
    'highlight': 'map-element',
    'history': 'skill',
    'icons': 'map-element',
    'image': 'fusion',
    'ivory-teal': 'fusion',
    'journal': 'bridge',
    'keyframes': 'fusion',
    'keys': 'fusion',
    'labels': 'map-element',
    'layout': 'fusion',
    'levels': 'sfx',
    'library': 'sfx',
    'loader': 'fusion',
    'locator3d': 'fusion',
    'map': 'map-element',
    'map-app': 'app',
    'map-element': 'map-element',
    'mapsnap': 'app',
    'markers': 'map-element',
    'mcp': 'bridge',
    'measure': 'data',
    'military': None,
    'moving-icon': 'map-element',
    'music': 'sfx',
    'native': 'fusion',
    'node-breakdowns': 'skill',
    'node-editor': 'fusion',
    'not-saved': None,
    'offline': None,
    'open-question': None,
    'optional-vectors': 'app',
    'osm': 'data',
    'outline': 'map-element',
    'pakistan': None,
    'pan': 'camera',
    'panels': 'bridge',
    'paper': 'skill',
    'paper-test': 'skill',
    'pending': None,
    'photocraft': 'thumbnail',
    'placement': 'fusion',
    'plan': 'skill',
    'png': 'fusion',
    'preference': 'skill',
    'push': 'camera',
    'python': 'bridge',
    'railway': 'map-element',
    'recovery': 'skill',
    'relink': 'bridge',
    'render': 'export',
    'research': 'data',
    'resolution': 'export',
    'resolve': 'bridge',
    'resolve_update': 'bridge',
    'retime': 'fusion',
    'screenshots': 'bridge',
    'session-audit': 'skill',
    'sfx': 'sfx',
    'skill': 'skill',
    'skills': None,
    'solved': None,
    'still': 'export',
    'studio': 'bridge',
    'style': 'fusion',
    'subtitle': 'subtitle',
    'subtitles': 'subtitle',
    'syria': None,
    'syria-railway': None,
    'tags': 'bridge',
    'telegram': 'skill',
    'template': 'fusion',
    'territories': 'map-element',
    'tested': None,
    'tests': None,
    'textplus': 'fusion',
    'thin': 'fusion',
    'thumbnail': 'thumbnail',
    'tiktok': 'export',
    'timeline': 'fusion',
    'timing': 'fusion',
    'title': 'fusion',
    'tool': None,
    'tools': None,
    'tracks': 'map-element',
    'train': 'map-element',
    'transcription': 'subtitle',
    'transitions': 'fusion',
    'transparency': 'fusion',
    'uncommitted': None,
    'usa': None,
    'voice': 'subtitle',
    'waves': 'sfx',
    'white-house': None,
    'write-on': 'fusion',
    'x': None,
    'youtube': 'export',
}

TAG_PRIORITY = ("map-element", "camera", "subtitle", "sfx", "export",
                "thumbnail", "data", "app", "bridge", "skill", "fusion")
STRUCTURED_MORE = re.compile(r"\s*DONE:\s*(.*?)\s*\|\s*OPEN:\s*(.*?)\s*\|\s*UNVERIFIED:\s*(.*?)\s*", re.DOTALL)


def project_slug(value):
    # The server's normalizer also applies aliases; use the same canonical names.
    return normalize_project(value)


def mapped_tag(tag, projects):
    if project_slug(tag) in projects:
        return None
    if tag not in TAG_MAP:
        raise ValueError(f"Unmapped tag {tag!r}; add it to TAG_MAP before migrating")
    return TAG_MAP[tag]


SECTION_TAGS = {'military': 'Military'}  # old tags that name a section


def migrate(rows):
    projects = {project_slug(row.get("project", "")) for row in rows}
    migrated = []
    for row in rows:
        result = dict(row)
        mapped = {mapped_tag(tag, projects) for tag in row.get("tags", [])}
        result["tags"] = [tag for tag in TAG_PRIORITY if tag in mapped][:2]
        result["project"] = normalize_project(row.get("project", ""))
        for tag in row.get("tags", []):
            if tag in SECTION_TAGS and not result.get("section"):
                result["section"] = SECTION_TAGS[tag]
        match = STRUCTURED_MORE.fullmatch(row.get("more", ""))
        if match:
            result.update(zip(("done", "open", "unverified"), (v.strip() for v in match.groups())))
            result.pop("more", None)
        migrated.append(result)
    return migrated


def report(rows, migrated):
    counts = Counter(tag for row in rows for tag in row.get("tags", []))
    after = Counter(tag for row in migrated for tag in row.get("tags", []))
    projects = {project_slug(row.get("project", "")) for row in rows}
    print("Old tag                  -> New tag          Count")
    print("-" * 56)
    for tag, count in sorted(counts.items()):
        target = mapped_tag(tag, projects)
        reason = "(project)" if project_slug(tag) in projects else ""
        print(f"{tag:<24} -> {target or '(drop)':<16} {count:>5} {reason}".rstrip())
    print("\nProject renames")
    renamed = Counter((a.get("project", ""), b["project"]) for a, b in zip(rows, migrated)
                      if a.get("project", "") != b["project"])
    for (old, new), count in sorted(renamed.items()):
        print(f"{old:<24} -> {new:<24} {count:>5}")
    print("\nTotals")
    print(f"Entries: {len(rows)} -> {len(migrated)}")
    print(f"Distinct tags: {len(counts)} -> {len(after)}")
    print(f"Tag assignments: {sum(counts.values())} -> {sum(after.values())}")
    print(f"Entries changed: {sum(a != b for a, b in zip(rows, migrated))}")
    print("New tag counts (after priority and max 2)")
    for tag in TAG_PRIORITY:
        print(f"  {tag:<16} {after[tag]:>5}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    path = args.path.expanduser()
    rows = json.loads(path.read_text(encoding="utf-8"))
    migrated = migrate(rows)
    report(rows, migrated)
    if args.write:
        backup = path.with_name(path.name + datetime.now().strftime(".bak-%Y%m%d-%H%M%S"))
        # Exclusive creation prevents a repeated run in the same second losing a backup.
        with backup.open("xb") as dest, path.open("rb") as source:
            shutil.copyfileobj(source, dest)
        write_data(path, migrated)
        print(f"Backup: {backup}")
        print(f"Wrote: {path}")
    else:
        print("Dry-run only; no files written.")


if __name__ == "__main__":
    main()
