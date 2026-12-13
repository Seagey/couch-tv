"""config.json "tv_designs": a design for one TV only. The TV named gets it in its config.js and /api/config; the other
TVs (and the default one) get none, so a house's other TVs are not touched."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BRIDGE = os.path.join(HERE, "..", "bridge")


class TvDesigns(unittest.TestCase):
    def run_py(self, cfg):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "config.json")
        with open(p, "w") as f:
            json.dump(cfg, f)
        code = ("import sys, json; sys.path.insert(0, %r); import config; "
                "print(json.dumps([config.public('bedroom').get('design'), config.public('living-room').get('design'), config.public().get('design')]))" % BRIDGE)
        out = subprocess.run([sys.executable, "-c", code], env=dict(os.environ, COUCH_CONFIG=p, COUCH_DATA=d), capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1]), d

    BASE = {"tvs": [{"id": "living-room", "name": "Living"}, {"id": "bedroom", "name": "Bed"}], "default_tv": "living-room"}

    def test_inline_and_file(self):
        got, d = self.run_py(dict(self.BASE, tv_designs={"bedroom": {"v": 1, "background": {"colour": "#112233"}}}))
        self.assertEqual(got[0]["background"]["colour"], "#112233")
        self.assertIsNone(got[1])
        self.assertIsNone(got[2])
        f = os.path.join(d, "d.json")
        with open(f, "w") as fh:
            json.dump({"design": {"v": 1, "background": {"colour": "#445566"}}}, fh)
        got, _ = self.run_py(dict(self.BASE, tv_designs={"bedroom": f}))
        self.assertEqual(got[0]["background"]["colour"], "#445566")
        self.assertIsNone(got[1])

    def test_global_design_still_for_all(self):
        got, _ = self.run_py(dict(self.BASE, design={"v": 1, "background": {"colour": "#010203"}}))
        self.assertEqual([g["background"]["colour"] for g in got], ["#010203"] * 3)


if __name__ == "__main__":
    unittest.main()
