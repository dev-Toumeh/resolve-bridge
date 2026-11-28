#!/usr/bin/env python3
"""Local HTTP server for video frame notes and questions."""
import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import math
import mimetypes
import sfx
from sfx_generate import generate
import re
from pathlib import Path
import subprocess
import tempfile
import threading
from urllib.parse import urlparse, parse_qs
import uuid

ROOT = Path(__file__).resolve().parent
DEFAULT_DATA = Path.home() / "edit-projects/shorts/gulf_trains_lines/kit/frames.json"
DEFAULT_JOURNAL = Path.home() / "edit-projects/map-generator/naseem-local/journal.json"
LABELS_DIR = DEFAULT_DATA.parent / "labels"
lock = threading.Lock()


def now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def read_data(path):
    if not path.exists():
        return {"video": "gulf_trains", "frames": [], "requests": []}
    return json.loads(path.read_text(encoding="utf-8"))


def write_data(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


JOURNAL_TAGS = {
    "fusion": "Fusion comps, nodes, templates, keyframes",
    "camera": "Camera moves",
    "map-element": "Flags, outlines, labels, icons, tracks, highlights, counters, routes on the map",
    "subtitle": "Subtitles, captions, transcription",
    "sfx": "Sound effects, audio",
    "export": "Render, export, delivery",
    "app": "Map-generator app, packages, plates",
    "bridge": "Resolve-bridge, MCP, frames page, its tools",
    "skill": "Skills, memory, docs, workflow",
    "data": "Data fetching, CSV, geocoding, research",
    "thumbnail": "Thumbnails, PhotoCraft",
}
PROJECT_ALIASES = {
    "gulf-trains": "gulf-trains", "china-sv-usa": "china-sv-usa", "money": "china-sv-usa",
    "edit-projects": "workspace", "skills": "workspace", "edit-projects-skills": "workspace",
    "tools": "workspace", "map-app": "map-generator", "davinvi-resolve": "davinci-resolve",
}


def normalize_project(project):
    slug = re.sub(r"[^\w-]+|_+", "-", project.strip().lower()).strip("-")
    slug = re.sub(r"-+", "-", slug)
    return PROJECT_ALIASES.get(slug, slug)


def journal_default():
    return Path(os.getenv("FRAMES_JOURNAL", str(DEFAULT_JOURNAL))).expanduser()


def journal_tags(tags):
    if not isinstance(tags, list): raise ValueError("tags must be a list of words")
    result = []
    for tag in tags:
        if not isinstance(tag, str): raise ValueError("tags must be words")
        tag = tag.strip().lstrip("#").lower()
        if not re.fullmatch(r"[\w]+(?:-[\w]+)*", tag): raise ValueError("tags must be words")
        if tag not in result: result.append(tag)
    return result


def journal_rows(path, q="", tags=None, project=""):
    rows = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    rows = [dict(row, tags=journal_tags(row.get("tags", []))) for row in rows]
    q = q.casefold()
    project = normalize_project(project)
    required = set(journal_tags(tags or []))
    return sorted((row for row in reversed(rows) if required.issubset(row["tags"]) and
                   (not project or normalize_project(row.get("project", "")) == project) and (not q or
                   any(q in row.get(key, "").casefold() for key in ("task", "link", "section", "done", "open", "unverified", "more")))),
                  key=lambda row: row["date"], reverse=True)


def journal_text(rows):
    lines = []
    for r in rows:
        project = r.get("project", "") + (" / " + r["section"] if r.get("section") else "")
        tags = "  " + " ".join("#" + tag for tag in r["tags"]) if r.get("tags") else ""
        lines.append(f"{r['date']} {r['who']} {project}: {r['task']} -> {r['link']}{tags}")
        for key in ("open", "unverified"):
            if r.get(key): lines.append(f"  {key}: {r[key]}")
        if r.get("more") and not any(r.get(key) for key in ("done", "open", "unverified")):
            more = " ".join(r["more"].split())[:160]
            lines.append(f"  more: {more}")
    return "\n".join(lines) + ("\n" if lines else "")


def journal_entry(obj):
    if not isinstance(obj, dict): raise ValueError("entry must be an object")
    row = {}
    for key in ("who", "project", "task", "link"):
        value = obj.get(key)
        if not isinstance(value, str) or not value.strip() or any(c in value for c in "\r\n"):
            raise ValueError(f"{key} must be nonempty, single-line text")
        row[key] = value
    if row["who"] not in ("claude", "codex", "user"): raise ValueError("invalid who")
    if len(row["task"]) > 120: raise ValueError(f"task: {len(row['task'])} > 120 characters")
    row["project"] = normalize_project(row["project"])
    if not row["project"]: raise ValueError("project must contain a slug")
    row["date"] = obj.get("date", now()[:10])
    if not isinstance(row["date"], str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["date"]):
        raise ValueError("date must be YYYY-MM-DD")
    datetime.strptime(row["date"], "%Y-%m-%d")
    row["id"] = obj.get("id", uuid.uuid4().hex[:12])
    if not isinstance(row["id"], str) or not row["id"].strip(): raise ValueError("invalid id")
    if "more" in obj:
        if not isinstance(obj["more"], str): raise ValueError("more must be text")
        if len(obj["more"]) > 1000: raise ValueError(f"more: {len(obj['more'])} > 1000 characters")
        row["more"] = obj["more"]
    for key, limit in (("section", 40), ("done", 400), ("open", 400), ("unverified", 400)):
        if key in obj:
            value = obj[key]
            if not isinstance(value, str) or any(c in value for c in "\r\n"):
                raise ValueError(f"{key} must be single-line text")
            if len(value) > limit: raise ValueError(f"{key}: {len(value)} > {limit} characters")
            row[key] = value
    allowed = ", ".join(JOURNAL_TAGS)
    tags = obj.get("tags", [])
    if not isinstance(tags, list) or len(tags) > 2:
        raise ValueError(f"tags must be a list of at most 2 from: {allowed}")
    try:
        row["tags"] = journal_tags(tags)
    except ValueError as error:
        raise ValueError(f"tags must be from: {allowed}") from error
    if any(tag not in JOURNAL_TAGS for tag in row["tags"]):
        raise ValueError(f"tags must be from: {allowed}")
    return row


def notify(title, count, kind="frames"):
    message = f"{count} {kind}: {title}"
    heading = "Claude needs label positions" if kind == "labels" else "Claude needs frames"
    try:
        subprocess.run(["osascript", "-e", f'display notification {json.dumps(message)} with title {json.dumps(heading)} sound name "Glass"'], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def app(data_path, open_browser=False, port=1745, journal_path=None):
    journal_path = Path(journal_path).expanduser() if journal_path is not None else journal_default()
    cue_path = Path(data_path).parent / "sfx_cues.json"
    version_cache = [None, 0]
    class Handler(BaseHTTPRequestHandler):
        def send_json(self, value, status=200):
            raw = json.dumps(value, ensure_ascii=False).encode()
            self.send_response(status); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

        def body(self):
            return json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")

        def do_GET(self):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query, keep_blank_values=True)
            if parsed.path in ("/sounds", "/header.js"):
                filename = "sounds.html" if parsed.path == "/sounds" else "header.js"
                raw = (ROOT / filename).read_bytes()
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8" if filename.endswith("html") else "text/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw); return
            if parsed.path == "/api/project":
                self.send_json({"video": read_data(data_path).get("video") or Path(data_path).parent.name}); return
            if parsed.path == "/api/journal/version":
                with lock:
                    version = journal_path.stat().st_mtime_ns if journal_path.exists() else 0
                    if version_cache[0] != version:
                        version_cache[:] = [version, len(journal_rows(journal_path))]
                    self.send_json({"version": version, "count": version_cache[1]})
                return
            if parsed.path.startswith("/api/sfx"):
                try:
                    if parsed.path == "/api/sfx":
                        rows = sfx.search(query.get("q", [""])[0], query.get("category", [None])[0], query.get("min", [0])[0], query.get("max", [0])[0])
                        counts = {}
                        for row in sfx.index(): counts[row['category']] = counts.get(row['category'], 0) + 1
                        self.send_json({"sounds": [dict(e, absolute_path=str(sfx.audio_path(e["path"]))) for e in rows], "categories": counts}); return
                    if parsed.path == "/api/sfx/cues":
                        with lock: self.send_json(sfx.cues(cue_path))
                        return
                    if parsed.path == "/api/sfx/audio":
                        path = sfx.audio_path(query.get("path", [""])[0])
                        if not path.is_file(): self.send_json({"error": "Sound not found"}, 404); return
                        size = path.stat().st_size
                        start, end, status = 0, size - 1, 200
                        requested = self.headers.get("Range")
                        if requested:
                            match = re.fullmatch(r"bytes=(\d*)-(\d*)", requested)
                            if not match or not any(match.groups()):
                                self.send_json({"error": "Invalid range"}, 416); return
                            a, b = match.groups()
                            start = int(a) if a else max(0, size - int(b))
                            end = min(int(b), size - 1) if a and b else size - 1
                            if start > end or start >= size:
                                self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.end_headers(); return
                            status = 206
                        self.send_response(status)
                        self.send_header("Content-Type", mimetypes.guess_type(str(path))[0] or "application/octet-stream")
                        self.send_header("Accept-Ranges", "bytes")
                        if status == 206: self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                        self.send_header("Content-Length", str(max(0, end-start+1))); self.end_headers()
                        with path.open('rb') as audio:
                            audio.seek(start); remaining = end-start+1
                            while remaining > 0:
                                chunk = audio.read(min(65536, remaining))
                                if not chunk: break
                                self.wfile.write(chunk); remaining -= len(chunk)
                        return
                except (ValueError, TypeError) as error:
                    self.send_json({"error": str(error)}, 400); return
            if parsed.path == "/journal":
                raw = (ROOT / "journal.html").read_text().replace("__JOURNAL_TAGS__", json.dumps(JOURNAL_TAGS)).encode("utf-8")
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw); return
            if parsed.path == "/api/journal/tags":
                with lock: rows = journal_rows(journal_path)
                counts = dict.fromkeys(JOURNAL_TAGS, 0)
                for row in rows:
                    for tag in row["tags"]:
                        if tag in counts: counts[tag] += 1
                self.send_json(counts)
                return
            if parsed.path == "/api/journal":
                query = parse_qs(parsed.query)
                try:
                    with lock: rows = journal_rows(journal_path, query.get("q", [""])[0], query.get("tag", []), query.get("project", [""])[0])
                except ValueError as error:
                    self.send_json({"error": str(error)}, 400); return
                if query.get("format", [""])[0] == "text":
                    raw = journal_text(rows).encode("utf-8")
                    self.send_response(200); self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
                else: self.send_json(rows)
                return
            if self.path == "/":
                raw = (ROOT / "page.html").read_bytes()
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw); return
            if self.path == "/api/state":
                with lock: self.send_json(read_data(data_path))
                return
            match = re.fullmatch(r"/api/labels/([a-f0-9]{8,32})/map\.png", self.path)
            if match:
                with lock:
                    req = next((r for r in read_data(data_path)["requests"] if r["id"] == match[1] and r.get("kind") == "labels"), None)
                path = LABELS_DIR / f"{match[1]}.png"
                if req and path.is_file():
                    raw = path.read_bytes()
                    self.send_response(200); self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw); return
            self.send_json({"error": "not found"}, 404)

        def do_POST(self):
            try:
                obj = self.body()
                route = urlparse(self.path).path
                if route == "/api/sfx/generate":
                    project = read_data(data_path).get("video") or Path(data_path).parent.name
                    files = generate(obj.get('prompt'), obj.get('seconds'), obj.get('influence', .3), obj.get('takes', 1), obj.get('loop', False), project)
                    with lock: sfx.reindex()
                    self.send_json({"files": [str(p.relative_to(sfx.library().resolve())) for p in files]}); return
                if route == "/api/sfx/reindex":
                    with lock:
                        old = {e['path']: (e.get('size'), e.get('mtime')) for e in sfx.index()}
                        rows = sfx.reindex()
                    measured = sum(old.get(e['path']) != (e.get('size'), e.get('mtime')) for e in rows)
                    self.send_json({"count": len(rows), "measured": measured}); return
                if route == "/api/sfx/cues":
                    with lock:
                        changes = obj.get('cues', [obj]) if isinstance(obj, dict) else obj
                        if isinstance(obj, dict) and obj.get('suggest'):
                            existing = {r['id'] for r in sfx.cues(cue_path)['cues']}
                            changes = [dict(id='cue.' + r['id'], frame=r.get('frame'), what=r.get('what', r.get('text', '')))
                                       for r in read_data(data_path)['frames'] if 'cue.' + r['id'] not in existing]
                        self.send_json(sfx.cues(cue_path, changes))
                    return
                if urlparse(self.path).path == "/api/journal":
                    if not isinstance(obj, dict): raise ValueError("entry must be an object")
                    with lock:
                        rows = json.loads(journal_path.read_text(encoding="utf-8")) if journal_path.exists() else []
                        if obj.get("delete") is True:
                            if not isinstance(obj.get("id"), str) or not obj["id"]: raise ValueError("id required")
                            rows = [r for r in rows if r["id"] != obj["id"]]
                            write_data(journal_path, rows); self.send_json({"id": obj["id"], "deleted": True})
                        elif obj.get("update") is True:  # replace the entry with this id (e.g. retag it)
                            row = journal_entry({k: v for k, v in obj.items() if k != "update"})
                            if not any(r["id"] == row["id"] for r in rows): raise ValueError("no entry with that id")
                            rows = [row if r["id"] == row["id"] else r for r in rows]
                            write_data(journal_path, rows); self.send_json(row)
                        else:
                            row = journal_entry(obj)
                            if any(r["id"] == row["id"] for r in rows): raise ValueError("duplicate id")
                            rows.append(row); write_data(journal_path, rows); self.send_json(row, 201)
                    return
                with lock:
                    data = read_data(data_path)
                    route = urlparse(self.path).path
                    if route == "/api/requests":
                        if obj.get("kind") == "labels":
                            ident = obj.get("id", "")
                            if not re.fullmatch(r"[a-f0-9]{8,32}", ident): raise ValueError("invalid label id")
                            if any(r["id"] == ident for r in data["requests"]): raise ValueError("duplicate id")
                            if not isinstance(obj.get("labels"), list) or not obj["labels"]: raise ValueError("labels required")
                            if len({l["group"] for l in obj["labels"]}) != len(obj["labels"]): raise ValueError("duplicate label group")
                            req = {k: obj[k] for k in ("id", "kind", "title", "frame", "roll", "crop", "labels")}
                            req.update(status="open", asked=now(), answered=None, answer=None)
                            data["requests"].append(req); write_data(data_path, data); self.send_json(req, 201)
                            notify(req["title"], len(req["labels"]), "labels")
                            if open_browser:
                                try: subprocess.Popen(["open", f"http://127.0.0.1:{port}"])
                                except Exception: pass
                            return
                        fields = obj.get("fields", [])
                        if not isinstance(fields, list) or not all(isinstance(f, dict) and f.get("key") and f.get("label") for f in fields):
                            raise ValueError("fields must contain key and label")
                        import uuid
                        req = {"id": uuid.uuid4().hex[:8], "title": str(obj.get("title", "")), "status": "open", "asked": now(), "answered": None,
                               "fields": [{"key": f["key"], "label": f["label"], "suggested": f.get("suggested"), "section": f.get("section"), "value": None} for f in fields]}
                        data["requests"].append(req); write_data(data_path, data); self.send_json(req, 201)
                        notify(req["title"], len(fields))
                        if open_browser:
                            try: subprocess.Popen(["open", f"http://127.0.0.1:{port}"])
                            except Exception: pass
                        return
                    if route.startswith("/api/requests/"):
                        bits = route.strip("/").split("/"); req = next((r for r in data["requests"] if r["id"] == bits[2]), None)
                        if not req: self.send_json({"error": "request not found"}, 404); return
                        if len(bits) == 4 and bits[3] == "answer":
                            values = obj.get("values", {})
                            if req.get("kind") == "labels":
                                req["answer"] = validate_label_answer(req, values)
                                req["status"] = "answered"; req["answered"] = now()
                                write_data(data_path, data); self.send_json(req); return
                            for field in req["fields"]:
                                value = values.get(field["key"])
                                if type(value) is not int and value is not None: raise ValueError("frames must be integers or null")
                                field["value"] = value
                                section = field.get("section") or field["key"].split(".", 1)[0].upper()
                                upsert(data, {"id": field["key"], "section": section, "what": field["label"], "frame": value, "note": ""})
                            req["status"] = "answered"; req["answered"] = now()
                        elif len(bits) == 4 and bits[3] == "used": req["status"] = "used"
                        else: self.send_json({"error": "not found"}, 404); return
                        write_data(data_path, data); self.send_json(req); return
                    if route == "/api/frames":
                        if obj.get("delete") is True:
                            data["frames"] = [r for r in data["frames"] if r["id"] != obj.get("id")]
                        else:
                            value = obj.get("frame")
                            if type(value) is not int and value is not None: raise ValueError("frames must be integers or null")
                            old = next((r for r in data["frames"] if r["id"] == obj.get("id")), {})
                            upsert(data, {**old, **obj, "frame": value});
                        write_data(data_path, data); self.send_json(data)
                        return
                self.send_json({"error": "not found"}, 404)
            except RuntimeError as e:
                self.send_json({"error": str(e)}, 502)
            except OSError:
                self.send_json({"error": "Sound storage or indexing failed"}, 500)
            except (ValueError, TypeError, KeyError, json.JSONDecodeError) as e:
                self.send_json({"error": str(e)}, 400)

        def log_message(self, *_): pass
    return Handler


def validate_label_answer(req, values):
    if not isinstance(values, dict) or set(values) != {l["group"] for l in req["labels"]}:
        raise ValueError("answer must include every label group")
    result = {}
    for group, value in values.items():
        offset = value["offset_px"]
        if not isinstance(offset, list) or len(offset) != 2 or any(type(v) not in (int, float) or not math.isfinite(v) for v in offset):
            raise ValueError("offset_px must contain two finite numbers")
        if not abs(offset[0]) < 500 or not abs(offset[1]) < 300: raise ValueError("offset outside drag limits")
        fade = value["fade"]
        if type(value["appear"]) is not int or type(value["leader"]) is not bool or type(fade["on"]) is not bool:
            raise ValueError("invalid label controls")
        if (fade["on"] and type(fade["frame"]) is not int) or (not fade["on"] and fade["frame"] is not None):
            raise ValueError("fade frame must be an integer when on, otherwise null")
        shadow = value.get("shadow", False)
        if type(shadow) is not bool:
            raise ValueError(f"{group}: shadow must be true or false")
        result[group] = {"offset_px": offset, "appear": value["appear"], "fade": fade, "leader": value["leader"], "shadow": shadow}
        if "count_end" in value:  # counters (a label entry with "counter"): the frame the count reaches its value
            if type(value["count_end"]) is not int:
                raise ValueError(f"{group}: count_end must be an integer frame")
            result[group]["count_end"] = value["count_end"]
    return result


def upsert(data, row):
    data.setdefault("frames", [])
    existing = next((i for i, item in enumerate(data["frames"]) if item["id"] == row["id"]), None)
    row.pop("delete", None)
    if existing is None: data["frames"].append(row)
    else: data["frames"][existing] = row


def main(argv=None):
    p = argparse.ArgumentParser(); p.add_argument("--port", type=int, default=int(os.getenv("FRAMES_PORT", "1745")))
    p.add_argument("--data", default=os.getenv("FRAMES_DATA", str(DEFAULT_DATA))); p.add_argument("--open", action="store_true", default=os.getenv("FRAMES_OPEN") == "1")
    p.add_argument("--journal", default=str(journal_default()))
    a = p.parse_args(argv); server = ThreadingHTTPServer(("127.0.0.1", a.port), app(Path(a.data), a.open, a.port, a.journal)); server.serve_forever()


if __name__ == "__main__": main()
