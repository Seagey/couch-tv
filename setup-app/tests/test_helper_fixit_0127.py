"""The Helper's half of "Fix it for me" on the TV's card (27 Jan 2027): the heartbeat the card reads, the request it answers, the
repair it runs, and the answer it writes. Pretend TV, pretend clock. No real TV is touched."""
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ["COUCHTV_SETUP_HOME"] = tempfile.mkdtemp()

from couchtv_setup import autostart, steps  # noqa: E402
from couchtv_setup.helper import wakewatch as ww  # noqa: E402
from couchtv_setup.tv import TvError  # noqa: E402
from test_autostart import AutoTv  # noqa: E402
from test_wakewatch import Clock, WakeTv  # noqa: E402

HOME = steps.HOME_PKG
TV_NOW = 1_800_000_000          # the TV's own clock, seconds


class CardTv(AutoTv):
    """AutoTv that keeps the three global settings, answers `date +%s` and the power ask like a real TV."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.g = {}
        self.tv_now = TV_NOW
        self.front_pkg = HOME

    def _one(self, c):
        if c.startswith("dumpsys power"):
            # real TVs print this line too when grep closes the pipe early
            return "  mWakefulness=" + ("Awake" if self.awake else "Asleep") + "\nFailed to write while dumping service power: Broken pipe"
        if c == "date +%s":
            return str(self.tv_now)
        m = re.match(r"settings get global (couchtv_\w+)$", c)
        if m:
            return self.g.get(m.group(1), "null")
        m = re.match(r"settings put global (couchtv_\w+) (\S+)$", c)
        if m:
            self.g[m.group(1)] = m.group(2)
            return ""
        m = re.match(r"settings put global (couchtv_\w+) \$\(date \+%s\)$", c)
        if m:
            self.g[m.group(1)] = str(self.tv_now)
            return ""
        m = re.match(r"settings delete global (couchtv_\w+)$", c)
        if m:
            self.g.pop(m.group(1), None)
            return ""
        if c.startswith("pm grant"):
            return ""
        return super()._one(c)


def watcher(tv, **kw):
    clk = Clock()
    w = ww.WakeWatcher({"ip": "192.0.2.10", "name": "Lounge", "route": "tcp", "port": 5555, "key": "k1"},
                       lambda e: tv, sleep=clk.sleep, clock=clk, **kw)
    w.clk = clk
    return w


_SLEEP = [mock.patch.object(autostart.time, "sleep", lambda s: None), mock.patch.object(steps.time, "sleep", lambda s: None)]


def setUpModule():
    for p in _SLEEP:
        p.start()


def tearDownModule():
    for p in _SLEEP:
        p.stop()


def request(tv, ms=None):
    tv.g[ww.REQUEST_KEY] = str(ms if ms is not None else TV_NOW * 1000)


class Heartbeat(unittest.TestCase):
    def test_the_first_look_writes_the_tvs_own_clock(self):
        tv = CardTv("google")
        w = watcher(tv)
        w.step()
        self.assertEqual(tv.g[ww.HEARTBEAT_KEY], str(TV_NOW))

    def test_it_is_written_about_every_30_seconds_not_every_poll(self):
        tv = CardTv("google")
        w = watcher(tv)
        w.step()
        puts = lambda: [c for c in tv.log if "couchtv_helper_seen" in c]
        self.assertEqual(len(puts()), 1)
        for _ in range(5):
            w.clk.t += ww.POLL_S
            w.step()
        self.assertEqual(len(puts()), 1)
        w.clk.t += ww.HEARTBEAT_EVERY
        tv.tv_now += 40
        w.step()
        self.assertEqual(len(puts()), 2)
        self.assertEqual(tv.g[ww.HEARTBEAT_KEY], str(tv.tv_now))

    def test_the_heartbeat_is_fresh_inside_two_minutes(self):
        self.assertLess(ww.HEARTBEAT_EVERY * 3, 120)

    def test_the_poll_is_still_one_shell_call_starting_with_the_power_ask(self):
        tv = WakeTv("google")
        w = watcher(tv)
        w.step()
        mark = len(tv.log)
        for _ in range(10):
            w.step()
        asked = tv.log[mark:]
        self.assertEqual(len(asked), 10)
        self.assertTrue(all(c.startswith("dumpsys power") for c in asked))

    def test_the_phone_remote_app_gets_the_same_secure_settings_grant(self):
        tv = CardTv("google", installed=(HOME, steps.ONTV_PKG))
        watcher(tv).step()
        grants = [c for c in tv.log if c.startswith("pm grant")]
        self.assertIn(f"pm grant {steps.ONTV_PKG} android.permission.WRITE_SECURE_SETTINGS", grants)
        self.assertIn(f"pm grant {HOME} android.permission.WRITE_SECURE_SETTINGS", grants)


class FixItForMe(unittest.TestCase):
    def test_a_request_runs_the_repair_and_writes_the_answer(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        w.step()
        request(tv)
        w.clk.t += 5
        w.step()
        self.assertEqual(tv.ops[(HOME, "SYSTEM_ALERT_WINDOW")], "allow")
        self.assertEqual(tv.ops[(HOME, "GET_USAGE_STATS")], "allow")
        self.assertIn(steps.WATCH, tv.a11y)
        self.assertNotIn(ww.REQUEST_KEY, tv.g)                        # the flag is cleared
        self.assertEqual(tv.g[ww.RESULT_KEY], f"{TV_NOW * 1000}:power")   # Google TV: the Power on step is left for the menu
        self.assertEqual(w.fixed, 1)

    def test_it_answers_ok_when_the_power_step_is_already_home(self):
        tv = CardTv("google", sdk=34, power_key={("global", "power_on_behavior"): "home"})
        w = watcher(tv)
        request(tv)
        w.step()
        self.assertEqual(tv.g[ww.RESULT_KEY], f"{TV_NOW * 1000}:ok")

    def test_it_sets_the_power_step_where_adb_can(self):
        tv = CardTv("google", sdk=34, power_key={("global", "power_on_behavior"): "last_input"})
        w = watcher(tv)
        request(tv)
        w.step()
        self.assertEqual(tv.power[("global", "power_on_behavior")], "home")
        self.assertTrue(tv.g[ww.RESULT_KEY].endswith(":ok"))
        autostart.undo(tv)                                            # and Undo still puts it back
        self.assertEqual(tv.power[("global", "power_on_behavior")], "last_input")

    def test_a_permission_the_tv_refuses_answers_failed(self):
        tv = CardTv("google", sdk=34, refuse=("SYSTEM_ALERT_WINDOW",))
        w = watcher(tv)
        request(tv)
        w.step()
        self.assertTrue(tv.g[ww.RESULT_KEY].endswith(":failed"))
        self.assertNotIn(ww.REQUEST_KEY, tv.g)

    def test_a_stale_request_is_cleared_and_not_acted_on(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        request(tv, (TV_NOW - ww.REQUEST_MAX_AGE - 5) * 1000)
        w.step()
        self.assertNotIn(ww.REQUEST_KEY, tv.g)
        self.assertNotIn(ww.RESULT_KEY, tv.g)
        self.assertNotIn((HOME, "SYSTEM_ALERT_WINDOW"), tv.ops)
        self.assertEqual(w.fixed, 0)

    def test_text_that_is_not_a_number_is_never_acted_on_or_put_in_a_command(self):
        for bad in ("1; reboot", "abc", "$(reboot)", "12"):
            tv = CardTv("google", sdk=34)
            w = watcher(tv)
            tv.g[ww.REQUEST_KEY] = bad
            w.step()
            self.assertEqual(w.fixed, 0, bad)
            self.assertFalse([c for c in tv.log if "reboot" in c], bad)
            self.assertNotIn(ww.RESULT_KEY, tv.g, bad)

    def test_nothing_is_done_while_the_tv_is_asleep(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        w.step()
        tv.awake = False
        request(tv)
        w.step()
        self.assertEqual(w.fixed, 0)

    def test_a_tv_lost_mid_fix_drops_the_link_and_keeps_the_request_for_the_retry(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        request(tv)
        tv.fail_on = "appops set"
        self.assertEqual(w.step(), "down")
        self.assertIn(ww.REQUEST_KEY, tv.g)
        self.assertNotIn(ww.RESULT_KEY, tv.g)

    def test_the_helper_opens_no_screen_for_it(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        request(tv)
        w.step()
        self.assertFalse([c for c in tv.log if c.startswith("am start")])

    def test_words_have_no_dashes(self):
        w = watcher(CardTv("google", sdk=34))
        request(w.connect(None))
        w.step()
        self.assertNotRegex(w.last_words, r"[–—]")


if __name__ == "__main__":
    unittest.main()
