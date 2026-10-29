import json
import re
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import claude_bridge_client as client

class FakeStudio:
    def __init__(self): self.data = {}; self.sources = []
    def SetData(self, key, value): self.data[key] = value
    def GetData(self, key): return self.data.get(key)
    def Execute(self, source):
        self.sources.append(source)
        n = int(re.search(r"id = (\d+)", source)[1])
        self.SetData("ClaudeBridge.Response", json.dumps({"id":n,"ok":True,"result":{"product":"Studio","version":"21"}}))

def test_no_live_studio_under_pytest():
    assert client.studio() is None

def test_direct_transport_and_state(tmp_path, monkeypatch):
    fake = FakeStudio()
    monkeypatch.setattr(client, "studio", lambda fresh=False: fake)
    monkeypatch.setattr(client, "SNAPS", tmp_path)
    assert client.call("ping", {}, 1)["ok"]
    assert client.bridge_state() == {"running":True,"product":"Studio","version":"21"}
    assert "CLAUDE_BRIDGE_CALL" in fake.sources[0]

def test_unavailable_studio(monkeypatch):
    monkeypatch.setattr(client, "studio", lambda: None)
    assert client.bridge_state()["running"] is False
    with pytest.raises(SystemExit, match="Studio is not running"):
        client.call("ping", {}, 1)

def test_missing_response_times_out(tmp_path, monkeypatch):
    fake = FakeStudio(); fake.Execute = lambda source: None
    monkeypatch.setattr(client, "SNAPS", tmp_path)
    with pytest.raises(SystemExit, match="no answer from Studio"):
        client.direct_call(fake, "ping", {}, 0.001)

@pytest.mark.parametrize("failure", [False, True])
def test_snap_restores_page(tmp_path, monkeypatch, failure):
    class App:
        page = "edit"
        def GetCurrentPage(self): return self.page
        def OpenPage(self, page): self.page = page; return True
    app = App(); fake = FakeStudio(); fake.GetResolve = lambda: app
    monkeypatch.setattr(client, "studio", lambda: fake)
    monkeypatch.setattr(client, "SNAPS", tmp_path)
    def capture(*args, **kwargs):
        assert app.page == "fusion"
        if failure: raise RuntimeError("capture failed")
    monkeypatch.setattr(client.subprocess, "run", capture)
    monkeypatch.setattr(client, "keep_still", lambda p: {"path":str(p),"preview":"preview.jpg"})
    if failure:
        with pytest.raises(RuntimeError, match="capture failed"): client.snap("fusion")
    else:
        assert client.snap("fusion")["preview"].endswith(".jpg")
    assert app.page == "edit"


@pytest.mark.parametrize("start,visits", [("fusion", ["color", "fusion"]), ("deliver", ["color", "deliver"]), ("edit", [])])
def test_still_uses_color_page_where_playhead_is_missing(tmp_path, monkeypatch, start, visits):
    class App:
        def __init__(self): self.page = start; self.opened = []
        def GetCurrentPage(self): return self.page
        def OpenPage(self, page): self.page = page; self.opened.append(page); return True
    app = App(); fake = FakeStudio(); fake.GetResolve = lambda: app
    seen = []
    def execute(source):
        seen.append(app.page)
        n = int(re.search(r"id = (\d+)", source)[1])
        fake.SetData("ClaudeBridge.Response", json.dumps({"id":n,"ok":True,"result":{"path":"x.png"}}))
    fake.Execute = execute
    monkeypatch.setattr(client, "studio", lambda: fake)
    monkeypatch.setattr(client, "SNAPS", tmp_path)
    monkeypatch.setattr(client.time, "sleep", lambda s: None)
    assert client.call("still", {"frame": 3000}, 1, quiet=True)["ok"]
    assert seen == [visits[0] if visits else start]
    assert app.opened == visits and app.page == start
