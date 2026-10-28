import importlib.util
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import threading
import urllib.request

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import frames_server as fs
import frames


def serve(tmp_path, monkeypatch):
    monkeypatch.setattr(fs, "notify", lambda *args: None)
    path = tmp_path / "data.json"
    server = ThreadingHTTPServer(("127.0.0.1", 0), fs.app(path))
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    return server, path, f"http://127.0.0.1:{server.server_port}"


def post(url, data):
    req = urllib.request.Request(url, json.dumps(data).encode(), {"Content-Type":"application/json"})
    with urllib.request.urlopen(req) as response: return json.loads(response.read())


def test_request_answer_used_and_validation(tmp_path, monkeypatch):
    server, path, base = serve(tmp_path, monkeypatch)
    try:
        r = post(base+"/api/requests", {"title":"Train", "fields":[{"key":"uae.train","label":"Arrives","suggested":12}]})
        answered = post(base+f"/api/requests/{r['id']}/answer", {"values":{"uae.train":16}})
        assert answered["status"] == "answered"
        state=json.loads(path.read_text()); assert state["frames"][0]["frame"]==16 and state["frames"][0]["section"]=="UAE"
        assert post(base+f"/api/requests/{r['id']}/used", {})["status"]=="used"
        try: post(base+"/api/frames", {"id":"bad","frame":"abc"})
        except Exception as e: assert getattr(e,"code",None)==400
        else: assert False, "invalid frame accepted"
    finally: server.shutdown(); server.server_close()


def test_cli_ask_wait_round_trip(tmp_path, monkeypatch, capsys):
    server, path, base = serve(tmp_path, monkeypatch)
    monkeypatch.setattr(frames, "request", lambda url, data=None: post(url, data) if data is not None else json.loads(urllib.request.urlopen(url).read()))
    monkeypatch.setattr(frames, "ensure", lambda *args: None)
    try:
        frames.main(["--port",str(server.server_port),"--data",str(path),"ask","Test","test.a=first frame:100"])
        req=json.loads(capsys.readouterr().out)
        post(base+f"/api/requests/{req['id']}/answer", {"values":{"test.a":103}})
        frames.main(["--port",str(server.server_port),"--data",str(path),"wait",req["id"],"--timeout","2"])
        assert json.loads(capsys.readouterr().out)=={"test.a":103}
    finally: server.shutdown(); server.server_close()


def test_notification_is_safe_when_mocked(monkeypatch):
    calls=[]
    monkeypatch.setattr(fs.subprocess,"run",lambda *a,**k:calls.append(a))
    fs.notify('quote " and slash \\',1)
    assert calls and "osascript" in calls[0][0]
