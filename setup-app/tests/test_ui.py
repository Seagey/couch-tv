"""The Setup page in a real browser (Playwright's Chromium), with the TV, the network scan, the download and
Couch TV Studio all faked (tests/ui_harness.py). Skipped when Playwright or its browser is not installed.

What it proves: Back on every screen and off while installing; Set up another TV resets the per TV state;
the finish screen never says Linked unless the server did; no TVs and many TVs; stale and unconfirmed rows
are never offered as ready; the keyboard alone gets through; no sideways scroll at 390, 768 and 1440;
nothing is fetched from outside this computer; the words follow the text rules.
"""
import os
import re
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ui_harness as uh  # noqa: E402

PW, BROWSER = uh.chromium()
WIDTHS = (390, 768, 1440)


def step(pg):
    return pg.evaluate("(document.querySelector('section:not([hidden])') || {dataset: {}}).dataset.step")


def visible_text(pg):
    return pg.evaluate("document.body.innerText")


@unittest.skipUnless(BROWSER, "Playwright and its Chromium are not installed")
class Page(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        pass

    def open(self, harness, width=1440, height=900):
        harness.start()
        self.addCleanup(harness.stop)
        self.h = harness
        ctx = BROWSER.new_context(viewport={"width": width, "height": height})
        self.addCleanup(ctx.close)
        pg = ctx.new_page()
        self.requests = []
        pg.on("request", lambda r: self.requests.append(r.url))
        self.errors = []
        pg.on("pageerror", lambda e: self.errors.append(str(e)))
        pg.goto(harness.url)
        pg.wait_for_selector("#setup-start")
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        return pg

    def sign_in(self, pg):
        pg.wait_for_selector("#acct-box:not([hidden])")
        pg.fill("#acct-code", "ABCD-EFGH")
        pg.click("#acct-go")
        pg.wait_for_selector("#link-ask:not([hidden])")      # whose account: nothing is used until Yes
        pg.click("#link-ask-yes")
        pg.wait_for_selector("#acct-top:not([hidden])")

    def to_plan(self, pg, which=0):
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc")
        pg.locator("#found .tvc").nth(which).get_by_role("button", name="Set up this TV").click()
        # a signed out Setup that links accounts asks "Link this TV to your account" first: these tests skip it
        pg.wait_for_selector('section[data-step="plan"]:not([hidden]), section[data-step="link"]:not([hidden])', timeout=20000)
        if step(pg) == "link":
            pg.click("#lk-skip")
        pg.wait_for_selector('section[data-step="plan"]:not([hidden])', timeout=20000)

    def menu(self, pg, sel):
        """An item in the Setup home's More menu."""
        if not pg.evaluate("document.getElementById('more-menu').open"):
            pg.click("#more-menu > summary")
        pg.click(sel)

    def code_panel(self, pg):
        """The typed code panel on Finish. Linking by code is no longer offered on screen (Link this TV opens the
        website instead), but a hand off still arrives as a code: this opens the panel to test that way in."""
        pg.evaluate("document.getElementById('fl-panel').hidden = false")

    def install(self, pg, name=None):
        if name:
            pg.fill("#tv-room", name)
        pg.click("#setup-go")
        # Tidy up your TV is the optional step between the progress screen and Finish: skip it
        pg.wait_for_selector('section[data-step="tidy"]:not([hidden])', timeout=30000)
        pg.click("#tidy-skip")
        uh.reach_done(pg, timeout=30000)

    def test_compatibility_preview_download_needs_no_install_or_account(self):
        import json
        from pathlib import Path
        from couchtv_setup import compatibility

        h = uh.Harness()
        pg = self.open(h)
        self.to_plan(pg)
        self.assertEqual(pg.locator("#compatibility-plan").count(), 1)
        before = list(h.tvs[-1].log)
        pg.click("#compatibility-plan")
        self.assertIn("Nothing is sent", pg.inner_text("section[data-step=compatibility]"))
        self.assertTrue(pg.is_disabled("#compatibility-save"))
        pg.click("#compatibility-read")
        pg.wait_for_selector("#compatibility-save:enabled")
        pg.click('section[data-step="compatibility"] details > summary')
        preview = json.loads(pg.inner_text("#compatibility-text"))
        compatibility.validate_report(preview)
        with pg.expect_download() as downloaded:
            pg.click("#compatibility-save")
        download = downloaded.value
        self.assertEqual(download.suggested_filename, "couch-tv-compatibility.json")
        self.assertEqual(json.loads(Path(download.path()).read_text(encoding="utf-8")), preview)
        added = h.tvs[-1].log[len(before):]
        self.assertEqual(set(added), set(compatibility.READS.values()))
        self.assertNotIn("/api/setup", h.log)
        self.assertNotIn("/api/health/send", h.log)
        self.assertFalse(any("install" in c.lower() for c in added))
        self.assertFalse(any(not u.startswith(h.url) for u in self.requests))

    def test_compatibility_back_discards_an_in_flight_report(self):
        from couchtv_setup import compatibility
        from test_compatibility import ReportTv

        pg = self.open(uh.Harness())
        self.to_plan(pg)
        self.assertEqual(pg.locator("#compatibility-plan").count(), 1)
        pg.click("#compatibility-plan")
        pending = []
        pg.route("**/api/compatibility/preview", lambda route: pending.append(route))
        with pg.expect_request("**/api/compatibility/preview"):
            pg.click("#compatibility-read")
        pg.click("#back")
        self.assertEqual(len(pending), 1)
        with pg.expect_request_finished(lambda request: request.url.endswith("/api/compatibility/preview")):
            pending[0].fulfill(json={"report": compatibility.collect(ReportTv(), {})})
        pg.wait_for_selector('section[data-step="plan"]:not([hidden])')
        self.assertEqual(step(pg), "plan")
        self.assertEqual(pg.text_content("#compatibility-text"), "")
        self.assertTrue(pg.locator("#compatibility-save").is_disabled())
        pg.click("#compatibility-plan")
        self.assertEqual(pg.inner_text("#compatibility-text"), "")
        self.assertTrue(pg.is_disabled("#compatibility-save"))

    def test_power_on_is_its_own_screen_after_tidy_and_the_sleep_test_is_asked_first(self):
        pg = self.open(uh.Harness(power_manual=True))
        self.to_plan(pg)
        self.assertTrue(pg.is_checked("#sleep-test"))
        self.assertIn("turn off and on for a moment", pg.inner_text("section[data-step=plan]"))
        pg.click("#plan-details > summary")
        shown = pg.inner_text("#plan-details").lower()
        for part in ("display over other apps", "home button watch", "power on setting", "sleep and wake", "keep this computer on"):
            self.assertIn(part, shown)
        pg.click("#setup-go")
        pg.wait_for_selector('section[data-step="tidy"]:not([hidden])', timeout=30000)
        pg.click("#tidy-skip")
        pg.wait_for_selector('section[data-step="poweron"]:not([hidden])', timeout=30000)
        self.assertIn("Power on behaviour", pg.inner_text("#power-words"))
        self.assertNotIn("Power on behaviour", pg.inner_text("#done-autostart"))
        pg.click("#power-go")
        uh.reach_done(pg, timeout=30000)

    def test_power_screen_opens_on_the_tv_with_one_short_line_and_can_open_again(self):
        h = uh.Harness(power_manual=True)
        pg = self.open(h)
        self.to_plan(pg)
        pg.click("#setup-go")
        pg.wait_for_selector('section[data-step="tidy"]:not([hidden])', timeout=30000)
        pg.click("#tidy-skip")
        pg.wait_for_selector('section[data-step="poweron"]:not([hidden])', timeout=30000)
        pg.wait_for_function("document.getElementById('power-words').textContent.indexOf('then press Back') > 0", timeout=10000)
        self.assertEqual(len(h.power_opened), 1)
        self.assertIn("Home screen", pg.inner_text("#power-words"))
        pg.click("#power-again")
        pg.wait_for_timeout(400)
        self.assertEqual(len(h.power_opened), 2)
        pg.click("#power-go")
        uh.reach_done(pg, timeout=30000)

    def no_sideways_scroll(self, pg, label):
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        self.assertLessEqual(over, 0, f"{label}: the page scrolls sideways by {over}px")

    # ---- Back ----

    def test_back_goes_one_screen_at_a_time(self):
        pg = self.open(uh.Harness())
        self.assertTrue(pg.is_disabled("#back"), "nothing is before the welcome screen")
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc")
        self.assertEqual(step(pg), "find")
        pg.click("#nohere-go")
        pg.wait_for_selector('section[data-step="nohere"]:not([hidden])')
        self.assertTrue(pg.is_enabled("#back"))
        pg.click("#back")
        self.assertEqual(step(pg), "find")
        pg.wait_for_selector("#found .tvc")          # the list is looking again after Back
        self.to_plan_from_find(pg)
        pg.click("#back")
        self.assertEqual(step(pg), "find")
        pg.click("#back")
        self.assertEqual(step(pg), "welcome")

    def to_plan_from_find(self, pg):
        pg.locator("#found .tvc").nth(0).get_by_role("button", name="Set up this TV").click()
        pg.wait_for_selector('section[data-step="plan"]:not([hidden]), section[data-step="link"]:not([hidden])', timeout=20000)
        if step(pg) == "link":
            pg.click("#lk-skip")
        pg.wait_for_selector('section[data-step="plan"]:not([hidden])', timeout=20000)

    def test_back_on_the_plan_page_button_too(self):
        pg = self.open(uh.Harness())
        self.to_plan(pg)
        pg.click("#plan-back")
        self.assertEqual(step(pg), "find")

    def test_back_is_off_while_installing(self):
        pg = self.open(uh.Harness(slow=5.0))
        self.to_plan(pg)
        pg.click("#setup-go")
        pg.wait_for_selector('section[data-step="work"]:not([hidden])')
        self.assertTrue(pg.is_disabled("#back"))
        self.assertIn("Back is off while Couch TV installs.", visible_text(pg))
        pg.keyboard.press("Alt+ArrowLeft")           # the browser's own back does not leave either
        self.assertEqual(step(pg), "work")
        pg.wait_for_selector('section[data-step="tidy"]:not([hidden])', timeout=30000)   # Tidy comes after the progress
        pg.click("#tidy-skip")
        uh.reach_done(pg, timeout=30000)
        self.assertTrue(pg.is_enabled("#back"))

    def ha_choice(self, installed, section=True):
        """S7: the plan screen with this computer's Home Assistant set for the TV (pretend) and the TV already having `installed`.
        Returns the page and the replace_ha values make_home was asked with."""
        from unittest import mock
        asked = []
        real = uh.steps.make_home

        def make_home(*a, **kw):
            asked.append(kw.get("replace_ha"))
            return real(*a, **kw)
        for patch in (mock.patch.object(uh.server.smarthome, "tv_section", lambda tv_id: {"url": "http://homeassistant.local:8123"} if section else None),
                      mock.patch.object(uh.server, "_rows", lambda: {"": "tv_abc123"}),
                      mock.patch.object(uh.server.steps, "make_home", make_home)):
            patch.start()
            self.addCleanup(patch.stop)
        pg = self.open(uh.Harness(installed=installed))
        self.to_plan(pg)
        pg.wait_for_function("document.getElementById('plan-list').children.length > 0")
        return pg, asked

    def test_ha_choice_shows_for_a_tv_with_our_app_and_something_to_send(self):
        pg, _ = self.ha_choice(("app.couchtv.launcher",))
        self.assertTrue(pg.is_visible("#ha-row"))
        self.assertIn("Send this computer's Home Assistant to it?", pg.inner_text("#ha-row"))

    def test_ha_choice_is_not_asked_of_a_tv_with_none_of_our_apps(self):
        pg, _ = self.ha_choice(())                      # sent it without asking
        self.assertFalse(pg.is_visible("#ha-row"))

    def test_ha_choice_is_not_asked_when_there_is_nothing_to_send(self):
        pg, _ = self.ha_choice(("dev.couchtv.ontv",), section=False)
        self.assertFalse(pg.is_visible("#ha-row"))

    def test_ha_choice_keep_is_the_default(self):
        pg, asked = self.ha_choice(("app.couchtv.launcher",))
        self.assertTrue(pg.is_checked("#ha-send-keep"))
        self.assertFalse(pg.is_checked("#ha-send-yes"))
        self.install(pg)
        self.assertEqual(asked, [False])                # untouched: keep what the TV has

    def test_ha_choice_send_it_sends_replace_ha(self):
        pg, asked = self.ha_choice(("app.couchtv.launcher",))
        pg.check("#ha-send-yes")
        self.install(pg)
        self.assertEqual(asked, [True])

    def test_back_from_finish_does_not_install_again(self):
        pg = self.open(uh.Harness())
        self.to_plan(pg)
        self.install(pg)
        installs = sum(1 for t in self.h.tvs for l in t.log if l.startswith("INSTALL"))
        self.assertTrue(pg.is_hidden("#back"), "the home has no Back")
        pg.evaluate("document.getElementById('back').click()")   # even so, it does not go to the progress screen
        self.assertEqual(step(pg), "plan")
        self.assertEqual(installs, sum(1 for t in self.h.tvs for l in t.log if l.startswith("INSTALL")))

    def test_back_on_every_instruction_screen(self):
        pg = self.open(uh.Harness(rows=[uh.row("192.0.2.23", "Garage TV", "switch", adb_5555=False)]))
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc")
        pg.get_by_role("button", name="Show me how").click()
        pg.wait_for_selector("#guide:not([hidden])")
        pg.click("#back")
        self.assertEqual(step(pg), "welcome")
        # and each legacy screen has the header Back
        for name in ("kind", "dev-google", "dev-google-pair", "dev-classic", "fix-home", "phone-route", "extras", "undo"):
            pg.evaluate("(n) => document.querySelectorAll('section').forEach(s => s.hidden = s.dataset.step !== n)", name)
            self.assertTrue(pg.is_visible("#back"), name)

    # ---- set up another TV ----

    def test_set_up_another_tv_resets_what_belongs_to_the_first(self):
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.sign_in(pg)
        self.to_plan(pg, 0)
        self.install(pg, "Lounge")
        self.menu(pg, "#remote-go")
        pg.wait_for_selector('section[data-step="remote"]:not([hidden])', timeout=30000)
        pg.click("#back")
        uh.reach_done(pg)
        pg.click("#another-go")
        pg.wait_for_selector("#found .tvc")
        self.assertEqual(step(pg), "find")
        info = pg.evaluate("fetch('/api/info', {method:'POST', headers:{'X-Setup-Key': document.querySelector('meta[name=setup-key]').content}, body:'{}'}).then(r => r.json())")
        self.assertFalse(info["connected"])
        self.assertIsNone(info["facts"])
        self.assertIsNone(info["ip"])
        acct = pg.evaluate("fetch('/api/account', {method:'POST', headers:{'X-Setup-Key': document.querySelector('meta[name=setup-key]').content}, body:'{}'}).then(r => r.json())")
        self.assertIsNone(acct["tv"], "the first TV's account row must not leak into the next TV")
        self.assertTrue(pg.is_visible("#acct-top"), "the sign in stays")
        self.assertEqual(pg.input_value("#tv-room"), "")
        self.assertTrue(pg.is_hidden("#remote-done"))
        self.assertEqual(pg.evaluate("document.getElementById('done-account').children.length"), 0)
        self.assertEqual(pg.evaluate("document.getElementById('plan-list').children.length"), 0)
        # the second TV starts from the plan again, with its own name
        pg.locator("#found .tvc").nth(1).get_by_role("button", name="Set up this TV").click()
        pg.wait_for_selector('section[data-step="plan"]:not([hidden])', timeout=20000)
        self.assertEqual(pg.input_value("#tv-room"), "Guest Room TV")
        pg.click("#setup-go")
        # Tidy up your TV is the optional step between the progress screen and Finish: skip it
        pg.wait_for_selector('section[data-step="tidy"]:not([hidden])', timeout=30000)
        pg.click("#tidy-skip")
        uh.reach_done(pg, timeout=30000)
        items = pg.locator("#session-list li")
        self.assertEqual(items.count(), 2)
        self.assertIn("Lounge", items.nth(0).inner_text())
        self.assertIn("Guest Room TV", items.nth(1).inner_text())
        self.assertEqual(len(self.h.tvs), 2)

    def test_set_up_another_is_refused_while_a_step_runs(self):
        from couchtv_setup import server
        pg = self.open(uh.Harness())
        self.to_plan(pg)
        self.install(pg)
        server.S.job = {"running": True}
        try:
            pg.click("#another-go")
            pg.wait_for_selector("#error:not([hidden])")
            self.assertEqual(step(pg), "done")
        finally:
            server.S.job = {"running": False}

    def test_a_partial_first_look_shows_the_first_tv_before_the_scan_ends(self):
        rows = [uh.row("192.0.2.61", "Early TV", "ready"), uh.row("192.0.2.62", "Late TV", "ready"),
                uh.row("192.0.2.63", "Missed TV", "switch", adb_5555=False, stale=True)]
        pg = self.open(uh.Harness(rows=rows, partial=4.0))
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc", timeout=3500)
        self.assertEqual(pg.locator("#found .tvc").count(), 1, "only the early announcement so far")
        self.assertIn("Early TV", pg.inner_text("#found"))
        deadline = time.monotonic() + 15
        while pg.locator("#found .tvc").count() != 3 and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertEqual(pg.locator("#found .tvc").count(), 3)
        self.assertEqual(pg.get_by_role("button", name="Set up this TV").count(), 2, "the stale one is never offered")
        self.assertEqual(pg.locator("#found .pill", has_text="Looking for it again").count(), 1)
        pg.get_by_role("button", name="Set up this TV").nth(0).click()
        pg.wait_for_selector('section[data-step="plan"]:not([hidden])', timeout=20000)

    # ---- linking is off in this release candidate ----

    def test_with_linking_off_the_finish_is_truthful_and_has_no_dead_end(self):
        pg = self.open(uh.Harness(features=["reset-tv"]))
        self.to_plan(pg)
        plan = visible_text(pg).lower()
        self.assertNotIn("ambient", plan, "Tidy's switch is the only ambient switch")
        self.assertTrue(pg.is_hidden("#ambient"))
        pg.click("#setup-go")
        # progress, then Tidy, then Finish: never Finish first
        pg.wait_for_selector('section[data-step="tidy"]:not([hidden])', timeout=30000)
        self.assertEqual(pg.locator("#tidy-idle").count(), 1)
        self.assertEqual(pg.locator("#ambient:visible").count(), 0)
        pg.click("#tidy-skip")
        uh.reach_done(pg)
        body = visible_text(pg).lower()
        for bad in ("linked", "link it", "your account", "sign in"):
            self.assertNotIn(bad, body)
        self.assertTrue(pg.is_hidden("#steps"), "no Account, Set up, Design bar")
        self.assertTrue(pg.is_hidden("#link-cta"))
        self.assertTrue(pg.is_visible("#studio-cta"))
        self.assertIn("Design my TV", pg.inner_text("#studio-cta"))
        self.assertTrue(pg.get_attribute("#studio-cta", "href").endswith("/design/"))
        self.assertNotIn("Installed, not linked", pg.inner_text("#session-list"))
        self.assertNotIn("Studio uses this", pg.inner_text("body"), "the speed check is not sent anywhere")
        self.menu(pg, "#health-look")
        pg.wait_for_selector('section[data-step="health"]:not([hidden])')
        self.assertNotIn("link your", visible_text(pg).lower())

    # ---- linked or not ----

    def test_linked_only_when_the_server_says_so(self):
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.sign_in(pg)
        self.to_plan(pg)
        self.install(pg)
        self.assertIn("Linked", pg.inner_text("#session-list"))
        self.assertTrue(pg.is_visible("#studio-cta"))
        self.assertTrue(pg.is_visible("#studio-cta"))

    def test_installed_not_linked_says_so_and_never_linked(self):
        stub = dict(uh.stub_account(), **{"/v1/setup/tv": {"error": "no", "message": "No."}})
        pg = self.open(uh.Harness(stub=stub, features=["reset-tv", "link-tv"]))
        self.sign_in(pg)
        self.to_plan(pg)
        self.install(pg)
        body = visible_text(pg)
        self.assertIn("Installed. Not linked to your account", body)
        self.assertNotIn("Linked to your Couch TV account", body)
        self.assertNotIn("already linked", body)
        self.assertTrue(pg.is_hidden("#studio-cta"))
        self.assertTrue(pg.is_visible("#link-cta"))
        self.assertIn("Installed, not linked", pg.inner_text("#session-list"))

    def test_link_it_hook_is_hidden_when_absent(self):
        stub = dict(uh.stub_account(), **{"/v1/setup/tv": {"error": "no"}})
        pg = self.open(uh.Harness(stub=stub, features=["reset-tv"]))          # no "link-tv" in features
        self.sign_in(pg)
        self.to_plan(pg)
        self.install(pg)
        self.assertTrue(pg.is_hidden("#link-cta"))
        self.assertNotIn("Linked to your Couch TV account", visible_text(pg))

    def test_link_it_runs_the_hook_and_trusts_only_its_answer(self):
        from couchtv_setup import server
        stub = dict(uh.stub_account(), **{"/v1/setup/tv": {"error": "no"}})
        pg = self.open(uh.Harness(stub=stub, features=["reset-tv", "link-tv"]))
        self.sign_in(pg)
        self.to_plan(pg)
        self.install(pg)
        seen = []

        def fake(path, body, token=None, timeout=15):
            seen.append(path)
            if path == "/v1/setup/tv":
                return {"tv_id": "tv_1", "link": uh.LINK, "code": "CTV1-ABCD", "design": "Couch Original", "home": None}
            return {"ok": True}
        # a link step that says "not linked": the page must not claim it
        orig = server.api

        def api(method, path, body):
            if path == "/api/link-tv":
                return server.run_job("link", lambda p: {"account": {"linked": False}})
            return orig(method, path, body)
        from unittest import mock
        with mock.patch.object(server, "api", api):
            pg.click("#link-cta")
            pg.wait_for_selector("#link-status:not([hidden])")
            pg.wait_for_selector("#link-status:has-text('still not linked')")
        self.assertNotIn("Linked to your Couch TV account", visible_text(pg))
        self.assertIn("Installed, not linked", pg.inner_text("#session-list"))

    def test_no_account_on_this_setup_says_nothing_about_linking(self):
        pg = self.open(uh.Harness())
        self.to_plan(pg)
        self.install(pg)
        body = visible_text(pg).lower()
        self.assertNotIn("linked", body)
        self.assertNotIn("account", body.replace("send it to my couch tv account", ""))
        self.assertTrue(pg.is_hidden("#steps"))
        self.assertTrue(pg.is_hidden("#link-cta"))

    def calls(self):
        return list(self.h.log)

    def not_linked_finish(self, harness):
        """Installed with no account, on Finish, with the sign in panel open and a code typed: the question is up."""
        pg = self.open(harness)
        self.to_plan(pg)
        self.install(pg)
        self.code_panel(pg)
        pg.fill("#fl-code", "ABCD-EFGH")
        pg.click("#fl-go")
        pg.wait_for_selector("#link-ask:not([hidden])")
        return pg

    def test_yes_on_finish_links_that_tv_and_only_after_yes(self):
        pg = self.not_linked_finish(uh.Harness(stub=uh.stub_account()))
        self.assertNotIn("/api/link-tv", self.calls())
        pg.click("#link-ask-yes")
        pg.wait_for_selector("#studio-cta:not([hidden])", timeout=20000)
        self.assertEqual(self.calls().count("/api/link-tv"), 1)
        self.assertTrue(pg.is_visible("#studio-cta"))

    def test_the_five_second_look_seeing_the_question_first_does_not_lose_the_link(self):
        from couchtv_setup import server
        from unittest import mock
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.to_plan(pg)
        self.install(pg)
        orig = server.api

        def slow(method, path, body):
            r = orig(method, path, body)
            if path == "/api/handoff":
                uh.real_sleep(7)                 # the answer is slow: the 5 s look shows the question before it
            return r
        with mock.patch.object(server, "api", slow):
            self.code_panel(pg)
            pg.fill("#fl-code", "ABCD-EFGH")
            pg.click("#fl-go")
            pg.wait_for_selector("#link-ask:not([hidden])", timeout=6500)
            pg.wait_for_selector("#fl-status:empty", state="attached", timeout=10000)
        pg.click("#link-ask-yes")
        pg.wait_for_selector("#studio-cta:not([hidden])", timeout=20000)

    def test_a_question_left_open_never_links_the_next_tv(self):
        pg = self.not_linked_finish(uh.Harness(stub=uh.stub_account()))
        pg.click("#another-go")
        pg.wait_for_selector("#found .tvc")
        pg.locator("#found .tvc").nth(1).get_by_role("button", name="Set up this TV").click()
        pg.wait_for_selector('section[data-step="plan"]:not([hidden]), section[data-step="link"]:not([hidden])', timeout=20000)
        pg.click("#link-ask-yes")                # signs Setup in, which is what it asks
        pg.wait_for_selector("#acct-top:not([hidden])")
        pg.wait_for_timeout(1500)
        self.assertNotIn("/api/link-tv", self.calls())

    def test_yes_after_back_signs_in_and_links_nothing(self):
        pg = self.not_linked_finish(uh.Harness(stub=uh.stub_account()))
        pg.evaluate("document.getElementById('back').click()")
        self.assertEqual(step(pg), "plan")
        pg.click("#link-ask-yes")
        pg.wait_for_selector("#acct-top:not([hidden])")
        pg.wait_for_timeout(1000)
        self.assertNotIn("/api/link-tv", self.calls())

    # ---- Link this TV, no codes (mockup 1 of 27 Nov 2026) ----

    def to_link_step(self, pg):
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc")
        pg.locator("#found .tvc").nth(0).get_by_role("button", name="Set up this TV").click()
        pg.wait_for_selector('section[data-step="link"]:not([hidden])', timeout=20000)

    def test_link_step_comes_before_the_plan_with_the_words_of_the_mockup(self):
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.to_link_step(pg)
        body = visible_text(pg)
        self.assertIn("Link this TV to your account", body)
        self.assertIn("Your designs, people, photos and town then arrive on this TV finished.", body)
        self.assertIn("Skip linking", body)
        self.assertIn("The TV will show empty cards until you link it.", body)
        self.assertTrue(pg.is_visible("#lk-go"))
        self.assertTrue(pg.is_hidden("#lk-wait"))
        self.assertTrue(pg.is_hidden("#fl-code"), "no code to type")
        self.assertNotIn("code", pg.inner_text('section[data-step="link"]').lower())

    def test_skip_linking_goes_on_and_back_goes_to_the_tv_list(self):
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.to_link_step(pg)
        pg.click("#lk-skip")
        pg.wait_for_selector('section[data-step="plan"]:not([hidden])')
        self.assertTrue(pg.is_hidden("#acct-top"))
        pg.click("#back")
        self.assertEqual(step(pg), "find")

    def test_link_this_tv_waits_for_the_website_then_moves_on_with_no_question(self):
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.to_link_step(pg)
        pg.click("#lk-go")
        self.assertTrue(pg.is_visible("#lk-wait"))
        self.assertIn("Waiting for you to say Yes in your browser", pg.inner_text("#lk-wait"))
        pg.wait_for_selector("#lk-code-row:not([hidden])", timeout=5000)
        self.assertIn("ABCD-EFGH", pg.inner_text("#lk-code-row"), "the code to compare with the website")
        pg.wait_for_selector('section[data-step="plan"]:not([hidden])', timeout=15000)
        self.assertTrue(pg.is_hidden("#link-ask"), "the website's Yes is the only question")
        self.assertTrue(pg.is_visible("#acct-top"))
        self.assertIn("Signed in as Sam", pg.inner_text("#plan-account"))
        self.assertIn("/api/device/start", self.calls())
        pg.click("#back")
        self.assertEqual(step(pg), "find")

    def test_link_this_tv_that_runs_out_says_so_and_can_try_again(self):
        stub = dict(uh.stub_account(), **{"/v1/setup/device/poll": {"_status": 401, "error": "That sign in ran out. Start again in Setup.", "code": "expired"}})
        pg = self.open(uh.Harness(stub=stub))
        self.to_link_step(pg)
        pg.click("#lk-go")
        pg.wait_for_selector("#lk-status:not([hidden])", timeout=15000)
        self.assertIn("Press Link this TV to try again", pg.inner_text("#lk-status"))
        self.assertIn("Not linked. The request was ended or ran out.", pg.inner_text("#lk-status"))
        self.assertTrue(pg.is_hidden("#lk-code-row"))
        self.assertTrue(pg.is_enabled("#lk-go"))
        self.assertTrue(pg.is_hidden("#lk-wait"))

    def test_finish_link_it_uses_the_website_not_a_code(self):
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.to_plan(pg)
        self.install(pg)
        pg.click("#link-cta")
        self.assertTrue(pg.is_hidden("#fl-panel"), "no code box")
        pg.wait_for_selector("#studio-cta:not([hidden])", timeout=25000)
        self.assertEqual(self.calls().count("/api/link-tv"), 1)
        self.assertTrue(pg.is_visible("#studio-cta"))

    def test_tidy_never_shows_the_last_tvs_switches_and_never_gets_stuck(self):
        from couchtv_setup import server, tidy
        from unittest import mock
        pg = self.open(uh.Harness())
        self.to_plan(pg)
        pg.click("#setup-go")
        pg.wait_for_selector("#tidy-idle", state="attached", timeout=30000)
        pg.click("#tidy-skip")
        uh.reach_done(pg)
        with mock.patch.object(tidy, "state", side_effect=server.TvError("The TV did not answer.", "lost")):
            self.menu(pg, "#tidy-go")
            pg.wait_for_selector(".tidy-note:has-text('did not answer')")
            self.assertEqual(pg.locator("#tidy-idle").count(), 0)
            pg.click("#tidy-save")               # nothing was read, so nothing to change: on to Finish
            uh.reach_done(pg)

    def test_tidy_shows_the_truth_after_save_and_continue_always_leaves(self):
        from couchtv_setup import server
        pg = self.open(uh.Harness())
        self.to_plan(pg)
        pg.click("#setup-go")
        pg.wait_for_selector("#tidy-idle", state="attached", timeout=30000)
        self.assertTrue(pg.is_hidden("#tidy-undo"))
        server.S.tv.refuse_disable = {"com.google.android.apps.tv.dreamx"}
        server.S.tv.refuse_secure = {"screensaver_enabled"}
        pg.check("#tidy-idle", force=True)
        pg.check("#tidy-anim", force=True)
        pg.click("#tidy-save")
        pg.wait_for_selector("#tidy-res-idle:not([hidden])", timeout=15000)
        self.assertIn("refused", pg.inner_text("#tidy-res-idle"))
        self.assertFalse(pg.is_checked("#tidy-idle"), "a refused switch is not shown as on")
        self.assertTrue(pg.is_checked("#tidy-anim"))
        self.assertTrue(pg.is_visible("#tidy-undo"))
        pg.click("#tidy-save")
        uh.reach_done(pg)

    def test_find_the_tv_after_a_lost_link_can_set_up_again(self):
        from couchtv_setup import server
        from unittest import mock
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.to_plan(pg)
        self.install(pg)
        orig = server.api

        def api(method, path, body):
            if path == "/api/link-tv":
                raise server.TvError("Gone.", "no_tv")
            return orig(method, path, body)
        with mock.patch.object(server, "api", api):
            self.code_panel(pg)
            pg.fill("#fl-code", "ABCD-EFGH")
            pg.click("#fl-go")
            pg.click("#link-ask-yes")
            pg.wait_for_selector("#link-fix:not([hidden])")
        pg.click("#link-fix-go")
        pg.wait_for_selector("#found .tvc")
        self.to_plan_from_find(pg)
        self.install(pg)                         # Finish must come up again
        self.assertTrue(pg.is_visible("#studio-cta"))

    # ---- the list ----

    def test_no_tvs_found(self):
        pg = self.open(uh.Harness(rows=[]))
        pg.click("#setup-start")
        pg.wait_for_selector("#find-help:not([hidden])")
        self.assertEqual(pg.locator("#found .tvc").count(), 0)
        self.assertIn("No TV found.", visible_text(pg))
        pg.click("#nohere-go")
        pg.wait_for_selector('section[data-step="nohere"]:not([hidden])')
        self.assertTrue(pg.is_visible("#ip"))

    def test_many_tvs(self):
        rows = [uh.row(f"192.0.2.{40 + i}", f"Room {i + 1} TV", "ready") for i in range(9)]
        pg = self.open(uh.Harness(rows=rows))
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc")
        self.assertEqual(pg.locator("#found .tvc").count(), 9)
        self.assertEqual(pg.get_by_role("button", name="Set up this TV").count(), 9)
        for w in WIDTHS:
            pg.set_viewport_size({"width": w, "height": 900})
            self.no_sideways_scroll(pg, f"find with 9 TVs at {w}")

    def test_details_shows_model_and_address(self):
        pg = self.open(uh.Harness())
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc")
        card = pg.locator("#found .tvc").nth(0)
        self.assertTrue(card.locator(".detail").is_hidden())
        card.get_by_role("button", name="Details").click()
        self.assertIn("Reported as AI PONT", card.locator(".detail").inner_text())
        self.assertIn("Address 192.0.2.21", card.locator(".detail").inner_text())

    def test_stale_and_unconfirmed_rows_are_never_offered_as_ready(self):
        rows = [uh.row("192.0.2.51", "Missed TV", "switch", adb_5555=False, stale=True),
                uh.row("192.0.2.52", "Silent TV", "switch", adb_5555=False, adb_unconfirmed=True),
                uh.row("192.0.2.53", "Wrongly ready TV", "ready", stale=True)]
        pg = self.open(uh.Harness(rows=rows))
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc")
        self.assertEqual(pg.get_by_role("button", name="Set up this TV").count(), 0)
        self.assertEqual(pg.locator("#found .pill", has_text="Looking for it again").count(), 2)
        stale = pg.locator("#found .tvc", has_text="Missed TV")
        self.assertTrue(stale.locator("button.btn").is_disabled())
        pg.locator("#found .tvc", has_text="Silent TV").get_by_role("button", name="Show me how").click()
        pg.wait_for_selector("#guide:not([hidden])")
        self.assertEqual(self.h.log.count("/api/connect"), 0)

    def test_a_tv_that_needs_the_helper_keeps_its_action(self):
        rows = [uh.row("192.0.2.61", "Den TV", "other", other="Tizen", android=False),
                uh.row("192.0.2.62", "Other TV", "other", other="VIDAA", android=False),
                uh.row("192.0.2.63", "Odd TV", "other", other="Somethingelse", android=False)]
        pg = self.open(uh.Harness(rows=rows))
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc")
        self.assertIn("Needs the Helper", pg.locator("#found .tvc").nth(0).inner_text())
        pg.get_by_role("button", name="Set up the helper").first.click()
        self.assertEqual(step(pg), "helper-tv")
        self.assertIn("Your Samsung TV needs the helper.", pg.inner_text("#helper-tv-title"))
        pg.click("#back")
        self.assertEqual(step(pg), "find")
        self.assertIn("Needs the Helper", pg.locator("#found .tvc").nth(1).inner_text())      # VIDAA now has the helper too
        self.assertEqual(pg.locator("#found .tvc").nth(1).get_by_role("button", name="Set up the helper").count(), 1)
        self.assertEqual(pg.locator("#found .tvc").nth(2).get_by_role("link", name="Open the guide").count(), 1)

    def test_the_address_box_is_on_the_help_page(self):
        pg = self.open(uh.Harness(rows=[]))
        pg.click("#setup-start")
        pg.wait_for_selector("#find-help:not([hidden])")
        self.assertTrue(pg.is_hidden("#ip"))
        pg.click("#nohere-go")
        pg.wait_for_selector('section[data-step="nohere"]:not([hidden])')
        pg.fill("#ip", "192.0.2.77")
        pg.press("#ip", "Enter")                    # Enter does what Use this does
        pg.wait_for_selector('section[data-step="kind"]:not([hidden])')

    # ---- website buttons land on the right screen, never on the home (3 Dec 2026) ----

    def open_on_intent(self, harness):
        harness.start()
        self.addCleanup(harness.stop)
        self.h = harness
        ctx = BROWSER.new_context(viewport={"width": 1440, "height": 900})
        self.addCleanup(ctx.close)
        pg = ctx.new_page()
        self.errors = []
        pg.on("pageerror", lambda e: self.errors.append(str(e)))
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        pg.goto(harness.url)
        return pg

    def with_intent(self, intent, kind=""):
        from unittest import mock
        from couchtv_setup import smarthome

        def fake_find(progress=lambda *a: None):
            smarthome.SM.reset()
            smarthome.SM.ha_found = [{"base": "http://192.0.2.50:8123", "name": "Home Assistant"}]
            smarthome.SM.hue_found = ["192.0.2.51"]
            return smarthome.view()
        p = mock.patch.object(smarthome, "find", fake_find)
        p.start()
        self.addCleanup(p.stop)
        uh.server.S.intent, uh.server.S.smart_kind = intent, kind
        self.addCleanup(lambda: setattr(uh.server.S, "intent", None))

    def test_smart_button_opens_the_smart_home_step_not_the_home(self):
        self.with_intent("smart")
        pg = self.open_on_intent(uh.Harness())
        pg.wait_for_selector('section[data-step="smart"]:not([hidden])', timeout=20000)
        pg.wait_for_selector("#sh-list .shrow", timeout=20000)
        text = pg.inner_text('section[data-step="smart"]')
        self.assertIn("Smart home", text)
        self.assertIn("Sign in once", text)
        self.assertIn("Press the Hue bridge button", text)
        self.assertIn("Not listed? Add by address", text)
        self.assertTrue(pg.is_visible("#sh-done0"))
        self.assertEqual(pg.evaluate("document.querySelector('section[data-step=\"done\"]').hidden"), True)

    def test_find_button_opens_the_tv_search(self):
        self.with_intent("find")
        pg = self.open_on_intent(uh.Harness())
        pg.wait_for_selector('section[data-step="find"]:not([hidden])', timeout=20000)

    def test_opened_card_has_open_again_and_copy_link(self):
        pg = self.open(uh.Harness())
        pg.evaluate("window.CouchApp.openSite('https://couchtv.joshuaseage.com/link?code=ABCD-EFGH', true)")
        pg.wait_for_selector("#opened:not([hidden])")
        self.assertIn("Opened in your browser", pg.inner_text("#opened"))
        self.assertIn("ABCD-EFGH", pg.inner_text("#opened-url"))
        self.assertTrue(pg.is_visible("#opened-again") and pg.is_visible("#opened-copy"))
        pg.click("#opened-close")
        self.assertTrue(pg.is_hidden("#opened"))

    # ---- the rest of the flows still work ----

    def test_phone_remote_health_report_and_debugging_off(self):
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.sign_in(pg)
        self.to_plan(pg)
        self.install(pg)
        self.menu(pg, "#health-look")
        pg.wait_for_selector('section[data-step="health"]:not([hidden])')
        self.assertTrue(pg.inner_text("#health-text").strip().startswith("{"))
        self.assertTrue(pg.is_visible("#health-send"))
        pg.click("#back")
        self.assertEqual(step(pg), "done")
        self.menu(pg, "#remote-go")
        pg.wait_for_selector('section[data-step="remote"]:not([hidden])', timeout=30000)
        self.assertTrue(pg.is_visible("#remote-addr"))
        pg.click("#remote-code")
        pg.wait_for_selector("#remote-status:not(:empty)")
        pg.click("#back")
        self.menu(pg, "#debug-off")
        pg.wait_for_selector('section[data-step="debug"]:not([hidden])')
        self.assertIn("safest", pg.inner_text("#debug-line"))
        pg.click("#debug-go")
        uh.reach_done(pg)
        self.assertIn("Debugging is off", pg.inner_text("#done-line"))
        self.assertTrue(pg.is_hidden("#debug-off"))
        self.assertTrue(pg.is_hidden("#remote-go"))

    def test_home_shows_the_card_four_tiles_and_a_closed_more_menu(self):
        pg = self.open(uh.Harness())
        self.to_plan(pg)
        self.install(pg)
        body = visible_text(pg)
        for word in ("Connect everything", "Add another TV", "Help"):
            self.assertIn(word, body)
        # the menu items are not on screen until More is opened, and each old feature is one press away
        for sel in ("#remote-go", "#health-look", "#perms-go", "#finish-go", "#debug-off", "#whatdone-go", "#undo-home"):
            self.assertTrue(pg.is_hidden(sel), sel)
        pg.click("#more-menu > summary")
        for sel in ("#remote-go", "#health-look", "#perms-go", "#finish-go", "#debug-off", "#whatdone-go", "#undo-home"):
            self.assertTrue(pg.is_visible(sel), sel)
        self.assertIn("Take Couch TV off a TV", pg.inner_text("#undo-home"))

    def test_helper_turns_itself_on_after_the_tv_is_linked_with_one_line(self):
        from couchtv_setup.helper import config as hconfig
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.sign_in(pg)
        self.assertNotEqual(hconfig.load()["mode"], "helper", "not before a TV is linked")
        self.to_plan(pg)
        pg.click("#setup-go")
        pg.wait_for_selector('section[data-step="tidy"]:not([hidden])', timeout=30000)
        pg.click("#tidy-skip")
        pg.wait_for_selector('section[data-step="connect"]:not([hidden])', timeout=20000)
        pg.wait_for_selector("#cn-list ~ .helperline:not([hidden])", timeout=30000)
        self.assertIn("Couch TV helper is on, so your TV gets your designs straight away.", pg.inner_text("#cn-list ~ .helperline"))
        self.assertEqual(hconfig.load()["mode"], "helper")

    def test_update_button_only_when_a_newer_version_exists(self):
        from unittest import mock
        m = mock.patch.object(uh.server.direct, "CHECK_INBOX_MIN", (0, 13, 15))    # the pretend TV has 0.13.15
        m.start()
        self.addCleanup(m.stop)
        pg = self.open(uh.Harness(latest="v0.13.15"))
        self.to_plan(pg)
        self.install(pg)
        pg.wait_for_selector("#tv-status:not(:empty)")
        self.assertIn("up to date", pg.inner_text("#tv-status"))
        self.assertTrue(pg.is_hidden("#update-go"))
        pg2 = self.open(uh.Harness(latest="v0.13.99"))
        self.to_plan(pg2)
        self.install(pg2)
        pg2.wait_for_selector("#update-go:not([hidden])")
        self.assertNotIn("up to date", pg2.inner_text("#tv-status"))

    def test_connect_everything_counts_only_connected_and_account_things(self):
        home = {"v": 1, "rev": 1, "people": [{"id": "p_mia12345", "name": "Mia"}], "town": {"name": "Sampletown", "lat": -28.8, "lon": 153.4}}
        pg = self.open(uh.Harness(stub=uh.stub_account(home=home)))
        self.sign_in(pg)
        self.to_plan(pg)
        pg.click("#setup-go")
        pg.wait_for_selector('section[data-step="tidy"]:not([hidden])', timeout=30000)
        pg.click("#tidy-skip")
        pg.wait_for_selector('section[data-step="connect"]:not([hidden])', timeout=20000)
        pg.wait_for_selector("#cn-list .cnrow", timeout=20000)
        text = pg.inner_text("#cn-list")
        self.assertIn("Sign in once", text)
        self.assertIn("Press the button on the Hue bridge", text)
        self.assertIn("Sonos speakers (3)", text)
        self.assertIn("Found", text)
        self.assertEqual(pg.locator("#cn-list .cnrow.found .tk").count(), 0)     # a speaker never gets the green tick
        self.assertNotIn("192.0.2", pg.evaluate("document.getElementById('cn-list').innerHTML"))   # no address reaches this screen
        pg.click("#cn-go")
        pg.wait_for_selector("#cn-go-text:has-text('Done')", timeout=20000)
        pg.click("#cn-go")
        pg.wait_for_selector('section[data-step="connect-done"]:not([hidden])')
        # Mia's people, the town and the TV itself count; the two found speakers and the two waiting steps do not
        self.assertIn("Your TV has 3 things connected", pg.inner_text("#cd-title"))
        self.assertTrue(pg.is_visible("#cd-editor"))
        self.assertIn("Open the editor", pg.inner_text("#cd-editor"))

    def test_welcome_keeps_the_extras_behind_more(self):
        pg = self.open(uh.Harness())
        body = visible_text(pg)
        self.assertNotIn("Extra features", body)
        self.assertNotIn("Which TVs work", body)
        self.assertNotIn("Take Couch TV off a TV", body)
        self.assertIn("More", body)
        self.assertEqual(pg.inner_text("h1").replace("\n", "|"), "Put Couch TV|on your TV")
        pg.click("#more > summary")
        pg.wait_for_selector("#undo-start", state="visible")
        self.assertTrue(pg.is_visible("#helper-later-go"))
        self.assertIn("Which TVs work", visible_text(pg))

    def test_cards_in_a_row_line_up(self):
        rows = [uh.row("192.0.2.71", "A", "ready"), uh.row("192.0.2.72", "A much longer name for a TV in the big house", "switch", adb_5555=False),
                uh.row("192.0.2.73", "Den TV", "other", other="Tizen", android=False)]
        pg = self.open(uh.Harness(rows=rows))
        pg.click("#setup-start")
        pg.wait_for_selector("#found .tvc")
        tops = pg.evaluate("[...document.querySelectorAll('#found .tvc')].map(c => [...c.querySelectorAll(':scope > button.btn, :scope > a.btn')].map(b => Math.round(b.getBoundingClientRect().top)))")
        self.assertEqual(len({t[0] for t in tops}), 1, tops)
        pills = pg.evaluate("[...document.querySelectorAll('#found .pill')].map(p => Math.round(p.getBoundingClientRect().height))")
        self.assertEqual(len(set(pills)), 1, pills)

    def test_take_couch_tv_off_a_tv(self):
        pg = self.open(uh.Harness())
        pg.click("#more > summary")
        pg.click("#undo-start")
        pg.wait_for_selector("#found .tvc")
        self.assertIn("Choose this TV", pg.inner_text("#found"))
        pg.locator("#found .tvc").nth(0).get_by_role("button", name="Choose this TV").click()
        pg.wait_for_selector('section[data-step="undo"]:not([hidden])', timeout=20000)
        self.assertTrue(pg.is_hidden("#steps"))
        pg.click("#back")
        self.assertEqual(step(pg), "find")
        pg.locator("#found .tvc").nth(0).get_by_role("button", name="Choose this TV").click()
        pg.wait_for_selector('section[data-step="undo"]:not([hidden])', timeout=20000)
        pg.click("#undo-go")
        pg.wait_for_selector('section[data-step="undone"]:not([hidden])', timeout=30000)

    def test_helper_is_still_reachable(self):
        pg = self.open(uh.Harness())
        pg.click("#more > summary")
        pg.wait_for_selector("#helper-later:not([hidden])")
        pg.click("#helper-later-go")
        self.assertEqual(step(pg), "extras")
        self.assertTrue(pg.is_visible("#extras-on"))

    # ---- keyboard ----

    def test_keyboard_alone_gets_through(self):
        pg = self.open(uh.Harness())
        pg.keyboard.press("Tab")
        for _ in range(8):
            if pg.evaluate("document.activeElement.id") == "setup-start":
                break
            pg.keyboard.press("Tab")
        self.assertEqual(pg.evaluate("document.activeElement.id"), "setup-start")
        pg.keyboard.press("Enter")
        pg.wait_for_selector("#found .tvc")
        self.assertEqual(pg.evaluate("document.activeElement.tagName"), "H1", "focus moves to the new screen's heading")
        for _ in range(12):
            pg.keyboard.press("Tab")
            if pg.evaluate("document.activeElement.textContent.trim()") == "Set up this TV":
                break
        self.assertEqual(pg.evaluate("document.activeElement.textContent.trim()"), "Set up this TV")
        outline = pg.evaluate("getComputedStyle(document.activeElement).outlineStyle")
        self.assertNotEqual(outline, "none", "the focused button shows a ring")
        pg.keyboard.press("Enter")
        pg.wait_for_selector('section[data-step="plan"]:not([hidden])', timeout=20000)
        pg.fill("#tv-room", "Keyboard TV")
        pg.keyboard.press("Enter")                   # Enter in the name box starts the setup
        pg.wait_for_selector('section[data-step="tidy"]:not([hidden])', timeout=30000)
        pg.click("#tidy-skip")
        uh.reach_done(pg, timeout=30000)

    # ---- layout ----

    def test_no_sideways_scroll_390(self):
        self.scroll_check(390)

    def test_no_sideways_scroll_768(self):
        self.scroll_check(768)

    def test_no_sideways_scroll_1440(self):
        self.scroll_check(1440)

    def scroll_check(self, w):
        if True:
            pg = self.open(uh.Harness(stub=uh.stub_account()), width=w)
            self.sign_in(pg)
            self.no_sideways_scroll(pg, f"welcome at {w}")
            self.to_plan(pg)
            self.no_sideways_scroll(pg, f"plan at {w}")
            pg.click("#plan-details > summary")
            pg.wait_for_selector("#plan-list li", state="attached")
            pg.click("#plan-details .sub > summary")
            self.no_sideways_scroll(pg, f"plan open at {w}")
            self.install(pg, "A very long name for a TV in a big house")
            self.no_sideways_scroll(pg, f"finish at {w}")
            self.menu(pg, "#health-look")
            pg.wait_for_selector('section[data-step="health"]:not([hidden])')
            self.no_sideways_scroll(pg, f"the report at {w}")
            pg.click("#back")
            pg.click("#another-go")
            pg.wait_for_selector("#found .tvc")
            self.no_sideways_scroll(pg, f"find at {w}")
            pg.click("#nohere-go")
            self.no_sideways_scroll(pg, f"help at {w}")
            for name in ("kind", "dev-google", "dev-google-pair", "dev-classic", "allow", "fix-home", "phone-route",
                         "stop", "blocked", "undo", "extras", "helper-tv", "work", "remote", "health", "debug"):
                pg.evaluate("(n) => document.querySelectorAll('section').forEach(s => s.hidden = s.dataset.step !== n)", name)
                self.no_sideways_scroll(pg, f"{name} at {w}")

    # ---- nothing leaves this computer ----

    def test_nothing_is_fetched_from_outside(self):
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.sign_in(pg)
        self.to_plan(pg)
        self.install(pg)
        pg.wait_for_timeout(300)
        outside = [u for u in self.requests if not u.startswith(self.h.url[:-1]) and not u.startswith("data:")]
        self.assertEqual(outside, [])
        fonts = [u for u in self.requests if u.endswith(".woff2")]
        self.assertTrue(any("nunito" in u for u in fonts) and any("inter" in u for u in fonts), fonts)
        got = pg.evaluate("[document.fonts.check('900 20px Nunito'), document.fonts.check('500 16px Inter')]")
        self.assertEqual(got, [True, True])

    # ---- words ----

    def test_words_follow_the_text_rules(self):
        banned = re.compile(r"couch-tv|\bbeta\b|experimental|coming soon|[–—]", re.I)
        pg = self.open(uh.Harness(stub=uh.stub_account()))
        self.sign_in(pg)
        seen = []
        for name in pg.evaluate("[...document.querySelectorAll('section')].map(s => s.dataset.step)"):
            pg.evaluate("(n) => document.querySelectorAll('section').forEach(s => s.hidden = s.dataset.step !== n)", name)
            seen.append((name, pg.evaluate("document.querySelector('section:not([hidden])').innerText")))
        seen.append(("header", pg.inner_text("header")))
        for name, text in seen:
            m = banned.search(text)
            self.assertIsNone(m, f"{name}: {m and m.group(0)}")
        # the help lines (the help page and the empty list) are 14 words or fewer
        for name, sel in (("nohere", 'section[data-step="nohere"]'), ("find-help", "#find-help")):
            pg.evaluate("(n) => document.querySelectorAll('section').forEach(s => s.hidden = s.dataset.step !== n)", "find" if name == "find-help" else name)
            pg.evaluate("document.getElementById('find-help').hidden = false")
            lines = pg.evaluate("(sel) => [...document.querySelectorAll(sel + ' li, ' + sel + ' .hint, ' + sel + ' .lede')].filter(e => e.offsetParent).map(e => e.innerText)", sel)
            self.assertTrue(lines, name)
            for line in lines:
                for sentence in re.split(r"(?<=[.?!])\s+", line.strip()):
                    self.assertLessEqual(len(sentence.split()), 14, f"{name}: {sentence}")


if __name__ == "__main__":
    unittest.main()
