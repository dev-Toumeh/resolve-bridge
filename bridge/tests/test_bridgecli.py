import subprocess
import sys
import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bridgecli


class BridgeCliTests(unittest.TestCase):
    def test_generated_lua_compiles(self):
        cases = [("read", dict(tool="Blur1", all=False)),
                 ("sample", dict(tool="Blur1", input_id="Blur", start=1, end=10, step=2)),
                 ("links", dict(tool="Blur1"))]
        for cmd, args in cases:
            with self.subTest(command=cmd):
                code = bridgecli.make_lua(cmd, args)
                env = {**os.environ, "LUA_SOURCE": code}
                subprocess.run(["luajit", "-e", "assert(loadstring('return ' .. os.getenv('LUA_SOURCE')))"], check=True, env=env)


    def test_arguments(self):
        self.assertTrue(bridgecli.parser().parse_args(["read", "Tool", "--all"]).all)
        a = bridgecli.parser().parse_args(["sample", "Tool", "Size", "2", "12", "--step", "3"])
        self.assertEqual((a.tool, a.input_id, a.start, a.end, a.step), ("Tool", "Size", 2, 12, 3))
        self.assertEqual(bridgecli.parser().parse_args(["stills", "1", "2", "3", "--sheet", "x.png"]).frames, [1, 2, 3])


    def test_contact_sheet(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td); paths = []
            for n, color in enumerate(("red", "green", "blue")):
                p = tmp_path / f"{n}.png"; Image.new("RGB", (80, 40), color).save(p); paths.append(p)
            out = tmp_path / "sheet.png"
            bridgecli.sheet(paths, [10, 20, 30], out)
            with Image.open(out) as im:
                self.assertEqual(im.size, (3 * 480 + 4 * 12, 1 * (270 + 36) + 2 * 12))


if __name__ == "__main__":
    unittest.main()

