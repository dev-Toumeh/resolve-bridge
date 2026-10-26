import fcntl
import importlib.util
import os
from pathlib import Path
import sys
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fake_bridge import FakeBridge
import server


def setup_fake(tmp_path, monkeypatch):
    fake=FakeBridge(tmp_path)
    monkeypatch.setattr(server.bridge,"MAILBOX",Path(os.environ["CLAUDE_BRIDGE_MAILBOX"]))
    monkeypatch.setattr(server.bridge,"PREFS",Path(os.environ["CLAUDE_BRIDGE_PREFS"]))
    monkeypatch.setattr(server.bridge,"PROJECTS",Path(os.environ["CLAUDE_BRIDGE_PROJECTS"]))
    monkeypatch.setattr(server.bridge,"bridge_state",fake.state)
    def fake_call(op,args,timeout,quiet=False):
        if not quiet: server.bridge.backup(op)
        return fake.call(op,args,timeout,quiet)
    monkeypatch.setattr(server.bridge,"call",fake_call)
    monkeypatch.setattr(server.bridge,"keep_still",lambda p:{"path":str(p),"preview":"preview.jpg"})
    monkeypatch.setattr(server.bridgecli,"sheet",lambda paths,labels,out: Path(out).write_text("sheet"))
    monkeypatch.setattr(server.safety,"LOCK_PATH",tmp_path/"lock")
    return fake


def test_each_registered_op_responds_offline(tmp_path,monkeypatch):
    fake=setup_fake(tmp_path,monkeypatch)
    examples={"ping":{},"info":{},"projects":{},"timelines":{},"tracks":{},"clips":{},"markers":{},"media":{},"settings":{},
      "marker_add":{"frame":3},"marker_delete":{"frame":3},"media_import":{"paths":["x.mov"]},"fusion_comps":{"item":"main"},
      "fusion_tools":{"item":"main"},"read_values":{"tool":"Camera3D1"},"sample":{"tool":"Camera3D1","input_id":"Translate.Z","start":1,"end":2},
      "links":{"tool":"Camera3D1"},"fusion_export":{"item":"main"},"fusion_run":{"run":"return function(ctx) return {} end","args":{"probe":"visible"}},
      "fusion_paste":{"settings":"{}"},"set_keys":{"tool":"T","input":"Size","keys":{"1":{"value":1}}},"still":{"frame":0},
      "render_presets":{},"render_jobs":{},"render_add":{"settings":{"TargetDir":"/tmp"}},"render_status":{},"render_delete":{"job":"j"},
      "render_start":{"confirm":True}}
    for name,args in examples.items():
        result=getattr(server,name)(**args)
        assert result is not None, name
    assert server.bridge_status()["running"] is True
    assert server.stills([0,1],sheet=str(tmp_path/"sheet.png"))["frames"]==[0,1]
    assert {c[0] for c in fake.calls} >= set(examples)-{"sample","links"}
    assert any(op == "fusion_run" and args.get("probe") == "visible" for op,args,_ in fake.calls)


def test_render_guards(tmp_path,monkeypatch):
    setup_fake(tmp_path,monkeypatch)
    with pytest.raises(ValueError,match="confirm=true"): server.render_start()
    with pytest.raises(ValueError,match="TargetDir"): server.render_add(settings={})


def test_lock_busy_message(tmp_path,monkeypatch):
    setup_fake(tmp_path,monkeypatch)
    with server.safety.LOCK_PATH.open("w") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with pytest.raises(RuntimeError,match="bridge busy"):
            server.ping()
        fcntl.flock(f,fcntl.LOCK_UN)


def test_edits_are_backed_up_before_call(tmp_path,monkeypatch):
    fake=setup_fake(tmp_path,monkeypatch)
    monkeypatch.setattr(server.bridge,"backup",lambda op: fake.calls.append(("backup",{"op":op},0)))
    lua=tmp_path/"noop.lua"; lua.write_text("function(ctx) end")
    for op in server.bridge.EDIT_OPS:
        args={"settings":{"TargetDir":"/tmp"},"confirm":True,"frame":1,"job":"j","paths":[],"run":"@lua:"+str(lua),"tool":"T","input":"Size","keys":{}}
        server._call(op,args)
    assert {args["op"] for name,args,_ in fake.calls if name=="backup"} == server.bridge.EDIT_OPS
