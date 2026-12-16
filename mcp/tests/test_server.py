import fcntl
import importlib.util
import json
import os
from pathlib import Path
import sys
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fake_bridge import FakeBridge
import server


def setup_fake(tmp_path, monkeypatch):
    fake=FakeBridge(tmp_path)
    monkeypatch.setattr(server.bridge,"studio",lambda fresh=False: fake)
    monkeypatch.setattr(server.bridge,"SNAPS",tmp_path/"snaps")
    monkeypatch.setattr(server.bridge,"backup",lambda op: None)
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
    examples={"ping":{},"info":{},"projects":{},"timelines":{},"tracks":{},"clips":{},"media":{},"settings":{},
      "fusion_comps":{"item":"main"},
      "fusion_tools":{"item":"main"},"read_values":{"tool":"Camera3D1"},"sample":{"tool":"Camera3D1","input_id":"Translate.Z","start":1,"end":2},
      "links":{"tool":"Camera3D1"},"fusion_export":{"item":"main"},"fusion_run":{"run":"return function(ctx) return {} end","args":{"probe":"visible"}},
      "fusion_delete":{"item":"main","names":["T"]},"set_keys":{"tool":"T","input":"Size","keys":{"1":{"value":1}}},"still":{"frame":0}}
    for name,args in examples.items():
        result=getattr(server,name)(**args)
        assert result is not None, name
    assert server.bridge_status()["running"] is True
    assert server.stills([0,1],sheet=str(tmp_path/"sheet.png"))["frames"]==[0,1]
    assert {c[0] for c in fake.calls} >= set(examples)-{"sample","links"}
    assert any(op == "fusion_run" and args.get("probe") == "visible" for op,args,_ in fake.calls)


def test_frames_tools_use_cli_client(monkeypatch):
    monkeypatch.setattr(server.frames_cli, "ensure", lambda *args: None)
    monkeypatch.setattr(server.frames_cli, "port_default", lambda: 19876)
    monkeypatch.setattr(server.frames_cli, "request", lambda url, data=None: {"id":"q1","title":data["title"]} if data else {"frames":[{"section":"UAE"}],"requests":[]})
    assert server.frames_ask("Question", [{"key":"uae.a","label":"A"}])["id"] == "q1"
    assert len(server.frames_get("UAE")["frames"]) == 1


def test_lock_busy_message(tmp_path,monkeypatch):
    setup_fake(tmp_path,monkeypatch)
    with server.safety.LOCK_PATH.open("w") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with pytest.raises(RuntimeError,match="bridge busy"):
            server.ping()
        fcntl.flock(f,fcntl.LOCK_UN)


def test_fatal_bridge_error_does_not_kill_server(tmp_path,monkeypatch):
    setup_fake(tmp_path,monkeypatch)
    calls=0
    def fail_once(op,args,timeout,quiet=False):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise SystemExit("no answer within 30 s")
        return {"ok":True,"result":{"op":op}}
    monkeypatch.setattr(server.bridge,"call",fail_once)
    with pytest.raises(RuntimeError,match="no answer"):
        server.ping()
    assert server.info() == {"op":"info"}


def test_large_tool_results_are_capped(tmp_path,monkeypatch):
    fake=setup_fake(tmp_path,monkeypatch)
    monkeypatch.setattr(server,"MAX_TOOL_RESULT_CHARS",500)
    original=fake.call
    def large_call(op,args,timeout,quiet=False):
        if op in {"fusion_tools","fusion_export"}:
            return {"ok":True,"result":{"rows":["x"*100]*20}}
        if op == "fusion_run":
            code=Path(args["run"][5:]).read_text()
            if "samples=rows" in code:
                samples=[{"frame":n,"value":n} for n in range(100)]
                return {"ok":True,"result":{"samples":samples}}
            if "inputs=ins,outputs=outs" in code:
                return {"ok":True,"result":{"inputs":["x"*100]*20,"outputs":[]}}
        return original(op,args,timeout,quiet)
    fake.call=large_call
    results=[
        server.fusion_tools(), server.fusion_export(), server.links(tool="T"),
        server.sample(tool="T",input_id="Size",start=0,end=99),
    ]
    for result in results:
        assert result["truncated"] is True
        assert "more characters; narrow the request" in result["note"]
        assert len(json.dumps(result,ensure_ascii=False)) <= 500
        full=json.loads(Path(result["full_reply"]).read_text())
        assert len(json.dumps(full)) > 500


def test_long_lists_are_summarised_and_the_full_reply_is_saved(tmp_path,monkeypatch):
    monkeypatch.setattr(server.bridge,"SNAPS",tmp_path)
    wires=[{"input":f"M{n}.Background"} for n in range(300)]
    short=server._tool_result("fusion_delete",{"deleted":["A"],"dropped_wires":wires})
    assert short["deleted"]==["A"] and short["dropped_wires"]==wires[:8] and short["dropped_wires_total"]==300
    assert json.loads(Path(short["full_reply"]).read_text())["dropped_wires"]==wires
    small={"pasted":True,"issues":["one"]}
    assert server._tool_result("fusion_place_paste",small)==small
    rows=[{"frame":n,"value":n} for n in range(200)]
    sample=server._tool_result("sample",{"samples":rows,"jumpCheck":{"atFrame":3}})["samples"]
    assert len(sample)==12 and sample[0]==rows[0] and sample[-1]==rows[-1]
    blocked=tmp_path/"file"; blocked.write_text("")
    monkeypatch.setattr(server.bridge,"SNAPS",blocked)
    assert server._tool_result("fusion_delete",{"dropped_wires":wires})["dropped_wires"]==wires


def test_edits_are_backed_up_before_call(tmp_path,monkeypatch):
    fake=setup_fake(tmp_path,monkeypatch)
    monkeypatch.setattr(server.bridge,"backup",lambda op: fake.calls.append(("backup",{"op":op},0)))
    lua=tmp_path/"noop.lua"; lua.write_text("function(ctx) end")
    for op in server.bridge.EDIT_OPS:
        args={"settings":{"TargetDir":"/tmp"},"confirm":True,"frame":1,"job":"j","paths":[],"run":"@lua:"+str(lua),"tool":"T","input":"Size","keys":{}}
        server._call(op,args)
    assert {args["op"] for name,args,_ in fake.calls if name=="backup"} == server.bridge.EDIT_OPS


def test_subtitles_srt_waits_for_source_words(tmp_path, monkeypatch):
    calls = []
    transcript = {"segments": [{"words": [{
        "start": "00:00:00:00", "end": "00:00:00:12", "text": "مرحبا"
    }]}]}

    def fake_call(op, args):
        assert op == "subtitle_transcriptions"
        calls.append(args.copy())
        ready = len(calls) > 1
        return {"project": "p", "timeline": "t", "frameRate": 24,
                "timelineStart": 86400, "missing": 0 if ready else 1,
                "startedMediaId": None if ready else "media-1",
                "items": [{"mediaId": "media-1", "name": "voice.mp3",
                           "start": 86400, "end": 86448, "leftOffset": 0,
                           "transcription": transcript if ready else {}}]}

    monkeypatch.setattr(server, "_call", fake_call)
    output = tmp_path / "captions.srt"
    result = server.subtitles_srt(str(output), "p", "t")
    assert result["count"] == 1
    assert "مرحبا" in output.read_text(encoding="utf-8")
    assert len(calls) == 3
    assert calls[0]["startMissing"] is True
    assert "startMissing" not in calls[1]


def test_node_change_tools():
    names = {tool.name for tool in server.mcp._tool_manager.list_tools()}
    assert "fusion_paste" not in names
    assert {"fusion_place_paste", "fusion_delete", "fusion_run"} <= names
    assert server.REQUIRED["fusion_delete"] == {"item", "names"}
    assert "bridge" in server.SPECS["fusion_delete"]
    for name in ("fusion_run", "fusion_delete", "fusion_place_paste"):
        assert "fusion_" in server.DOCS[name]


def test_pack_section_schema_and_dispatch(monkeypatch):
    seen=[]
    monkeypatch.setattr(server,'_call',lambda op,args: seen.append((op,args)) or {'status':'packed'})
    assert server.pack_section(timeline='Timeline 1 - pack test',start=93183,end=93322,name='Yuan')['status']=='packed'
    assert seen==[('pack_section',{'timeline':'Timeline 1 - pack test','start':93183,'end':93322,'name':'Yuan'})]
    assert server.REQUIRED['pack_section']=={'timeline','start','end','name'}
    assert server.SPECS['pack_section']['handles'] is int


@pytest.mark.parametrize('sheet', ['bare-sheet', 'bare-sheet.jpg'])
def test_stills_timeline_frames_and_bare_name(tmp_path, monkeypatch, sheet):
    setup_fake(tmp_path, monkeypatch)
    seen = []
    monkeypatch.setattr(server, '_call', lambda op, args: seen.append((op, args)) or {'path': str(tmp_path/'f.png')})
    result = server.stills([10,20], sheet=sheet)
    assert Path(result['sheet']) == tmp_path/'snaps/bare-sheet.jpg'
    assert seen == [('still', {'frame':10}), ('still', {'frame':20})]
    server.stills([5], item='Compound/Inner', sheet=sheet)
    assert seen[-1] == ('still', {'frame':5, 'item':'Compound/Inner'})


def test_new_tools_and_pack_description(monkeypatch):
    monkeypatch.setattr(server, '_call', lambda op, args: (op,args))
    assert server.timeline_use(name='Test') == ('timeline_use', {'name':'Test'})
    assert server.keys(item='Inner', prefix='S1_') == ('keys', {'item':'Inner','prefix':'S1_'})
    assert 'Timeline 1 or a test copy' in server.DOCS['pack_section']
    assert '- pack test' not in server.DOCS['pack_section']
