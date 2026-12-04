"""JustWatch WEBOS deeplinkURL parsing and LG /api/play launch path."""
import json
import os
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bridge"))

import apps
import finder


def _load(name):
    with open(os.path.join(ROOT, "tests", "fixtures", name)) as f:
        return json.load(f)


class WebosParseTests(unittest.TestCase):
    def test_fantus_drtv_has_content_target(self):
        data = _load("justwatch-fantus-webos.json")
        node = data["popularTitles"]["edges"][0]["node"]
        shaped = finder._shape(node)
        drtv = next(p for p in shaped["providers"] if p["service"] == "drtv")
        self.assertTrue(finder.webos_launchable(drtv["webos"]))
        self.assertEqual(drtv["webos"]["id"], "dk.dr.drtv.webos2")
        self.assertIn("fantus-og-maskinerne", drtv["webos"]["params"]["contentTarget"])

    def test_tv2_empty_target_not_launchable(self):
        data = _load("justwatch-masha-webos.json")
        node = data["popularTitles"]["edges"][0]["node"]
        shaped = finder._shape(node)
        tv2 = next((p for p in shaped["providers"] if p["service"] == "tv2-play"), None)
        self.assertIsNotNone(tv2)
        self.assertFalse(finder.webos_launchable(tv2.get("webos")))

    def test_viaplay_webos_launchable(self):
        data = _load("justwatch-masha-webos.json")
        node = data["popularTitles"]["edges"][0]["node"]
        shaped = finder._shape(node)
        via = next(p for p in shaped["providers"] if p["service"] == "viaplay")
        self.assertTrue(finder.webos_launchable(via["webos"]))
        self.assertEqual(via["webos"]["id"], "viaplay-lg")
        self.assertTrue(via["webos"]["params"]["contentTarget"].startswith("https://"))

    def test_nordic_jw_names(self):
        self.assertEqual(apps.BY_JW["drdk"]["id"], "drtv")
        self.assertEqual(apps.BY_JW["viaplay"]["id"], "viaplay")
        self.assertEqual(apps.BY_JW["tv2dk"]["id"], "tv2-play")
        self.assertEqual(apps.BY_JW["skyshowtime"]["id"], "skyshowtime")

    def test_webos_launchable_helpers(self):
        self.assertFalse(finder.webos_launchable(None))
        self.assertFalse(finder.webos_launchable({"id": "x", "params": {"contentTarget": ""}}))
        self.assertTrue(finder.webos_launchable({"id": "x", "params": {"contentTarget": "https://a.b/c"}}))
        self.assertTrue(finder.webos_launchable({"id": "x", "contentId": "m=1"}))


class PlayWebosTests(unittest.IsolatedAsyncioTestCase):
    async def test_play_lg_uses_webos_payload(self):
        import server

        data = _load("justwatch-fantus-webos.json")
        node = data["popularTitles"]["edges"][0]["node"]
        shaped = finder._shape(node)
        drtv = next(p for p in shaped["providers"] if p["service"] == "drtv")
        best = {**shaped, "providers": [drtv]}

        launched = []

        class FakeLG:
            kind = "lg"
            can_read_media = False

            def can_deeplink(self, app):
                return app.get("id") in ("netflix", "youtube", "drtv", "viaplay")

            async def launch_package(self, package, content_id=None, params=None):
                launched.append({"package": package, "content_id": content_id, "params": params})
                return "remote"

            async def wait_for_app(self, pkgs, timeout=10):
                return True

            def require(self):
                pass

        fake = FakeLG()
        with patch.object(server, "tv", fake), \
             patch.object(server, "_adb_lost", return_value=False), \
             patch.object(server, "installed_packages", new=AsyncMock()), \
             patch.object(server.finder, "find", new=AsyncMock(return_value=(best, []))), \
             patch.object(server, "is_installed", return_value=True), \
             patch.object(server, "pkg_of", side_effect=lambda a: a["package"]), \
             patch.object(server, "finish_play", side_effect=lambda *a, **k: {"ok": True, "method": a[2], "note": a[3]}):
            result = await server.play("Fantus and the Machines", service="drtv")
        self.assertEqual(result["method"], "deeplink")
        self.assertEqual(len(launched), 1)
        self.assertIn("fantus-og-maskinerne", launched[0]["params"]["contentTarget"])
        self.assertEqual(launched[0]["package"], "lg.dk.dr.drtv.webos2")

    async def test_play_lg_empty_webos_falls_through(self):
        import server

        data = _load("justwatch-masha-webos.json")
        node = data["popularTitles"]["edges"][0]["node"]
        shaped = finder._shape(node)
        tv2 = next(p for p in shaped["providers"] if p["service"] == "tv2-play")
        best = {**shaped, "providers": [tv2]}

        class FakeLG:
            kind = "lg"
            can_read_media = False

            def can_deeplink(self, app):
                return False

            async def launch_package(self, *a, **k):
                raise AssertionError("webos empty should not launch_package from webos branch")

            async def wait_for_app(self, pkgs, timeout=10):
                return True

            def require(self):
                pass

        with patch.object(server, "tv", FakeLG()), \
             patch.object(server, "_adb_lost", return_value=False), \
             patch.object(server, "installed_packages", new=AsyncMock()), \
             patch.object(server.finder, "find", new=AsyncMock(return_value=(best, []))), \
             patch.object(server, "is_installed", return_value=True), \
             patch.object(server, "pkg_of", side_effect=lambda a: a["package"]), \
             patch.object(server, "search_in_app", new=AsyncMock(return_value=("search", "searched"))), \
             patch.object(server, "finish_play", side_effect=lambda *a, **k: {"ok": True, "method": a[2]}):
            result = await server.play("Masha and the Bear", service="tv2-play")
        self.assertEqual(result["method"], "search")


if __name__ == "__main__":
    unittest.main()
