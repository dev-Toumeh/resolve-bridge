#!/usr/bin/env python3
"""CLI for the local frames page."""
import argparse, json, os, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import frames_server

def port_default(): return int(os.getenv("FRAMES_PORT", "1745"))
def data_default(): return Path(os.getenv("FRAMES_DATA", str(frames_server.DEFAULT_DATA)))
def open_default(): return os.getenv("FRAMES_OPEN") == "1"

def request(url, data=None):
    raw=None if data is None else json.dumps(data).encode()
    req=urllib.request.Request(url,data=raw,headers={"Content-Type":"application/json"} if raw else {})
    with urllib.request.urlopen(req,timeout=3) as r:return json.loads(r.read())

def ensure(port,data,open_browser=False,journal=None):
    base=f"http://127.0.0.1:{port}"
    try: request(base+"/api/state");return
    except Exception: pass
    log=(HERE/"server.log").open("a")
    subprocess.Popen([sys.executable,str(HERE/"frames_server.py"),"--port",str(port),"--data",str(data)]+(["--open"] if open_browser else [])+(["--journal",str(journal)] if journal is not None else []),stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
    for _ in range(30):
        try:request(base+"/api/state");return
        except Exception:time.sleep(.1)
    raise RuntimeError("frames server did not start")

def main(argv=None):
    p=argparse.ArgumentParser();p.add_argument("--port",type=int,default=port_default());p.add_argument("--data",default=str(data_default()))
    p.add_argument("--open",action="store_true",default=open_default());sp=p.add_subparsers(dest="command",required=True)
    a=sp.add_parser("ask");a.add_argument("title");a.add_argument("fields",nargs="+")
    w=sp.add_parser("wait");w.add_argument("id");w.add_argument("--timeout",type=float,default=0)
    g=sp.add_parser("get");g.add_argument("section",nargs="?",default="")
    u=sp.add_parser("used");u.add_argument("id")
    s=sp.add_parser("seed");s.add_argument("file")
    x=p.parse_args(argv);data=Path(x.data);base=f"http://127.0.0.1:{x.port}"
    if x.command=="seed":
        seeded=not data.exists()
        if seeded:
            seed=json.loads(Path(x.file).read_text(encoding="utf-8"));frames_server.write_data(data,{"video":"gulf_trains","frames":seed,"requests":[]})
        print(json.dumps({"data":str(data),"seeded":seeded}));return
    ensure(x.port,data,x.open)
    if x.command=="ask":
        fields=[]
        for spec in x.fields:
            key, label=spec.split("=",1); suggested=None
            if ":" in label:
                label,n=label.rsplit(":",1)
                try:suggested=int(n)
                except ValueError:pass
            fields.append({"key":key,"label":label,"suggested":suggested})
        print(json.dumps(request(base+"/api/requests",{"title":x.title,"fields":fields}),ensure_ascii=False));return
    if x.command=="wait":
        start=time.monotonic()
        while True:
            d=request(base+"/api/state");r=next((r for r in d["requests"] if r["id"]==x.id),None)
            if r and r["status"] in ("answered","used"):
                print(json.dumps({f["key"]:f["value"] for f in r["fields"]},ensure_ascii=False));return
            if x.timeout and time.monotonic()-start>=x.timeout:raise SystemExit(1)
            time.sleep(.25)
    if x.command=="get":
        d=request(base+"/api/state"); print(json.dumps({"frames":[r for r in d["frames"] if not x.section or r.get("section")==x.section],"requests":[r for r in d["requests"] if r["status"]=="open"]},ensure_ascii=False));return
    if x.command=="used": print(json.dumps(request(base+f"/api/requests/{x.id}/used",{}),ensure_ascii=False));return

if __name__=="__main__":main()
