"""Fixes from round 2 of the 4 Dec 2026 auto start review (N5, row 13's gap, row 15's gaps, N9). Pretend TVs only."""
import os
import pathlib
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ["COUCHTV_SETUP_HOME"] = tempfile.mkdtemp()

from couchtv_setup import autostart, server, steps  # noqa: E402
from couchtv_setup.helper import config as hconfig, control, menu, wakewatch  # noqa: E402
from faketv import FakeTv  # noqa: E402
from test_autostart import AutoTv, HOME  # noqa: E402

WEB = pathlib.Path(HERE).parent / "couchtv_setup" / "web"


class MenuWordsForLinks(unittest.TestCase):
    def _state(self, link, ready=True):
        tv = {"name": "Lounge", "ip": "192.0.2.10", "kind": "android", "ready": ready}
        return {"running": True, "paused": False, "tvs": [tv], "wake": [{"name": "Lounge", "ip": "192.0.2.10", "state": link}]}

    def test_a_tv_that_turned_the_key_down_is_not_connected_or_ready(self):
        st = self._state("rejected")
        self.assertNotIn("connected", menu.headline(st))
        self.assertEqual(menu.headline(st), "Running. 0 of 1 TVs reachable.")
        self.assertEqual(menu.dot(st), "amber")
        self.assertEqual(menu.tv_line(st["tvs"][0], st), "Lounge: Google TV, needs linking again")

    def test_asleep_and_waiting_tvs_are_never_ready(self):
        for link, word in (("asleep", "asleep"), ("reconnecting", "waiting for the TV")):
            st = self._state(link)
            self.assertNotIn("ready", menu.tv_line(st["tvs"][0], st))
            self.assertIn(word, menu.tv_line(st["tvs"][0], st))
            self.assertNotIn("connected", menu.headline(st))

    def test_a_watching_tv_is_still_connected(self):
        st = self._state("watching")
        self.assertEqual(menu.headline(st), "Running. 1 TV connected.")
        self.assertEqual(menu.tv_line(st["tvs"][0], st), "Lounge: Google TV, ready")


class SleepTestCannotBeChecked(unittest.TestCase):
    def test_no_wakefulness_means_no_pass_and_the_computer_tick_stays_on(self):
        tv = AutoTv("google")
        tv.front_pkg = HOME
        orig = tv._one

        def mute(c):
            return "" if c.startswith("dumpsys power") else orig(c)
        tv._one = mute
        r = autostart.sleep_wake(tv)
        self.assertEqual(r["status"], "unchecked")
        self.assertIn("could not be checked", r["words"])
        self.assertIn("WAKEUP", tv.keys)                      # the TV is not left asleep
        self.assertTrue(autostart.wake_default(tv, r, None))
        self.assertNotRegex(r["words"], r"[–—]")


class ComputerTick(unittest.TestCase):
    def setUp(self):
        self.old = (server.S.tv, server.S.ip, server.S.tv_key, server.S.route, server.run_job)
        server.run_job = lambda name, fn: fn(lambda f, m=None: None)
        self.calls = []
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

    def test_a_helper_the_person_turned_off_is_not_turned_on_by_the_tick_alone(self):
        hconfig.turn_off()
        r = server.api("POST", "/api/helper/wake", {"on": True})
        self.assertTrue(r.get("declined"))
        self.assertEqual(hconfig.load()["wake_tvs"], [])
        self.assertNotIn("enable", self.calls)

    def test_ticking_it_after_the_plain_words_turns_the_helper_on(self):
        hconfig.turn_off()
        r = server.api("POST", "/api/helper/wake", {"on": True, "allow_helper": True})
        self.assertTrue(r["on"])
        cfg = hconfig.load()
        self.assertEqual(cfg["mode"], "helper")
        self.assertFalse(cfg["declined"])
        self.assertEqual(len(cfg["wake_tvs"]), 1)

    def test_the_setup_answer_says_when_the_helper_is_off(self):
        self.assertFalse(hconfig.load()["declined"])
        hconfig.turn_off()
        self.assertTrue(hconfig.load()["declined"])

    def test_the_tick_is_on_the_finish_screen_and_applies_at_the_end_of_setup(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        js = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIn('id="wake-on"', html.split('data-step="whatdone"')[0].split('data-step="done"')[1])
        self.assertNotIn('id="wake-on"', html.split('data-step="whatdone"')[1])
        self.assertIn('id="wake-done"', html)
        self.assertNotIn("if (box.checked && !a.wake_on) send(true)", js)
        self.assertIn("state.wakeApply", js)
        self.assertIn("helper_declined", js)
        self.assertIn("The helper is off on this computer. Ticking this turns it on", js)
        for t in (html, js):
            self.assertNotRegex(t, r"[–—]")

    def test_the_plan_words_match(self):
        src = pathlib.Path(steps.__file__).read_text(encoding="utf-8")
        self.assertIn("Keep this computer on so Couch TV opens when the TV turns on to its home. It is ticked for you", src)
        self.assertIn("Setup adds this TV to the helper and a start up item to this computer when setup ends", src)
        self.assertIn("If you turned the helper off before, it starts unticked", src)
        self.assertNotIn("every time the TV turns on", src)


class MenuWords(unittest.TestCase):
    def test_a_tls_tv_after_a_restart_has_a_step(self):
        line = menu.wake_line({"name": "Lounge", "state": "reconnecting", "route": "tls"})
        self.assertIn("Wireless debugging", line)
        self.assertIn("press Find the TV", line)
        self.assertNotRegex(line, r"[–—]")

    def test_a_tcp_tv_keeps_the_waiting_words(self):
        self.assertEqual(menu.wake_line({"name": "Lounge", "state": "reconnecting", "route": "tcp"}),
                         "Lounge: waiting for the TV to answer")

    def test_an_asleep_tv_says_asleep_not_link_again(self):
        w = wakewatch.WakeWatcher({"ip": "192.0.2.10", "name": "Lounge", "route": "tcp", "port": 5555, "key": "k"},
                                  lambda e: (_ for _ in ()).throw(
                                      __import__("couchtv_setup.tv", fromlist=["TvError"]).TvError(
                                          "asleep", "lost", "TimeoutError: timed out", refused=False)),
                                  sleep=lambda s: None, clock=lambda: 0)
        w.step()
        line = menu.wake_line(w.snapshot())
        self.assertIn("asleep", line)
        self.assertNotIn("link this TV again", line)

    def test_the_snapshot_carries_the_route(self):
        w = wakewatch.WakeWatcher({"ip": "192.0.2.10", "name": "L", "route": "tls", "port": 1, "key": "k"}, lambda e: None,
                                  sleep=lambda s: None, clock=lambda: 0)
        self.assertEqual(w.snapshot()["route"], "tls")


class Quiet(unittest.TestCase):
    def _fleet(self):
        class Fleet:
            def sync(self, *a, **k):
                pass

            def snapshot(self):
                return []

            def stop(self):
                pass

        class Awake:
            def update(self, *a, **k):
                pass

            def release(self):
                pass
        return Fleet(), Awake()

    def test_the_helper_quits_when_setup_took_the_last_reason_away(self):
        d = tempfile.mkdtemp()
        hconfig.turn_on(True, d)
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "L", "key": "a"}, d)
        fleet, awake = self._fleet()
        ctl = control.Controller(d, None, {}, awake=awake, knock=lambda *a, **k: True, wakes=fleet)
        ctl.tick()
        self.assertFalse(ctl.quit_event.is_set())
        cfg = hconfig.load(d)
        cfg["mode"], cfg["autostart"], cfg["wake_tvs"] = "once", False, []
        hconfig.save(cfg, d)
        ctl.tick()
        self.assertTrue(ctl.quit_event.is_set())

    def test_the_helper_quits_within_a_second_of_the_file_change(self):
        import threading
        d = tempfile.mkdtemp()
        hconfig.turn_on(True, d)
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "L", "key": "a"}, d)
        fleet, awake = self._fleet()
        ctl = control.Controller(d, None, {}, awake=awake, knock=lambda *a, **k: True, wakes=fleet)
        ctl.tick()
        t = threading.Thread(target=ctl.watch_file, args=(0.05,), daemon=True)
        t.start()
        time.sleep(0.2)
        self.assertFalse(ctl.quit_event.is_set())
        cfg = hconfig.load(d)
        cfg["mode"], cfg["autostart"], cfg["wake_tvs"] = "once", False, []
        hconfig.save(cfg, d)
        self.assertTrue(ctl.quit_event.wait(3))     # no tick ran: the file watcher did it
        t.join(2)

    def test_the_helper_stays_while_another_tv_needs_it(self):
        d = tempfile.mkdtemp()
        hconfig.turn_on(True, d)
        hconfig.add_tv("192.0.2.30", "samsung", "Bedroom", d)
        fleet, awake = self._fleet()
        ctl = control.Controller(d, None, {}, awake=awake, knock=lambda *a, **k: True, wakes=fleet)
        ctl.tick()
        cfg = hconfig.load(d)
        cfg["mode"] = "once"
        hconfig.save(cfg, d)
        ctl.tick()
        self.assertFalse(ctl.quit_event.is_set())

    def test_the_trays_own_switch_clears_wake_autostart(self):
        d = tempfile.mkdtemp()
        hconfig.turn_on(True, d)
        cfg = hconfig.load(d)
        cfg["wake_autostart"] = True
        hconfig.save(cfg, d)

        class Item:
            on = False

            def is_enabled(self):
                return self.on

            def enable(self):
                self.on = True

            def disable(self):
                self.on = False
        fleet, awake = self._fleet()
        ctl = control.Controller(d, None, {}, awake=awake, knock=lambda *a, **k: True, wakes=fleet, autostart_mod=Item())
        ctl.cfg["wake_autostart"] = True
        ctl.toggle_autostart()
        self.assertFalse(hconfig.load(d)["wake_autostart"])
        self.assertTrue(hconfig.load(d)["autostart"])


if __name__ == "__main__":
    unittest.main()
