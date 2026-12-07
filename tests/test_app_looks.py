"""Your own name and icon on an app tile (#320): home.app_looks in config.json and Home settings'
app_looks, checked by the bridge. Only the input tiles' icons; a picture only from config.json, only as a
file inside the TV app, never a web address."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bridge"))
import config
import server


class AppLooksConfigTests(unittest.TestCase):
    def test_off_by_default(self):
        self.assertNotIn("app_looks", config._home({}))
        self.assertNotIn("app_looks", server.clean_settings({}))

    def test_the_issue_example(self):
        h = config._home({"app_looks": {"com.cvte.tv.tiflauncher": {"name": "PS5", "icon": "ps5"}}})
        self.assertEqual(h["app_looks"], {"com.cvte.tv.tiflauncher": {"name": "PS5", "icon": "ps5"}})

    def test_known_icons_only(self):
        for icon in config.INPUT_ICONS:
            self.assertEqual(config.app_looks({"a.b": {"icon": icon}}), {"a.b": {"icon": icon}})
        for bad in ("PS5", "playstation", "", 5, None, "<svg/>"):
            with self.subTest(icon=bad):
                self.assertEqual(config.app_looks({"a.b": {"icon": bad}}), {"a.b": {}})

    def test_the_same_icons_as_inputs(self):
        self.assertEqual(config._inputs([{"port": 1, "label": "PC", "icon": "pc"}])[0]["icon"], "pc")
        self.assertEqual(config._inputs([{"port": 1, "label": "X", "icon": "nope"}])[0]["icon"], "hdmi")

    def test_names(self):
        out = config.app_looks({"a.b": {"name": "  Play   Station  "}, "c.d": {"name": "x" * 50}, "e.f": {"name": 5}, "g.h": {"name": "   "}})
        self.assertEqual(out["a.b"], {"name": "Play Station"})
        self.assertEqual(out["c.d"], {"name": "x" * 30})
        self.assertEqual(out["e.f"], {})
        self.assertEqual(out["g.h"], {})

    def test_pictures_are_files_inside_the_app(self):
        good = "backgrounds/mine/ps5.svg"
        self.assertEqual(config.app_looks({"a.b": {"image": good}}), {"a.b": {"image": good}})
        for bad in ("https://example.com/ps5.png", "//example.com/ps5.png", "../secret.png", "/sdcard/x.png",
                    "data:image/png;base64,AAAA", "javascript:alert(1)//.png", "backgrounds/x.gif", "x.png?y", 5):
            with self.subTest(image=bad):
                self.assertEqual(config.app_looks({"a.b": {"image": bad}}), {"a.b": {}})

    def test_keys_and_shape(self):
        out = config.app_looks({"": {"name": "a"}, "../x": {"name": "a"}, "a b": {"name": "a"}, "com.ok": "PS5",
                                "com.ok2": ["x"], "3201907018807": {"name": "Tizen id"}})
        self.assertEqual(out, {"3201907018807": {"name": "Tizen id"}})
        self.assertEqual(config.app_looks(["a"]), {})
        self.assertEqual(config.app_looks(None), {})
        many = config.app_looks({f"com.app{i}": {"name": "n"} for i in range(100)})
        self.assertEqual(len(many), config.APP_LOOKS_MAX)


class AppLooksSettingsTests(unittest.TestCase):
    def test_settings_keep_names_and_icons_not_pictures(self):
        out = server.clean_settings({"app_looks": {"com.cvte.tv.tiflauncher": {"name": "PS5", "icon": "ps5", "image": "backgrounds/mine/a.png"}}})
        self.assertEqual(out["app_looks"], {"com.cvte.tv.tiflauncher": {"name": "PS5", "icon": "ps5"}})

    def test_settings_drop_bad_values(self):
        self.assertNotIn("app_looks", server.clean_settings({"app_looks": ["x"]}))
        self.assertNotIn("app_looks", server.clean_settings({"app_looks": {"../x": {"name": "y"}}}))
        out = server.clean_settings({"app_looks": {"a.b": {"icon": "https://example.com/a.svg"}}})
        self.assertEqual(out["app_looks"], {"a.b": {}})   # the app's own look, over config.json's

    def test_the_phone_may_change_them(self):
        self.assertIn("app_looks", server.PHONE_PATCH_KEYS)
        self.assertIn("app_looks", server.PHONE_KEYS)


if __name__ == "__main__":
    unittest.main()
