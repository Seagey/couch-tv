"""The new Setup screens (3 Dec 2026): Connect everything routes and counting, the home screen's features and Update rule,
step routing from website intents, and the loopback POST /v1/connect. All fake: no TV, no network, no device is touched."""
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ.setdefault("COUCHTV_SETUP_HOME", tempfile.mkdtemp())
os.environ["COUCHTV_SETUP_NO_BROWSER"] = "1"

from couchtv_setup import connectall, connectview, direct, homeinfo, server, smarthome  # noqa: E402
from couchtv_setup.tv import TvError  # noqa: E402

WEB = os.path.join(os.path.dirname(HERE), "couchtv_setup", "web")


def thing(kind, name, state="ready", step=None, count=1, address="http://192.0.2.50:8123"):
    return {"kind": kind, "name": name, "count": count, "devices": [], "address": address, "local": {"base": address},
            "state": state, "step": step}


FOUND = [thing("home_assistant", "Home Assistant", "needs_step", {"label": "Sign in once", "action": "ha_sign_in"}),
         thing("hue", "Philips Hue", "needs_step", {"label": "Press the button on the Hue bridge", "action": "hue_press_button"}, address="192.0.2.51"),
         thing("sonos", "Sonos speakers", count=3), thing("chromecast", "Chromecast"), thing("airplay", "AirPlay speakers")]
ACCOUNT = {"town": "Sampletown", "people": ["Mia", "Sam"], "guest_wifi": True, "tv_name": "Spare bedroom",
           "calendars": ["Home"], "calendar_events": 12}


class Counting(unittest.TestCase):
    def rows(self):
        return connectview.rows(connectview.combine(FOUND, ACCOUNT))

    def test_speakers_are_found_not_connected(self):
        by = {r["kind"]: r for r in self.rows()}
        for k in ("sonos", "chromecast", "airplay"):
            self.assertEqual(by[k]["state"], "found")
            self.assertFalse(by[k]["counted"])
        self.assertEqual(by["sonos"]["title"], "Sonos speakers (3)")

    def test_steps_use_the_agreed_words(self):
        by = {r["kind"]: r for r in self.rows()}
        self.assertEqual(by["home_assistant"]["step"]["label"], "Sign in once")
        self.assertEqual(by["hue"]["step"]["label"], "Press the button on the Hue bridge")
        m = connectview.row(thing("matter", "Matter devices", "needs_step", {"label": "Enter the pairing code", "action": "matter_code"}))
        self.assertEqual(m["step"]["label"], "Type its code")
        self.assertFalse(m["counted"])

    def test_count_is_only_connected_or_from_the_account(self):
        rs = self.rows()
        # calendar, town, people, guest wifi, the TV = 5; nothing from the Wi-Fi is connected yet
        self.assertEqual(connectview.count(rs), 5)
        for r in rs:
            if r["kind"] == "hue":
                r["state"], r["counted"] = "connected", True
        self.assertEqual(connectview.count(rs), 6)
        self.assertEqual(connectview.done_title(6), "All set. Your TV has 6 things connected.")
        self.assertEqual(connectview.done_title(1), "All set. Your TV has 1 thing connected.")

    def test_account_items_say_from_your_account(self):
        by = {r["kind"]: r for r in self.rows()}
        self.assertEqual(by["town"]["note"], "From your account")
        self.assertEqual(by["calendar"]["detail"], "12 events")

    def test_account_dict_never_carries_the_wifi_password(self):
        d = connectview.account_dict({"home": {"town": {"name": "Sampletown"}, "people": [{"name": "Mia"}], "wifi": {"name": "Guest", "password": "hunter2hunter2"}}}, "Lounge")
        self.assertEqual((d["town"], d["people"], d["guest_wifi"], d["tv_name"]), ("Sampletown", ["Mia"], True, "Lounge"))
        self.assertNotIn("hunter2", json.dumps(d))


class Routes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.Httpd(("127.0.0.1", 0), server.Handler)
        server.S.httpd, server.S.port = cls.httpd, cls.httpd.server_address[1]
        cls.base = f"http://127.0.0.1:{server.S.port}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def setUp(self):
        server.S.tv = server.S.ip = server.S.route = server.S.facts = server.S.profile = None
        server.S.job = {"running": False}
        server.S.connect_things = {}
        server.S.link = server.studio.Link()
        self.patches = [mock.patch.object(connectall, "scan", lambda *a, **k: [dict(t) for t in FOUND]),
                        mock.patch.object(smarthome, "ha_start", lambda base, port: "http://192.0.2.50:8123/auth?x=1")]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def call(self, path, body=None, key=True, host=None):
        h = {"Content-Type": "application/json"}
        if key:
            h["X-Setup-Key"] = server.SECRET
        if host:
            h["Host"] = host
        req = urllib.request.Request(self.base + path, data=json.dumps(body or {}).encode(), method="POST", headers=h)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def job(self, path, body=None):
        code, got = self.call(path, body)
        self.assertEqual(code, 200, got)
        for _ in range(100):
            code, j = self.call("/api/job")
            if not j.get("running"):
                return j
            threading.Event().wait(0.1)
        self.fail("the job did not finish")

    def test_routes_need_the_key_and_the_host(self):
        for path in ("/api/connect/scan", "/api/connect/run", "/api/connect/hue", "/api/home", "/api/update"):
            self.assertEqual(self.call(path, key=False)[0], 403, path)
            self.assertEqual(self.call(path, host="evil.example:%d" % server.S.port)[0], 403, path)

    def test_scan_keeps_the_full_result_here_and_sends_only_public_rows(self):
        j = self.job("/api/connect/scan")
        text = json.dumps(j)
        self.assertNotIn("192.0.2", text)
        self.assertNotIn("address", text)
        self.assertNotIn("local", text)
        kinds = [r["kind"] for r in j["result"]["things"]]
        self.assertEqual(kinds[:3], ["home_assistant", "hue", "sonos"])
        self.assertIn("home_assistant", server.S.connect_things)
        self.assertEqual(server.S.connect_things["hue"]["address"], "192.0.2.51")

    def test_run_needs_a_scan_first_then_opens_the_sign_in_on_the_computer_only(self):
        code, j = self.call("/api/connect/run", {"kind": "home_assistant"})
        self.assertEqual((code, j.get("code")), (400, "no_scan"))
        self.job("/api/connect/scan")
        code, j = self.call("/api/connect/run", {"kind": "home_assistant"})
        self.assertEqual(code, 200)
        self.assertEqual(j["status"], "needs_step")
        self.assertTrue(j["opened"])
        self.assertNotIn("open_url", j)
        self.assertNotIn("192.0.2", json.dumps(j))

    def test_run_speakers_say_found_everywhere(self):
        self.job("/api/connect/scan")
        code, j = self.call("/api/connect/run", {"kind": "sonos"})
        self.assertEqual((code, j["status"]), (200, "found"))
        rows = self.job("/api/connect/scan")["result"]["things"]
        self.assertEqual([r["state"] for r in rows if r["kind"] == "sonos"], ["found"])

    def test_hue_route_waits_for_the_button(self):
        self.job("/api/connect/scan")
        with mock.patch.object(smarthome, "hue_pair", lambda addr, wait=30: (_ for _ in ()).throw(TvError("The button was not pressed.", "hue_button"))):
            j = self.job("/api/connect/hue")
            self.assertIn("button", j["error"])
        with mock.patch.object(smarthome, "hue_pair", lambda addr, wait=30: {"ok": True}):
            j = self.job("/api/connect/hue")
            self.assertEqual(j["result"]["status"], "connected")


class UpdateRule(unittest.TestCase):
    def test_no_button_when_up_to_date(self):
        s = homeinfo.status("0.13.21", "v0.13.21", (0, 13, 21))
        self.assertEqual((s["update"], s["line"]), (False, "Couch TV is up to date"))

    def test_button_when_newer_exists(self):
        s = homeinfo.status("0.13.20", "v0.13.21", (0, 13, 15))
        self.assertTrue(s["update"])
        self.assertFalse(s["required"])

    def test_button_when_required(self):
        s = homeinfo.status("0.13.20", "v0.13.20", (0, 13, 21))
        self.assertTrue(s["update"] and s["required"])

    def test_no_button_and_no_claim_when_unknown(self):
        for args in ((None, "v0.13.21"), ("0.13.20", None)):
            s = homeinfo.status(*args)
            self.assertFalse(s["update"], args)
            self.assertNotEqual(s["line"], "Couch TV is up to date", args)

    def test_newest_release_is_cached_and_offline_is_quiet(self):
        homeinfo.reset()
        calls = []
        self.assertEqual(homeinfo.latest_tag(lambda: calls.append(1) or {"tag_name": "v1.2.3"}), "v1.2.3")
        self.assertEqual(homeinfo.latest_tag(lambda: calls.append(1) or {"tag_name": "v9"}), "v1.2.3")
        self.assertEqual(len(calls), 1)
        homeinfo.reset()
        self.assertIsNone(homeinfo.latest_tag(lambda: (_ for _ in ()).throw(TvError("offline", "offline"))))
        homeinfo.reset()


class HomeKeepsEveryFeature(unittest.TestCase):
    """The old finish screen's buttons are all still on the page, now behind the tiles and the More menu (mockup 08)."""
    OLD = ("remote-go", "health-look", "debug-off", "perms-go", "tidy-go", "finish-go", "another-go", "check-go", "link-cta",
           "link-fix-go", "studio-cta", "undo-start", "helper-later-go", "close-top", "smart-go", "acct-out", "link-ask-yes")

    def test_every_old_button_id_exists(self):
        html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        for i in self.OLD:
            self.assertIn('id="%s"' % i, html, i)

    def test_more_menu_holds_the_listed_items_in_order(self):
        html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        menu = re.search(r'<details class="moremenu".*?</details>', html, re.S).group(0)
        ids = re.findall(r'<button class="tool(?: rm)?" id="([\w-]+)"', menu)
        self.assertEqual(ids, ["remote-go", "health-look", "compatibility-go", "perms-go", "finish-go", "debug-off", "tidy-go", "helper-toggle", "whatdone-go", "undo-home"])
        self.assertIn("Take Couch TV off a TV", menu)

    def test_four_tiles(self):
        html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        tiles = re.search(r'<div class="tiles">(.*?)</div>\s*<p class="small helperline"', html, re.S).group(1)
        for i in ("connect-all-go", "studio-cta", "another-go", "help-go"):
            self.assertIn('id="%s"' % i, tiles)
        self.assertIn("Connect everything", tiles)
        self.assertIn("Design my TV", tiles)
        self.assertIn("Add another TV", tiles)

    def test_help_tile_opens_the_website_help_page(self):
        js = open(os.path.join(WEB, "app.js"), encoding="utf-8").read()
        self.assertIn('var HELP_URL = "https://couchtv.joshuaseage.com/help/";', js)

    def test_home_is_the_card_and_four_tiles_only(self):
        html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        home = re.search(r'<section data-step="done".*?</section>', html, re.S).group(0)
        for gone in ("session-box", "done-account", 'id="fin-cap"', "What was done</summary>"):
            self.assertNotIn(gone, home)
        self.assertIn('id="check-go"', home)                        # the refresh button sits in the TV card
        self.assertLess(home.index('id="check-go"'), home.index('class="tiles"'))
        other = re.search(r'<section data-step="whatdone".*?</section>', html, re.S).group(0)
        self.assertIn("session-box", other)
        self.assertIn("done-account", other)

    def test_sign_out_is_in_the_account_chip_menu(self):
        html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        menu = re.search(r'<div class="acctmenu".*?</div>', html, re.S).group(0)
        self.assertIn('id="acct-out"', menu)

    def test_ask_ai_is_one_item_with_one_screen(self):
        html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        menu = re.search(r'<details class="moremenu".*?</details>', html, re.S).group(0)
        for gone in ("live-ask-go", "live-agent-go", "live-apps-go", "live-watch-go"):
            self.assertNotIn(gone, menu)
        screen = re.search(r'<section data-step="ask-ai".*?</section>', html, re.S).group(0)
        self.assertIn('id="extras-go"', screen)
        live = open(os.path.join(WEB, "live.js"), encoding="utf-8").read()
        self.assertIn('"live-ask-go"', live)
        self.assertIn("cn-extra", live)                              # Apps and Now playing sit with Connect everything

    def test_connect_buttons_say_connect(self):
        html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        for i in ("pair-go", "ip-go", "sh-matter-go", "sh-ha-token-go", "sh-ha-tok2-go"):
            self.assertRegex(html, r'id="%s" type="button">Connect<' % i)

    def test_connect_loopback_states_are_documented_for_the_editor(self):
        doc = direct.__doc__
        for word in ("connected", "needs_you", "found", "never", "Connected"):
            self.assertIn(word, doc)

    def test_update_button_starts_hidden(self):
        html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        self.assertRegex(html, r'id="update-go" type="button" hidden')

    def test_text_rules_on_the_new_screens(self):
        banned = re.compile(r"[–—]|\bbeta\b|experimental|coming soon", re.I)
        for f in ("index.html", "connect.js", "home.css", "smart.js", "app.js"):
            self.assertIsNone(banned.search(open(os.path.join(WEB, f), encoding="utf-8").read()), f)
        html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
        for word in ("color", "organize", "authorize", "Set up smart"):
            self.assertNotRegex(re.sub(r"<[^>]+>", " ", html), r"\b%s" % word)


class AutoHelper(unittest.TestCase):
    """The helper turns itself on after a TV is linked or Connect everything is pressed, never before (3 Dec 2026, owner test)."""
    def setUp(self):
        from couchtv_setup.helper import config as hconfig
        self.hconfig = hconfig
        self.dir = tempfile.mkdtemp()
        self.patches = [mock.patch.dict(os.environ, {"COUCHTV_SETUP_HOME": self.dir, "COUCHTV_SETUP_NO_HELPER_START": "1"}),
                        mock.patch.object(server.hautostart, "enable", lambda *a, **k: None),
                        mock.patch.object(server.hautostart, "disable", lambda *a, **k: None),
                        mock.patch.object(server.hsingle, "running", lambda *a, **k: False)]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        from couchtv_setup import paths
        self.paths = paths

    def test_nothing_turns_it_on_by_itself_before_a_link_or_connect(self):
        self.assertEqual(self.hconfig.load()["mode"], "once")
        server.api("POST", "/api/home", {})
        server.api("POST", "/api/info", {})
        self.assertEqual(self.hconfig.load()["mode"], "once")

    def test_auto_turns_it_on_with_start_with_the_computer(self):
        with mock.patch.object(server.placement, "needs_move", lambda *a, **k: False):
            r = server._auto_helper()
        cfg = self.hconfig.load()
        self.assertEqual((r["on"], cfg["mode"], cfg["autostart"]), (True, "helper", True))
        self.assertIsNone(r["move_first"])

    def test_from_downloads_it_still_starts_for_this_session_and_says_to_move(self):
        with mock.patch.object(server.placement, "needs_move", lambda *a, **k: True):
            r = server._auto_helper()
        cfg = self.hconfig.load()
        self.assertEqual((r["on"], cfg["mode"], cfg["autostart"]), (True, "helper", False))
        self.assertEqual(r["move_first"], server.placement.LINE)

    def test_a_person_who_turned_it_off_is_not_overruled(self):
        self.hconfig.turn_on(True)
        server.helper_api("off", {})
        self.assertTrue(self.hconfig.load()["declined"])
        self.assertEqual(server._auto_helper(), {"on": False, "declined": True})
        self.assertEqual(self.hconfig.load()["mode"], "once")
        server.helper_api("on", {"autostart": False})          # their own Turn on clears it
        self.assertFalse(self.hconfig.load()["declined"])

    def test_a_link_waiting_for_the_page_is_kept(self):
        server.S.intent, server.S.smart_kind = "smart", "hue"
        with mock.patch.object(server.placement, "needs_move", lambda *a, **k: False):
            server._auto_helper()
        self.assertEqual((server.S.intent, server.S.smart_kind), ("smart", "hue"))
        server.S.intent, server.S.smart_kind = None, ""

    def test_the_route_exists(self):
        with mock.patch.object(server.placement, "needs_move", lambda *a, **k: False):
            self.assertTrue(server.api("POST", "/api/helper/auto", {})["on"])


class IntentRouting(unittest.TestCase):
    def test_a_link_in_the_arguments_becomes_the_intent(self):
        self.assertEqual(server.intent_from_argv(["setup", "couchtv://smart"]), ("smart", ""))
        self.assertEqual(server.intent_from_argv(["setup", "couchtv://smart?kind=hue"]), ("smart", "hue"))
        self.assertEqual(server.intent_from_argv(["setup", "couchtv-setup://smart?kind=nope"]), ("smart", ""))
        self.assertEqual(server.intent_from_argv(["setup", "couchtv://find"]), ("find", ""))
        self.assertEqual(server.intent_from_argv(["setup", "couchtv://helper/on"]), ("helper", ""))
        self.assertEqual(server.intent_from_argv(["setup", "couchtv://open?step=smart&kind=ha"]), ("smart", "ha"))
        self.assertIsNone(server.intent_from_argv(["setup"]))

    def test_the_built_mac_app_turns_a_link_into_an_argument(self):
        wf = open(os.path.join(os.path.dirname(os.path.dirname(HERE)), ".github", "workflows", "setup-app.yml"), encoding="utf-8").read()
        self.assertIn('ARGV="--argv-emulation"', wf)    # without it a link that starts Setup on a Mac is lost and the intent is null

    def test_website_buttons_land_on_the_right_screen(self):
        self.assertEqual(server.screen_for_intent("smart"), "smart")
        self.assertEqual(server.screen_for_intent("find"), "find")
        self.assertEqual(server.screen_for_intent("watch"), "find")     # the TV search, then Now playing opens by itself
        self.assertEqual(server.screen_for_intent("helper"), "extras")
        self.assertIsNone(server.screen_for_intent(None))
        self.assertIsNone(server.screen_for_intent("home"))              # nothing lands on the home screen from the website

    def test_open_step_sets_the_intent_the_account_route_reports(self):
        server.S.intent = None
        self.assertTrue(server._open_step("smart", "hue"))
        self.assertEqual((server.S.intent, server.S.smart_kind), ("smart", "hue"))
        self.assertEqual(server.screen_for_intent(server.S.intent), "smart")
        server.S.intent = None


class ConnectOverLoopback(unittest.TestCase):
    """POST /v1/connect {kind}: connected with no steps, or needs_you with the one step (3 Dec 2026)."""
    def make(self, fn, rec=None):
        known = {"192.0.2.9": rec or {"room": "Lounge", "route": "tcp", "tv_id": "tv_1"}}

        class FakeTv:
            closed = False

            def close(self):
                FakeTv.closed = True
        d = direct.Direct({"known": lambda: known, "identity": lambda: None, "connect": fn, "open": lambda s, k="": True,
                           "opener": lambda ip, rec: FakeTv()}, sleep=lambda s: None)
        return d, FakeTv

    def test_now_playing_just_connects(self):
        d, tv = self.make(lambda kind, t: {"state": "connected"})
        r = d.connect_kind({"kind": "now_playing", "tv_name": "Lounge"})
        self.assertEqual((r["ok"], r["state"]), (True, "connected"))
        self.assertTrue(tv.closed)

    def test_needs_you_carries_the_step(self):
        d, _ = self.make(lambda kind, t: {"state": "needs_you", "step": {"label": "Sign in once", "screen": "smart"}})
        r = d.connect_kind({"kind": "home_assistant"})
        self.assertEqual((r["state"], r["step"]["label"]), ("needs_you", "Sign in once"))

    def test_unknown_kind_and_unknown_tv(self):
        d, _ = self.make(lambda kind, t: {"state": "connected"})
        self.assertEqual(d.connect_kind({"kind": "toaster"})["state"], "bad_request")
        self.assertEqual(d.connect_kind({"kind": "now_playing", "tv_name": "Nowhere"})["state"], "tv_unknown")

    def test_server_connect_kinds(self):
        smarthome.SM.reset()
        opened = []
        with mock.patch.object(server, "_open_step", lambda s, k="": opened.append((s, k)) or True):
            self.assertEqual(server._direct_connect("sonos", None), {"state": "found"})           # never "connected"
            r = server._direct_connect("home_assistant", None)
            self.assertEqual((r["state"], r["step"]["label"]), ("needs_you", "Sign in once"))
            r = server._direct_connect("hue", None)
            self.assertEqual(r["step"]["label"], "Press the button on the Hue bridge")
            r = server._direct_connect("matter", None)
            self.assertEqual(r["step"]["label"], "Type its code")
        self.assertEqual([k for _, k in opened], ["ha", "hue", "matter"])

    def test_hello_lists_connect_and_the_route_exists(self):
        d = direct.Direct({"known": dict, "identity": lambda: None, "connect": lambda k, t: {"state": "connected"}})
        h = direct.make_handler(d, "0.0.0")
        self.assertTrue(h)
        src = open(os.path.join(os.path.dirname(HERE), "couchtv_setup", "direct.py"), encoding="utf-8").read()
        self.assertIn('"/v1/connect": direct.connect_kind', src)

    def test_watch_from_the_website_connects_without_a_window_when_the_tv_is_known(self):
        called = []
        d, _ = self.make(lambda kind, t: {"state": "connected"})
        d.ctx["open"] = lambda s, k="": called.append(s) or True
        r = d.open_step({"step": "watch", "tv_name": "Lounge"})
        self.assertEqual(r["state"], "connected")
        self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
