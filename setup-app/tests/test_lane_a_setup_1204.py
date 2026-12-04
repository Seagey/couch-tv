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
        pg.click("#power-go")
        pg.wait_for_selector('section[data-step="connect"]:not([hidden])', timeout=30000)
        self.assertTrue(self.box(pg, "connect").is_visible())
        self.assertTrue(self.box(pg, "connect").is_checked())
        pg.click("#cn-go")
        pg.wait_for_selector('section[data-step="connect-done"]:not([hidden])', timeout=30000)
        self.assertTrue(self.box(pg, "connect-done").is_visible())
        self.assertTrue(self.box(pg, "connect-done").is_checked())
        # it can be unticked here, and the TV leaves the helper's list
        self.box(pg, "connect-done").uncheck()
        self.says(pg, "Couch TV opens when you press Home")
        self.assertEqual(hconfig.load()["wake_tvs"], [])
        self.box(pg, "connect-done").check()
        self.says(pg, "Couch TV Helper will open")
        self.assertEqual(len(hconfig.load()["wake_tvs"]), 1)
        pg.click("#cd-home")
        pg.wait_for_selector('section[data-step="done"]:not([hidden])')
        self.assertTrue(pg.is_checked("#wake-on"))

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


if __name__ == "__main__":
    unittest.main()
