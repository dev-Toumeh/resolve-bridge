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
    assert client.call("still", {"frame": 3000, "_legacy": True}, 1, quiet=True)["ok"]
    assert seen == [visits[0] if visits else start]
    assert app.opened == visits and app.page == start


@pytest.mark.parametrize("code", [
    "ctx.comp:Paste({})", "comp:AddTool('Blur')", "tool:Delete()",
    "comp:Paste", "Paste({})", "comp : Paste ({})", "AddTool ('Blur')",
    "comp:DeleteTool(tool)",
])
@pytest.mark.parametrize("from_file", [False, True])
def test_native_change_guard(code, from_file, tmp_path, monkeypatch):
    path = tmp_path / "nodes.lua"
    path.write_text("function(ctx) " + code + " end")
    run = "@lua:" + str(path) if from_file else code
    monkeypatch.setattr(client, "backup", lambda op: pytest.fail("backup before guard"))
    monkeypatch.setattr(client, "studio", lambda: pytest.fail("Studio before guard"))
    with pytest.raises(ValueError, match="native node changes are blocked: use fusion_place_paste / fusion_delete"):
        client.call("fusion_run", {"run": run}, 1)
    fake = FakeStudio()
    monkeypatch.setattr(client, "SNAPS", tmp_path / "snaps")
    with pytest.raises(ValueError, match="native node changes are blocked"):
        client.direct_call(fake, "fusion_run", {"run": run}, 1)
    assert not fake.sources
    # allow_native from an untrusted script is refused too (only the bridge's own asset scripts may use it)
    with pytest.raises(ValueError, match="native node changes are blocked"):
        client.direct_call(fake, "fusion_run", {"run": run, "allow_native": True}, 1)
    monkeypatch.setattr(client, "studio", lambda: fake)
    with pytest.raises(ValueError, match="native node changes are blocked"):
        client.call("fusion_run", {"run": run, "allow_native": True}, 1, quiet=True)


def test_guard_allows_value_and_wiring_edits():
    client.guard_native_changes("fusion_run", {"run": "comp.T:SetInput('Size', 2); comp.T.Input:ConnectTo(comp.X.Output)"})


def test_guard_blocks_manual_moves():
    import claude_bridge_client as c
    with pytest.raises(ValueError, match="native node changes are blocked"):
        c.guard_native_changes("fusion_run", {"run": "function(ctx) ctx.comp.CurrentFrame.FlowView:SetPos(t, 1, 2) end"})
    with pytest.raises(ValueError, match="native node changes are blocked"):
        c.guard_native_changes("fusion_run", {"run": "function(ctx) ctx.comp.CurrentFrame.FlowView:SetPos(t, 1, 2) end",
                                              "allow_native": True})


def test_allow_native_only_for_bridge_scripts(tmp_path):
    import claude_bridge_client as c
    rogue = tmp_path / "rogue.lua"
    rogue.write_text("function(ctx) ctx.comp:AddTool('Merge') end")
    with pytest.raises(ValueError, match="native node changes are blocked"):
        c.guard_native_changes("fusion_run", {"run": "@lua:" + str(rogue), "allow_native": True})
    with pytest.raises(ValueError, match="native node changes are blocked"):
        c.guard_native_changes("fusion_run", {"run": "function(ctx) ctx.comp:AddTool('Merge') end", "allow_native": True})
    trusted = c.Path(c.__file__).resolve().parent / "replace_nodes.lua"
    c.guard_native_changes("fusion_run", {"run": "@lua:" + str(trusted), "allow_native": True})


def test_new_layout_faults_are_refused():
    import claude_bridge_client as c
    c.refuse_new_faults(["stacked  A and B"], ["stacked  A and B", "stray    C far"], "x")   # nothing new: ok
    with pytest.raises(RuntimeError, match="breaks the layout rules"):
        c.refuse_new_faults([], ["stacked  A and B at (0, 0)"], "paste")


def test_timeline_focus_remembers_only_what_it_switched_off(tmp_path, monkeypatch):
    import claude_bridge_client as c
    clips = [{"track": 1, "start": 0, "name": "A", "enabled": True}, {"track": 1, "start": 10, "name": "B", "enabled": True},
             {"track": 2, "start": 0, "name": "C", "enabled": False}]
    def fake(op, args, timeout, quiet=False):
        if op == "timeline_video_items":
            return {"ok": True, "result": {"timeline": "T", "items": [dict(x) for x in clips]}}
        for ch in args["changes"]:
            next(x for x in clips if x["track"] == ch["track"] and x["start"] == ch["start"])["enabled"] = ch["enabled"]
        return {"ok": True, "result": {"changed": len(args["changes"]), "missing": []}}
    monkeypatch.setattr(c, "call", fake)
    monkeypatch.setattr(c, "LAYOUT_PLANS", tmp_path)
    assert c.timeline_focus(["A"])["switched_off"] == 1
    assert [x["enabled"] for x in clips] == [True, False, False]
    with pytest.raises(RuntimeError, match="already active"):
        c.timeline_focus(["A"])
    c.timeline_unfocus()
    assert [x["enabled"] for x in clips] == [True, True, False]   # C was off before and stays off


def test_prune_backups_keeps_newest_ten(tmp_path, monkeypatch):
    import os, claude_bridge_client as c
    monkeypatch.setattr(c, "BACKUPS", tmp_path)
    for i in range(14):
        f = tmp_path / f"china sv usa-2026112{i:02d}.db"; f.write_text("x"); os.utime(f, (1000 + i, 1000 + i))
    (tmp_path / "other-1.db").write_text("x")
    assert c.prune_backups("china sv usa") == 4
    left = sorted(p.name for p in tmp_path.glob("china sv usa-*.db"))
    assert len(left) == 10 and left[0].endswith("04.db")
    assert (tmp_path / "other-1.db").exists()


def test_still_exportframe_does_not_switch_page(tmp_path, monkeypatch):
    fake = FakeStudio()
    # No GetResolve method: the new path must not use Python UI/page APIs.
    monkeypatch.setattr(client, 'studio', lambda: fake)
    monkeypatch.setattr(client, 'SNAPS', tmp_path)
    seen = []
    def direct(fu, op, args, timeout):
        seen.append(args)
        return {'ok': True, 'result': {'path': 'frame.png', 'method': 'ExportFrame'}}
    monkeypatch.setattr(client, 'direct_call', direct)
    args = {'item': 'Military_map.png', 'frame': 120, 'roi': [.1, .2, .3, .4], 'max_dimension': 800}
    assert client.call('still', args, 1, quiet=True)['result']['method'] == 'ExportFrame'
    assert seen == [args]


def test_still_missing_exportframe_falls_back(tmp_path, monkeypatch):
    class App:
        def GetCurrentPage(self): return 'edit'
    fake = FakeStudio(); fake.GetResolve = lambda: App()
    monkeypatch.setattr(client, 'studio', lambda: fake)
    seen = []
    def direct(fu, op, args, timeout):
        seen.append(dict(args))
        return {'ok': True, 'result': {'path': 'x.png'} if args.get('_legacy') else {'legacyRequired': True}}
    monkeypatch.setattr(client, 'direct_call', direct)
    assert client.call('still', {'frame': 120}, 1, quiet=True)['result']['path'] == 'x.png'
    assert len(seen) == 2 and seen[-1]['_legacy'] is True


@pytest.mark.parametrize('args', [{'roi': [0, 0, 2, 1]}, {'roi': [0, 0, 0, 1]},
    {'roi': [0, 0, float('nan'), 1]}, {'max_dimension': -1}])
def test_still_rejects_invalid_export_options(args, monkeypatch):
    monkeypatch.setattr(client, 'studio', lambda: FakeStudio())
    monkeypatch.setattr(client, 'direct_call', lambda *a: pytest.fail('invalid request reached Studio'))
    with pytest.raises(ValueError):
        client.call('still', args, 1, quiet=True)


# 2026-12-02 crash: Output:GetValue on a graph with broken Loaders (Codex water rig)
@pytest.mark.parametrize("code", [
    "local o=t:FindMainOutput(1); local img=o:GetValue(0)",          # the exact crashing call
    "return comp.Map.Output:GetValue(12)",
    "local img = t:FindMainOutput(1):GetValue(5)",
    "local out = tool:FindOutput('Output'); return out:GetValue(3)",
    "t.Output:GetValue(1):Save('/tmp/x.png')",
])
def test_image_output_reads_blocked(code):
    with pytest.raises(ValueError, match="image output"):
        client.guard_image_reads("fusion_run", {"run": code})


@pytest.mark.parametrize("code", [
    "m.Foreground:ConnectTo(w:FindMainOutput(1))",                    # wiring stays allowed
    "local p = r:FindOutput('Position'); return p:GetValue(8)",      # number outputs stay allowed
    "return comp.T.Size:GetValue(12)",                               # input values stay allowed
])
def test_value_reads_allowed(code):
    client.guard_image_reads("fusion_run", {"run": code})


def test_image_guard_reads_lua_files(tmp_path):
    f = tmp_path / "x.lua"; f.write_text("local o=t:FindMainOutput(1)\nreturn o:GetValue(0)")
    for run in ("@lua:" + str(f), str(f)):
        with pytest.raises(ValueError, match="image output"):
            client.guard_image_reads("fusion_run", {"run": run})


def loader_setting(path):
    return 'L = Loader { Clips = { Clip { ID = "Clip1", Filename = "%s", StartFrame = -1, }, }, }' % path


def test_loader_files(tmp_path):
    still = tmp_path / "Basins_b7d363b71735.png"; still.write_bytes(b"x")
    good = tmp_path / "Basins_still.png"; good.write_bytes(b"x")
    for i in (1, 2, 3):
        (tmp_path / f"render_{i:04d}.exr").write_bytes(b"x")
    assert "frame number" in client.bad_loader_files(loader_setting(still))[0]
    assert "missing" in client.bad_loader_files(loader_setting(tmp_path / "gone.png"))[0]
    assert client.bad_loader_files(loader_setting(good)) == []
    assert "relative" in client.bad_loader_files(loader_setting("media/Water_Plate_still.png"))[0]
    assert client.bad_loader_files(loader_setting(tmp_path / "render_0001.exr")) == []   # a real sequence


def test_loader_guard_on_paste_and_import(tmp_path):
    still = tmp_path / "Lake1_Data1_1a77b0ea8b93.png"; still.write_bytes(b"x")
    with pytest.raises(ValueError, match="nothing was changed"):
        client.guard_loader_files("fusion_place_paste", {"item": "X", "settings": loader_setting(still)})
    comp = tmp_path / "Test.comp"; comp.write_text(loader_setting(still))
    with pytest.raises(ValueError, match="frame number"):
        client.guard_loader_files("fusion_run", {"run": "x", "args": {"path": str(comp)}})
    client.guard_loader_files("fusion_run", {"run": "x", "args": {"path": str(tmp_path / "none.comp")}})


def test_call_runs_new_guards(tmp_path, monkeypatch):
    monkeypatch.setattr(client, "SNAPS", tmp_path)
    with pytest.raises(ValueError, match="image output"):
        client.call("fusion_run", {"run": "local o=t:FindMainOutput(1); return o:GetValue(0)"}, 1)
