"""Liquid glass dock (home.dock_glass "liquid"): the key rides config.json and /api/settings, the phone page's stand-in
(tv-home/web/mock.js) keeps it, every language has its label, and the look is off unless chosen."""
import os
import re
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "bridge"))
import config  # noqa: E402
import server  # noqa: E402

WEB = os.path.join(ROOT, "tv-home", "web")


def read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


class LiquidDock(unittest.TestCase):
    def test_kept(self):
        for v in ("liquid", "frosted"):
            self.assertEqual(server.clean_settings({"dock_glass": v})["dock_glass"], v)
            self.assertEqual(config._home({"dock_glass": v})["dock_glass"], v)

    def test_anything_else_dropped(self):
        for v in ("clear", "", True, 1, None, "<b>"):
            self.assertNotIn("dock_glass", server.clean_settings({"dock_glass": v}))
            self.assertNotIn("dock_glass", config._home({"dock_glass": v}))

    def test_mock_keeps_the_key(self):
        self.assertIn('"dock_glass"', read("mock.js"))

    def test_every_language_has_the_label(self):
        i18n = read("i18n.js")
        self.assertEqual(i18n.count("dock_mac:"), i18n.count("dock_liquid:"))

    def test_off_unless_chosen(self):
        app = read("app.js")
        self.assertIn('DOCK_LIQUID = DOCK_MAC && (ST.dock_glass || HOME.dock_glass) === "liquid"', app)
        css = read("app.css")
        # every liquid rule waits for html.dock-liquid
        for rule in re.findall(r"^html[^{]*lq-edge[^{]*\{", css, re.M):
            self.assertIn("dock-liquid", rule)

    def test_script_loaded(self):
        self.assertIn('<script src="liquid-edge.js"></script>', read("index.html"))


if __name__ == "__main__":
    unittest.main()
