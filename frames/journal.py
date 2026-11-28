#!/usr/bin/env python3
"""Project journal client for the local frames server."""
import argparse
import json
import urllib.error
import urllib.parse
import urllib.request

import frames


RECENT = 8   # default number of entries an agent gets back


def get(q="", text=False, tag=None, project="", limit=None):
    """Newest first. limit=None -> all rows (old behaviour); limit=N -> N newest + a line saying how many are older;
    limit=0 -> all rows (ask for this only when the history is really needed)."""
    frames.ensure(frames.port_default(), frames.data_default(), frames.open_default())
    if limit is None: return read(frames.port_default(), q, text, tag, project)
    rows = read(frames.port_default(), q, False, tag, project)
    return limited(rows, limit, text, q=q, tag=tag, project=project)


def limited(rows, limit, text=True, q="", tag=None, project=""):
    total = len(rows)
    shown = rows if limit <= 0 else rows[:limit]
    if not text: return shown
    out = frames.frames_server.journal_text(shown)
    if len(shown) < total:
        where = " ".join(x for x in (f"project={project}" if project else "", f"q={q}" if q else "", f"tag={tag}" if tag else "") if x) or "all projects"
        out += f"({len(shown)} newest of {total} for {where}; older: q=<word> to search, or limit=0 for all)\n"
    return out


def read(port, q="", text=False, tag=None, project=""):
    tags = [tag] if isinstance(tag, str) else (tag or [])
    query = urllib.parse.urlencode({"q": q, "format": "text" if text else "json", "tag": tags, "project": project}, doseq=True)
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/journal?{query}", timeout=3) as response:
        raw = response.read().decode("utf-8")
    return raw if text else json.loads(raw)


def add(who, project, task, link, more=None, port=None, tags=None, section="", done="", open="", unverified=""):
    port = frames.port_default() if port is None else port
    entry = dict(who=who, project=project, task=task, link=link, section=section, done=done, open=open, unverified=unverified)
    if more is not None: entry["more"] = more
    if tags is not None: entry["tags"] = tags
    # Validate locally too: an older running server may only return bare HTTP 400.
    frames.frames_server.journal_entry(entry)
    frames.ensure(port, frames.data_default(), frames.open_default())
    try:
        return frames.request(f"http://127.0.0.1:{port}/api/journal", entry)
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("error")
        except (ValueError, UnicodeError):
            detail = None
        raise ValueError(detail or f"journal: HTTP {exc.code} {exc.reason}") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=frames.port_default())
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("add")
    create.add_argument("--who", choices=("claude", "codex", "user"), required=True)
    for key in ("project", "task", "link"): create.add_argument("--" + key, required=True)
    create.add_argument("--more")
    for key in ("section", "done", "open", "unverified"): create.add_argument("--" + key, default="")
    create.add_argument("--tags", default="", help="At most 2 comma-separated journal tags")
    listing = sub.add_parser("list")
    listing.add_argument("--q", default="")
    listing.add_argument("--project", default="")
    listing.add_argument("--tag", action="append", default=[])
    listing.add_argument("--text", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "add":
        print(json.dumps(add(args.who, args.project, args.task, args.link, args.more, args.port, [t.strip() for t in args.tags.split(",") if t.strip()], section=args.section, done=args.done, open=args.open, unverified=args.unverified), ensure_ascii=False))
    else:
        frames.ensure(args.port, frames.data_default(), frames.open_default())
        rows = read(args.port, args.q, args.text, args.tag, args.project)
        print(rows if args.text else json.dumps(rows, ensure_ascii=False), end="" if args.text else "\n")


if __name__ == "__main__": main()
