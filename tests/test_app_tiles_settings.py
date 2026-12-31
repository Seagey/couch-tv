"""Your own name and icon for an app tile (ST.app_tiles, #320) survive the bridge's copy of Home settings.

The TV home hands its Home settings to the bridge and takes the bridge's copy back. A key clean_settings does
not know is dropped, so the copy would wipe a tile renamed with the TV remote. It is kept now, checked, and a
good entry comes back exactly as the TV sent it (so the home does not start again for nothing).
"""
import os
import re
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "bridge"))
import server  # noqa: E402


class AppTilesSettingsTests(unittest.TestCase):
    def test_kept_as_sent(self):
        tiles = {"com.cvte.tiflauncher": {"name": "PS5", "icon": "ps5"}, "com.netflix.ninja": {"name": "Films"},
                 "org.example.box": {"icon": "hdmi"}}
        self.assertEqual(server.clean_settings({"app_tiles": tiles})["app_tiles"], tiles)

    def test_absent_stays_absent(self):
        self.assertNotIn("app_tiles", server.clean_settings({}))
        for junk in ("x", ["com.netflix.ninja"], None, 3):
            self.assertNotIn("app_tiles", server.clean_settings({"app_tiles": junk}))

    def test_bad_entries_dropped(self):
        tiles = {"bad package!": {"name": "X"}, "com.a": "not a dict", "com.b": {"icon": "rocket", "name": ""},
                 "com.c": {"name": " padded "}, "com.d": {"name": "two\nlines", "icon": "xbox"},
                 "com.e": {"name": "x" * 41}, "com.f": {"name": "x" * 40, "extra": 1}, "com.g": {"name": 5, "icon": ["ps5"]}}
        self.assertEqual(server.clean_settings({"app_tiles": tiles})["app_tiles"],
                         {"com.d": {"icon": "xbox"}, "com.f": {"name": "x" * 40}})

    def test_limit(self):
        tiles = {"com.app%d" % i: {"icon": "hdmi"} for i in range(250)}
        self.assertEqual(len(server.clean_settings({"app_tiles": tiles})["app_tiles"]), 200)

    def test_same_icons_as_the_tv_home(self):
        js = open(os.path.join(ROOT, "tv-home", "web", "app.js"), encoding="utf8").read()
        icons = re.findall(r'"(\w+)"', re.search(r"var TILE_ICONS = \[([^\]]*)\]", js).group(1))
        self.assertEqual(tuple(icons), server.TILE_ICONS)

    def test_mock_keeps_the_key(self):
        js = open(os.path.join(ROOT, "tv-home", "web", "mock.js"), encoding="utf8").read()
        self.assertIn('"app_tiles"', re.search(r"var BRIDGE_KEYS = \[([^\]]*)\]", js).group(1))

    def test_show_apps_not_made_for_tv_is_kept(self):
        self.assertIs(server.clean_settings({"other_apps": True})["other_apps"], True)
        for junk in ("yes", 1, None):
            self.assertNotIn("other_apps", server.clean_settings({"other_apps": junk}))


if __name__ == "__main__":
    unittest.main()
