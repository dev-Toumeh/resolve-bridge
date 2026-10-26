"""In-process fake mailbox endpoint used by offline MCP tests."""
import json
import os
from pathlib import Path

class FakeBridge:
    def __init__(self, root):
        self.root=Path(root)
        self.mailbox=self.root/"mailbox"; self.mailbox.mkdir(parents=True)
        self.prefs=self.root/"Fusion.prefs"; self.prefs.write_text("return {}")
        self.projects=self.root/"projects"; self.projects.mkdir()
        os.environ.update(CLAUDE_BRIDGE_MAILBOX=str(self.mailbox),CLAUDE_BRIDGE_PREFS=str(self.prefs),CLAUDE_BRIDGE_PROJECTS=str(self.projects))
        self.calls=[]
    def state(self): return {"Status":"running","Beat":9999999999,"Next":1,"Response":""}
    def call(self,op,args,timeout,quiet=False):
        self.calls.append((op,args,timeout))
        if op=="fusion_run":
            code=args.get("run","")
            if "samples=rows" in code:
                return {"ok":True,"result":{"tool":"X","input":"Y","samples":[{"frame":1,"value":0},{"frame":2,"value":1}]}}
            if "inputs=ins,outputs=outs" in code: return {"ok":True,"result":{"inputs":[],"outputs":[]}}
        if op=="still": return {"ok":True,"result":{"path":str(self.root/"fake.png")}}
        return {"ok":True,"result":{"op":op,"args":args}}
