"""The Roku channel's app logos: a list in the package, not a file system check while the scene draws (#307).

logoFor() runs while a design's app tiles are drawn. Asking roFileSystem there slowed the render thread, so
make-assets.py writes images/logos.json (the packages that have a logo) and the scene reads it once in init.
"""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHANNEL = os.path.join(ROOT, "roku", "channel")
SCENE = os.path.join(CHANNEL, "components", "HomeScene.brs")
LOGOS = os.path.join(CHANNEL, "images", "logos")
MANIFEST = os.path.join(CHANNEL, "images", "logos.json")
MAKE = os.path.join(ROOT, "roku", "make-assets.py")


class RokuLogosTest(unittest.TestCase):
    def test_manifest_lists_every_bundled_logo(self):
        with open(MANIFEST) as f:
            listed = json.load(f)
        pngs = sorted(n[:-4] for n in os.listdir(LOGOS) if n.endswith(".png"))
        self.assertEqual(sorted(listed), pngs)

    def test_make_assets_writes_the_manifest(self):
        src = open(MAKE, encoding="utf-8").read()
        body = src.split("def logos():", 1)[1].split("\ndef ", 1)[0]
        self.assertIn('"logos.json"', body)

    def test_logo_for_reads_the_list_not_the_file_system(self):
        src = open(SCENE, encoding="utf-8").read()
        init = src.split("sub init()", 1)[1].split("\nend sub", 1)[0]
        self.assertIn('readJson("pkg:/images/logos.json")', init)
        body = src.split("function logoFor(", 1)[1].split("\nend function", 1)[0]
        self.assertIn("m.logoSet.DoesExist(a.package)", body)
        # the fallback (an older package) is the only place the file system is asked
        self.assertLessEqual(len(re.findall(r"roFileSystem", body)), 1)

    def test_package_can_ship_the_manifest(self):
        src = open(os.path.join(ROOT, "roku", "build.py"), encoding="utf-8").read()
        self.assertNotIn("images/logos.json", src, "build.py must not leave the manifest out")


if __name__ == "__main__":
    unittest.main()
