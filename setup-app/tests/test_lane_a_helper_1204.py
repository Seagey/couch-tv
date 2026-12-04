"""Lane A, 4 Dec 2026 (0.13.31), the Helper side: a full restart (boot wait, FallbackHome), a blip is not a wake, the bounded repair of the
Home button watch, the cached package list. Pretend TV and pretend clock only."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ["COUCHTV_SETUP_HOME"] = tempfile.mkdtemp()

from couchtv_setup import paths, steps  # noqa: E402
from couchtv_setup.helper import config as hconfig, menu, wakewatch  # noqa: E402
from faketv import GOOGLE_HOME  # noqa: E402
from test_wakewatch import HDMI, WakeTv, watcher  # noqa: E402

HOME = steps.HOME_PKG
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


class WatchTv(WakeTv):
    """The TV drops Couch TV's watch from the accessibility list. `fixes`: the app puts it back on the broadcast."""

    def __init__(self, fixes=True, listed=False, **kw):
        super().__init__("google", **kw)
        self.fixes = fixes
        self.a11y = WATCH if listed else "null"

    def _one(self, c):
        if c.startswith("am broadcast -n app.couchtv.launcher/.SetupLink --ez watch_back true"):
            if self.fixes:
                self.a11y = WATCH
            return "Broadcast completed: result=0"
        if c.startswith("dumpsys activity exit-info"):
            return "\n".join(f"line {i}" for i in range(100))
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

    def test_a_tv_set_up_without_the_watch_is_left_alone(self):
        tv = WatchTv(fixes=True)
        w = watched(tv)
        for _ in range(5):
            w.step()
            w.clk.t += 900
        self.assertEqual(tv.broadcasts(), [])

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

    def test_the_menu_and_the_file_say_the_plain_line(self):
        line = menu.wake_line({"name": "Lounge", "state": "watching", "watch_off": True})
        self.assertEqual(line, "Lounge: the TV keeps switching Couch TV's Home button watch off")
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


if __name__ == "__main__":
    unittest.main()
