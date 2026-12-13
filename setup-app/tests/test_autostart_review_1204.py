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


class StartUpItem(unittest.TestCase):
    """Ticking Keep this computer on makes the start up item (app.couchtv.helper.plist on a Mac). Unticking and Undo take it away
    again, unless the helper is wanted for something else."""

    def setUp(self):
        from unittest import mock
        self.calls = []
        self.old = (server.S.tv, server.S.ip, server.S.tv_key, server.S.route, server.run_job)
        server.run_job = lambda name, fn: fn(lambda f, m=None: None)
        self.patches = [mock.patch.object(server.hautostart, "enable", lambda *a, **k: self.calls.append("enable")),
                        mock.patch.object(server.hautostart, "disable", lambda *a, **k: self.calls.append("disable") or True),
                        mock.patch.object(server.placement, "needs_move", lambda: False),
                        mock.patch.object(server, "_start_helper", lambda: False),
                        mock.patch.object(server.hsingle, "running", lambda *a, **k: False)]
        for p in self.patches:
            p.start()
        hconfig.save(hconfig.default())
        server.S.tv, server.S.ip, server.S.tv_key, server.S.route = FakeTv("google"), "192.0.2.10", "k1", "tcp"

    def tearDown(self):
        for p in self.patches:
            p.stop()
        server.S.tv, server.S.ip, server.S.tv_key, server.S.route, server.run_job = self.old

    def test_ticking_makes_it_and_unticking_removes_it(self):
        server.api("POST", "/api/helper/wake", {"on": True})
        self.assertIn("enable", self.calls)
        self.assertTrue(hconfig.load()["autostart"] and hconfig.load()["wake_autostart"])
        server.api("POST", "/api/helper/wake", {"on": False})
        self.assertIn("disable", self.calls)
        cfg = hconfig.load()
        self.assertFalse(cfg["autostart"])
        self.assertFalse(cfg["wake_autostart"])
        self.assertEqual(cfg["wake_tvs"], [])

    def test_undo_removes_it_even_when_the_uninstall_fails(self):
        tv = server.S.tv
        server.api("POST", "/api/helper/wake", {"on": True})
        self.calls.clear()
        orig = tv.shell

        def failing(cmd, *a, **k):
            if cmd.startswith("pm uninstall") or cmd.startswith("pm enable"):
                raise TvError("The TV stopped answering", "lost")
            return orig(cmd, *a, **k)
        tv.shell = failing
        with self.assertRaises(TvError):
            server.api("POST", "/api/undo", {})
        self.assertIn("disable", self.calls)
        self.assertFalse(hconfig.load()["autostart"])

    def test_it_stays_when_the_helper_is_wanted_for_another_tv(self):
        server.api("POST", "/api/helper/wake", {"on": True})
        hconfig.add_tv("192.0.2.30", "samsung", "Bedroom")
        self.calls.clear()
        server.api("POST", "/api/helper/wake", {"on": False})
        self.assertNotIn("disable", self.calls)
        self.assertTrue(hconfig.load()["autostart"])

    def test_it_stays_when_a_link_or_connect_everything_turned_the_helper_on_after_the_tick(self):
        server.api("POST", "/api/helper/wake", {"on": True})
        self.assertTrue(hconfig.load()["wake_autostart"])
        server._auto_helper()                    # what linking a TV, Connect everything or the website's send now call
        self.assertFalse(hconfig.load()["wake_autostart"])
        self.calls.clear()
        server.api("POST", "/api/helper/wake", {"on": False})
        self.assertNotIn("disable", self.calls)
        self.assertTrue(hconfig.load()["autostart"])

    def test_undo_keeps_it_when_the_person_turns_start_with_the_computer_on_after_the_tick(self):
        server.api("POST", "/api/helper/wake", {"on": True})
        server.api("POST", "/api/helper/on", {"autostart": True})      # the person's own switch in Setup
        self.calls.clear()
        server.api("POST", "/api/undo", {})
        self.assertNotIn("disable", self.calls)
        self.assertTrue(hconfig.load()["autostart"])

    def test_it_stays_when_another_tv_is_still_in_the_wake_list(self):
        server.api("POST", "/api/helper/wake", {"on": True})
        hconfig.add_wake_tv({"ip": "192.0.2.50", "name": "Study", "key": "k2"})
        self.calls.clear()
        server.api("POST", "/api/helper/wake", {"on": False})
        self.assertNotIn("disable", self.calls)
        self.assertTrue(hconfig.load()["autostart"])

    def test_it_stays_when_the_person_had_turned_start_with_the_computer_on_themselves(self):
        hconfig.turn_on(True)
        server.api("POST", "/api/helper/wake", {"on": True})
        self.assertFalse(hconfig.load()["wake_autostart"])
        self.calls.clear()
        server.api("POST", "/api/helper/wake", {"on": False})
        self.assertNotIn("disable", self.calls)


class EmulatorRows(unittest.TestCase):
    def test_the_plan_names_the_new_steps(self):
        text = " ".join(steps.plan(FakeTv("google"), steps.facts(FakeTv("google")))).lower()
        for part in ("display over other apps", "usage access", "restricted settings", "home button watch", "power on setting",
                     "sleep and wake", "keep this computer on"):
            self.assertIn(part, text)
        for line in steps.plan(FakeTv("google"), steps.facts(FakeTv("google"))):
            self.assertNotRegex(line, r"[–—]")

    def test_the_plan_names_the_watch_on_a_tv_with_only_the_makers_home(self):
        tv = FakeTv("android")
        tv.packages = {"com.maker.home", "com.android.tv.settings"}
        self.assertIn("home button watch", " ".join(steps.plan(tv, steps.facts(tv))).lower())

    def test_known_tvs_come_without_a_scan(self):
        import json
        from couchtv_setup import paths
        (paths.data() / "known-tvs.json").write_text(json.dumps({"192.0.2.10": {"room": "Lounge"}, "8.8.8.8": {"room": "Bad"}}), encoding="utf-8")
        got = server.api("POST", "/api/known-tvs", {})
        self.assertEqual(got, {"tvs": [{"ip": "192.0.2.10", "name": "Lounge"}]})

    def test_a_tv_found_only_by_adb_is_never_called_a_fire_tv(self):
        js = pathlib.Path(HERE).parent.joinpath("couchtv_setup", "web", "app.js").read_text(encoding="utf-8")
        guess = js[js.index("function guessKind"):js.index("function pick")]
        self.assertNotIn("adb_5555", guess)
        self.assertIn('r.kind === "silent"', guess)
        self.assertIn("answers over ADB", js)

    def test_undo_offers_the_known_tvs_before_any_scan(self):
        js = pathlib.Path(HERE).parent.joinpath("couchtv_setup", "web", "app.js").read_text(encoding="utf-8")
        self.assertIn('state.mode = "undo"; undoStart();', js)
        start = js[js.index("function undoStart"):]
        self.assertLess(start.index("/api/known-tvs"), start.index("scan()"))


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
        self.assertIn('"poweron"', js)
        self.assertNotRegex(html, r"[–—]")


if __name__ == "__main__":
    unittest.main()
