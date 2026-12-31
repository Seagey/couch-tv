"""Coming on by itself when the TV is switched on (4 Dec 2026): the permissions, the Power on step, the sleep and wake test with its
repair, the optional restart test, and Undo, against a pretend TV. No real TV is touched."""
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
from couchtv_setup.tv import TvError  # noqa: E402
from faketv import GOOGLE_HOME, FakeTv  # noqa: E402

HOME = steps.HOME_PKG
ONTV = steps.ONTV_PKG
APK = "/x/couch-tv-home.apk"
# steps.time and autostart.time are the one shared time module, so patch it once. Two patches of the same
# attribute, stopped in start order, left time.sleep a no-op for every later test module (0.13.26 CI).
_SLEEP = mock.patch.object(steps.time, "sleep", lambda s: None)


def setUpModule():
    assert steps.time is autostart.time
    _SLEEP.start()


def tearDownModule():
    _SLEEP.stop()


class AutoTv(FakeTv):
    """FakeTv with app ops, power state, a Power on setting, keys for sleep and wake, and a restart."""

    def __init__(self, *a, installed=(HOME,), refuse=(), power_key=None, wake_ok=True, fix_by=None, **kw):
        super().__init__(*a, installed=installed, **kw)
        self.ops = {}
        self.refuse = set(refuse)
        self.awake = True
        self.wake_ok = wake_ok          # Couch TV is in front when the TV wakes
        self.fix_by = fix_by            # an app op that, once allowed, makes the wake work (a TCL that resets AUTO_START)
        self.record = None
        self.power = dict(power_key or {})   # {("global", "power_on_behavior"): "last_input"}
        self.refuse_power = False
        self.drop_on_wake = False
        self.reboots = 0
        self.front_after_boot = None
        self.booted = True
        self.ignore_sleep = False       # a TV that ignores KEYCODE_SLEEP over ADB
        self.drop_on_sleep = False      # a TV that drops its Wi-Fi as it sleeps

    def key(self, name):
        self.keys.append(name)
        if name == "SLEEP":
            if self.ignore_sleep:
                return
            self.awake, self.front_pkg = False, ""
        elif name == "WAKEUP":
            if self.drop_on_wake:
                raise TvError("The TV stopped answering", "lost")
            self.awake = True
            self.front_pkg = HOME if self.wake_ok else GOOGLE_HOME
        else:
            super().key(name)

    def shell(self, cmd, timeout_s=60):
        if cmd == "reboot":
            self.log.append(cmd)
            self.reboots += 1
            self.front_pkg = self.front_after_boot or GOOGLE_HOME
            raise TvError("link dropped", "lost")
        return super().shell(cmd, timeout_s)

    def _one(self, c):
        m = re.match(r"appops get (\S+) (\S+)$", c)
        if m:
            return f"{m.group(2)}: {self.ops.get((m.group(1), m.group(2)), 'default')}; time=+1d"
        m = re.match(r"appops set (\S+) (\S+) (\S+)$", c)
        if m:
            if m.group(2) not in self.refuse:
                self.ops[(m.group(1), m.group(2))] = m.group(3)
            if self.fix_by and m.group(2) == self.fix_by and m.group(3) == "allow":
                self.wake_ok = True
            return ""
        m = re.match(r"settings get (global|secure) (power_\w+|tv_power_\w+)$", c)
        if m:
            return self.power.get((m.group(1), m.group(2)), "null")
        m = re.match(r"settings put (global|secure) (power_\w+|tv_power_\w+) (\S+)$", c)
        if m:
            if not self.refuse_power:
                self.power[(m.group(1), m.group(2))] = m.group(3)
            return ""
        if c.startswith("cat " + autostart.RECORD_FILE):
            return self.record or ""
        if c.startswith("printf") and autostart.RECORD_FILE in c:
            self.record = " ".join(re.search(r"printf '%s\\n' (.*) >", c).group(1).split())
            return ""
        if c == "rm -f " + autostart.RECORD_FILE:
            self.record = None
            return ""
        if c.startswith("mkdir -p"):
            return ""
        if c == "getprop sys.boot_completed":
            return "1" if self.booted else ""
        if c.startswith("dumpsys power"):
            if not self.awake and self.drop_on_sleep:
                raise TvError("The TV stopped answering", "lost")
            return "  mWakefulness=" + ("Awake" if self.awake else "Asleep")
        if c.startswith("dumpsys window") and not self.awake:
            return "  mCurrentFocus=null"
        return super()._one(c)

    def reconnect(self):
        pass


def words(r):
    out = []
    if isinstance(r, dict):
        for k, v in r.items():
            out += words(v) if k in ("words", "results", "lines", "test") else []
        for k in ("words",):
            if k in r:
                out.append(r[k])
    elif isinstance(r, list):
        for x in r:
            out += words(x)
    return out


class Grants(unittest.TestCase):
    def test_google_tv_gets_overlay_usage_and_restricted(self):
        tv = AutoTv("google", sdk=34)
        r = autostart.grant(tv)
        self.assertEqual(tv.ops[(HOME, "SYSTEM_ALERT_WINDOW")], "allow")
        self.assertEqual(tv.ops[(HOME, "GET_USAGE_STATS")], "allow")
        self.assertEqual(tv.ops[(HOME, "ACCESS_RESTRICTED_SETTINGS")], "allow")
        self.assertTrue(all(x["status"] == "done" for x in r["results"]))
        self.assertIn(f"overlay:{HOME}", tv.record)

    def test_usage_access_on_every_android_tv_not_only_fire(self):
        for kind in ("google", "android"):
            tv = AutoTv(kind, sdk=30, installed=(HOME, ONTV))
            autostart.grant(tv)
            self.assertEqual(tv.ops[(ONTV, "GET_USAGE_STATS")], "allow", kind)
            self.assertEqual(tv.ops[(HOME, "GET_USAGE_STATS")], "allow", kind)

    def test_no_restricted_settings_before_android_13(self):
        tv = AutoTv("google", sdk=32)
        autostart.grant(tv)
        self.assertNotIn((HOME, "ACCESS_RESTRICTED_SETTINGS"), tv.ops)
        self.assertFalse([c for c in tv.log if "ACCESS_RESTRICTED_SETTINGS allow" in c])

    def test_both_apps_get_restricted_settings_on_android_14(self):
        tv = AutoTv("google", sdk=34, installed=(HOME, ONTV))
        autostart.grant(tv)
        self.assertEqual(tv.ops[(ONTV, "ACCESS_RESTRICTED_SETTINGS")], "allow")

    def test_a_refusal_is_read_back_and_said_plainly(self):
        tv = AutoTv("google", sdk=34, refuse={"GET_USAGE_STATS"})
        r = autostart.grant(tv)
        usage = [x for x in r["results"] if x["id"] == f"usage:{HOME}"][0]
        self.assertEqual(usage["status"], "refused")
        self.assertIn("tries again", usage["words"])
        self.assertNotIn(f"usage:{HOME}", tv.record)

    def test_already_allowed_is_left_and_not_noted(self):
        tv = AutoTv("google", sdk=34)
        tv.ops[(HOME, "SYSTEM_ALERT_WINDOW")] = "allow"
        r = autostart.grant(tv)
        self.assertEqual([x for x in r["results"] if x["id"] == f"overlay:{HOME}"][0]["status"], "already")
        self.assertNotIn("appops set " + HOME + " SYSTEM_ALERT_WINDOW allow", tv.log)

    def test_nothing_for_an_app_that_is_not_there(self):
        tv = AutoTv("google", sdk=34, installed=())
        r = autostart.grant(tv)
        self.assertEqual([x for x in r["results"] if x["status"] != "not_needed"], [])


class SetupStep(unittest.TestCase):
    def test_setup_no_longer_resets_display_over_other_apps(self):
        tv = AutoTv("google", sdk=34)
        tv.ops[(HOME, "SYSTEM_ALERT_WINDOW")] = "allow"
        r = steps.make_home(tv, APK)
        self.assertNotIn("appops set " + HOME + " SYSTEM_ALERT_WINDOW default", tv.log)
        self.assertEqual(tv.ops[(HOME, "SYSTEM_ALERT_WINDOW")], "allow")
        self.assertIn("grants", r["autostart"])

    def test_setup_grants_and_reports_the_power_step(self):
        tv = AutoTv("google", sdk=34)
        r = steps.make_home(tv, APK)
        self.assertEqual(tv.ops[(HOME, "GET_USAGE_STATS")], "allow")
        self.assertEqual(r["autostart"]["power_on"]["status"], "manual")
        self.assertIn("Power-on behaviour, then choose Google TV home screen", r["autostart"]["power_on"]["words"])   # a Google TV reads its own words

    def test_the_watch_goes_on_a_tv_with_only_the_makers_own_home(self):
        tv = AutoTv("android", sdk=30)
        tv.packages = {"com.maker.home", "com.android.tv.settings"} | {HOME}
        tv.home = "com.maker.home/.Main"
        tv.front_pkg = "com.maker.home"
        r = steps.make_home(tv, APK)
        self.assertTrue(r["watch"])
        self.assertIn(steps.WATCH, tv.a11y)

    def test_phone_remote_gives_usage_access_off_fire_too(self):
        tv = AutoTv("google", sdk=34, installed=(HOME,))
        steps.phone_remote(tv, "/x/couch-tv-ontv.apk", {"fire": False})
        self.assertEqual(tv.ops[(ONTV, "GET_USAGE_STATS")], "allow")
        self.assertEqual(tv.ops[(ONTV, "ACCESS_RESTRICTED_SETTINGS")], "allow")


class PowerOn(unittest.TestCase):
    def test_fire_tv_has_nothing_to_change(self):
        tv = AutoTv("fire")
        r = autostart.power_on(tv)
        self.assertEqual(r["status"], "not_needed")

    def test_sony_and_tcl_get_the_exact_menu(self):
        for maker in ("Sony", "TCL"):
            tv = AutoTv("android", maker=maker)      # not a Google TV home: the brand's own word, Home screen
            r = autostart.power_on(tv)
            self.assertEqual(r["status"], "manual")
            self.assertIn("Settings, System, Power and energy, Power on behaviour", r["words"])
            self.assertIn("Home screen", r["words"])

    def test_other_brands_get_one_plain_step(self):
        tv = AutoTv("android", maker="Hisense")
        r = autostart.power_on(tv)
        self.assertEqual(r["status"], "manual")
        self.assertIn("Home screen", r["words"])

    def test_last_input_is_set_to_home_and_undo_puts_it_back(self):
        tv = AutoTv("google", power_key={("global", "power_on_behavior"): "last_input"})
        r = autostart.power_on(tv)
        self.assertEqual(r["status"], "set")
        self.assertEqual(tv.power[("global", "power_on_behavior")], "home")
        back = autostart.undo(tv)
        self.assertEqual(tv.power[("global", "power_on_behavior")], "last_input")
        self.assertIn("Power on behaviour put back", back)
        self.assertIsNone(tv.record)

    def test_already_home_is_left_alone(self):
        tv = AutoTv("google", power_key={("global", "power_on_behavior"): "home"})
        self.assertEqual(autostart.power_on(tv)["status"], "already")
        self.assertFalse([c for c in tv.log if c.startswith("settings put")])

    def test_an_unknown_value_is_never_written(self):
        tv = AutoTv("google", power_key={("global", "power_on_behavior"): "7"})
        r = autostart.power_on(tv)
        self.assertEqual(r["status"], "manual")
        self.assertFalse([c for c in tv.log if c.startswith("settings put")])

    def test_a_refused_write_is_put_back_and_the_menu_is_given(self):
        tv = AutoTv("google", maker="Sony", power_key={("global", "power_on_behavior"): "last_input"})
        tv.refuse_power = True
        r = autostart.power_on(tv)
        self.assertEqual(r["status"], "manual")
        self.assertEqual(tv.power[("global", "power_on_behavior")], "last_input")


class SleepWake(unittest.TestCase):
    def front_home(self, tv):
        tv.front_pkg = HOME

    def test_passes_when_couch_tv_is_in_front_after_the_wake(self):
        tv = AutoTv("google")
        self.front_home(tv)
        r = autostart.test_and_repair(tv)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(tv.keys[:2], ["SLEEP", "WAKEUP"])

    def test_is_skipped_and_never_sleeps_the_tv_when_something_else_is_on(self):
        tv = AutoTv("google")
        tv.front_pkg = "com.example.hdmi.input"
        r = autostart.test_and_repair(tv)
        self.assertEqual(r["status"], "skipped")
        self.assertEqual(tv.keys, [])

    def test_a_failure_runs_the_repair_and_says_so(self):
        tv = AutoTv("google", maker="TCL", wake_ok=False, fix_by="AUTO_START")
        self.front_home(tv)
        r = autostart.test_and_repair(tv)
        self.assertEqual(r["status"], "repaired")
        self.assertIn("repaired", r["words"])
        self.assertIn("appops set " + HOME + " AUTO_START allow", tv.log)
        self.assertIn("cmd package set-home-activity " + steps.HOME_ACT, tv.log)

    def test_tcl_repair_allows_app_auto_start_too(self):
        tv = AutoTv("google", maker="TCL", wake_ok=False, fix_by="APP_AUTO_START")
        self.front_home(tv)
        r = autostart.test_and_repair(tv)
        self.assertEqual(r["status"], "repaired")
        self.assertIn("appops set " + HOME + " APP_AUTO_START allow", tv.log)

    def test_a_failure_that_stays_points_to_the_computer_choice(self):
        tv = AutoTv("google", wake_ok=False)
        self.front_home(tv)
        r = autostart.test_and_repair(tv)
        self.assertEqual(r["status"], "failed")
        self.assertIn("Keep this computer on", r["words"])

    def test_a_tv_that_stops_answering_is_not_a_crash(self):
        tv = AutoTv("google")
        tv.drop_on_wake = True
        self.front_home(tv)
        r = autostart.sleep_wake(tv)
        self.assertEqual(r["status"], "unchecked")

    def test_it_asks_first_and_does_nothing_when_the_person_says_no(self):
        tv = AutoTv("google")
        self.front_home(tv)
        r = autostart.test_and_repair(tv, agree=False)
        self.assertEqual(r["status"], "skipped")
        self.assertEqual(tv.keys, [])
        self.assertEqual(autostart.sleep_wake(tv, agree=None)["status"], "skipped")

    def test_a_tv_that_ignores_sleep_is_not_a_pass(self):
        tv = AutoTv("google")
        tv.ignore_sleep = True
        self.front_home(tv)
        r = autostart.sleep_wake(tv)
        self.assertEqual(r["status"], "unchecked")
        self.assertNotIn("WAKEUP", tv.keys)
        self.assertIn("did not go to sleep", r["words"])

    def test_a_tv_that_drops_wifi_asleep_says_to_use_the_remote_and_setup_carries_on(self):
        tv = AutoTv("google")
        tv.drop_on_sleep = True
        self.front_home(tv)
        r = autostart.test_and_repair(tv)
        self.assertEqual(r["status"], "unchecked")
        self.assertTrue(r["remote"])
        self.assertIn("TV remote", r["words"])
        self.assertIn("carry on", r["words"])
        self.assertNotIn("WAKEUP", tv.keys)

    def test_the_repair_never_switches_off_googles_home(self):
        tv = AutoTv("google", wake_ok=False)
        self.front_home(tv)
        autostart.test_and_repair(tv)
        self.assertFalse([c for c in tv.log if c.startswith("pm disable")])


class WakeDefault(unittest.TestCase):
    ok = {"status": "ok"}

    def test_ticked_after_any_failed_or_unfinished_test(self):
        for maker in ("Sony", "TCL", "Amazon"):
            tv = AutoTv("google", maker=maker)
            self.assertTrue(autostart.wake_default(tv, {"status": "failed"}, None), maker)
            self.assertTrue(autostart.wake_default(tv, {"status": "unchecked"}, None), maker)
            self.assertTrue(autostart.wake_default(tv, self.ok, {"status": "failed"}), maker)

    def test_ticked_by_default_on_every_brand_that_fails_at_restart_when_the_restart_was_not_tested(self):
        for maker in ("Sony", "Hisense", "Philips", "Kogan", "Xiaomi"):
            tv = AutoTv("google", maker=maker)
            self.assertTrue(autostart.wake_default(tv, self.ok, None), maker)
            self.assertTrue(autostart.wake_default(tv, {"status": "skipped"}, {"status": "skipped"}), maker)

    def test_not_ticked_for_tcl_and_fire_tv_after_a_pass(self):
        for maker in ("TCL", "Amazon"):
            tv = AutoTv("google", maker=maker)
            self.assertFalse(autostart.wake_default(tv, self.ok, None), maker)

    def test_not_ticked_when_the_restart_test_passed(self):
        tv = AutoTv("google", maker="Sony")
        self.assertFalse(autostart.wake_default(tv, self.ok, {"status": "ok"}))


class RebindWatch(unittest.TestCase):
    def test_it_acts_on_a_tv_with_only_the_makers_own_home(self):
        tv = AutoTv("android", sdk=30)
        tv.packages = {"com.maker.home", "com.android.tv.settings", HOME}
        self.assertTrue(autostart.rebind_watch(tv))
        self.assertIn(steps.WATCH, tv.a11y)


class RestartTest(unittest.TestCase):
    def test_default_is_no(self):
        tv = AutoTv("google")
        tv.front_pkg = HOME
        for agree in (None, False, "yes"):
            self.assertEqual(autostart.restart_test(tv, agree)["status"], "skipped")
        self.assertEqual(tv.reboots, 0)

    def test_agreed_restart_passes_when_couch_tv_comes_back(self):
        tv = AutoTv("google")
        tv.front_pkg = HOME
        tv.front_after_boot = HOME
        r = autostart.restart_test(tv, True, back_s=30, front_s=3)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(tv.reboots, 1)

    def test_agreed_restart_says_so_when_google_home_comes_back(self):
        tv = AutoTv("google")
        tv.front_pkg = HOME
        r = autostart.restart_test(tv, True, back_s=30, front_s=2)
        self.assertEqual(r["status"], "failed")
        self.assertIn("Keep this computer on", r["words"])

    def test_not_run_when_something_else_is_on_screen(self):
        tv = AutoTv("google")
        tv.front_pkg = "com.example.hdmi.input"
        self.assertEqual(autostart.restart_test(tv, True)["status"], "skipped")
        self.assertEqual(tv.reboots, 0)

    def test_a_tv_that_never_comes_back_is_reported(self):
        tv = AutoTv("google")
        tv.front_pkg = HOME
        tv.booted = False
        r = autostart.restart_test(tv, True, back_s=10)
        self.assertEqual(r["status"], "unchecked")


class UndoAndWords(unittest.TestCase):
    def test_undo_reverses_every_grant(self):
        tv = AutoTv("google", sdk=34, installed=(HOME, ONTV))
        steps.make_home(tv, APK)
        steps.phone_remote(tv, "/x/couch-tv-ontv.apk", {})
        steps.undo(tv)
        for key, val in tv.ops.items():
            self.assertEqual(val, "default", key)
        self.assertIsNone(tv.record)

    def test_undo_puts_the_power_setting_back_through_the_whole_undo(self):
        tv = AutoTv("google", power_key={("global", "power_on_behavior"): "last_input"})
        steps.make_home(tv, APK)
        self.assertEqual(tv.power[("global", "power_on_behavior")], "home")
        r = steps.undo(tv)
        self.assertEqual(tv.power[("global", "power_on_behavior")], "last_input")
        self.assertIn("Power on behaviour put back", r["changed"])

    def test_undo_is_safe_when_nothing_was_done(self):
        tv = AutoTv("google")
        self.assertEqual(autostart.undo(tv), [])

    def test_a_tampered_record_never_reaches_the_shell(self):
        tv = AutoTv("google")
        tv.record = "poweron:global:power_on_behavior:x;reboot poweron:global:a:b"
        autostart.undo(tv)
        self.assertFalse([c for c in tv.log if "reboot" in c])

    def test_words_have_no_dashes_or_not_possible_wording(self):
        tv = AutoTv("google", sdk=34, refuse={"GET_USAGE_STATS"}, wake_ok=False, installed=(HOME, ONTV))
        tv.front_pkg = HOME
        r = steps.make_home(tv, APK)
        tv.front_pkg = HOME
        every = words(r["autostart"]) + [autostart.GENERIC_STEP, autostart.MENU]
        every += [autostart.test_and_repair(tv)["words"], autostart.restart_test(tv, True, back_s=5, front_s=1)["words"]]
        for w in every:
            self.assertNotRegex(w, r"[–—]|\s-\s|\w-\w", w)
            self.assertNotRegex(w.lower(), r"not possible|cannot|can't|impossible", w)


if __name__ == "__main__":
    unittest.main()
