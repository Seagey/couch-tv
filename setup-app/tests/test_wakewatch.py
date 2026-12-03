"""The computer left on opener for Android TV and Google TV (helper/wakewatch.py): wake detection, the safe rule (never cover an
input, live TV or an app), reconnecting and finding a TV that moved, keep awake on power only, and the config. Pretend TV, pretend clock."""
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ["COUCHTV_SETUP_HOME"] = tempfile.mkdtemp()

from couchtv_setup import steps  # noqa: E402
from couchtv_setup.helper import config as hconfig, control, keepawake, menu, wakewatch  # noqa: E402
from couchtv_setup.tv import TvError  # noqa: E402
from faketv import GOOGLE_HOME, FakeTv  # noqa: E402

HOME = steps.HOME_PKG
HDMI = "com.sony.dtv.tvx"


class WakeTv(FakeTv):
    def __init__(self, *a, **kw):
        super().__init__(*a, installed=(HOME,), **kw)
        self.awake = True
        self.front_pkg = HOME
        self.closed = False

    def shell(self, cmd, timeout_s=60):
        if self.down:
            raise TvError("The TV stopped answering", "lost")
        return super().shell(cmd, timeout_s)

    down = False

    def close(self):
        self.closed = True

    def _one(self, c):
        if c.startswith("dumpsys power"):
            return "  mWakefulness=" + ("Awake" if self.awake else "Asleep")
        if c.startswith("am start -n " + steps.HOME_ACT):
            self.front_pkg = HOME
            return "Starting: Intent { cmp=" + steps.HOME_ACT + " }"
        return super()._one(c)

    def started(self):
        return [c for c in self.log if c.startswith("am start")]


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def watcher(tv, **kw):
    clk = Clock()
    box = {"tv": tv}
    w = wakewatch.WakeWatcher({"ip": "192.0.2.10", "name": "Lounge", "route": "tcp", "port": 5555, "key": "k1"},
                              kw.pop("connect", lambda e: box["tv"]), sleep=clk.sleep, clock=clk, **kw)
    w.clk = clk
    return w


def sleep_then_wake(w, tv, front, wake=True):
    """The TV goes to sleep with what it had in front, then wakes to `front`."""
    w.step()                      # a look while awake
    tv.awake = False
    w.step()                      # a look while asleep
    tv.awake = wake
    tv.front_pkg = front


class Wake(unittest.TestCase):
    def test_a_wake_to_googles_home_opens_couch_tv(self):
        tv = WakeTv("google")
        w = watcher(tv)
        sleep_then_wake(w, tv, GOOGLE_HOME)
        self.assertEqual(w.step(), "opened")
        self.assertEqual(tv.started(), ["am start -n " + steps.HOME_ACT])
        self.assertEqual(tv.front_pkg, HOME)
        self.assertEqual(w.opened, 1)

    def test_nothing_opens_while_the_tv_is_awake_and_still(self):
        tv = WakeTv("google")
        w = watcher(tv)
        for _ in range(5):
            self.assertEqual(w.step(), "idle")
        self.assertEqual(tv.started(), [])

    def test_a_wake_to_an_hdmi_input_is_never_covered(self):
        tv = WakeTv("google")
        w = watcher(tv)
        sleep_then_wake(w, tv, HDMI)
        self.assertEqual(w.step(), "left")
        self.assertEqual(tv.started(), [])
        self.assertEqual(w.state, "left")

    def test_a_wake_to_an_app_or_live_tv_is_never_covered_even_if_couch_tv_was_in_front(self):
        for pkg in ("com.netflix.ninja", "com.google.android.tv"):
            tv = WakeTv("google")
            w = watcher(tv)
            sleep_then_wake(w, tv, pkg)     # Couch TV was in front when it went to sleep
            self.assertEqual(w.step(), "left", pkg)
            self.assertEqual(tv.started(), [], pkg)

    def test_couch_tv_already_in_front_is_left_alone(self):
        tv = WakeTv("google")
        w = watcher(tv)
        sleep_then_wake(w, tv, HOME)
        self.assertEqual(w.step(), "woke")
        self.assertEqual(tv.started(), [])

    def test_nothing_readable_opens_only_if_couch_tv_was_in_front_at_sleep(self):
        tv = WakeTv("google")
        w = watcher(tv, look_s=6)
        sleep_then_wake(w, tv, "")
        self.assertEqual(w.step(), "opened")
        tv2 = WakeTv("google")
        tv2.front_pkg = GOOGLE_HOME           # Google's home was in front at sleep, not Couch TV
        w2 = watcher(tv2, look_s=6)
        w2.step()
        tv2.awake = False
        w2.step()
        tv2.awake, tv2.front_pkg = True, ""
        self.assertEqual(w2.step(), "woke")
        self.assertEqual(tv2.started(), [])

    def test_a_makers_own_home_counts_as_a_home(self):
        tv = WakeTv("android")
        tv.other_homes = ["com.maker.home"]
        w = watcher(tv)
        sleep_then_wake(w, tv, "com.maker.home")
        self.assertEqual(w.step(), "opened")
        self.assertIn("com.maker.home", w.homes)

    def test_the_front_is_looked_at_again_when_a_logo_shows_first(self):
        tv = WakeTv("google")
        w = watcher(tv, look_s=10)
        sleep_then_wake(w, tv, "")
        w.was_couch = False                    # not where it went to sleep
        calls = {"n": 0}
        orig = tv._one

        def later(c):
            if c.startswith("dumpsys window"):
                calls["n"] += 1
                shown = HOME if tv.front_pkg == HOME else (GOOGLE_HOME if calls["n"] > 2 else "")
                return "  mCurrentFocus=Window{1 u0 %s/x}" % shown
            return orig(c)
        tv._one = later
        self.assertEqual(w.step(), "opened")


class Reconnect(unittest.TestCase):
    def test_a_link_lost_in_standby_that_comes_back_counts_as_a_wake(self):
        tv = WakeTv("google")
        w = watcher(tv)
        w.step()
        tv.down = True                      # standby switched the Wi-Fi off
        self.assertEqual(w.step(), "down")
        self.assertEqual(w.state, "asleep")
        tv.down = False
        tv.front_pkg = GOOGLE_HOME
        w.clk.t += 100
        self.assertEqual(w.step(), "opened")
        self.assertEqual(tv.started(), ["am start -n " + steps.HOME_ACT])

    def test_a_restart_that_boots_to_an_input_is_not_covered(self):
        tv = WakeTv("google")
        w = watcher(tv)
        w.step()
        tv.down = True
        w.step()
        tv.down, tv.front_pkg = False, HDMI
        w.clk.t += 100
        self.assertEqual(w.step(), "left")
        self.assertEqual(tv.started(), [])

    def test_retries_wait_longer_each_time(self):
        tries = []

        def connect(e):
            tries.append(w.clk.t)
            raise TvError("no", "lost")
        w = watcher(WakeTv("google"), connect=connect)
        for _ in range(40):
            w.step()
            w.clk.t += 1
        gaps = [b - a for a, b in zip(tries, tries[1:])]
        self.assertEqual(gaps[:2], [5, 10])
        self.assertTrue(all(g <= wakewatch.RETRY_MAX + 1 for g in gaps))
        self.assertTrue(len(tries) < 12)

    def test_a_moved_tv_is_found_by_name_and_the_address_follows(self):
        moved = []
        new = WakeTv("google")
        new.front_pkg = GOOGLE_HOME

        def connect(e):
            if e["ip"] == "192.0.2.77":
                return new
            raise TvError("no", "lost")
        w = watcher(WakeTv("google"), connect=connect, locate=lambda e: "192.0.2.77", on_move=lambda was, e: moved.append((was, e["ip"])))
        for _ in range(60):
            w.step()
            w.clk.t += 5
            if moved:
                break
        self.assertEqual(moved, [("192.0.2.10", "192.0.2.77")])
        self.assertEqual(w.entry["ip"], "192.0.2.77")
        w.clk.t += 100
        w.step()
        self.assertEqual(w.tv, new)

    def test_nothing_ever_raises(self):
        tv = WakeTv("google")
        w = watcher(tv)
        tv.shell = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        self.assertEqual(w.step(), "down")


class KeepAwake(unittest.TestCase):
    cfg = {"mode": "helper", "allow_sleep": False, "tvs": [], "wake_tvs": [{"ip": "192.0.2.10"}]}

    def test_held_on_power_for_a_google_tv_watched_from_this_computer(self):
        self.assertTrue(keepawake.wanted(self.cfg, True))

    def test_never_on_battery(self):
        self.assertFalse(keepawake.wanted(self.cfg, False))
        self.assertFalse(keepawake.wanted(self.cfg, None))

    def test_let_this_computer_sleep_wins(self):
        self.assertFalse(keepawake.wanted(dict(self.cfg, allow_sleep=True), True))

    def test_not_when_the_helper_is_off_or_no_tv_needs_it(self):
        self.assertFalse(keepawake.wanted(dict(self.cfg, mode="once"), True))
        self.assertFalse(keepawake.wanted(dict(self.cfg, wake_tvs=[]), True))

    def test_samsung_still_counts(self):
        self.assertTrue(keepawake.wanted({"mode": "helper", "allow_sleep": False, "tvs": [{"kind": "samsung"}], "wake_tvs": []}, True))


class Config(unittest.TestCase):
    def test_add_remove_and_clean(self):
        d = tempfile.mkdtemp()
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "Lounge<b>", "route": "tls", "port": 40001, "key": "k1", "sid": "s1"}, d)
        hconfig.add_wake_tv({"ip": "192.0.2.11", "name": "Lounge", "route": "tcp", "key": "k1"}, d)   # the same TV moved: replaced
        cfg = hconfig.load(d)
        self.assertEqual([t["ip"] for t in cfg["wake_tvs"]], ["192.0.2.11"])
        hconfig.add_wake_tv({"ip": "not an ip"}, d)
        hconfig.add_wake_tv({"ip": "192.0.2.12", "name": "Study", "route": "weird", "port": "x"}, d)
        t = hconfig.load(d)["wake_tvs"][-1]
        self.assertEqual((t["route"], t["port"]), ("tcp", 5555))
        self.assertEqual(len(hconfig.load(d)["wake_tvs"]), 2)
        hconfig.remove_wake_tv(key="k1", data=d)
        self.assertEqual([t["ip"] for t in hconfig.load(d)["wake_tvs"]], ["192.0.2.12"])
        hconfig.remove_wake_tv(ip="192.0.2.12", data=d)
        self.assertEqual(hconfig.load(d)["wake_tvs"], [])

    def test_the_bridge_config_is_not_changed_by_wake_tvs(self):
        cfg = hconfig.default()
        cfg["wake_tvs"] = [{"ip": "192.0.2.10"}]
        self.assertEqual(hconfig.bridge_tvs({}, cfg), [])


class Fleet(unittest.TestCase):
    class Made:
        def __init__(self, entry, connect, locate, on_move=None):
            self.entry, self.stopped, self.started = entry, False, False

        def start(self):
            self.started = True

        def stop(self):
            self.stopped = True

        def snapshot(self):
            return {"name": self.entry.get("name")}

    def test_sync_starts_new_tvs_and_stops_removed_ones(self):
        s = wakewatch.WakeSet(connect=None, locate=None, factory=self.Made)
        s.sync([{"ip": "192.0.2.10", "key": "a"}, {"ip": "192.0.2.11", "key": "b"}])
        a = s.watchers["a"]
        self.assertTrue(a.started)
        s.sync([{"ip": "192.0.2.10", "key": "a"}])
        self.assertEqual(list(s.watchers), ["a"])
        self.assertIs(s.watchers["a"], a)
        s.sync([])
        self.assertEqual(s.watchers, {})
        self.assertTrue(a.stopped)

    def test_controller_follows_the_file_and_never_puts_an_old_list_back(self):
        d = tempfile.mkdtemp()
        hconfig.turn_on(False, d)
        made = wakewatch.WakeSet(factory=self.Made)

        class Awake:
            def update(self, cfg, power=None):
                self.last = cfg

            def release(self):
                pass
        class Sup:
            paused = False

            @staticmethod
            def alive():
                return True

            @staticmethod
            def stop():
                pass
        ctl = control.Controller(d, Sup(), {}, awake=Awake(), knock=lambda *a, **k: True, wakes=made)
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "Lounge", "key": "a"}, d)   # Setup adds a TV in its own program
        ctl.tick()
        self.assertEqual(list(made.watchers), ["a"])
        self.assertTrue(ctl.awake.last["wake_tvs"])
        ctl.toggle_sleep()
        self.assertEqual(len(hconfig.load(d)["wake_tvs"]), 1)
        self.assertTrue(ctl.state()["awake"]["needed"])
        hconfig.remove_wake_tv(key="a", data=d)
        ctl.tick()
        self.assertEqual(made.watchers, {})
        ctl.quit()

    def test_turning_the_helper_off_stops_every_watcher(self):
        d = tempfile.mkdtemp()
        hconfig.turn_on(False, d)
        hconfig.add_wake_tv({"ip": "192.0.2.10", "name": "Lounge", "key": "a"}, d)
        made = wakewatch.WakeSet(factory=self.Made)

        class Awake:
            def update(self, *a, **k):
                pass

            def release(self):
                pass
        ctl = control.Controller(d, None, {}, awake=Awake(), knock=lambda *a, **k: True, wakes=made)
        ctl.tick()
        w = made.watchers["a"]

        class Auto:
            @staticmethod
            def disable():
                return True
        ctl.autostart = Auto
        ctl.turn_off()
        self.assertTrue(w.stopped)
        self.assertEqual(made.watchers, {})

    def test_the_menu_says_which_tv_opens_by_itself(self):
        items = menu.build({"running": True, "tvs": [], "wake": [{"name": "Lounge"}], "awake": {"needed": True, "allow_sleep": False}})
        self.assertIn("Lounge: opens Couch TV when it switches on", menu.labels(items))
        for label in menu.labels(items):
            self.assertNotRegex(label or "", r"[–—]")


if __name__ == "__main__":
    unittest.main()
