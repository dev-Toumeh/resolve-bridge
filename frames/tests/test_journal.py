"""Journal HTTP and CLI round trips, isolated from the user's journal."""
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import threading
import urllib.error
import urllib.request

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import frames_server as fs


@pytest.fixture
def service(tmp_path):
    path = tmp_path / "journal.json"
    server = ThreadingHTTPServer(("127.0.0.1", 0), fs.app(tmp_path / "frames.json", journal_path=path))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", path, server.server_port
    server.shutdown(); server.server_close(); thread.join()


def request(base, route, obj=None):
    req = urllib.request.Request(base + route, data=None if obj is None else json.dumps(obj).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as response:
        raw = response.read().decode()
        return json.loads(raw) if "application/json" in response.headers["Content-Type"] else raw


def entry(**extra):
    return dict(who="codex", project="workspace", task="Build a journal", link="~/notes.md", **extra)


def test_api_add_list_query_text_delete(service):
    base, path, _ = service
    assert request(base, "/api/journal") == []
    old = request(base, "/api/journal", entry(date="2026-10-26", more="Searchable details"))
    new = request(base, "/api/journal", dict(entry(date="2026-10-28"), task="New thing", link="https://example.org"))
    assert old["id"] != new["id"]
    assert request(base, "/api/journal") == [new, old]
    assert request(base, "/api/journal?q=SEARCHABLE") == [old]
    assert request(base, "/api/journal?q=JOURNAL") == [old]
    assert request(base, "/api/journal?q=EXAMPLE.ORG") == [new]
    assert request(base, "/api/journal?q=absent") == []
    assert request(base, "/api/journal?format=text") == fs.journal_text([new, old])
    assert request(base, "/api/journal?q=searchable&format=text") == "2026-10-26 codex workspace: Build a journal -> ~/notes.md\n  more: Searchable details\n"
    request(base, "/api/journal", {"id": new["id"], "delete": True})
    assert request(base, "/api/journal") == [old]
    assert json.loads(path.read_text()) == [old]
    assert request(base, "/api/state")["frames"] == []
    same = request(base, "/api/journal", dict(entry(date="2026-10-26"), id="explicit"))
    assert request(base, "/api/journal")[0] == same


@pytest.mark.parametrize("change", [{"who":"other"}, {"task":"x"*121}, {"task":"two\nlines"},
                                    {"date":"2026-02-30"}, {"link":""}, {"project":None},
                                    {"id":123}, {"more":"x"*1001}])
def test_validation(service, change):
    base, _, _ = service
    with pytest.raises(urllib.error.HTTPError) as error:
        request(base, "/api/journal", {**entry(), **change})
    assert error.value.code == 400
    assert request(base, "/api/journal") == []


def test_cli_and_page(service):
    base, _, port = service
    script = str(Path(__file__).resolve().parents[1] / "journal.py")
    def cli(*args):
        return subprocess.run([sys.executable, script, "--port", str(port), *args], check=True,
                              capture_output=True, text=True).stdout
    added = json.loads(cli("add", "--who", "claude", "--project", "gulf_trains", "--task", "CLI task",
                           "--link", "skill:map-app/SKILL.md", "--more", "CLI note", "--section", "Military S1", "--done", "Built", "--open", "Review", "--unverified", "Render", "--tags", "Skill,bridge"))
    assert added["who"] == "claude"
    assert added["section"] == "Military S1" and added["done"] == "Built"
    assert added["open"] == "Review" and added["unverified"] == "Render"
    assert json.loads(cli("list", "--project", "gulf_trains")) == [added]
    assert added["tags"] == ["skill", "bridge"]
    assert json.loads(cli("list", "--tag", "skill", "--tag", "bridge")) == [added]
    assert json.loads(cli("list", "--tag", "missing")) == []
    assert json.loads(cli("list", "--q", "CLI NOTE")) == [added]
    assert cli("list", "--text") == fs.journal_text([added])
    assert cli("list", "--q", "missing", "--text") == ""
    page = request(base, "/journal")
    assert 'id="shared-header"' in page and 'id="search"' in page and 'id="add"' in page
    assert 'id="tags"' in page and 'id="tag-options"' in page and "function chip" in page
    assert "__JOURNAL_TAGS__" not in page and all(meaning in page for meaning in fs.JOURNAL_TAGS.values())
    assert 'src="/header.js"' in request(base, "/")


def test_tag_collection_filter_and_counts(service):
    base, _, _ = service
    first = request(base, "/api/journal", {**entry(), "task": "Build #Counter", "more": "Use #Fusion", "tags": ["Skill", "#FUSION"]})
    assert first["tags"] == ["skill", "fusion"]
    second = request(base, "/api/journal", entry(tags=["fusion"]))
    assert request(base, "/api/journal?tag=fusion") == [second, first]
    assert request(base, "/api/journal?tag=fusion&tag=skill") == [first]
    assert request(base, "/api/journal?tag=FUSION&q=use") == [first]
    assert request(base, "/api/journal?tag=fusion&q=absent") == []
    assert request(base, "/api/journal?tag=missing") == []
    counts = request(base, "/api/journal/tags")
    assert list(counts) == list(fs.JOURNAL_TAGS)
    assert counts == {tag: {"skill": 1, "fusion": 2}.get(tag, 0) for tag in fs.JOURNAL_TAGS}
    assert request(base, "/api/journal?tag=skill&format=text") == f"{first['date']} codex workspace: Build #Counter -> ~/notes.md  #skill #fusion\n  more: Use #Fusion\n"


def test_no_hashtag_extraction(service):
    base, _, _ = service
    row = request(base, "/api/journal", {**entry(more="#fusion #skill"), "task": "A #camera task"})
    assert row["tags"] == []


@pytest.mark.parametrize("tags", ["counter", None, [1], ["two words"], [""], ["x/y"]])
def test_invalid_tags(service, tags):
    base, _, _ = service
    with pytest.raises(urllib.error.HTTPError) as error:
        request(base, "/api/journal", entry(tags=tags))
    assert error.value.code == 400


def test_legacy_rows_have_empty_tags(service):
    base, path, _ = service
    path.write_text(json.dumps([{**entry(), "id": "legacy", "date": "2026-10-28"}]))
    assert request(base, "/api/journal")[0]["tags"] == []
    assert request(base, "/api/journal/tags") == dict.fromkeys(fs.JOURNAL_TAGS, 0)


def test_mcp_journal_round_trip(service):
    """Exercise discovery and both tools through the server's stdio transport."""
    import asyncio
    import os
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    base, _, port = service
    server_script = Path(__file__).resolve().parents[2] / "mcp/server.py"

    async def check():
        params = StdioServerParameters(command=sys.executable, args=[str(server_script)],
                                       env={**os.environ, "FRAMES_PORT": str(port)})
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                assert "tag" in tools["journal_get"].inputSchema["properties"]
                assert "tags" in tools["journal_add"].inputSchema["properties"]
                added = await session.call_tool("journal_add", {**entry(), "task": "MCP #Fusion", "tags": ["Skill"], "section": "MCP S1", "done": "Built", "open": "Review", "unverified": "Render"})
                assert not added.isError
                result = await session.call_tool("journal_get", {"tag": "skill", "q": "MCP", "project": "workspace"})
                assert not result.isError
                assert "workspace / MCP S1:" in result.content[0].text
                assert "  open: Review" in result.content[0].text
                assert "MCP #Fusion -> ~/notes.md  #skill" in result.content[0].text
                empty = await session.call_tool("journal_get", {"tag": "counter"})
                assert not empty.isError and all(not block.text for block in empty.content)

    asyncio.run(check())
    assert request(base, "/api/journal")[0]["tags"] == ["skill"]


def test_api_update_replaces_entry(service):
    base, path, _ = service
    row = request(base, "/api/journal", entry(tags=["bridge"]))
    updated = request(base, "/api/journal", dict(row, tags=["app"], update=True))
    assert updated["tags"] == ["app"] and updated["id"] == row["id"]
    assert request(base, "/api/journal") == [updated]
    with pytest.raises(urllib.error.HTTPError):
        request(base, "/api/journal", dict(row, id="missing", update=True))


@pytest.mark.parametrize("tags", [["counter"], ["fusion", "camera", "skill"]])
def test_tag_allowlist_and_maximum(service, tags):
    base, _, _ = service
    with pytest.raises(urllib.error.HTTPError) as error:
        request(base, "/api/journal", entry(tags=tags))
    assert error.value.code == 400
    message = json.loads(error.value.read())["error"]
    assert all(tag in message for tag in fs.JOURNAL_TAGS)


@pytest.mark.parametrize("project,expected", [("gulf_trains", "gulf-trains"), ("china sv usa", "china-sv-usa"),
    ("Money", "china-sv-usa"), ("edit-projects skills", "workspace"), ("map_app", "map-generator"),
    ("davinvi-resolve", "davinci-resolve"), (" New Project ", "new-project")])
def test_project_slug_alias_and_filter(service, project, expected):
    base, _, _ = service
    row = request(base, "/api/journal", {**entry(), "project": project})
    assert row["project"] == expected
    from urllib.parse import quote
    assert request(base, "/api/journal?project=" + quote(project)) == [row]
    assert request(base, "/api/journal?project=absent") == []


def test_structured_fields_and_text(service):
    base, _, _ = service
    row = request(base, "/api/journal", entry(section="Military S1", done="Built plate", open="Need review",
                  unverified="Playback", tags=["app", "camera"], date="2026-11-27"))
    assert request(base, "/api/journal") == [row]
    for value in ("Military", "Built", "Need", "Playback"):
        assert request(base, "/api/journal?q=" + value) == [row]
    assert request(base, "/api/journal?format=text") == (
        "2026-11-27 codex workspace / Military S1: Build a journal -> ~/notes.md  #app #camera\n"
        "  open: Need review\n  unverified: Playback\n")
    assert fs.journal_text([{**row, "more": "x" * 300, "done": "", "open": "", "unverified": ""}]).endswith("  more: " + "x" * 160 + "\n")


@pytest.mark.parametrize("key,limit", [("section", 40), ("done", 400), ("open", 400), ("unverified", 400)])
@pytest.mark.parametrize("invalid", ["length", "newline", "type"])
def test_structured_field_validation(service, key, limit, invalid):
    base, _, _ = service
    value = {"length": "x" * (limit + 1), "newline": "a\nb", "type": None}[invalid]
    with pytest.raises(urllib.error.HTTPError) as error:
        request(base, "/api/journal", entry(**{key: value}))
    assert error.value.code == 400


def test_migration_dry_run_and_write_temp_copy(tmp_path):
    import migrate_journal as migration
    rows = [dict(entry(), id="one", date="2026-11-27", project="gulf_trains",
                 tags=["gulf_trains", "flag", "camera", "not-saved", "fusion"],
                 more="DONE: Added flag | OPEN: Review | UNVERIFIED: Render"),
            dict(entry(), id="two", date="2026-11-26", project="money", tags=["tests", "audio"], more="Old note"),
            dict(entry(), id="three", date="2026-11-25", project="map-app", tags=["map-app", "close_up"])]
    path = tmp_path / "journal.json"
    path.write_text(json.dumps(rows))
    original = path.read_bytes()
    script = str(Path(migration.__file__))
    dry = subprocess.run([sys.executable, script, str(path)], check=True, capture_output=True, text=True)
    assert "Distinct tags:" in dry.stdout and "Entries changed: 3" in dry.stdout
    assert path.read_bytes() == original and list(tmp_path.iterdir()) == [path]
    subprocess.run([sys.executable, script, str(path), "--write"], check=True, capture_output=True, text=True)
    backup, = tmp_path.glob("journal.json.bak-*")
    assert backup.read_bytes() == original
    migrated = json.loads(path.read_text())
    assert migrated[0]["tags"] == ["map-element", "camera"]
    assert migrated[0]["project"] == "gulf-trains"
    assert {k: migrated[0][k] for k in ("done", "open", "unverified")} == {"done": "Added flag", "open": "Review", "unverified": "Render"}
    assert "more" not in migrated[0]
    assert migrated[1]["project"] == "china-sv-usa" and migrated[1]["tags"] == ["sfx"]
    assert migrated[1]["more"] == "Old note"
    assert migrated[2]["project"] == "map-generator" and migrated[2]["tags"] == ["app"]
    for before, after in zip(rows, migrated):
        assert all(before[k] == after[k] for k in ("id", "date", "who", "link"))
    assert migration.migrate(migrated) == migrated
    with pytest.raises(ValueError, match="Unmapped tag"):
        migration.migrate([{**entry(), "tags": ["unknown-future-tag"]}])


@pytest.mark.parametrize("key,limit", [("task", 120), ("more", 1000), ("section", 40),
                                      ("done", 400), ("open", 400), ("unverified", 400)])
def test_field_length_limit_and_http_error(service, key, limit):
    base, _, _ = service
    accepted = request(base, "/api/journal", {**entry(), key: "x" * limit})
    assert accepted[key] == "x" * limit
    with pytest.raises(urllib.error.HTTPError) as error:
        request(base, "/api/journal", {**entry(), key: "x" * (limit + 1)})
    assert error.value.code == 400
    assert json.loads(error.value.read())["error"] == f"{key}: {limit + 1} > {limit} characters"
    assert request(base, "/api/journal") == [accepted]


def test_journal_client_returns_validation_details(monkeypatch):
    import journal
    monkeypatch.setattr(journal.frames, 'ensure', lambda *a: None)
    with pytest.raises(ValueError, match='task: 125 > 120 characters'):
        journal.add('codex', 'workspace', 'x'*125, 'file:test')


def test_journal_client_preserves_server_validation_message(monkeypatch):
    import io
    import journal
    monkeypatch.setattr(journal.frames, 'ensure', lambda *a: None)
    def fail(*args):
        raise urllib.error.HTTPError('http://test',400,'Bad Request',{},io.BytesIO(b'{"error":"task: server validation rule"}'))
    monkeypatch.setattr(journal.frames, 'request', fail)
    with pytest.raises(ValueError, match='task: server validation rule'):
        journal.add('codex', 'workspace', 'small task', 'file:test')


def test_client_limit_keeps_newest_and_says_how_many_are_older(monkeypatch):
    import journal
    rows = [dict(date=f"2026-11-{d:02d}", who="claude", project="china-sv-usa", task=f"job {d}", link="x", tags=[])
            for d in range(20, 0, -1)]
    monkeypatch.setattr(journal.frames, "ensure", lambda *a: None)
    monkeypatch.setattr(journal, "read", lambda port, q, text, tag, project: rows)
    out = journal.get(project="china-sv-usa", text=True, limit=3)
    assert out.count("\n") == 4 and "job 20" in out and "job 17" not in out
    assert "(3 newest of 20 for project=china-sv-usa; older: q=<word> to search, or limit=0 for all)" in out
    assert "newest of" not in journal.get(project="china-sv-usa", text=True, limit=0)
    assert journal.get(project="china-sv-usa") == rows
