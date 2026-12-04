"""LG content deep links: catalogue apps, launch_fields, and launch_package kwargs."""
import ast
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bridge"))

import apps
import custom_cards


class CatalogueTests(unittest.TestCase):
    def test_nordic_apps_in_catalogue(self):
        for aid, lid in (
            ("drtv", "dk.dr.drtv.webos2"),
            ("skyshowtime", "com.skyshowtime.tv"),
            ("viaplay", "viaplay-lg"),
            ("tv2-play", "tv2play"),
        ):
            self.assertIn(aid, apps.BY_ID)
            self.assertIn(lid, (apps.WEBOS.get(aid) or {}).get("ids", []))
            self.assertEqual(apps.WEBOS_TO_PACKAGE[lid], apps.BY_ID[aid]["package"])

    def test_fixture_cards_clean(self):
        path = os.path.join(ROOT, "tests", "fixtures", "lg-deeplink-cards.json")
        with open(path) as f:
            import json
            cards = custom_cards.clean(json.load(f))
        self.assertEqual(cards[0]["app"], "lg.dk.dr.drtv.webos2")
        self.assertIn("fantus-og-maskinerne_278022", cards[0]["contentTarget"])
        self.assertEqual(cards[1]["app"], "lg.com.skyshowtime.tv")
        self.assertNotIn("contentTarget", cards[1])


class LaunchSignatureTests(unittest.TestCase):
    def test_lg_launch_package_takes_content(self):
        with open(os.path.join(ROOT, "bridge", "lg.py")) as f:
            src = f.read()
        tree = ast.parse(src)
        found = False
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == "LGTV":
                for item in node.body:
                    if isinstance(item, ast.AsyncFunctionDef) and item.name == "launch_package":
                        names = [a.arg for a in item.args.args]
                        self.assertIn("content_id", names)
                        self.assertIn("params", names)
                        found = True
        self.assertTrue(found)

    def test_webos_js_exports_launch_content(self):
        with open(os.path.join(ROOT, "lg", "app", "webos.js")) as f:
            src = f.read()
        self.assertIn("function launchContent(", src)
        self.assertIn("launchContent: launchContent", src)


if __name__ == "__main__":
    unittest.main()
