"""Lane A, 4 Dec 2026 (0.13.31): switch-on by the Helper is part of setup. Pretend TVs only; the page in Playwright where it is installed."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ.setdefault("COUCHTV_SETUP_HOME", tempfile.mkdtemp())

import ui_harness as uh  # noqa: E402
from couchtv_setup import autostart, server  # noqa: E402
from couchtv_setup.helper import config as hconfig  # noqa: E402
from unittest import mock  # noqa: E402

PW, BROWSER = uh.chromium()


def step(pg):
    return pg.evaluate("(document.querySelector('section:not([hidden])') || {dataset: {}}).dataset.step")


@unittest.skipUnless(BROWSER, "Playwright's Chromium is not installed")
class LinkedJourney(unittest.TestCase):
    """Account, linked TV, Connect everything, All set: the tick is there, ticked, and the helper already watches the TV."""

    def open(self, harness):
        harness.start()
        self.addCleanup(harness.stop)
        self.h = harness
        ctx = BROWSER.new_context(viewport={"width": 1440, "height": 900})
        self.addCleanup(ctx.close)
        pg = ctx.new_page()
        self.errors = []
        pg.on("pageerror", lambda e: self.errors.append(str(e)))
        pg.goto(harness.url)
        pg.wait_for_selector("#setup-start")
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        return pg

    def install(self, pg):
        pg.wait_for_selector("#acct-box:not([hidden])")
        pg.fill("#acct-code", "ABCD-EFGH")
        pg.click("#acct-go")
        pg.wait_for_selector("#link-ask:not([hidden])")
        pg.click("#link-ask-yes")
        pg.wait_for_selector("#link-ask", state="hidden")
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc")
        pg.locator("#found .tvc").nth(0).get_by_role("button", name="Set up this TV").click()
        pg.wait_for_selector('section[data-step="plan"]:not([hidden]), section[data-step="link"]:not([hidden])', timeout=20000)
        if step(pg) == "link":
            pg.click("#lk-skip")
        pg.wait_for_selector('section[data-step="plan"]:not([hidden])', timeout=20000)
        pg.click("#setup-go")
        pg.wait_for_selector('section[data-step="tidy"]:not([hidden])', timeout=30000)
        pg.click("#tidy-skip")

    def says(self, pg, words):
        for _ in range(50):
            if words in pg.inner_text("#wake-line"):
                return
            pg.wait_for_timeout(200)
        self.fail(f"#wake-line never said {words!r}: {pg.inner_text('#wake-line')!r}")

    def shown(self, pg, section, words):
        """The line on this screen is on show (not only in the page's text) and says `words`."""
        line = pg.locator(f'section[data-step="{section}"] .wake-copy-line')
        for _ in range(50):
            if line.is_visible() and words in line.inner_text():
                return
            pg.wait_for_timeout(200)
        self.fail(f"the line on {section} is not on show with {words!r}: visible={line.is_visible()} text={line.inner_text()!r}")

    def box(self, pg, section):
        return pg.locator(f'section[data-step="{section}"] .wake-box')

    def test_the_tick_is_applied_at_once_and_shown_on_every_screen_of_the_linked_path(self):
        pg = self.open(uh.Harness(stub=uh.stub_account(), power_manual=True, found=[uh.thing("sonos", "Sonos speakers", "ready", count=2)]))
        self.install(pg)
        pg.wait_for_selector('section[data-step="poweron"]:not([hidden])', timeout=30000)
        # applied by Setup itself: before Done, before Close setup
        self.assertEqual(len(hconfig.load()["wake_tvs"]), 1)
        self.assertEqual(hconfig.load()["mode"], "helper")
        self.assertTrue(self.box(pg, "poweron").is_visible())
        self.assertTrue(self.box(pg, "poweron").is_checked())
        # untick and tick again on this screen: each says its own line, on show
        self.box(pg, "poweron").uncheck()
        self.shown(pg, "poweron", "Couch TV opens when you press Home")
        self.box(pg, "poweron").check()
        self.shown(pg, "poweron", "Couch TV Helper will open")
        self.assertEqual(len(hconfig.load()["wake_tvs"]), 1)
        pg.click("#power-go")
        pg.wait_for_selector('section[data-step="connect"]:not([hidden])', timeout=30000)
        self.assertTrue(self.box(pg, "connect").is_visible())
        self.assertTrue(self.box(pg, "connect").is_checked())
        self.box(pg, "connect").uncheck()
        self.shown(pg, "connect", "Couch TV opens when you press Home")
        self.box(pg, "connect").check()
        self.shown(pg, "connect", "Couch TV Helper will open")
        self.assertEqual(len(hconfig.load()["wake_tvs"]), 1)
        pg.click("#cn-go")
        pg.wait_for_selector('section[data-step="connect-done"]:not([hidden])', timeout=30000)
        self.assertTrue(self.box(pg, "connect-done").is_visible())
        self.assertTrue(self.box(pg, "connect-done").is_checked())
        # it can be unticked here, and the TV leaves the helper's list
        self.box(pg, "connect-done").uncheck()
        self.says(pg, "Couch TV opens when you press Home")
        self.shown(pg, "connect-done", "Couch TV opens when you press Home")
        self.assertEqual(hconfig.load()["wake_tvs"], [])
        self.box(pg, "connect-done").check()
        self.says(pg, "Couch TV Helper will open")
        self.shown(pg, "connect-done", "Couch TV Helper will open")      # re-ticking after an untick shows the line again
        self.assertEqual(len(hconfig.load()["wake_tvs"]), 1)
        pg.click("#cd-home")
        pg.wait_for_selector('section[data-step="done"]:not([hidden])')
        self.assertTrue(pg.is_checked("#wake-on"))
        # the same on All set: untick says Home opens it, re-tick says the helper will, both on show
        pg.uncheck("#wake-on")
        self.says(pg, "Couch TV opens when you press Home")
        self.assertTrue(pg.is_visible("#wake-line"))
        self.assertEqual(hconfig.load()["wake_tvs"], [])
        pg.check("#wake-on")
        self.says(pg, "Couch TV Helper will open")
        self.assertTrue(pg.is_visible("#wake-line"), "re-ticking after an untick shows the line again")
        self.assertEqual(len(hconfig.load()["wake_tvs"]), 1)

    def test_airtouch_shows_a_connect_button_that_connects_it(self):
        from couchtv_setup import smarthome
        pg = self.open(uh.Harness(stub=uh.stub_account(), found=[uh.thing("airtouch", "AirTouch air con", "ready")]))
        with mock.patch.object(smarthome, "airtouch_use", lambda a: {"zones": [1, 2]}):
            self.install(pg)
            pg.wait_for_selector('section[data-step="connect"]:not([hidden])', timeout=30000)
            row = pg.locator('#cn-list li[data-kind="airtouch"]')
            row.wait_for()
            self.assertEqual(row.get_by_role("button", name="Connect").count(), 1)
            row.get_by_role("button", name="Connect").click()
            for _ in range(50):
                if "connected" in (row.get_attribute("class") or ""):
                    break
                pg.wait_for_timeout(200)
            self.assertIn("connected", row.get_attribute("class"))
            self.assertEqual(row.locator(".tk").count(), 1)

    def test_the_plan_and_first_screen_words_match_what_setup_does(self):
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.assertIn("unless you keep it on to open Couch TV every time the TV is switched on", pg.evaluate("document.body.textContent"))
        pg.wait_for_selector("#acct-box:not([hidden])")
        pg.fill("#acct-code", "ABCD-EFGH")
        pg.click("#acct-go")
        pg.wait_for_selector("#link-ask:not([hidden])")
        pg.click("#link-ask-yes")
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc")
        pg.locator("#found .tvc").nth(0).get_by_role("button", name="Set up this TV").click()
        pg.wait_for_selector('section[data-step="plan"]:not([hidden]), section[data-step="link"]:not([hidden])', timeout=20000)
        if step(pg) == "link":
            pg.click("#lk-skip")
        pg.wait_for_selector('section[data-step="plan"]:not([hidden])', timeout=20000)
        plan = pg.evaluate("document.querySelector('section[data-step=plan]').textContent")
        self.assertNotIn("until you press Done", plan)
        for part in ("adds a start-up item", "runs the Couch TV Helper", "keeps this computer awake while it is plugged in", "untick it any time"):
            self.assertIn(part, plan)

    def test_a_tv_the_person_unticked_before_stays_unticked(self):
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        hconfig.remember_untick("192.0.2.21")
        self.install(pg)
        pg.wait_for_selector('section[data-step="connect"]:not([hidden])', timeout=30000)
        self.assertFalse(self.box(pg, "connect").is_checked())
        self.assertEqual(hconfig.load()["wake_tvs"], [])
        pg.click("#cn-skip")
        pg.wait_for_selector('section[data-step="done"]:not([hidden])')
        pg.click("#close-top")                              # Close setup does not apply it behind their back
        pg.wait_for_timeout(500)
        self.assertEqual(hconfig.load()["wake_tvs"], [])

    def test_run_from_downloads_the_line_says_move_it(self):
        from couchtv_setup import placement
        with mock.patch.object(placement, "needs_move", lambda *a, **k: True):
            pg = self.open(uh.Harness(stub=uh.stub_account(), power_manual=True))
            self.install(pg)
            pg.wait_for_selector('section[data-step="poweron"]:not([hidden])', timeout=30000)
            pg.click("#power-go")
            pg.wait_for_selector('section[data-step="connect"]:not([hidden])', timeout=30000)
            for _ in range(50):
                if "Applications folder" in pg.inner_text('section[data-step="connect"]'):
                    break
                pg.wait_for_timeout(200)
        self.assertIn("On for now. Move Couch TV Setup to your Applications folder, then open it from there, so it starts with this computer.",
                      pg.inner_text('section[data-step="connect"]'))

    def test_setup_says_it_switched_it_on_when_it_did(self):
        pg = self.open(uh.Harness(stub=uh.stub_account(), power_manual=True))
        self.install(pg)
        pg.wait_for_selector('section[data-step="poweron"]:not([hidden])', timeout=30000)
        for _ in range(50):
            if "Setup switched this on" in pg.inner_text('section[data-step="poweron"]'):
                break
            pg.wait_for_timeout(200)
        self.assertIn("Setup switched this on. It added Couch TV Helper to this computer's start-up items and keeps this computer awake while it is plugged in. Untick it any time.",
                      pg.inner_text('section[data-step="poweron"]'))

    def test_a_person_who_turned_the_helper_off_is_left_alone(self):
        h = uh.Harness(stub=uh.stub_account())
        pg = self.open(h)
        hconfig.turn_off()
        self.install(pg)
        pg.wait_for_selector('section[data-step="connect"]:not([hidden])', timeout=30000)
        self.assertEqual(hconfig.load()["wake_tvs"], [])
        self.assertFalse(self.box(pg, "connect").is_checked())


class ServerSide(unittest.TestCase):
    def test_wake_default_applies_the_tv_at_the_end_of_setup(self):
        src = open(os.path.join(os.path.dirname(HERE), "couchtv_setup", "server.py"), encoding="utf-8").read()
        self.assertIn("_apply_wake(tv)", src)
        self.assertIn('r["autostart"]["wake_default"] and not r["autostart"]["helper_declined"]', src)

    def test_the_test_words_are_true_again(self):
        src = open(os.path.join(os.path.dirname(HERE), "couchtv_setup", "autostart.py"), encoding="utf-8").read()
        self.assertIn("is switched on for you", src)


@unittest.skipUnless(BROWSER, "Playwright's Chromium is not installed")
class HelperScreenPerBrand(unittest.TestCase):
    def test_the_computer_off_line_is_true_for_each_brand(self):
        rows = [uh.row("192.0.2.61", "Den TV", "other", other="Tizen", android=False),
                uh.row("192.0.2.62", "Vidaa TV", "other", other="VIDAA", android=False),
                uh.row("192.0.2.63", "Vizio TV", "other", other="Somethingelse", android=False, helper_kind="vizio")]
        h = uh.Harness(rows=rows).start()
        self.addCleanup(h.stop)
        ctx = BROWSER.new_context(viewport={"width": 1440, "height": 900})
        self.addCleanup(ctx.close)
        pg = ctx.new_page()
        pg.goto(h.url)
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc")
        seen = {}
        for i, name in enumerate(("samsung", "vidaa", "vizio")):
            pg.locator("#found .tvc").nth(i).get_by_role("button", name="Set up the helper").click()
            seen[name] = pg.inner_text("#helper-tv-off")
            pg.click("#back")
            pg.wait_for_selector("#found .tvc")
        self.assertIn("Open it from the app row", seen["samsung"])
        self.assertNotIn("app row", seen["vidaa"])             # nothing is installed on a VIDAA: it opens in the TV's browser
        self.assertIn("browser", seen["vidaa"])
        self.assertNotIn("app row", seen["vizio"])
        pg.locator("#found .tvc").nth(2).get_by_role("button", name="Set up the helper").click()
        lines = pg.inner_text("#helper-tv-list")
        self.assertIn("guide on GitHub", lines)
        self.assertNotIn("does not open", lines)


class Connect(unittest.TestCase):
    def test_airtouch_has_its_own_connect_and_speakers_say_where_they_play(self):
        from couchtv_setup import connectview
        at = connectview.row({"kind": "airtouch", "name": "AirTouch air con", "state": "ready"})
        self.assertEqual((at["state"], at["step"]["label"], at["counted"]), ("needs_step", "Connect", False))
        done = connectview.row({"kind": "airtouch", "name": "AirTouch air con", "state": "connected"})
        self.assertEqual((done["state"], done["counted"]), ("connected", True))
        for kind in ("sonos", "chromecast", "airplay"):
            r = connectview.row({"kind": kind, "name": kind, "state": "ready"})
            self.assertEqual((r["state"], r["note"], r["counted"]), ("found", "Found. Plays through Home Assistant.", False))
        js = open(os.path.join(os.path.dirname(HERE), "couchtv_setup", "web", "connect.js"), encoding="utf-8").read()
        self.assertIn("Found. Plays through Home Assistant.", js)
        self.assertIn('a === "airtouch"', js)


class Words(unittest.TestCase):
    """Row 17: what a person sees in Setup carries none of the words that say a thing cannot be done."""
    BANNED = (r"\bcannot\b", r"can't", r"can\u2019t", r"not supported", r"not possible", r"\bwill not\b", r"won't", r"coming soon", r"\bbeta\b",
              r"[\u2013\u2014]")

    def test_the_pages_and_the_helper_menu_use_plain_words(self):
        import re
        web = os.path.join(os.path.dirname(HERE), "couchtv_setup", "web")
        for name in ("index.html", "app.js", "connect.js", "smart.js", "live.js", "perms.js", "tidy.js"):
            text = open(os.path.join(web, name), encoding="utf-8").read()
            text = re.sub(r"(?m)^\s*//.*$", "", text)
            text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
            for pat in self.BANNED:
                self.assertIsNone(re.search(pat, text, re.I), f"{name}: {pat}")

    def test_the_extras_screen_and_the_readme_name_switch_on(self):
        root = os.path.dirname(HERE)
        html = open(os.path.join(root, "couchtv_setup", "web", "index.html"), encoding="utf-8").read()
        self.assertIn("Opens Couch TV when you switch the TV on", html)
        self.assertIn("Couch TV works on its own. A computer that stays on also opens it every time you switch the TV on.", html)
        self.assertNotIn("The TV needs no computer", html)
        readme = open(os.path.join(root, "README.md"), encoding="utf-8").read()
        for old in ("(not yet tried on a real Roku)", "Not through this app", "Vega OS cannot install apps", "The last screen asks", "off until you pick it"):
            self.assertNotIn(old, readme)
        self.assertIn("Keep this computer on so Couch TV opens when the TV turns on to its home", readme)


class OtherTvs(unittest.TestCase):
    """Row 4: VIDAA, Panasonic, Philips, VIZIO and TiVo OS are found by their ports and go to the Couch TV Helper."""

    def test_classify_in_check_tvs_order(self):
        from couchtv_setup import finder
        self.assertEqual(finder.classify_other({36669}), "vidaa")
        self.assertEqual(finder.classify_other({36668}), "vidaa")
        self.assertEqual(finder.classify_other({55000}), "panasonic")
        self.assertEqual(finder.classify_other({1925}), "philips")
        self.assertEqual(finder.classify_other({1926, 1925}), "philips")
        self.assertEqual(finder.classify_other({56789}), "tivo")
        self.assertEqual(finder.classify_other({9000}), None)                 # port 9000 alone is not a VIZIO
        self.assertEqual(finder.classify_other({9000}, vizio_ok=True), "vizio")
        self.assertEqual(finder.classify_other({7345}, vizio_ok=True), "vizio")
        self.assertEqual(finder.classify_other({36669, 55000}), "vidaa")      # check-tv.py's order
        self.assertEqual(finder.classify_other(set()), None)

    def test_only_the_addresses_given_are_knocked_and_a_vizio_needs_the_smartcast_read(self):
        from couchtv_setup import finder
        asked = []
        up = {("192.0.2.31", 36669), ("192.0.2.32", 9000), ("192.0.2.33", 9000), ("192.0.2.34", 55000)}

        def knock(ip, port):
            asked.append(ip)
            return (ip, port) in up
        got = finder.find_others(["192.0.2.31", "192.0.2.32", "192.0.2.33", "192.0.2.34", "8.8.8.8"], knock_fn=knock,
                                 smartcast_fn=lambda ip, p: ip == "192.0.2.33")
        self.assertEqual(got, {"192.0.2.31": "vidaa", "192.0.2.33": "vizio", "192.0.2.34": "panasonic"})
        self.assertNotIn("8.8.8.8", asked)
        self.assertEqual(set(asked), {"192.0.2.31", "192.0.2.32", "192.0.2.33", "192.0.2.34"})

    def test_merge_lists_them_as_needing_the_helper_and_leaves_android_alone(self):
        from couchtv_setup import finder
        rows = finder.merge([], [("192.0.2.31", 36669), ("192.0.2.35", 6466), ("192.0.2.35", 55000), ("192.0.2.36", 8002)], {}, {}, {},
                            {"192.0.2.31": "vidaa", "192.0.2.35": "panasonic", "192.0.2.36": "panasonic"})
        by = {r["ip"]: r for r in rows}
        self.assertEqual((by["192.0.2.31"]["status"], by["192.0.2.31"]["helper_kind"]), ("other", "vidaa"))
        self.assertNotIn("192.0.2.35", by if by["192.0.2.35"]["status"] == "other" else {})     # an Android TV is set up as before
        self.assertIsNone(by["192.0.2.35"]["helper_kind"])
        self.assertIsNone((by.get("192.0.2.36") or {}).get("helper_kind"))                                  # a Samsung port wins: not called a Panasonic

    def test_the_helper_knows_the_kinds_and_the_bridge_gets_them(self):
        data = tempfile.mkdtemp()
        for n, kind in enumerate(("vidaa", "panasonic", "philips", "vizio", "tivo")):
            self.assertTrue(hconfig.needs_helper(kind))
            hconfig.add_tv("192.0.2." + str(41 + n), kind, kind.capitalize() + " TV", data)
        cfg = hconfig.load(data)
        self.assertEqual(sorted(t["kind"] for t in cfg["tvs"]), ["panasonic", "philips", "tivo", "vidaa", "vizio"])
        bridge = hconfig.bridge_config({}, cfg)
        self.assertEqual(sorted(t["kind"] for t in bridge["tvs"]), ["panasonic", "philips", "tivo", "vidaa", "vizio"])
        self.assertEqual(hconfig.bridge_tv_id({}, cfg, "192.0.2.41"), "vidaa-tv")
        self.assertIsNone(hconfig.bridge_tv_id({}, cfg, "192.0.2.99"))
        self.assertFalse(hconfig.needs_helper("android"))

    def test_the_pin_goes_to_the_helpers_bridge_on_this_computer(self):
        import io
        import json as _json
        hconfig.add_tv("192.0.2.45", "vidaa", "Den TV")
        sent = []

        class Said(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def urlopen(req, timeout=None):
            sent.append((req.full_url, _json.loads(req.data.decode()), req.headers.get("Authorization")))
            return Said(_json.dumps({"ok": True, "step": "pin"} if not _json.loads(req.data.decode()) else {"ok": True, "paired": True}).encode())
        with mock.patch.object(server.urllib.request, "urlopen", urlopen), mock.patch.object(server, "_known", lambda: {}):
            first = server.api("POST", "/api/helper/pair", {"ip": "192.0.2.45", "kind": "vidaa"})
            second = server.api("POST", "/api/helper/pair", {"ip": "192.0.2.45", "kind": "vidaa", "pin": "1234"})
        self.assertEqual(first, {"step": "pin"})
        self.assertEqual(second, {"paired": True})
        self.assertTrue(sent[0][0].startswith("http://127.0.0.1:") and "/api/vidaa/pair?tv=den-tv" in sent[0][0])
        self.assertEqual(sent[1][1], {"pin": "1234"})
        self.assertTrue(sent[0][2].startswith("Bearer "))
        from couchtv_setup.tv import TvError
        for bad in ({"ip": "192.0.2.45", "kind": "roku"}, {"ip": "192.0.2.45", "kind": "vidaa", "pin": "ab; rm"}, {"ip": "8.8.8.8", "kind": "vidaa"},
                    {"ip": "192.0.2.99", "kind": "vidaa"}):
            with self.assertRaises(TvError):
                server.api("POST", "/api/helper/pair", bad)

    def test_the_page_shows_the_pin_box_on_the_helper_screen(self):
        root = os.path.dirname(HERE)
        html = open(os.path.join(root, "couchtv_setup", "web", "index.html"), encoding="utf-8").read()
        js = open(os.path.join(root, "couchtv_setup", "web", "app.js"), encoding="utf-8").read()
        self.assertIn('id="helper-pin-box"', html.split('data-step="helper-tv"')[1].split("</section>")[0])
        for kind in ("vidaa", "panasonic", "philips", "vizio", "tivo"):
            self.assertIn(kind, js)
        self.assertIn("/api/helper/pair", js)


if __name__ == "__main__":
    unittest.main()
