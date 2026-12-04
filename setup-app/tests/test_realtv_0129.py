"""Real TV test 4 Dec 2026 (Toshiba Google TV): Setup wakes a TV in standby, and says Google TV's own words. A pretend TV only."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from couchtv_setup import autostart, steps  # noqa: E402
from couchtv_setup.tv import TvError  # noqa: E402
from faketv import GOOGLE_HOME  # noqa: E402
from test_autostart import AutoTv  # noqa: E402
from test_power_screen_0127 import ScreenTv, couch_tv  # noqa: E402

HOME, ONTV = steps.HOME_PKG, steps.ONTV_PKG
_SLEEP = mock.patch.object(autostart.time, "sleep", lambda s: None)


def setUpModule():
    _SLEEP.start()


def tearDownModule():
    _SLEEP.stop()


class StandbyTv(AutoTv):
    """A TV in standby that still answers ADB. WAKEUP brings it up on `wakes_on`."""

    def __init__(self, *a, wakes_on=GOOGLE_HOME, never_wakes=False, dozing=False, **kw):
        super().__init__(*a, **kw)
        self.awake, self.front_pkg = False, ""
        self.wakes_on = wakes_on
        self.never_wakes = never_wakes
        self.dozing = dozing

    def key(self, name):
        if name == "WAKEUP" and self.never_wakes:
            self.keys.append(name)
            return
        super().key(name)
        if name == "WAKEUP":
            self.front_pkg = self.wakes_on

    def _one(self, c):
        if c.startswith("dumpsys power") and not self.awake and self.dozing:
            return "  mWakefulness=Dozing"
        return super()._one(c)


class WakeIfAsleep(unittest.TestCase):
    def test_a_sleeping_tv_is_woken_and_home_opens_couch_tv(self):
        tv = StandbyTv("google", installed=(HOME,), a11y="app.couchtv.launcher/.FireWatch")
        r = autostart.wake_if_asleep(tv)
        self.assertTrue(r["woke"] and r["awake"])
        self.assertEqual(tv.keys[0], "WAKEUP")
        self.assertIn("HOME", tv.keys)             # (the pretend TV lists a Home press twice)
        self.assertIn(HOME, r["front"])

    def test_a_dozing_tv_is_woken_too(self):
        tv = StandbyTv("google", installed=(HOME,), a11y="app.couchtv.launcher/.FireWatch", dozing=True)
        self.assertTrue(autostart.wake_if_asleep(tv)["woke"])
        self.assertEqual(tv.keys[0], "WAKEUP")

    def test_an_awake_tv_is_never_touched(self):
        for front in ("com.example.hdmi.input", GOOGLE_HOME, HOME):
            tv = AutoTv("google", installed=(HOME,))
            tv.front_pkg = front
            r = autostart.wake_if_asleep(tv)
            self.assertFalse(r["woke"], front)
            self.assertEqual(tv.keys, [], front)
            self.assertEqual(tv.front_pkg, front)

    def test_a_tv_that_does_not_say_is_not_woken(self):
        tv = AutoTv("google")
        tv.front_pkg = "com.example.hdmi.input"
        with mock.patch.object(autostart, "_asleep", lambda t: None):
            self.assertFalse(autostart.wake_if_asleep(tv)["woke"])
        self.assertEqual(tv.keys, [])

    def test_something_else_the_tv_wakes_on_is_not_covered(self):
        tv = StandbyTv("google", installed=(HOME,), wakes_on="com.example.hdmi.input")
        r = autostart.wake_if_asleep(tv)
        self.assertTrue(r["awake"])
        self.assertNotIn("HOME", tv.keys)
        self.assertEqual(tv.front_pkg, "com.example.hdmi.input")

    def test_no_home_press_when_asked_not_to(self):
        tv = StandbyTv("google", installed=(HOME,))
        autostart.wake_if_asleep(tv, to_home=False)
        self.assertEqual(tv.keys, ["WAKEUP"])

    def test_a_tv_that_never_wakes_is_reported_not_raised(self):
        tv = StandbyTv("google", never_wakes=True)
        r = autostart.wake_if_asleep(tv, wait=3)
        self.assertEqual((r["woke"], r["awake"]), (True, False))

    def test_a_lost_link_is_not_a_crash(self):
        tv = StandbyTv("google")
        tv.drop_on_wake = True
        self.assertEqual(autostart.wake_if_asleep(tv)["woke"], False)


class StandbyFlows(unittest.TestCase):
    def test_sleep_wake_runs_on_a_tv_that_was_in_standby(self):
        tv = StandbyTv("google", installed=(HOME,), a11y="app.couchtv.launcher/.FireWatch", wakes_on=HOME)
        r = autostart.sleep_wake(tv)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(tv.keys[:3], ["WAKEUP", "SLEEP", "WAKEUP"])

    def test_sleep_wake_still_skips_when_the_awake_tv_shows_another_app(self):
        tv = AutoTv("google")
        tv.front_pkg = "com.example.hdmi.input"
        self.assertEqual(autostart.sleep_wake(tv)["status"], "skipped")
        self.assertEqual(tv.keys, [])

    def test_the_settings_screen_opens_on_a_tv_that_was_in_standby(self):
        tv = StandbyTv("google", installed=(HOME,), a11y="app.couchtv.launcher/.FireWatch", wakes_on=GOOGLE_HOME)
        tv.screens = {"android.settings.SETTINGS": "com.android.tv.settings/.MainSettings"}
        tv.started = []
        orig = tv._one

        def one(c):
            if c.startswith("cmd package resolve-activity --brief -a "):
                return "priority=0\n" + tv.screens.get(c.rsplit(" ", 1)[1], "")
            if c.startswith("am start -a "):
                tv.started.append(c.rsplit(" ", 1)[1])
                tv.front_pkg = "com.android.tv.settings"
                return "Starting: Intent { act=x }"
            return orig(c)
        tv._one = one
        r = autostart.open_power_screen(tv)
        self.assertTrue(r["opened"], r)
        self.assertEqual(tv.started, ["android.settings.SETTINGS"])


class GoogleTvWords(unittest.TestCase):
    def test_a_google_tv_reads_google_tv_home_screen(self):
        r = autostart.open_power_screen(couch_tv())
        self.assertEqual(r["words"], autostart.SHORT_SETTINGS_GTV)
        self.assertIn("Power-on behaviour", r["words"])
        self.assertIn("Google TV home screen", r["words"])

    def test_the_google_tv_power_words_when_a_power_screen_opens(self):
        tv = couch_tv()
        with mock.patch.object(autostart, "POWER_SCREENS", (("power", "com.google.android.tv.settings.energymodes"),)):
            r = autostart.open_power_screen(tv)
        self.assertEqual(r["words"], autostart.SHORT_POWER_GTV)

    def test_other_brands_keep_their_own_word(self):
        tv = ScreenTv("android", maker="Sony")
        tv.front_pkg = HOME
        r = autostart.open_power_screen(tv)
        self.assertEqual(r["words"], autostart.SHORT_SETTINGS)
        self.assertNotIn("Google TV", r["words"])

    def test_the_menu_words_for_a_google_tv(self):
        self.assertEqual(autostart.power_steps({"maker": "Toshiba", "google_tv": True}), autostart.GTV_STEP)
        self.assertIn("Google TV home screen", autostart.GTV_STEP)
        self.assertNotIn("Google TV", autostart.power_steps({"maker": "Sony"}))
        self.assertNotIn("Google TV", autostart.power_steps({"maker": "TCL"}))

    def test_power_on_manual_says_google_tv_words_on_a_google_tv(self):
        tv = AutoTv("google", maker="Toshiba")
        self.assertEqual(autostart.power_on(tv)["words"], autostart.GTV_STEP)
        tv = AutoTv("android", maker="Sony")
        self.assertNotIn("Google TV", autostart.power_on(tv)["words"])

    def test_all_the_lines_are_short_and_have_no_dashes(self):
        for s in (autostart.SHORT_POWER_GTV, autostart.SHORT_SETTINGS_GTV, autostart.GTV_STEP):
            self.assertLess(len(s), 120)
            self.assertNotIn("—", s)
            self.assertNotIn("–", s)


class HomeFlashThenInput(unittest.TestCase):
    def test_a_tv_on_last_used_input_is_not_covered(self):
        tv = StandbyTv("google", installed=(HOME,), a11y="app.couchtv.launcher/.FireWatch")
        seen = iter([GOOGLE_HOME + "/.home.HomeActivity", "com.example.hdmi.input/.Main"])
        with mock.patch.object(steps, "front", lambda t: next(seen, "com.example.hdmi.input/.Main")):
            r = autostart.wake_if_asleep(tv)
        self.assertTrue(r["awake"])
        self.assertNotIn("HOME", tv.keys)
        self.assertIn("hdmi", r["front"])


class OwnOpenMark(unittest.TestCase):
    """Setup and the Helper open Couch TV with the extra the app reads to tell them from a hand open (WakeRules.EXTRA_OWN_OPEN)."""

    def test_the_extra_name_matches_the_apps(self):
        import re
        src = open(os.path.join(HERE, "..", "..", "tv-home", "android", "app", "src", "main", "java", "app", "couchtv", "launcher", "WakeRules.kt")).read()
        self.assertIn('EXTRA_OWN_OPEN = "%s"' % steps.OWN_OPEN_EXTRA, src)

    def test_the_helper_opens_the_home_app_with_the_mark(self):
        from couchtv_setup.helper import wakewatch
        tv = AutoTv("google", installed=(HOME,))
        tv.front_pkg = GOOGLE_HOME
        wakewatch.open_couch_tv(tv)
        starts = [c for c in tv.log if c.startswith("am start")]
        self.assertTrue(starts and all("--ez couchtv_own_open true" in c for c in starts), starts)

    def test_the_helper_opens_the_phone_remote_app_through_its_launcher_activity_with_the_mark(self):
        from couchtv_setup.helper import wakewatch
        tv = AutoTv("google", installed=(ONTV,))
        wakewatch.open_couch_tv(tv)
        starts = [c for c in tv.log if c.startswith("am start")]
        self.assertEqual(starts, ["am start -n dev.couchtv.ontv/.SetupActivity --ez couchtv_own_open true"])
        self.assertFalse([c for c in tv.log if c.startswith("monkey")], "an unmarked monkey start would count as a hand open")

    def test_setups_own_start_of_the_phone_remote_app_is_marked(self):
        src = open(os.path.join(HERE, "..", "couchtv_setup", "steps.py")).read()
        self.assertIn("am start -n {ONTV_PKG}/.SetupActivity --ez {OWN_OPEN_EXTRA} true", src)
        self.assertNotIn('am start -n {ONTV_PKG}/.SetupActivity")', src)

    def test_setup_start_activity_marks_the_home_app_only(self):
        tv = AutoTv("google", installed=(HOME,))
        steps.start_activity(tv, steps.HOME_ACT, " --es x y")
        self.assertIn("am start -n %s --es x y --ez couchtv_own_open true" % steps.HOME_ACT, tv.log)


if __name__ == "__main__":
    unittest.main()
