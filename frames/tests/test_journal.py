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
    assert request(base, "/api/journal?q=searchable&format=text") == "2026-10-26 codex: Build a journal -> ~/notes.md\n"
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
                           "--link", "skill:map-app/SKILL.md", "--more", "CLI note", "--tags", "Skill,CLI"))
    assert added["who"] == "claude"
    assert added["tags"] == ["skill", "cli"]
    assert json.loads(cli("list", "--tag", "skill", "--tag", "cli")) == [added]
    assert json.loads(cli("list", "--tag", "missing")) == []
    assert json.loads(cli("list", "--q", "CLI NOTE")) == [added]
    assert cli("list", "--text") == fs.journal_text([added])
    assert cli("list", "--q", "missing", "--text") == ""
    page = request(base, "/journal")
    assert 'id="shared-header"' in page and 'id="search"' in page and 'id="add"' in page
    assert 'id="tags"' in page and 'name="tags"' in page and "function chip" in page
    assert 'src="/header.js"' in request(base, "/")


def test_tag_collection_filter_and_counts(service):
    base, _, _ = service
    first = request(base, "/api/journal", {**entry(), "task": "Build #Counter", "more": "Use #Fusion #counter #3D #country-stack", "tags": ["Skill", "#COUNTER", "gulf_trains"]})
    assert first["tags"] == ["skill", "counter", "gulf_trains", "fusion", "3d", "country-stack"]
    assert first["project"] == "workspace"
    second = request(base, "/api/journal", entry(tags=["counter", "tool", "counter"]))
    assert request(base, "/api/journal?tag=counter") == [second, first]
    assert request(base, "/api/journal?tag=counter&tag=skill") == [first]
    assert request(base, "/api/journal?tag=COUNTER&q=use") == [first]
    assert request(base, "/api/journal?tag=counter&q=absent") == []
    assert request(base, "/api/journal?tag=missing") == []
    assert request(base, "/api/journal/tags") == {"skill": 1, "counter": 2, "gulf_trains": 1, "fusion": 1, "3d": 1, "country-stack": 1, "tool": 1}
    assert request(base, "/api/journal?tag=skill&format=text") == f"{first['date']} codex: Build #Counter -> ~/notes.md  #skill #counter #gulf_trains #fusion #3d #country-stack\n"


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
    assert request(base, "/api/journal/tags") == {}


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
                added = await session.call_tool("journal_add", {**entry(), "task": "MCP #Fusion", "tags": ["Skill"]})
                assert not added.isError
                result = await session.call_tool("journal_get", {"tag": "skill", "q": "MCP"})
                assert not result.isError
                assert "MCP #Fusion -> ~/notes.md  #skill #fusion" in result.content[0].text
                empty = await session.call_tool("journal_get", {"tag": "counter"})
                assert not empty.isError and all(not block.text for block in empty.content)

    asyncio.run(check())
    assert request(base, "/api/journal")[0]["tags"] == ["skill", "fusion"]


def test_api_update_replaces_entry(service):
    base, path, _ = service
    row = request(base, "/api/journal", entry(tags=["bridge"]))
    updated = request(base, "/api/journal", dict(row, tags=["bridge_run"], update=True))
    assert updated["tags"] == ["bridge_run"] and updated["id"] == row["id"]
    assert request(base, "/api/journal") == [updated]
    with pytest.raises(urllib.error.HTTPError):
        request(base, "/api/journal", dict(row, id="missing", update=True))
