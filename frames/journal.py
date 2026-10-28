#!/usr/bin/env python3
"""Project journal client for the local frames server."""
import argparse
import json
import urllib.parse
import urllib.request

import frames


def get(q="", text=False, tag=None):
    frames.ensure(frames.port_default(), frames.data_default(), frames.open_default())
    return read(frames.port_default(), q, text, tag)


def read(port, q="", text=False, tag=None):
    tags = [tag] if isinstance(tag, str) else (tag or [])
    query = urllib.parse.urlencode({"q": q, "format": "text" if text else "json", "tag": tags}, doseq=True)
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/journal?{query}", timeout=3) as response:
        raw = response.read().decode("utf-8")
    return raw if text else json.loads(raw)


def add(who, project, task, link, more=None, port=None, tags=None):
    port = frames.port_default() if port is None else port
    frames.ensure(port, frames.data_default(), frames.open_default())
    entry = dict(who=who, project=project, task=task, link=link)
    if more is not None: entry["more"] = more
    if tags is not None: entry["tags"] = tags
    return frames.request(f"http://127.0.0.1:{port}/api/journal", entry)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=frames.port_default())
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("add")
    create.add_argument("--who", choices=("claude", "codex", "user"), required=True)
    for key in ("project", "task", "link"): create.add_argument("--" + key, required=True)
    create.add_argument("--more")
    create.add_argument("--tags", default="", help="Comma-separated tags")
    listing = sub.add_parser("list")
    listing.add_argument("--q", default="")
    listing.add_argument("--tag", action="append", default=[])
    listing.add_argument("--text", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "add":
        print(json.dumps(add(args.who, args.project, args.task, args.link, args.more, args.port, [t.strip() for t in args.tags.split(",") if t.strip()]), ensure_ascii=False))
    else:
        frames.ensure(args.port, frames.data_default(), frames.open_default())
        rows = read(args.port, args.q, args.text, args.tag)
        print(rows if args.text else json.dumps(rows, ensure_ascii=False), end="" if args.text else "\n")


if __name__ == "__main__": main()
