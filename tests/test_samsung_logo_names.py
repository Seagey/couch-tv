"""samsung/build.py logo_names(): the bundled logo for a store app the TV lists under an id couch-tv does
not know, found by the app's name (an Instagram report from a Samsung owner: "apps show as text not
icons"). Every name points at one logo only, and only at the logo of the app with that name."""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bridge"))
spec = importlib.util.spec_from_file_location("samsung_build", os.path.join(ROOT, "samsung", "build.py"))
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
import apps  # noqa: E402

LOGOS = {n[:-4] for n in os.listdir(os.path.join(ROOT, "remote", "src", "app-logos")) if n.endswith(".png")}


class LogoNames(unittest.TestCase):
    def setUp(self):
        self.names = build.logo_names(LOGOS)

    def test_apps_with_no_checked_tizen_id_get_their_logo(self):
        # ABC iview and SBS On Demand have no Tizen app id in bridge/apps.py; DAZN is an LG only entry
        self.assertEqual(self.names["abciview"], "au.net.abc.iview")
        self.assertEqual(self.names["iview"], "au.net.abc.iview")
        self.assertEqual(self.names["sbsondemand"], "com.sbs.ondemand.tv")
        self.assertEqual(self.names["dazn"], "dazn")
        self.assertEqual(self.names["netflix"], "com.netflix.ninja")
        self.assertEqual(self.names["disneyplus"], "com.disney.disneyplus")

    def test_every_logo_is_a_bundled_file(self):
        for name, logo in self.names.items():
            self.assertIn(logo, LOGOS, name)

    def test_each_name_belongs_to_the_app_with_that_logo(self):
        # worked out again here from bridge/apps.py: the names each logo's own app goes by
        claims = {}
        for app in apps.APPS:
            titles = [app["name"]]
            for table in (apps.WEBOS, apps.ROKU):
                titles += (table.get(app["id"]) or {}).get("names", [])
            for t in titles:
                claims.setdefault(build.plain_name(t), set()).add(app["package"])
        for lg_id, title in apps.WEBOS_ONLY.items():
            claims.setdefault(build.plain_name(title), set()).add(lg_id)
        for name, logo in self.names.items():
            self.assertIn(logo, claims[name], name)
            self.assertEqual(len(claims[name] & LOGOS), 1, name + " is claimed by two logos")

    def test_no_logo_for_an_app_without_one_or_a_system_name(self):
        # Settings and Home are couch-tv entries with no logo; Plex and Peacock have none bundled
        for name in ("settings", "home", "plex", "peacock", "hulu", "youtubetv", "tubi", ""):
            self.assertNotIn(name, self.names)

    def test_a_name_two_logos_claim_is_left_out(self):
        real = list(apps.WEBOS_ONLY.items())
        try:
            apps.WEBOS_ONLY["com.example.other"] = "Netflix"
            names = build.logo_names(LOGOS | {"com.example.other"})
        finally:
            apps.WEBOS_ONLY.clear()
            apps.WEBOS_ONLY.update(real)
        self.assertNotIn("netflix", names)
        self.assertEqual(names["stan"], "au.com.stan.and")

    def test_plain_name_matches_tizen_js(self):
        # tizen.js plain(): lower case letters and digits only
        self.assertEqual(build.plain_name("Disney+"), "disney")
        self.assertEqual(build.plain_name("ABC iview"), "abciview")
        self.assertEqual(build.plain_name("10 play"), "10play")
        self.assertEqual(build.plain_name(None), "")


if __name__ == "__main__":
    unittest.main()
