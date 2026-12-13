"""couchtv://smart: the link that opens Couch TV Setup straight on the Smart home step, for a person whose TVs are
already set up (no TV search, nothing installed on a TV). Link parsing, the intent a running Setup takes, the air
con that already comes from Home Assistant, and, in a real browser (skipped without Playwright), landing on Smart
home and the signed out path that signs in and comes back to Smart home, never to TV setup.
No TV, no network scan and no real Home Assistant is touched."""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ.setdefault("COUCHTV_SETUP_HOME", tempfile.mkdtemp())

import ui_harness as uh  # noqa: E402
from couchtv_setup import linkin, paths, server, smarthome  # noqa: E402
from couchtv_setup.helper import deeplink  # noqa: E402

PW, BROWSER = uh.chromium()


class Parse(unittest.TestCase):
    def test_both_schemes_and_no_kind(self):
        self.assertEqual(deeplink.parse_smart("couchtv://smart"), "")
        self.assertEqual(deeplink.parse_smart("couchtv-setup://smart"), "")
        self.assertEqual(deeplink.parse_smart("COUCHTV://Smart/"), "")

    def test_each_kind(self):
        for k in ("ha", "airtouch", "hue", "pool", "matter"):
            self.assertEqual(deeplink.parse_smart("couchtv://smart?kind=" + k), k)
            self.assertEqual(deeplink.parse_smart("couchtv-setup://smart?kind=" + k.upper()), k)

    def test_an_unknown_kind_still_opens_the_step(self):
        self.assertEqual(deeplink.parse_smart("couchtv://smart?kind=lock"), "")
        self.assertEqual(deeplink.parse_smart("couchtv://smart?kind="), "")

    def test_other_links_are_not_smart_links(self):
        for bad in ("couchtv://helper/on", "couchtv://setup?handoff=ABCD-EFGH", "https://smart", "couchtv://smart/extra",
                    "couchtv://smarter", "", None, "couchtv://[bad"):
            self.assertIsNone(deeplink.parse_smart(bad), bad)

    def test_find_in_the_arguments(self):
        self.assertEqual(deeplink.find_smart(["app", "couchtv://smart?kind=hue"]), "hue")
        self.assertEqual(deeplink.find_smart(["app", "couchtv-setup://smart"]), "")
        self.assertIsNone(deeplink.find_smart(["app"]))
        self.assertIsNone(deeplink.find_smart(["couchtv://smart"]))   # argv[0] is the program

    def test_a_smart_link_is_not_a_helper_or_handoff_link(self):
        self.assertIsNone(deeplink.parse("couchtv://smart"))
        self.assertEqual(server.studio.parse_url("couchtv://smart?kind=ha"), "")


class Intent(unittest.TestCase):
    def setUp(self):
        server.S.intent, server.S.smart_kind = None, ""
        self.addCleanup(lambda: setattr(server.S, "intent", None))

    def test_a_running_setup_takes_it_and_the_page_can_clear_it(self):
        server.api("POST", "/api/helper/intent", {"intent": "smart", "kind": "pool"})
        a = server.api("POST", "/api/account", {})
        self.assertEqual((a["intent"], a["smart_kind"]), ("smart", "pool"))
        server.api("POST", "/api/helper/intent", {"intent": "clear"})
        a = server.api("POST", "/api/account", {})
        self.assertEqual((a["intent"], a["smart_kind"]), (None, ""))

    def test_a_bad_kind_is_dropped_and_helper_still_works(self):
        server.api("POST", "/api/helper/intent", {"intent": "smart", "kind": "../../x"})
        self.assertEqual(server.S.smart_kind, "")
        server.api("POST", "/api/helper/intent", {"intent": "helper"})
        self.assertEqual(server.S.intent, "helper")

    def test_main_hands_the_link_to_a_running_setup_and_stops(self):
        seen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                seen.append((self.path, self.headers.get("X-Setup-Key"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")
        httpd = HTTPServer(("127.0.0.1", 0), H)
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        run = paths.data() / linkin.RUNNING
        run.write_text(json.dumps({"port": httpd.server_address[1], "key": "KEY123", "pid": 1}), encoding="utf-8")
        self.addCleanup(lambda: run.exists() and run.unlink())
        with mock.patch.dict(os.environ, {"COUCHTV_SETUP_NO_BROWSER": "1"}):
            server.main(["app", "couchtv://smart?kind=airtouch"])
        self.assertEqual(seen, [("/api/helper/intent", "KEY123", {"intent": "smart", "kind": "airtouch"})])

    def test_main_with_no_running_setup_starts_its_own_on_smart_home(self):
        run = paths.data() / linkin.RUNNING
        if run.exists():
            run.unlink()

        class Stop(Exception):
            pass

        def httpd(*a, **kw):
            raise Stop()
        with mock.patch.object(server, "Httpd", httpd), mock.patch.object(server.linkin, "register_windows", lambda: None):
            with self.assertRaises(Stop):
                server.main(["app", "couchtv-setup://smart?kind=ha"])
        self.assertEqual((server.S.intent, server.S.smart_kind), ("smart", "ha"))
        self.assertIsNone(server.S.handoff)     # not a "Set up my TV" code


class AirFromHa(unittest.TestCase):
    def setUp(self):
        smarthome.SM.reset()
        self.addCleanup(smarthome.SM.reset)

    def test_nothing_connected_asks_as_before(self):
        self.assertFalse(smarthome.air_from_ha(None))
        self.assertFalse(smarthome.air_from_ha({"tvs": []}))
        self.assertFalse(smarthome.air_from_ha({"ha": {"connected": True, "climate": 0}}))

    def test_the_account_says_home_assistant_provides_climate(self):
        self.assertTrue(smarthome.air_from_ha({"ha": {"connected": True, "climate": 2}}))
        self.assertTrue(smarthome.air_from_ha({"ha": {"connected": True, "climate": [{"id": "climate.lounge"}]}}))
        self.assertFalse(smarthome.air_from_ha({"ha": {"connected": False, "climate": 2}}))

    def test_a_room_already_ticking_climate_things_says_so_too(self):
        acct = {"tvs": [{"id": "tv_a", "room": {"label": "Lounge", "climate": ["climate.lounge"]}}]}
        self.assertTrue(smarthome.air_from_ha(acct))

    def test_this_setup_holding_home_assistant_with_climate(self):
        smarthome.SM.ha = {"base": "http://homeassistant.local:8123", "token": "x", "entities": [{"entity": "climate.a", "name": "A", "domain": "climate"}]}
        self.assertTrue(smarthome.air_from_ha(None))
        smarthome.SM.ha["entities"] = [{"entity": "light.a", "name": "A", "domain": "light"}]
        self.assertFalse(smarthome.air_from_ha(None))

    def test_the_state_carries_it(self):
        acct = {"ha": {"connected": True, "climate": 1}, "tvs": []}
        with mock.patch.object(server, "_account", lambda f: acct):
            server.S.link.token = "T" * 40
            self.addCleanup(lambda: setattr(server.S.link, "token", None))
            self.assertTrue(server.smart_api("state", {})["air_from_ha"])


def step(pg):
    return pg.evaluate("(document.querySelector('section:not([hidden])') || {dataset: {}}).dataset.step")


@unittest.skipUnless(BROWSER, "Playwright and its Chromium are not installed")
class Page(unittest.TestCase):
    def open(self, stub, kind="", signed_in=False):
        h = uh.Harness(stub=stub)
        h.start()
        self.addCleanup(h.stop)
        self.h = h
        for patch in (mock.patch.object(server.smarthome, "find", lambda progress=None: {}),
                      mock.patch.object(server.smarthome, "ha_start", lambda *a, **k: "http://127.0.0.1:1/")):
            patch.start()
            self.addCleanup(patch.stop)
        smarthome.SM.reset()
        self.addCleanup(smarthome.SM.reset)
        if signed_in:
            server.S.link.token = "T" * 40
            server.S.link.account = {"email": "s***@example.test", "name": "Sam"}
        server.S.intent, server.S.smart_kind = "smart", kind
        self.addCleanup(lambda: setattr(server.S, "intent", None))
        ctx = BROWSER.new_context(viewport={"width": 1280, "height": 900})
        self.addCleanup(ctx.close)
        pg = ctx.new_page()
        self.requests, self.errors = [], []
        pg.on("request", lambda r: self.requests.append(r.url))
        pg.on("pageerror", lambda e: self.errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        pg.goto(h.url)
        return pg

    def test_signed_in_lands_on_smart_home_with_no_tv_search(self):
        pg = self.open({**uh.stub_account(), "/v1/setup/smarthome": {"tvs": [], "choices": {}}}, signed_in=True)
        pg.wait_for_selector('section[data-step="smart"]:not([hidden])')
        self.assertEqual(step(pg), "smart")
        for bad in ("/api/scan", "/api/find", "/api/setup", "/api/connect/run", "/api/connect/hue"):
            self.assertFalse([p for p in self.h.log if p.startswith(bad)], self.h.log)
        self.assertEqual(server.S.intent, None)        # taken: a reload does not repeat it

    def test_signed_out_signs_in_then_returns_to_smart_home_not_tv_setup(self):
        pg = self.open({**uh.stub_account(), "/v1/setup/smarthome": {"tvs": [], "choices": {}}}, kind="hue")
        pg.wait_for_selector('section[data-step="smart-signin"]:not([hidden])')
        self.assertIn("Sign in", pg.inner_text("h1:visible"))
        pg.click("#ss-device")
        pg.wait_for_selector("#link-ask:not([hidden])", timeout=15000)    # whose account: Yes or Not me
        self.assertEqual(step(pg), "smart-signin")
        pg.click("#link-ask-yes")
        pg.wait_for_selector('section[data-step="smart"]:not([hidden])', timeout=15000)
        self.assertEqual(step(pg), "smart")
        self.assertNotIn(step(pg), ("welcome", "find", "plan", "link"))
        self.assertFalse([p for p in self.h.log if p in ("/api/scan", "/api/find")])

    def test_signed_out_with_a_code_also_returns_to_smart_home(self):
        pg = self.open({**uh.stub_account(), "/v1/setup/smarthome": {"tvs": [], "choices": {}}})
        pg.wait_for_selector('section[data-step="smart-signin"]:not([hidden])')
        pg.click("summary:has-text('Use a code from the website')")
        pg.fill("#ss-code", "ABCD-EFGH")
        pg.click("#ss-go")
        pg.wait_for_selector("#link-ask:not([hidden])", timeout=15000)
        pg.click("#link-ask-yes")
        pg.wait_for_selector('section[data-step="smart"]:not([hidden])', timeout=15000)

    def test_air_con_from_home_assistant_is_said_and_airtouch_is_not_asked(self):
        acct = {"tvs": [], "choices": {}, "ha": {"connected": True, "climate": 2}}
        pg = self.open({**uh.stub_account(), "/v1/setup/smarthome": acct}, signed_in=True)
        pg.wait_for_selector('section[data-step="smart"]:not([hidden])')
        pg.wait_for_function("document.getElementById('sh-list').innerText.indexOf('From Home Assistant') >= 0")
        txt = pg.inner_text("#sh-list")
        self.assertNotIn("AirTouch", txt)
        self.assertFalse(pg.is_visible("#sh-at-label"))

    def test_the_link_with_a_kind_opens_that_card(self):
        pg = self.open({**uh.stub_account(), "/v1/setup/smarthome": {"tvs": [], "choices": {}}}, kind="matter", signed_in=True)
        pg.wait_for_selector('section[data-step="smart"]:not([hidden])')
        pg.wait_for_selector("#sh-matter-inline")
        self.assertEqual(pg.evaluate("document.activeElement.id"), "sh-matter-inline")


if __name__ == "__main__":
    unittest.main()
