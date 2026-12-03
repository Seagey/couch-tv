"""Fixes from the 4 Dec 2026 auto start review (rows 6, 14, 15, 17, 21, 22 and the Setup lines): the helper's file, the page
server's undo and connect, and the words. Pretend TVs only."""
import os
import pathlib
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ["COUCHTV_SETUP_HOME"] = tempfile.mkdtemp()

from couchtv_setup import autostart, server, steps  # noqa: E402
from couchtv_setup.helper import config as hconfig, control, wakewatch  # noqa: E402
from couchtv_setup.tv import TvError  # noqa: E402
from faketv import FakeTv  # noqa: E402


class Entry(unittest.TestCase):
    def test_a_save_from_setup_is_stamped_and_clears_a_rejected_note(self):
        d = tempfile.mkdtemp()
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "Lounge", "key": "k"}, d)
        first = hconfig.load(d)["wake_tvs"][0]
        self.assertTrue(first["at"] > 0)
        self.assertTrue(hconfig.mark_wake_link("192.0.2.10", True, d))
        self.assertEqual(hconfig.load(d)["wake_tvs"][0]["link"], "rejected")
        self.assertFalse(hconfig.mark_wake_link("192.0.2.10", True, d))      # no write when nothing changed
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "Lounge", "key": "k"}, d)
        self.assertNotIn("link", hconfig.load(d)["wake_tvs"][0])

    def test_a_move_is_one_locked_step_and_keeps_the_stamp(self):
        d = tempfile.mkdtemp()
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "Lounge", "key": "k", "at": 5}, d)
        hconfig.move_wake_tv("192.0.2.10", {"ip": "192.0.2.77", "name": "Lounge", "key": "k", "at": 5}, d)
        rows = hconfig.load(d)["wake_tvs"]
        self.assertEqual([(t["ip"], t["at"]) for t in rows], [("192.0.2.77", 5)])

    def test_the_set_asks_a_tv_again_when_setup_saves_it_again(self):
        class W:
            def __init__(self, entry, connect, locate, on_move=None):
                self.entry, self.retried = dict(entry), 0

            def start(self):
                pass

            def stop(self):
                pass

            def retry(self):
                self.retried += 1
        s = wakewatch.WakeSet(connect=None, locate=None, factory=W)
        s.sync([{"ip": "192.0.2.10", "key": "a", "at": 1}])
        s.sync([{"ip": "192.0.2.10", "key": "a", "at": 1}])
        self.assertEqual(s.watchers["a"].retried, 0)
        s.sync([{"ip": "192.0.2.10", "key": "a", "at": 2}])
        self.assertEqual(s.watchers["a"].retried, 1)

    def test_the_controller_writes_a_rejected_link_into_the_file_for_setup(self):
        d = tempfile.mkdtemp()
        hconfig.turn_on(False, d)
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "Lounge", "key": "a"}, d)

        class Fleet:
            rows = [{"name": "Lounge", "ip": "192.0.2.10", "state": "rejected"}]

            def sync(self, *a, **k):
                pass

            def snapshot(self):
                return self.rows

            def stop(self):
                pass

        class Awake:
            def update(self, *a, **k):
                pass

            def release(self):
                pass
        fleet = Fleet()
        ctl = control.Controller(d, None, {}, awake=Awake(), knock=lambda *a, **k: True, wakes=fleet)
        ctl.tick()
        self.assertEqual(hconfig.load(d)["wake_tvs"][0].get("link"), "rejected")
        fleet.rows = [{"name": "Lounge", "ip": "192.0.2.10", "state": "watching"}]
        ctl.tick()
        self.assertNotIn("link", hconfig.load(d)["wake_tvs"][0])
        ctl.quit()


class PageServer(unittest.TestCase):
    def setUp(self):
        self.old = (server.S.tv, server.S.ip, server.S.tv_key, server.S.route, server.run_job)
        server.run_job = lambda name, fn: fn(lambda f, m=None: None)
        hconfig.save(hconfig.default())
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "Lounge", "key": "k1"})

    def tearDown(self):
        server.S.tv, server.S.ip, server.S.tv_key, server.S.route, server.run_job = self.old

    def test_a_failed_undo_still_takes_the_tv_out_of_the_helper_list(self):
        tv = FakeTv("google")
        server.S.tv, server.S.ip, server.S.tv_key, server.S.route = tv, "192.0.2.10", "k1", "tcp"
        orig = tv.shell

        def failing(cmd, *a, **k):
            if cmd.startswith("pm uninstall") or cmd.startswith("pm enable"):
                raise TvError("The TV stopped answering", "lost")
            return orig(cmd, *a, **k)
        tv.shell = failing
        with self.assertRaises(TvError):
            server.api("POST", "/api/undo", {})
        self.assertEqual(hconfig.load()["wake_tvs"], [])

    def test_a_good_undo_does_the_same(self):
        tv = FakeTv("google")
        server.S.tv, server.S.ip, server.S.tv_key, server.S.route = tv, "192.0.2.10", "k1", "tcp"
        server.api("POST", "/api/undo", {})
        self.assertEqual(hconfig.load()["wake_tvs"], [])

    def test_setup_says_which_tvs_turned_the_key_down(self):
        self.assertEqual(server.helper_state()["wake_lost"], [])
        hconfig.mark_wake_link("192.0.2.10", True)
        self.assertEqual(server.helper_state()["wake_lost"], ["Lounge"])

    def test_connecting_a_watched_tv_again_stamps_it_so_the_helper_asks_at_once(self):
        before = hconfig.load()["wake_tvs"][0]["at"]
        hconfig.mark_wake_link("192.0.2.10", True)
        import time
        orig = time.time
        time.time = lambda: before + 100
        try:
            server._attach(FakeTv("google"), "192.0.2.10", "tcp")
        finally:
            time.time = orig
        row = hconfig.load()["wake_tvs"][0]
        self.assertGreater(row["at"], before)
        self.assertNotIn("link", row)


class Words(unittest.TestCase):
    def test_new_lines_are_plain(self):
        every = [autostart.LOST_WORDS, wakewatch.REJECTED_WORDS, autostart.GENERIC_STEP]
        for w in every:
            self.assertNotRegex(w, r"[–—]")
            self.assertNotRegex(w.lower(), r"not possible|cannot|can't|could not look|could not reach")
        self.assertNotIn("already starts on its home", autostart.GENERIC_STEP)

    def test_the_page_asks_before_the_sleep_test_and_gives_power_on_its_own_screen(self):
        html = pathlib.Path(HERE).parent.joinpath("couchtv_setup", "web", "index.html").read_text(encoding="utf-8")
        js = pathlib.Path(HERE).parent.joinpath("couchtv_setup", "web", "app.js").read_text(encoding="utf-8")
        self.assertRegex(html, r'id="sleep-test" checked')
        self.assertIn("turn off and on for a moment", html)
        self.assertIn("soundbar", html)
        self.assertIn('data-step="poweron"', html)
        self.assertIn("sleep_test: $(\"sleep-test\").checked", js)
        self.assertIn('show("poweron")', js)
        self.assertNotRegex(html, r"[–—]")


if __name__ == "__main__":
    unittest.main()
