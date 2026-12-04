"""Lane A, 4 Dec 2026 (0.13.31), the Helper side: a full restart (boot wait, FallbackHome), a blip is not a wake, the bounded repair of the
Home button watch, the cached package list. Pretend TV and pretend clock only."""
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ["COUCHTV_SETUP_HOME"] = tempfile.mkdtemp()

from couchtv_setup import paths, steps  # noqa: E402
from couchtv_setup.helper import config as hconfig, menu, wakewatch  # noqa: E402
from couchtv_setup.tv import TvError  # noqa: E402
from faketv import GOOGLE_HOME  # noqa: E402
from test_wakewatch import HDMI, WakeTv, watcher  # noqa: E402

HOME = steps.HOME_PKG
_SLEEP = mock.patch.object(steps.time, "sleep", lambda s: None)     # steps.time and autostart.time are the one shared time module


def setUpModule():
    _SLEEP.start()


def tearDownModule():
    _SLEEP.stop()

FALLBACK = "com.android.settings/com.android.settings.FallbackHome"
WATCH = "app.couchtv.launcher/.FireWatch"


class BootTv(WakeTv):
    """A TV whose front goes through a boot: nothing, then Settings' FallbackHome, then its own home."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.script = []       # fronts handed out one per read, then front_pkg

    def _one(self, c):
        if c.startswith("dumpsys window") and self.script:
            f = self.script.pop(0)
            return f"  mCurrentFocus=Window{{1 u0 {f}}}" if f else "  mCurrentFocus=null"
        return super()._one(c)


class Restart(unittest.TestCase):
    def down_then_back(self, tv, w, seconds):
        w.step()
        tv.down = True
        self.assertEqual(w.step(), "down")
        w.clk.t += seconds
        tv.down = False

    def test_a_restart_waits_for_boot_completed_and_opens_through_fallbackhome(self):
        tv = BootTv("google")
        w = watcher(tv)
        self.down_then_back(tv, w, 90)
        tv.booting = 6                                   # sys.boot_completed says 0 for six asks
        tv.script = [FALLBACK] * 32 + [GOOGLE_HOME + "/.Home"] * 3     # then am start brings Couch TV forward
        tv.front_pkg = GOOGLE_HOME
        self.assertEqual(w.step(), "opened")
        self.assertEqual(tv.started(), ["am start -n " + steps.HOME_ACT + " --ez couchtv_own_open true"])
        self.assertNotEqual(w.state, "left")
        self.assertGreater(w.clk.t, 90 + 50)             # it looked for a good while: more than the old 20 seconds

    def test_fallbackhome_and_an_empty_front_are_never_left(self):
        tv = BootTv("google")
        w = watcher(tv)
        self.down_then_back(tv, w, 90)
        tv.script = [FALLBACK] * 500
        self.assertEqual(w.step(), "woke")               # gave up looking after the boot window, but never "left"
        self.assertNotEqual(w.state, "left")
        self.assertEqual(tv.started(), [])
        self.assertGreaterEqual(w.clk.t, 90 + wakewatch.BOOT_LOOK_S)

    def test_boot_wait_is_bounded(self):
        tv = BootTv("google")
        w = watcher(tv)
        self.down_then_back(tv, w, 90)
        tv.booting = 10 ** 6                             # boot never completes
        tv.script = [GOOGLE_HOME + "/.Home"] * 1000
        w.step()
        self.assertLessEqual(w.clk.t, 90 + wakewatch.BOOT_WAIT_S + wakewatch.BOOT_LOOK_S + 20)

    def test_an_hdmi_input_after_a_restart_is_left_alone(self):
        tv = BootTv("google")
        w = watcher(tv)
        self.down_then_back(tv, w, 90)
        tv.script = [FALLBACK] * 3 + [HDMI + "/.Input"] * 40
        self.assertEqual(w.step(), "left")
        self.assertEqual(tv.started(), [])


class Blip(unittest.TestCase):
    def test_a_short_link_loss_while_awake_is_not_a_wake(self):
        tv = WakeTv("google")
        w = watcher(tv)
        w.step()
        tv.down = True
        w.step()
        w.clk.t += 10
        tv.down = False
        tv.front_pkg = GOOGLE_HOME                       # the person is browsing the TV's own home
        self.assertEqual(w.step(), "idle")
        self.assertEqual(tv.started(), [])

    def test_a_link_back_after_asleep_is_a_wake(self):
        tv = WakeTv("google")
        w = watcher(tv)
        w.step()
        tv.awake = False
        w.step()
        tv.down = True
        w.step()
        w.clk.t += 5
        tv.down = False
        tv.awake = True
        tv.front_pkg = GOOGLE_HOME
        self.assertEqual(w.step(), "opened")

    def test_a_link_down_over_a_minute_is_a_wake(self):
        tv = WakeTv("google")
        w = watcher(tv)
        w.step()
        tv.down = True
        w.step()
        w.clk.t += 120
        tv.down = False
        tv.front_pkg = GOOGLE_HOME
        self.assertEqual(w.step(), "opened")


class Cheap(unittest.TestCase):
    def test_the_front_is_read_again_before_am_start_and_packages_are_cached(self):
        tv = WakeTv("google")
        w = watcher(tv)
        w.step()
        tv.awake = False
        w.step()
        tv.awake = True
        tv.front_pkg = GOOGLE_HOME
        mark = len(tv.log)
        self.assertEqual(w.step(), "opened")
        asked = tv.log[mark:]
        start = [i for i, c in enumerate(asked) if c.startswith("am start")][0]
        self.assertTrue(asked[start - 1].startswith("dumpsys window"), asked[start - 2:start + 1])   # the front, right before
        self.assertEqual([c for c in asked[:start] if c.startswith("pm list packages")], [])         # none between the looks and am start

    def test_a_tv_that_switches_to_an_input_in_the_last_second_is_not_covered(self):
        tv = BootTv("google")
        w = watcher(tv)
        w.step()
        tv.awake = False
        w.step()
        tv.awake = True
        tv.front_pkg = GOOGLE_HOME
        # the front reads: home, home (settled), then an HDMI input right before am start
        tv.script = [GOOGLE_HOME + "/.Home", GOOGLE_HOME + "/.Home", HDMI + "/.Input"] + [HDMI + "/.Input"] * 40
        w.step()
        self.assertEqual(tv.started(), [])

    def test_the_heartbeat_is_every_90_seconds(self):
        self.assertEqual(wakewatch.HEARTBEAT_EVERY, 90)
        tv = WakeTv("google")
        w = watcher(tv)
        w.step()
        beats = lambda: len([c for c in tv.log if "couchtv_helper_seen" in c and c.startswith("dumpsys power") or c.startswith("settings put global couchtv_helper_seen")])
        w.clk.t += 30
        for _ in range(3):
            w.step()
            w.clk.t += 5
        n = len([c for c in tv.log if "settings put global couchtv_helper_seen" in c])
        self.assertEqual(n, 1)                            # the first one only: not again at 30 s
        w.clk.t += 100
        w.step()
        n2 = len([c for c in tv.log if "settings put global couchtv_helper_seen" in c])
        self.assertEqual(n2, 2)


class RebindAsksTheAppFirst(unittest.TestCase):
    """The coordinator's lane B rule: the watch_back broadcast first; the older remove and re-add only when the app gives no answer."""

    def tv(self, answer):
        from faketv import FakeTv
        tv = FakeTv("google", installed=(HOME,))
        tv.watch_answer = answer
        tv.a11y = "null"
        return tv

    def test_on_is_read_back_and_the_old_way_is_not_used(self):
        from couchtv_setup import autostart
        tv = self.tv("on")
        with mock.patch.object(autostart.time, "sleep", lambda s: None):
            self.assertTrue(autostart.rebind_watch(tv))
        self.assertEqual(tv.watch_back_asked, 1)
        self.assertFalse(getattr(tv, "own_change_told", False))
        self.assertFalse([c for c in tv.log if c.startswith("settings put secure enabled_accessibility_services")])

    def test_an_older_app_gets_told_it_is_us_then_the_old_way(self):
        from couchtv_setup import autostart
        tv = self.tv(None)
        with mock.patch.object(autostart.time, "sleep", lambda s: None):
            self.assertTrue(autostart.rebind_watch(tv))
        self.assertTrue(tv.own_change_told)
        told = [i for i, c in enumerate(tv.log) if "watch_own_change" in c][0]
        put = [i for i, c in enumerate(tv.log) if c.startswith("settings put secure enabled_accessibility_services")][0]
        self.assertLess(told, put)

    def test_off_falls_back_to_the_old_way_too(self):
        from couchtv_setup import autostart
        tv = self.tv("off")
        with mock.patch.object(autostart.time, "sleep", lambda s: None):
            self.assertTrue(autostart.rebind_watch(tv))
        self.assertTrue(tv.own_change_told)

    def test_declined_is_left_off(self):
        from couchtv_setup import autostart
        tv = self.tv("declined")
        with mock.patch.object(autostart.time, "sleep", lambda s: None):
            self.assertFalse(autostart.rebind_watch(tv))
        self.assertNotIn("FireWatch", tv.a11y)
        self.assertFalse(getattr(tv, "own_change_told", False))

    def test_repair_counts_done_only_when_bound(self):
        from couchtv_setup import autostart
        tv = self.tv("on")
        tv.binds = False
        tv.maker = "Sony"                               # not Fire OS: bound is read from dumpsys accessibility
        with mock.patch.object(autostart.time, "sleep", lambda s: None), mock.patch.object(steps.time, "sleep", lambda s: None):
            self.assertFalse(autostart.repair(tv))      # listed but never bound
            tv.binds = True
            self.assertTrue(autostart.repair(tv))


class FixItAfterThePersonsOwnOff(unittest.TestCase):
    def test_declined_to_a_fix_it_request_is_a_failed_fix_with_its_own_words(self):
        from test_helper_fixit_0127 import CardTv, request, watcher as card_watcher
        from couchtv_setup import autostart
        tv = CardTv("google", sdk=34, installed=(HOME,))
        tv.watch_answer = "declined"
        tv.a11y = "null"
        w = card_watcher(tv)
        w.step()
        request(tv)
        w.step()
        self.assertRegex(tv.g[wakewatch.RESULT_KEY], r"^\d+:failed$")
        self.assertEqual(w.last_words, autostart.WATCH_DECLINED_WORDS)
        self.assertIn("Turn on the watch now on the TV", w.last_words)


class RestartUnderTheLink(unittest.TestCase):
    """A quick restart that Tv.shell's own retries bridge never shows as a down link: the boot id in the poll tells."""

    def test_a_new_boot_id_is_a_wake(self):
        from test_helper_fixit_0127 import CardTv, watcher as card_watcher

        class Tv(CardTv):
            boot_id = "11111111-2222-3333-4444-555555555555"

            def started(self):
                return [c for c in self.log if c.startswith("am start")]

            def shell(self, cmd, timeout_s=60):
                out = super().shell(cmd, timeout_s)
                if cmd.startswith("am start -n " + steps.HOME_ACT):
                    self.front_pkg = HOME
                if wakewatch.M_REQ in cmd and self.awake:
                    out += f"\n{wakewatch.M_BID}\n{self.boot_id}"
                return out
        tv = Tv("google", installed=(HOME,))
        w = card_watcher(tv)
        w.step()
        w.step()
        self.assertEqual(tv.started(), [])
        tv.boot_id = "99999999-2222-3333-4444-555555555555"
        tv.front_pkg = GOOGLE_HOME
        self.assertEqual(w.step(), "opened")
        self.assertEqual(len(tv.started()), 1)
        self.assertEqual(w.step(), "idle")                    # the same id again: nothing more



class WatchTv(WakeTv):
    """The TV drops Couch TV's watch from the accessibility list. `fixes`: the app puts it back on the broadcast."""

    def __init__(self, fixes=True, listed=False, declined=False, allow_put=False, **kw):
        super().__init__("google", **kw)
        self.fixes = fixes
        self.allow_put = allow_put       # True: a plain `settings put` of the list sticks (Setup's own way works)
        self.declined = declined
        self.a11y = WATCH if listed else "null"

    def _one(self, c):
        if c.startswith("am broadcast -n app.couchtv.launcher/.SetupLink --ez watch_back true"):
            if self.declined:
                return 'Broadcast completed: result=1, data="couchtv-watch declined"'
            if self.fixes:
                self.a11y = WATCH
                return 'Broadcast completed: result=1, data="couchtv-watch on"'
            return 'Broadcast completed: result=1, data="couchtv-watch off"' if self.fixes is False else "Broadcast completed: result=0"
        if c.startswith("dumpsys activity exit-info"):
            return "\n".join(f"line {i}" for i in range(100))
        if c.startswith(("settings put secure enabled_accessibility_services", "settings delete secure enabled_accessibility_services")) \
                and not self.fixes and not self.allow_put:
            return ""                        # Android keeps the list as it is (the app was force stopped)
        return super()._one(c)

    def broadcasts(self):
        return [c for c in self.log if "watch_back" in c]


def watched(tv, **entry):
    w = watcher(tv)
    w.entry.update(entry)
    w.watch_seen = bool(w.entry.get("watch"))
    return w


class WatchRepair(unittest.TestCase):
    def test_a_missing_watch_is_put_back_with_the_broadcast_and_read_back(self):
        tv = WatchTv(fixes=True)
        w = watched(tv, watch=True)
        w.step()
        self.assertEqual(len(tv.broadcasts()), 1)
        self.assertEqual(tv.broadcasts()[0], "am broadcast -n app.couchtv.launcher/.SetupLink --ez watch_back true --include-stopped-packages")
        self.assertIn(WATCH, tv.a11y)
        self.assertFalse(w.watch_off)
        w.clk.t += 900
        w.step()
        self.assertEqual(len(tv.broadcasts()), 1)         # listed now: nothing more is sent

    def test_the_exit_info_is_saved_in_the_helpers_log_last_40_lines(self):
        tv = WatchTv(fixes=True)
        w = watched(tv, watch=True)
        w.step()
        log = (paths.data() / "helper-watch.log").read_text(encoding="utf-8")
        self.assertIn("line 99", log)
        self.assertIn("line 60", log)
        self.assertNotIn("line 59\n", log)
        self.assertEqual(len(w.exit_info.splitlines()), 40)

    def test_a_legacy_entry_without_the_watch_flag_is_repaired_when_the_app_answers(self):
        tv = WatchTv(fixes=True)              # 0.13.29 and 0.13.30 saved no "watch" on the TV's entry
        w = watched(tv)
        w.step()
        self.assertEqual(len(tv.broadcasts()), 1)
        self.assertIn(WATCH, tv.a11y)
        self.assertTrue(w.watch_seen)
        self.assertTrue(w.snapshot()["watch_seen"])

    def test_a_legacy_tv_with_an_older_app_that_never_answers_is_left_quiet(self):
        tv = WatchTv(fixes=None, allow_put=True)
        w = watched(tv)
        for _ in range(6):
            w.step()
            w.clk.t += 900
        self.assertEqual(len(tv.broadcasts()), 1)          # asked once, no answer, never again
        self.assertFalse(w.watch_off)
        self.assertEqual(tv.a11y, "null")

    def test_a_watch_seen_is_kept_in_the_file_and_across_a_save_from_setup(self):
        data = tempfile.mkdtemp()
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "Lounge", "key": "k1"}, data)
        self.assertNotIn("watch", hconfig.load(data)["wake_tvs"][0])
        self.assertTrue(hconfig.mark_wake_seen_watch("192.0.2.10", data))
        self.assertTrue(hconfig.load(data)["wake_tvs"][0]["watch"])
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "Lounge", "key": "k1"}, data)      # Setup opened again while the watch was dropped
        self.assertTrue(hconfig.load(data)["wake_tvs"][0]["watch"])

    def test_the_helper_writes_a_seen_watch_to_the_file(self):
        from couchtv_setup.helper import control
        data = tempfile.mkdtemp()
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "Lounge", "key": "k1"}, data)

        class Wakes:
            def snapshot(self):
                return [{"ip": "192.0.2.10", "state": "watching", "watch_seen": True}]

            def sync(self, *a, **k):
                return []
        ctl = control.Controller(data=data, sup=None, known={}, wakes=Wakes())
        ctl._mark_links()
        self.assertTrue(hconfig.load(data)["wake_tvs"][0]["watch"])

    def test_listed_but_never_bound_is_repaired_at_a_wake(self):
        tv = WatchTv(fixes=True, listed=True)
        tv.binds = False
        w = watched(tv, watch=True)
        w.step()
        mark = len(tv.broadcasts())
        tv.awake = False
        w.step()
        tv.awake = True
        tv.front_pkg = GOOGLE_HOME
        w.step()
        self.assertGreater(len(tv.broadcasts()), mark)      # the bind is checked at each wake too

    def test_an_older_app_is_held_only_when_listed_and_bound(self):
        tv = WatchTv(fixes=None, allow_put=True)            # no answer: Setup's own way puts it in the list
        tv.binds = False                                    # but Android never binds it
        w = watched(tv, watch=True)
        w.step()
        self.assertIn(WATCH, tv.a11y)
        self.assertEqual(len(w.watch_tries), 1)             # not counted as put back
        self.assertNotEqual(w.last_words, "Put Couch TV's Home button watch back.")
        tv2 = WatchTv(fixes=None, allow_put=True)
        w2 = watched(tv2, watch=True)
        w2.step()
        self.assertEqual(w2.last_words, "Put Couch TV's Home button watch back.")      # listed and bound
        self.assertTrue(any("watch_own_change" in c for c in tv2.log))                  # and the app was told the change is ours

    def test_the_watch_is_checked_every_15_minutes_while_awake_and_at_each_wake(self):
        tv = WatchTv(fixes=True, listed=True)
        w = watched(tv, watch=True)
        w.step()
        mark = len(tv.log)
        for _ in range(10):
            w.step()
        self.assertEqual([c for c in tv.log[mark:] if "enabled_accessibility_services" in c], [])      # not on every look
        w.clk.t += 900
        w.step()
        self.assertEqual(len([c for c in tv.log[mark:] if "enabled_accessibility_services" in c]), 1)
        tv.a11y = "null"                                   # the TV drops it, then sleeps and wakes
        tv.awake = False
        w.step()
        tv.awake = True
        tv.front_pkg = GOOGLE_HOME
        w.step()
        self.assertIn(WATCH, tv.a11y)                      # put back at the wake

    def test_the_bounds_three_an_hour_and_ten_a_day_then_one_plain_line(self):
        tv = WatchTv(fixes=False)
        w = watched(tv, watch=True)
        per_hour = {}
        for _ in range(24 * 4 + 8):                        # 26 hours, a look every 15 minutes
            before = len(tv.broadcasts())
            w.step()
            if len(tv.broadcasts()) > before:
                per_hour.setdefault(int(w.clk.t // 3600), 0)
                per_hour[int(w.clk.t // 3600)] += 1
            w.clk.t += 900
        self.assertTrue(all(v <= 3 for v in per_hour.values()), per_hour)
        self.assertLessEqual(len(tv.broadcasts()), 10 + 3 * 2)    # 10 a day, a few more only once a day has passed
        self.assertTrue(w.watch_off)
        self.assertEqual(w.last_words, wakewatch.WATCH_WORDS)
        self.assertEqual(w.snapshot()["watch_off"], True)

    def test_ten_in_a_day_exactly(self):
        tv = WatchTv(fixes=False)
        w = watched(tv, watch=True)
        for _ in range(23 * 4):                            # 23 hours
            w.step()
            w.clk.t += 900
        self.assertEqual(len(tv.broadcasts()), 10)
        self.assertTrue(w.watch_off)

    def test_declined_stops_the_tries_with_no_line_and_no_count(self):
        tv = WatchTv(fixes=False, declined=True)
        w = watched(tv, watch=True)
        for _ in range(30):
            w.step()
            w.clk.t += 900
        self.assertEqual(len(tv.broadcasts()), 1)          # asked once, then left alone
        self.assertFalse(w.watch_off)
        self.assertEqual(w.watch_tries, [])
        self.assertNotEqual(w.last_words, wakewatch.WATCH_WORDS)
        tv.a11y = WATCH                                   # the person switched it back on: tries are open again
        w.clk.t += 900
        w.step()
        self.assertFalse(w.watch_declined)

    def test_on_is_read_back_and_off_counts_a_try(self):
        tv = WatchTv(fixes=True)
        w = watched(tv, watch=True)
        w.step()
        self.assertEqual(len(w.watch_tries), 1)
        self.assertFalse(w.watch_off)

    def test_the_menu_and_the_file_say_the_plain_line(self):
        line = menu.wake_line({"name": "Lounge", "state": "watching", "watch_off": True})
        self.assertEqual(line, "Lounge: the TV keeps switching Couch TV's Home button watch off. Open Couch TV on the TV once, or press Fix it for me")
        asleep = menu.wake_line({"name": "Lounge", "state": "asleep", "watch_off": True})
        self.assertIn("watch off", asleep)                  # shown even while the TV is asleep
        data = tempfile.mkdtemp()
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "Lounge", "key": "k1", "watch": True}, data)
        self.assertTrue(hconfig.mark_wake_watch("192.0.2.10", True, data))
        self.assertTrue(hconfig.load(data)["wake_tvs"][0]["watch_off"])
        self.assertTrue(hconfig.load(data)["wake_tvs"][0]["watch"])
        self.assertTrue(hconfig.mark_wake_watch("192.0.2.10", False, data))
        self.assertNotIn("watch_off", hconfig.load(data)["wake_tvs"][0])


class FixItReadsBack(unittest.TestCase):
    """Row 7: Fix it for me answers ok only when the watch is listed afterwards."""

    def run_fix(self, refuse):
        from test_helper_fixit_0127 import CardTv, request, watcher as card_watcher
        from couchtv_setup import autostart

        class Tv(CardTv):
            def _one(self, c):
                if refuse and c.startswith(("settings put secure enabled_accessibility_services", "settings delete secure enabled_accessibility_services")):
                    return ""                                   # Android keeps the list as it is (an app that was force stopped)
                return super()._one(c)
        tv = Tv("google", sdk=34, installed=(HOME,))
        w = card_watcher(tv)
        w.step()
        request(tv)
        w.step()
        return tv, w, autostart

    def test_ok_when_the_watch_is_listed_after_the_repair(self):
        tv, w, autostart = self.run_fix(False)
        self.assertIn(WATCH, tv.a11y)
        self.assertRegex(tv.g[wakewatch.RESULT_KEY], r"^\d+:(ok|power|check)$")

    def test_failed_when_the_watch_is_not_listed_after_the_repair(self):
        tv, w, autostart = self.run_fix(True)
        self.assertNotIn(WATCH, tv.a11y)
        self.assertRegex(tv.g[wakewatch.RESULT_KEY], r"^\d+:failed$")
        self.assertFalse(autostart.rebind_watch(tv))            # the read back says no
        self.assertFalse(autostart.repair(tv))


class TheTvsOwnSwitch(unittest.TestCase):
    def wake(self, value):
        tv = WakeTv("google")
        if value is not None:
            tv.settings[wakewatch.OPEN_KEY] = value
        w = watcher(tv)
        w.step()
        tv.awake = False
        w.step()
        tv.awake = True
        tv.front_pkg = GOOGLE_HOME
        return tv, w, w.step()

    def test_off_means_nothing_at_a_wake(self):
        tv, w, event = self.wake("0")
        self.assertEqual(tv.started(), [])
        self.assertEqual(event, "woke")

    def test_missing_or_anything_else_is_on(self):
        for value in (None, "1", "banana"):
            tv, w, event = self.wake(value)
            self.assertEqual(event, "opened", value)
            self.assertEqual(len(tv.started()), 1)


class PortClash(unittest.TestCase):
    def test_a_free_port_is_used(self):
        from couchtv_setup.helper import bridge_proc
        self.assertEqual(bridge_proc.choose_port(5400, state=lambda p: "free"), (5400, "free", ""))

    def test_a_bridge_already_there_is_used_and_not_started_twice(self):
        from couchtv_setup.helper import bridge_proc
        port, how, words = bridge_proc.choose_port(5400, state=lambda p: "bridge")
        self.assertEqual((port, how), (5400, "bridge"))
        self.assertIn("is not the helper's", words)
        self.assertIn("The helper's own TVs are not served by it", words)
        self.assertNotIn("uses it", words)
        ext = bridge_proc.ExternalBridge()
        self.assertTrue(ext.alive())
        ext.start()
        ext.stop()

    def test_something_else_on_the_port_moves_to_the_next_free_one(self):
        from couchtv_setup.helper import bridge_proc
        held = {5400: "other", 5401: "other", 5402: "free"}
        self.assertEqual(bridge_proc.choose_port(5400, state=lambda p: held.get(p, "free"))[:2], (5402, "moved"))
        none = bridge_proc.choose_port(5400, state=lambda p: "other", tries=3)
        self.assertEqual(none[:2], (5400, "busy"))

    def test_real_sockets_tell_free_bridge_and_other_apart(self):
        import json as _json
        import socket
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from couchtv_setup.helper import bridge_proc

        class Health(BaseHTTPRequestHandler):
            def do_GET(self):
                body = _json.dumps({"ok": True, "tv_connected": False, "adb": False, "version": "1"}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        srv = HTTPServer(("127.0.0.1", 0), Health)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.assertEqual(bridge_proc.port_state(srv.server_address[1]), "bridge")
        other = socket.socket()
        other.bind(("127.0.0.1", 0))
        other.listen(5)
        self.addCleanup(other.close)
        self.assertEqual(bridge_proc.port_state(other.getsockname()[1], timeout=0.3), "other")
        free = socket.socket()
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
        free.close()
        self.assertEqual(bridge_proc.port_state(port), "free")

    def test_the_menu_says_it_in_one_plain_line(self):
        from couchtv_setup.helper import bridge_proc
        items = menu.build({"running": True, "tvs": [], "wake": [], "bridge_note": bridge_proc.BRIDGE_ALREADY})
        self.assertIn(bridge_proc.BRIDGE_ALREADY, menu.labels(items))


class BridgeWhileTheHelperRuns(unittest.TestCase):
    """Review items 2, 5 and 6: Setup adds a TV to a running Helper; a per-TV untick; the Helper's own orphan bridge."""

    def test_a_tv_added_while_the_helper_runs_reaches_the_bridge_config_and_restarts_the_child(self):
        import json as _json
        from couchtv_setup.helper import control
        data = tempfile.mkdtemp()
        killed = []

        class Sup:
            paused = False

            def alive(self):
                return True

            def _kill(self):
                killed.append(1)

        class Wakes:
            def sync(self, *a, **k):
                return []

            def snapshot(self):
                return []
        ctl = control.Controller(data=data, sup=Sup(), known={}, wakes=Wakes())
        ctl.bridge_port = 5402
        hconfig.add_tv("192.0.2.60", "vidaa", "Den TV", data)      # Setup's Set up the helper, while the helper is already running
        ctl.refresh_wake()
        cfg = _json.loads((hconfig._dir(data) / hconfig.BRIDGE_FILE).read_text(encoding="utf-8"))
        self.assertEqual([t.get("kind") for t in cfg["tvs"]], ["vidaa"])
        self.assertEqual(cfg["bridge"]["port"], 5402)
        self.assertEqual(killed, [1])
        ctl.refresh_wake()
        self.assertEqual(killed, [1])                              # nothing changed: not restarted again

    def test_unknown_tv_from_the_bridge_is_a_retry_not_a_raw_error(self):
        import io
        import json as _json
        import urllib.error
        from couchtv_setup import server
        from couchtv_setup.tv import TvError
        hconfig.add_tv("192.0.2.61", "vizio", "Lounge VIZIO")

        def urlopen(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(_json.dumps({"error": "unknown tv"}).encode()))
        with mock.patch.object(server.urllib.request, "urlopen", urlopen), mock.patch.object(server, "_known", lambda: {}):
            with self.assertRaises(TvError) as e:
                server.api("POST", "/api/helper/pair", {"ip": "192.0.2.61", "kind": "vizio"})
        self.assertEqual(e.exception.code, "helper_starting")
        self.assertNotIn("unknown tv", str(e.exception))

        def urlopen_pin(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(_json.dumps({"error": "pin is the 4 digits the TV shows"}).encode()))
        with mock.patch.object(server.urllib.request, "urlopen", urlopen_pin), mock.patch.object(server, "_known", lambda: {}):
            with self.assertRaises(TvError) as e2:
                server.api("POST", "/api/helper/pair", {"ip": "192.0.2.61", "kind": "vizio", "pin": "123"})
        self.assertNotIn("4 digits", str(e2.exception))

    def test_a_unticked_tv_is_not_switched_on_again_until_it_is_ticked(self):
        from couchtv_setup import server
        data_ip, key = "192.0.2.62", "k62"
        server.S.tv, server.S.ip, server.S.tv_key = object(), data_ip, key
        try:
            hconfig.add_wake_tv({"ip": data_ip, "name": "Den", "key": key})
            server.api("POST", "/api/helper/wake", {"on": False})
            self.assertTrue(hconfig.was_unticked(key, data_ip))
            self.assertEqual(hconfig.load()["wake_tvs"], [])
            self.assertTrue(hconfig.was_unticked(key, None))
            hconfig.add_wake_tv({"ip": data_ip, "name": "Den", "key": key})        # the person ticks it again
            self.assertFalse(hconfig.was_unticked(key, data_ip))
        finally:
            server.S.tv = server.S.ip = server.S.tv_key = None

    def test_windows_knows_its_own_leftover_bridge_by_its_image_name(self):
        import subprocess as sp
        from couchtv_setup.helper import bridge_proc

        class R:
            def __init__(self, out): self.stdout = out
        exe = os.path.basename(sys.executable)
        with mock.patch.object(bridge_proc.os, "name", "nt"):
            with mock.patch.object(bridge_proc.subprocess, "run", lambda *a, **k: R(f'"{exe}","4242","Console","1","40,000 K"')):
                self.assertTrue(bridge_proc._alive_bridge_of_ours(4242))
            with mock.patch.object(bridge_proc.subprocess, "run", lambda *a, **k: R('"notepad.exe","4242","Console","1","1 K"')):
                self.assertFalse(bridge_proc._alive_bridge_of_ours(4242))
            with mock.patch.object(bridge_proc.subprocess, "run", lambda *a, **k: R("INFO: No tasks are running which match the specified criteria.")):
                self.assertFalse(bridge_proc._alive_bridge_of_ours(4242))

    def test_other_helper_calls_use_the_port_in_use_and_refuse_a_bridge_that_is_not_ours(self):
        from couchtv_setup import live
        hconfig.turn_on(False)
        cfg = hconfig.load()
        cfg["mode"], cfg["pairing_key"] = "helper", "k" * 20
        hconfig.save(cfg)
        try:
            hconfig.write_bridge_state(5407, False)
            self.assertEqual(hconfig.bridge_target(), (5407, False))
            self.assertIn("5407", str(live.agent_helper()))
            hconfig.write_bridge_state(5407, True)
            self.assertEqual(live.agent_helper(), {"helper": False})
        finally:
            hconfig.write_bridge_state(5400, False)

    def test_the_helpers_own_orphan_bridge_is_replaced_and_a_stranger_is_not_touched(self):
        from couchtv_setup.helper import bridge_proc
        d = tempfile.mkdtemp()
        killed = []
        self.assertFalse(bridge_proc.kill_own_orphan(d, kill=lambda p, s: killed.append(p), alive=lambda p: True))   # no pid file: not ours
        with open(os.path.join(d, bridge_proc.PID_FILE), "w") as f:
            f.write("4242")
        with mock.patch.object(bridge_proc.time, "sleep", lambda s: None):
            self.assertFalse(bridge_proc.kill_own_orphan(d, kill=lambda p, s: killed.append(p), alive=lambda p: False))   # pid reused by a stranger
            self.assertEqual(killed, [])
            self.assertTrue(bridge_proc.kill_own_orphan(d, kill=lambda p, s: killed.append(p), alive=lambda p: True))
        self.assertEqual(killed, [4242])

    def test_the_supervisor_records_its_childs_pid(self):
        from couchtv_setup.helper import bridge_proc
        d = tempfile.mkdtemp()

        class P:
            pid = 31337

            def poll(self):
                return None
        sup = bridge_proc.Supervisor(["x"], {"COUCH_DATA": d}, popen=lambda *a, **k: P())
        sup.start_once()
        self.assertEqual(open(os.path.join(d, bridge_proc.PID_FILE)).read(), "31337")

    def test_a_bridge_that_is_not_ours_never_gets_the_helpers_key(self):
        from couchtv_setup import server
        from couchtv_setup.tv import TvError
        hconfig.add_tv("192.0.2.63", "philips", "Den Philips")
        hconfig.write_bridge_state(5400, True)
        called = []
        try:
            with mock.patch.object(server.urllib.request, "urlopen", lambda *a, **k: called.append(1)), mock.patch.object(server, "_known", lambda: {}):
                with self.assertRaises(TvError) as e:
                    server.api("POST", "/api/helper/pair", {"ip": "192.0.2.63", "kind": "philips"})
            self.assertEqual(e.exception.code, "bridge_not_ours")
            self.assertEqual(called, [])
        finally:
            hconfig.write_bridge_state(5400, False)

    def test_a_moved_port_is_for_one_run_and_the_pair_goes_to_the_port_in_use(self):
        import io
        import json as _json
        from couchtv_setup import server
        hconfig.add_tv("192.0.2.64", "vidaa", "Den VIDAA")
        hconfig.write_bridge_state(5403, False)
        seen = []

        class Said(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def urlopen(req, timeout=None):
            seen.append(req.full_url)
            return Said(b'{"ok": true, "step": "pin"}')
        try:
            with mock.patch.object(server.urllib.request, "urlopen", urlopen), mock.patch.object(server, "_known", lambda: {}):
                server.api("POST", "/api/helper/pair", {"ip": "192.0.2.64", "kind": "vidaa"})
        finally:
            hconfig.write_bridge_state(5400, False)
        self.assertTrue(seen[0].startswith("http://127.0.0.1:5403/"))
        self.assertEqual(hconfig.load()["port"], 5400)         # the saved port was never changed


class BootIdRules(unittest.TestCase):
    def tv(self, boot_id="11111111-2222-3333-4444-555555555555"):
        from test_helper_fixit_0127 import CardTv, watcher as card_watcher

        class Tv(CardTv):
            def started(self):
                return [c for c in self.log if c.startswith("am start")]

            def shell(self, cmd, timeout_s=60):
                if cmd == "cat /proc/sys/kernel/random/boot_id":
                    self.log.append(cmd)
                    return self.boot_id + "\n"
                out = super().shell(cmd, timeout_s)
                if cmd.startswith("am start -n " + steps.HOME_ACT):
                    self.front_pkg = HOME
                if wakewatch.M_REQ in cmd and self.awake:
                    out += f"\n{wakewatch.M_BID}\n{self.boot_id}"
                if cmd == "getprop sys.boot_completed" and self.sleep_after_boot:
                    self.awake = False
                return out
        t = Tv("google", installed=(HOME,))
        t.boot_id, t.sleep_after_boot = boot_id, False
        return t, card_watcher(t)

    def test_a_tv_that_dropped_wifi_within_seconds_of_standby_still_opens_hours_later_with_the_same_boot_id(self):
        tv, w = self.tv()
        w.step()                                             # last read: awake. Standby came and the Wi-Fi went before it was ever read asleep
        w._drop()
        w.clk.t += 3 * 3600
        tv.front_pkg = GOOGLE_HOME                           # woken to Google's home, same boot id
        self.assertEqual(w.step(), "opened")
        self.assertEqual(len(tv.started()), 1)

    def test_a_long_outage_never_covers_an_input(self):
        tv, w = self.tv()
        w.step()
        w._drop()
        w.clk.t += 300
        tv.front_pkg = HDMI                                  # the person is on an HDMI input
        w.step()
        self.assertEqual(tv.started(), [])

    def test_a_short_blip_with_the_same_boot_id_is_not_a_wake(self):
        tv, w = self.tv()
        w.step()
        w._drop()
        w.clk.t += 10
        tv.front_pkg = GOOGLE_HOME
        self.assertEqual(w.step(), "idle")
        self.assertEqual(tv.started(), [])

    def test_a_restart_whose_wake_could_not_start_keeps_the_long_look_when_retried(self):
        # A restart is told by a new boot id at the link back. If the link drops again before the wake starts, the next link back sees the
        # same (new) boot id and would read a plain wake with the short look: the restart is kept beside down_since until _woke runs.
        tv, w = self.tv()
        w.step()
        w._drop()
        w.clk.t += 10                                        # short: only the new boot id makes this a wake
        tv.boot_id = "99999999-2222-3333-4444-555555555555"
        tv.front_pkg = GOOGLE_HOME
        real = w._beat
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] == 1:
                raise TvError("lost again", "lost")
            return real()
        w._beat = flaky
        self.assertEqual(w.step(), "down")                   # lost before _woke started
        self.assertTrue(w.pending_restart)
        self.assertIsNotNone(w.down_since)
        w.clk.t += 10
        seen = []
        orig = w._woke
        w._woke = lambda: (seen.append((w.boot, w.pending_restart)), orig())[1]
        w.step()
        self.assertEqual(seen, [(True, True)])               # the retried wake still takes the long look
        self.assertFalse(w.pending_restart)                  # and the flag is spent once _woke has started

    def test_a_link_lost_in_the_middle_of_a_wake_is_still_a_wake_next_time(self):
        tv, w = self.tv()
        w.step()
        w._drop()
        w.clk.t += 300
        tv.front_pkg = GOOGLE_HOME
        real = tv.shell

        def shell(cmd, timeout_s=60):
            if cmd.startswith("settings get global couchtv_open_on_switch_on"):
                tv.shell = real
                raise TvError("The TV stopped answering", "lost")      # lost right at the start of the wake, once
            return real(cmd, timeout_s)
        tv.shell = shell
        self.assertEqual(w.step(), "down")
        self.assertEqual(w.last, "asleep")
        w.clk.t += 10
        self.assertEqual(w.step(), "opened")                 # the next link back is still a wake, though it was down only seconds

    def test_a_long_outage_with_a_new_boot_id_is_a_wake_and_looks_once(self):
        tv, w = self.tv()
        w.step()
        w._drop()
        w.clk.t += 300
        tv.boot_id = "99999999-2222-3333-4444-555555555555"
        tv.front_pkg = GOOGLE_HOME
        self.assertEqual(w.step(), "opened")
        self.assertEqual(w.step(), "idle")                   # the new id was taken at the reconnect: no second wake, no second look

    def test_a_restart_that_leaves_the_tv_asleep_opens_nothing(self):
        tv, w = self.tv()
        w.step()
        w._drop()
        w.clk.t += 300
        tv.boot_id = "99999999-2222-3333-4444-555555555555"
        tv.front_pkg = GOOGLE_HOME
        tv.sleep_after_boot = True                           # an overnight update: the TV boots and goes back to sleep
        w.step()
        self.assertEqual(tv.started(), [])
        self.assertEqual(w.last, "asleep")                   # the real wake later still counts


if __name__ == "__main__":
    unittest.main()
