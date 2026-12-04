"""Setup opens the TV's Power on behaviour screen (27 Jan 2027, couch-tv "autostart 0127"). A pretend TV; no real TV is touched."""
import os
import re
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from couchtv_setup import autostart, steps  # noqa: E402
from couchtv_setup.tv import TvError  # noqa: E402
from test_autostart import AutoTv  # noqa: E402

HOME, ONTV = steps.HOME_PKG, steps.ONTV_PKG
ENERGY = "com.android.tv.settings/.device.eco.EnergyModesActivity"
MAIN = "com.android.tv.settings/.MainSettings"
ACTION = "com.google.android.tv.settings.energymodes"


class ScreenTv(AutoTv):
    """AutoTv that answers resolve-activity and am start for actions, and brings the resolved package to the front."""

    def __init__(self, *a, screens=None, stay=(), start_error=(), **kw):
        super().__init__(*a, **kw)
        self.screens = {ACTION: ENERGY, "android.settings.SETTINGS": MAIN} if screens is None else screens
        self.stay = set(stay)             # actions that start but leave the front as it was
        self.start_error = set(start_error)
        self.started = []

    def _one(self, c):
        m = re.match(r"cmd package resolve-activity --brief -a (\S+)$", c)
        if m:
            comp = self.screens.get(m.group(1))
            return ("priority=0 preferredOrder=0\n" + comp) if comp else "No activity found"
        m = re.match(r"am start -a (\S+)$", c)
        if m:
            self.started.append(m.group(1))
            if m.group(1) in self.start_error:
                return "Starting: Intent { act=x }\nError: Activity not started, unable to resolve Intent"
            comp = self.screens.get(m.group(1))
            if comp and m.group(1) not in self.stay:
                self.front_pkg = comp.split("/")[0]
            return "Starting: Intent { act=%s }" % m.group(1)
        return super()._one(c)


def couch_tv(**kw):
    tv = ScreenTv("google", **kw)
    tv.front_pkg = HOME
    return tv


_SLEEP = mock.patch.object(autostart.time, "sleep", lambda s: None)


def setUpModule():
    _SLEEP.start()


def tearDownModule():
    _SLEEP.stop()


class OpenPowerScreen(unittest.TestCase):
    def test_opens_the_power_screen_and_says_one_short_line(self):
        tv = couch_tv()
        r = autostart.open_power_screen(tv)
        self.assertTrue(r["opened"])
        self.assertEqual(r["screen"], "power")
        self.assertEqual(r["words"], "On the TV, pick Power on behaviour, then Home screen, then press Back.")
        self.assertEqual(tv.started, [ACTION])
        self.assertEqual(r["again"], "Open it on the TV again")

    def test_falls_back_to_the_generic_settings_screen(self):
        tv = couch_tv(screens={"android.settings.SETTINGS": MAIN})
        r = autostart.open_power_screen(tv)
        self.assertTrue(r["opened"])
        self.assertEqual(r["screen"], "settings")
        self.assertEqual(tv.started, ["android.settings.SETTINGS"])
        self.assertIn("Power on behaviour", r["words"])

    def test_an_action_that_resolves_to_nothing_is_never_started(self):
        tv = couch_tv(screens={})
        r = autostart.open_power_screen(tv)
        self.assertFalse(r["opened"])
        self.assertEqual(tv.started, [])
        self.assertIn("Power on behaviour", r["words"])      # the written menu is still given

    def test_a_start_that_errors_tries_the_next_screen(self):
        tv = couch_tv(start_error={ACTION})
        r = autostart.open_power_screen(tv)
        self.assertEqual(r["screen"], "settings")
        self.assertEqual(tv.started, [ACTION, "android.settings.SETTINGS"])

    def test_a_start_that_does_not_come_to_the_front_tries_the_next_screen(self):
        tv = couch_tv(stay={ACTION})
        self.assertEqual(autostart.open_power_screen(tv)["screen"], "settings")

    def test_nothing_opens_when_couch_tv_was_not_in_front(self):
        for other in ("com.android.tv", "com.google.android.apps.tv.launcherx", "com.example.game"):
            tv = couch_tv()
            tv.front_pkg = other
            r = autostart.open_power_screen(tv)
            self.assertFalse(r["opened"], other)
            self.assertEqual(tv.started, [], other)
            self.assertFalse([c for c in tv.log if c.startswith("am start")], other)
            self.assertIn("Couch TV was not on screen", r["why"])

    def test_the_phone_remote_app_in_front_counts_too(self):
        tv = couch_tv()
        tv.front_pkg = ONTV
        self.assertTrue(autostart.open_power_screen(tv)["opened"])

    def test_a_lost_tv_is_not_an_error(self):
        tv = couch_tv()
        tv.fail_on = "am start"
        r = autostart.open_power_screen(tv)
        self.assertFalse(r["opened"])

    def test_only_fixed_text_reaches_the_shell(self):
        tv = couch_tv()
        autostart.open_power_screen(tv)
        for c in tv.log:
            if c.startswith(("am start", "cmd package resolve-activity")):
                self.assertRegex(c, r"-a (com\.google\.android\.tv\.settings\.energymodes|android\.settings\.SETTINGS)$")

    def test_opening_a_screen_changes_nothing_so_undo_still_works(self):
        tv = couch_tv(power_key={("global", "power_on_behavior"): "last_input"})
        self.assertEqual(autostart.power_on(tv)["status"], "set")
        autostart.open_power_screen(tv)
        self.assertNotIn("poweron", " ".join(c for c in tv.log if c.startswith("am start")))
        back = autostart.undo(tv)
        self.assertEqual(tv.power[("global", "power_on_behavior")], "last_input")
        self.assertIn("Power on behaviour put back", back)

    def test_power_on_itself_opens_nothing(self):
        # it runs before the sleep and wake test, which needs Couch TV in front
        tv = couch_tv(maker="Sony")
        self.assertEqual(autostart.power_on(tv)["status"], "manual")
        self.assertFalse([c for c in tv.log if c.startswith("am start")])


class Words(unittest.TestCase):
    def test_the_lines_are_plain(self):
        for w in (autostart.SHORT_POWER, autostart.SHORT_SETTINGS, autostart.OPEN_AGAIN):
            self.assertNotRegex(w, r"[–—]")
        self.assertNotIn("Beta", autostart.SHORT_POWER)

    def test_the_page_has_the_open_again_button_and_calls_the_endpoint(self):
        web = os.path.join(os.path.dirname(HERE), "couchtv_setup", "web")
        html = open(os.path.join(web, "index.html"), encoding="utf-8").read()
        js = open(os.path.join(web, "app.js"), encoding="utf-8").read()
        self.assertIn("Open it on the TV again", html)
        self.assertIn("/api/power/open", js)
        self.assertNotRegex(html, r"[–—]")


if __name__ == "__main__":
    unittest.main()
