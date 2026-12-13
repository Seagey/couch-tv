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

from couchtv_setup import autostart, server, steps  # noqa: E402
from couchtv_setup.helper import wakewatch as ww  # noqa: E402
from couchtv_setup.tv import TvError  # noqa: E402
from test_autostart import AutoTv  # noqa: E402
from test_wakewatch import Clock, WakeTv  # noqa: E402

HOME = steps.HOME_PKG
ONTV = steps.ONTV_PKG
TV_NOW = 1_800_000_000          # the TV's own clock, seconds
GOOGLE_HOME = "com.google.android.apps.tv.launcherx"

# steps.time and autostart.time are the one shared time module, so patch it once. Two patches of the same attribute, stopped in start
# order, left time.sleep a no-op for every later test module (the 0.13.26 CI failure).
_SLEEP = mock.patch.object(steps.time, "sleep", lambda s: None)


def setUpModule():
    assert steps.time is autostart.time
    _SLEEP.start()


def tearDownModule():
    _SLEEP.stop()


class CardTv(AutoTv):
    """AutoTv that keeps the three global settings and answers the Helper's one poll call the way a real TV's shell does."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.g = {}
        self.tv_now = TV_NOW
        self.front_pkg = HOME
        self.unknown_wake = False       # a TV whose dumpsys power has no mWakefulness line
        self.warn_between = False       # the pipe warning lands between the two markers

    def shell(self, cmd, timeout_s=60):
        if cmd.startswith("dumpsys power") and ww.M_REQ in cmd:
            self.log.append(cmd)
            if self.fail_on and self.fail_on in cmd:
                raise TvError("The TV stopped answering", "lost")
            warn = "Failed to write while dumping service power: Broken pipe"
            out = ("" if self.unknown_wake else "  mWakefulness=" + ("Awake" if self.awake else "Asleep")) + "\n" + warn
            if self.awake or self.unknown_wake:                         # the case branch runs only while awake
                m = re.search(r"settings put global (couchtv_\w+) \$\(date \+%s\)", cmd)
                if m:
                    self.g[m.group(1)] = str(self.tv_now)
                out += f"\n{ww.M_REQ}\n" + self.g.get(ww.REQUEST_KEY, "null") + (f"\n{warn}" if self.warn_between else "") + f"\n{ww.M_NOW}\n" + str(self.tv_now)
            return out
        return super().shell(cmd, timeout_s)

    def _one(self, c):
        if c.startswith("dumpsys power"):
            return "  mWakefulness=" + ("Awake" if self.awake else "Asleep")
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
        m = re.match(r'\[ "\$\(settings get global (couchtv_\w+)\)" = "([0-9]+)" \] && settings delete global (couchtv_\w+)$', c)
        if m:
            if self.g.get(m.group(1)) == m.group(2):
                self.g.pop(m.group(3), None)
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
        puts = lambda: [c for c in tv.log if "settings put global couchtv_helper_seen" in c]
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
        self.assertLess(ww.HEARTBEAT_EVERY + ww.POLL_S + 10, 120)

    def test_the_link_coming_back_after_standby_writes_the_heartbeat_before_anything_else(self):
        tv = CardTv("google")
        w = watcher(tv)
        w.step()
        w.tv = None                       # the link was lost (standby switched the Wi-Fi off) and is back
        w.down_since = w.clock()
        w.last = "asleep"                 # it was last seen asleep, so the link coming back is a wake
        tv.g.pop(ww.HEARTBEAT_KEY)
        tv.tv_now += 500
        woke = []
        orig = w._woke
        w._woke = lambda: (woke.append(tv.g.get(ww.HEARTBEAT_KEY)), orig())[1]
        w.step()
        self.assertEqual(woke, [str(tv.tv_now)])

    def test_a_beat_that_was_due_while_asleep_is_written_at_the_first_awake_look(self):
        tv = CardTv("google")
        w = watcher(tv)
        w.step()
        tv.g.pop(ww.HEARTBEAT_KEY)
        w.clk.t += ww.HEARTBEAT_EVERY + 1
        tv.awake = False
        w.step()
        self.assertNotIn(ww.HEARTBEAT_KEY, tv.g)
        tv.awake = True
        w.step()
        self.assertIn(ww.HEARTBEAT_KEY, tv.g)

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

    def test_asleep_only_the_power_state_comes_back_and_nothing_is_acted_on(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        w.step()
        tv.awake = False
        request(tv)
        before = len(tv.log)
        w.step()
        self.assertEqual(len(tv.log) - before, 1)
        self.assertEqual(w.fixed, 0)
        # the request, its age and the heartbeat are inside the awake branch of that one call
        cmd = tv.log[-1]
        self.assertRegex(cmd, r'case "\$l" in ""\|\*Awake\*\|\*Dreaming\*\)')
        self.assertLess(cmd.index("case"), cmd.index(ww.M_REQ))

    def test_the_helper_never_grants_the_phone_remote_app_anything(self):
        # steps.ontv_home_off revokes WRITE_SECURE_SETTINGS from the on-TV app on purpose: the Helper must not give it back
        tv = CardTv("google", installed=(HOME, ONTV))
        w = watcher(tv)
        w.step()
        request(tv)
        w.step()
        self.assertEqual(w.fixed, 1)
        self.assertFalse([c for c in tv.log if c.startswith("pm grant")])
        self.assertFalse(hasattr(w, "_grant"))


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
        self.assertEqual(tv.g[ww.RESULT_KEY], f"{TV_NOW * 1000}:power")   # Sony: its Power on menu is the one thing left
        self.assertEqual(w.fixed, 1)

    def test_it_answers_ok_when_the_power_step_is_already_home(self):
        tv = CardTv("google", sdk=34, power_key={("global", "power_on_behavior"): "home"})
        w = watcher(tv)
        request(tv)
        w.step()
        self.assertEqual(tv.g[ww.RESULT_KEY], f"{TV_NOW * 1000}:ok")

    def test_a_brand_with_no_known_power_menu_is_told_to_check_not_nearly_fixed(self):
        for maker in ("Hisense", "Google", "Xiaomi"):
            tv = CardTv("google", sdk=34, maker=maker)
            w = watcher(tv)
            request(tv)
            w.step()
            self.assertEqual(tv.g[ww.RESULT_KEY], f"{TV_NOW * 1000}:check", maker)
        for maker in ("Sony", "TCL"):
            tv = CardTv("google", sdk=34, maker=maker)
            w = watcher(tv)
            request(tv)
            w.step()
            self.assertEqual(tv.g[ww.RESULT_KEY], f"{TV_NOW * 1000}:power", maker)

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

    def test_it_runs_only_while_a_couch_tv_app_is_in_front(self):
        for front in ("com.sony.dtv.tvx", "com.android.tv", GOOGLE_HOME, "com.example.game", ""):
            tv = CardTv("google", sdk=34)
            tv.front_pkg = front
            w = watcher(tv)
            request(tv)
            w.step()
            self.assertEqual(tv.g[ww.RESULT_KEY], f"{TV_NOW * 1000}:failed", front)
            self.assertNotIn((HOME, "SYSTEM_ALERT_WINDOW"), tv.ops, front)
            self.assertFalse([c for c in tv.log if c.startswith(("am start", "cmd package set-home"))], front)
        tv = CardTv("google", sdk=34)
        tv.front_pkg = ONTV                                            # the phone remote app counts too
        w = watcher(tv)
        request(tv)
        w.step()
        self.assertNotEqual(tv.g[ww.RESULT_KEY], f"{TV_NOW * 1000}:failed")

    def test_the_request_is_claimed_first_and_runs_once(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        request(tv)
        seen = []
        orig = autostart.repair
        with mock.patch.object(autostart, "repair", lambda t: (seen.append(t.g.get(ww.RESULT_KEY)), orig(t))[1]):
            w.step()
        self.assertEqual(seen, [f"{TV_NOW * 1000}:working"])
        # asked again with the same id (a slow card): already answered, not run again
        request(tv)
        before = len(tv.log)
        w._fix(str(TV_NOW * 1000))
        self.assertEqual(len([c for c in tv.log[before:] if c.startswith("appops set")]), 0)

    def test_a_claimed_request_is_skipped(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        request(tv)
        tv.g[ww.RESULT_KEY] = f"{TV_NOW * 1000}:working"
        w.step()
        self.assertEqual(w.fixed, 0)
        self.assertNotIn((HOME, "SYSTEM_ALERT_WINDOW"), tv.ops)

    def test_the_delete_is_guarded_so_a_newer_request_is_not_lost(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        request(tv)
        orig = autostart.repair

        def asked_again(t):
            t.g[ww.REQUEST_KEY] = str(TV_NOW * 1000 + 5)       # the person pressed again mid fix
            return orig(t)
        with mock.patch.object(autostart, "repair", asked_again):
            w.step()
        self.assertEqual(tv.g[ww.REQUEST_KEY], str(TV_NOW * 1000 + 5))
        self.assertTrue([c for c in tv.log if c.startswith('[ "$(settings get global couchtv_fix_request)" = "')])

    def test_a_stale_request_is_cleared_and_not_acted_on(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        request(tv, (TV_NOW - ww.REQUEST_MAX_AGE - 5) * 1000)
        w.step()
        self.assertNotIn(ww.REQUEST_KEY, tv.g)
        self.assertNotIn(ww.RESULT_KEY, tv.g)
        self.assertNotIn((HOME, "SYSTEM_ALERT_WINDOW"), tv.ops)
        self.assertEqual(w.fixed, 0)

    def test_text_that_is_not_one_plain_number_is_never_acted_on_or_put_in_a_command(self):
        for bad in ("1; reboot", "abc", "$(reboot)", "12", "1800000000000\n1800000000001", "1800000000000\n", "١٨٠٠٠٠٠٠٠٠",
                    "1800000000000 1", "-1800000000000"):
            tv = CardTv("google", sdk=34)
            w = watcher(tv)
            tv.g[ww.REQUEST_KEY] = bad
            w.step()
            self.assertEqual(w.fixed, 0, repr(bad))
            self.assertFalse([c for c in tv.log if "reboot" in c], repr(bad))
            self.assertNotIn(ww.RESULT_KEY, tv.g, repr(bad))

    def test_a_tv_lost_mid_fix_drops_the_link_and_the_request_is_retried_after_reconnect(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        request(tv)
        tv.fail_on = "appops set"
        self.assertEqual(w.step(), "down")
        self.assertIn(ww.REQUEST_KEY, tv.g)
        self.assertEqual(tv.g[ww.RESULT_KEY], f"{TV_NOW * 1000}:working")     # our own claim is left behind
        tv.fail_on = None
        w.clk.t += 200                                                          # past the retry back-off
        w.step()                                                                # reconnects (a wake look) ...
        w.step()                                                                # ... and the next poll retries the request
        self.assertEqual(w.fixed, 1)
        self.assertEqual(tv.g[ww.RESULT_KEY], f"{TV_NOW * 1000}:power")
        self.assertNotIn(ww.REQUEST_KEY, tv.g)

    def test_a_claim_made_by_someone_else_is_still_never_retried(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        request(tv)
        tv.g[ww.RESULT_KEY] = f"{TV_NOW * 1000}:working"      # not this watcher's claim
        w.step()
        self.assertEqual(w.fixed, 0)

    def test_a_tv_with_no_wakefulness_line_still_reads_the_request(self):
        tv = CardTv("google", sdk=34)
        tv.unknown_wake = True
        w = watcher(tv)
        w.step()
        self.assertIn(ww.HEARTBEAT_KEY, tv.g)
        request(tv)
        w.clk.t += 5
        w.step()
        self.assertEqual(w.fixed, 1)
        self.assertIn(ww.RESULT_KEY, tv.g)

    def test_a_pipe_warning_between_the_markers_does_not_hide_the_request(self):
        tv = CardTv("google", sdk=34)
        tv.warn_between = True
        w = watcher(tv)
        request(tv)
        w.step()
        self.assertEqual(w.fixed, 1)

    def test_the_helper_opens_no_screen_for_it(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        request(tv)
        w.step()
        self.assertFalse([c for c in tv.log if c.startswith("am start")])

    def test_words_have_no_dashes(self):
        tv = CardTv("google", sdk=34)
        w = watcher(tv)
        request(tv)
        w.step()
        self.assertNotRegex(w.last_words, r"[–—]")


class Undo(unittest.TestCase):
    def test_undo_removes_the_three_settings(self):
        tv = CardTv("google", sdk=34)
        for k in (ww.HEARTBEAT_KEY, ww.REQUEST_KEY, ww.RESULT_KEY):
            tv.g[k] = "1"
        autostart.undo(tv)
        self.assertEqual(tv.g, {})

    def test_the_helper_stops_looking_after_the_tv_before_undo_runs(self):
        order = []
        tv = CardTv("google", sdk=34)
        with mock.patch.object(server, "need_tv", lambda: tv), \
             mock.patch.object(server, "run_job", lambda name, fn: fn(lambda *a, **k: None)), \
             mock.patch.object(server.hconfig, "remove_wake_tv", lambda **k: order.append("stop watcher")), \
             mock.patch.object(server.steps, "undo", lambda t, p: order.append("undo") or {}), \
             mock.patch.object(server, "_wake_release", lambda *a, **k: order.append("release")):
            server.api("POST", "/api/undo", {})
        self.assertEqual(order[:2], ["stop watcher", "undo"])


if __name__ == "__main__":
    unittest.main()
