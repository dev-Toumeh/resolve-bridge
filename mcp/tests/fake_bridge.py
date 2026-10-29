"""Python Studio stub; the MCP tests exercise the real direct-call transport."""
import json
import re
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'bridge'))
import claude_bridge_client as client

class FakeBridge:
    def __init__(self, root):
        self.root = Path(root)
        self.calls = []
        self.data = {}
    def SetData(self, key, value): self.data[key] = value
    def GetData(self, key): return self.data.get(key)
    def Execute(self, source):
        request_id = int(re.search(r"id = (\d+)", source)[1])
        op = json.loads(re.search(r'op = ("[^" ]+")', source)[1])
        args, timeout = self.pending
        answer = self.respond(op, args, timeout)
        self.SetData("ClaudeBridge.Response", json.dumps(dict(answer, id=request_id)))
    def call(self, op, args, timeout, quiet=False):
        self.pending = args, timeout
        return client.direct_call(self, op, args, timeout)
    def respond(self,op,args,timeout,quiet=False):
        self.calls.append((op,args,timeout))
        if op=="fusion_run":
            # Strict like the real bridge: run must be Lua code (sent as "@lua:<file>"),
            # plain text arrives as a string and the bridge refuses it.
            run=args.get("run","")
            if not run.startswith("@lua:") or not Path(run[5:]).is_file():
                return {"ok":False,"error":"args.run: a function(ctx)"}
            code=Path(run[5:]).read_text()
            if "samples=rows" in code:
                return {"ok":True,"result":{"tool":"X","input":"Y","samples":[{"frame":1,"value":0},{"frame":2,"value":1}]}}
            if "inputs=ins,outputs=outs" in code: return {"ok":True,"result":{"inputs":[],"outputs":[]}}
        if op == "still": return {"ok":True,"result":{"path":str(self.root/"fake.png")}}
        if op == "info": return {"ok": True, "result": {"product": "DaVinci Resolve Studio", "version": "21.1.2"}}
        return {"ok":True,"result":{"op":op,"args":args}}
