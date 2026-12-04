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

    window_null = False      # mCurrentFocus says null (a logo, a switch of input) while the resumed activity still answers

    def _one(self, c):
        if c.startswith("dumpsys window") and self.window_null:
            return "  mCurrentFocus=null"
        if c.startswith("dumpsys activity") and self.window_null:
            return "  mResumedActivity: ActivityRecord{1 u0 %s/.Main t1}" % self.front_pkg if self.front_pkg else ""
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
        self.assertEqual(tv.started(), ["am start -n " + steps.HOME_ACT + " --ez couchtv_own_open true"])
        self.assertEqual(tv.front_pkg, HOME)
        self.assertEqual(w.opened, 1)

    def test_nothing_opens_while_the_tv_is_awake_and_still(self):
        tv = WakeTv("google")
        w = watcher(tv)
        for _ in range(5):
            self.assertEqual(w.step(), "idle")
        self.assertEqual(tv.started(), [])

    def test_polling_only_asks_the_power_state_and_reads_no_window_until_a_wake(self):
        tv = WakeTv("google")
        w = watcher(tv)
        w.step()
        mark = len(tv.log)
        for _ in range(10):
            w.step()
        asked = tv.log[mark:]
        self.assertEqual(len(asked), 10)
        self.assertTrue(all(c.startswith("dumpsys power") for c in asked), asked)
        self.assertEqual(wakewatch.POLL_S, 5)
        tv.awake = False
        for _ in range(5):
            w.step()
        self.assertFalse([c for c in tv.log[mark:] if c.startswith("dumpsys window") or c.startswith("dumpsys activity")])

    def test_leaving_the_screen_saver_is_not_a_wake(self):
        tv = WakeTv("google")
        w = watcher(tv)
        w.step()
        orig = tv._one
        tv._one = lambda c: "  mWakefulness=Dreaming" if c.startswith("dumpsys power") else orig(c)
        self.assertEqual(w.step(), "idle")
        tv._one = orig
        tv.front_pkg = GOOGLE_HOME
        self.assertEqual(w.step(), "idle")             # awake again after the screen saver: no wake, nothing opened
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

    def test_an_empty_front_never_opens_even_if_couch_tv_was_in_front_at_sleep(self):
        tv = WakeTv("google")
        w = watcher(tv, look_s=20)
        sleep_then_wake(w, tv, "")            # Couch TV was in front at sleep, then the TV shows nothing readable
        self.assertEqual(w.step(), "woke")
        self.assertEqual(tv.started(), [])
        self.assertNotEqual(w.state, "opened")

    def test_a_front_that_keeps_changing_never_opens(self):
        tv = WakeTv("google")
        w = watcher(tv, look_s=12)
        sleep_then_wake(w, tv, "")
        seq = iter([GOOGLE_HOME, "", GOOGLE_HOME, "", GOOGLE_HOME, ""] * 3)
        orig = tv._one

        def flicker(c):
            if c.startswith("dumpsys window"):
                return "  mCurrentFocus=Window{1 u0 %s/x}" % next(seq, "")
            return orig(c)
        tv._one = flicker
        self.assertEqual(w.step(), "woke")
        self.assertEqual(tv.started(), [])

    def test_the_home_must_read_the_same_twice_in_a_row_before_it_opens(self):
        tv = WakeTv("google")
        w = watcher(tv, look_s=12)
        sleep_then_wake(w, tv, GOOGLE_HOME)
        reads = []
        orig = tv._one

        def count(c):
            if c.startswith("dumpsys window"):
                reads.append(c)
            return orig(c)
        tv._one = count
        self.assertEqual(w.step(), "opened")
        self.assertGreaterEqual(len(reads), 2)
        self.assertGreaterEqual(w.clk.t, 2)         # it waited for the second read

    def test_a_null_window_falls_back_to_the_resumed_activity(self):
        tv = WakeTv("google")
        tv.window_null = True
        tv.front_pkg = GOOGLE_HOME
        self.assertIn(GOOGLE_HOME, steps.front(tv))
        self.assertEqual(wakewatch.front_pkg(tv), GOOGLE_HOME)
        tv.front_pkg = ""
        self.assertEqual(wakewatch.front_pkg(tv), "")      # nothing at all: empty, which never opens

    def test_a_wake_with_a_null_window_and_hdmi_resumed_is_left_alone(self):
        tv = WakeTv("google")
        tv.window_null = True
        w = watcher(tv)
        sleep_then_wake(w, tv, HDMI)
        self.assertEqual(w.step(), "left")
        self.assertEqual(tv.started(), [])

    def test_a_makers_own_home_counts_when_it_is_the_default_home(self):
        tv = WakeTv("android")
        tv.home = "com.maker.home/.Main"
        w = watcher(tv)
        sleep_then_wake(w, tv, "com.maker.home")
        self.assertEqual(w.step(), "opened")
        self.assertIn("com.maker.home", w.homes)

    def test_settings_fallback_home_and_other_launchers_are_not_homes(self):
        tv = WakeTv("android")
        tv.other_homes = ["com.android.tv.settings", "com.maker.livetv", "com.maker.other"]
        homes = wakewatch.home_packages(tv)
        for p in ("com.android.tv.settings", "com.maker.livetv", "com.maker.other"):
            self.assertNotIn(p, homes)
        self.assertIn("com.google.android.tvlauncher", homes)
        tv.home = "com.android.tv.settings/.FallbackHome"       # even if Settings answers as the default home
        self.assertNotIn("com.android.tv.settings", wakewatch.home_packages(tv))
        w = watcher(tv)
        sleep_then_wake(w, tv, "com.android.tv.settings")
        self.assertEqual(w.step(), "left")
        self.assertEqual(tv.started(), [])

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


class RefusedOrAsleep(unittest.TestCase):
    """A TV that is off at the wall is not a TV that turned the key down (review N1)."""

    def test_real_error_strings_for_a_tv_that_is_off(self):
        import errno
        import socket
        from couchtv_setup.tv import key_refused
        off = [
            socket.timeout("timed out"),
            TimeoutError("[Errno 60] Operation timed out"),
            ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused"),
            OSError(errno.EHOSTDOWN, "Host is down"),
            OSError(errno.EHOSTUNREACH, "No route to host"),
            OSError(errno.ENETUNREACH, "Network is unreachable"),
            ConnectionResetError(errno.ECONNRESET, "Connection reset by peer"),
        ]
        for e in off:
            self.assertFalse(key_refused(e), repr(e))
            self.assertFalse(key_refused(e, reached=False), repr(e))

    def test_real_error_strings_for_a_key_the_tv_turned_down(self):
        from couchtv_setup.tv import key_refused
        import ssl
        for e in (RuntimeError("device unauthorized. Please check the confirmation dialog on your device."),
                  ssl.SSLError(1, "[SSL: TLSV1_ALERT_UNKNOWN_CA] tlsv1 alert unknown ca (_ssl.c:2559)"),
                  ssl.SSLError(1, "[SSL: SSLV3_ALERT_BAD_CERTIFICATE] sslv3 alert bad certificate")):
            self.assertTrue(key_refused(e), repr(e))
            self.assertTrue(key_refused(e, reached=True), repr(e))
        from adb_shell.exceptions import AdbTimeoutError
        self.assertTrue(key_refused(AdbTimeoutError("Never got one of the expected responses: [b'CNXN']")))
        # the link opened and the TV then never answered the "Allow?" step
        self.assertTrue(key_refused(TimeoutError("timed out"), reached=True))

    def test_tv_open_on_a_closed_port_says_lost_not_refused(self):
        import socket
        from couchtv_setup.tv import Tv
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()                       # nothing listens: connection refused
        for route in ("tcp", "tls"):
            with self.assertRaises(TvError) as cm:
                Tv("127.0.0.1", object(), route=route, port=port, allow_wait_s=2)
            self.assertEqual(cm.exception.code, "lost", route)
            self.assertIs(cm.exception.extra.get("refused"), False)

    def test_a_tv_that_is_off_overnight_works_next_morning(self):
        err = {"on": True}
        tries = []
        tv = WakeTv("google")

        def connect(e):
            tries.append(w.clk.t)
            if err["on"]:
                raise TvError("asleep", "lost", "TimeoutError: timed out", refused=False)
            return tv
        w = watcher(tv, connect=connect, locate=lambda e: None)
        while w.clk.t < 8 * 3600:
            w.step()
            w.clk.t += 5
        self.assertNotEqual(w.state, "rejected")
        self.assertGreater(len(tries), 50)             # normal backoff, not one try a day
        err["on"] = False
        tv.front_pkg = GOOGLE_HOME
        for _ in range(30):
            w.clk.t += 5
            w.step()
        self.assertGreaterEqual(w.opened, 1)           # the later reconnect counts as a wake

    def test_a_reconnect_after_a_unreachable_run_with_no_refused_flag_is_not_rejected(self):
        # an older TvError with the code but no flag must not stop the helper for a day
        def connect(e):
            raise TvError("no", "not_allowed")
        w = watcher(WakeTv("google"), connect=connect, locate=lambda e: None)
        w.step()
        self.assertNotEqual(w.state, "rejected")


class Reconnect(unittest.TestCase):
    def test_a_link_that_drops_again_before_the_wake_starts_is_still_a_wake_next_time(self):
        # down over LINK_WAKE_S with the TV last read awake: the first link back is a wake, but it is lost again before _woke starts
        tv = WakeTv("google")
        w = watcher(tv)
        w.step()
        tv.down = True
        w.step()
        w.clk.t += wakewatch.LINK_WAKE_S + 30
        tv.down = False
        tv.front_pkg = GOOGLE_HOME
        real_beat = w._beat
        calls = {"n": 0}

        def flaky_beat():
            calls["n"] += 1
            if calls["n"] == 1:
                raise TvError("lost again", "lost")
            return real_beat()
        w._beat = flaky_beat
        w.clk.t += 30
        self.assertEqual(w.step(), "down")          # three bad reads in a row used to lose the wake here
        self.assertIsNotNone(w.down_since)
        w.clk.t += 30
        events = [w.step() for _ in range(30)]
        self.assertIn("opened", events)
        self.assertIsNone(w.down_since)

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
        self.assertEqual(tv.started(), ["am start -n " + steps.HOME_ACT + " --ez couchtv_own_open true"])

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
        for _ in range(600):
            w.step()
            w.clk.t += 30
            if moved:
                break
        self.assertEqual(moved, [("192.0.2.10", "192.0.2.77")])
        self.assertEqual(w.entry["ip"], "192.0.2.77")
        w.clk.t += 100
        w.step()
        self.assertEqual(w.tv, new)

    def test_the_network_is_not_searched_in_the_first_ten_minutes(self):
        looks = []
        w = watcher(WakeTv("google"), connect=lambda e: (_ for _ in ()).throw(TvError("no", "lost")),
                    locate=lambda e: looks.append(w.clk.t) or None)
        while w.clk.t < 590:
            w.step()
            w.clk.t += 5
        self.assertEqual(looks, [])

    def test_the_search_for_a_moved_tv_is_at_most_once_an_hour(self):
        looks = []
        w = watcher(WakeTv("google"), connect=lambda e: (_ for _ in ()).throw(TvError("no", "lost")),
                    locate=lambda e: looks.append(w.clk.t) or None)
        while w.clk.t < 3 * 3600:
            w.step()
            w.clk.t += 5
        self.assertTrue(1 <= len(looks) <= 4, looks)
        self.assertTrue(all(b - a >= wakewatch.RELOCATE_EVERY_S for a, b in zip(looks, looks[1:])), looks)
        self.assertGreaterEqual(looks[0], wakewatch.RELOCATE_FIRST_S)

    def test_a_tv_that_turns_the_key_down_is_asked_once_not_every_half_minute(self):
        for code in ("not_allowed", "not_paired"):
            tries = []

            def connect(e):
                tries.append(w.clk.t)
                raise TvError("no", code, refused=True)
            looks = []
            w = watcher(WakeTv("google"), connect=connect, locate=lambda e: looks.append(1))
            while w.clk.t < 3600 * 12:
                w.step()
                w.clk.t += 5
            self.assertEqual(len(tries), 1, code)
            self.assertEqual(w.state, "rejected")
            self.assertEqual(looks, [])               # the TV answered, so it is not searched for
            self.assertIn("press Find the TV", w.last_words)
            self.assertEqual(w.snapshot()["link"], "rejected")
            while w.clk.t < 3600 * 25:
                w.step()
                w.clk.t += 5
            self.assertEqual(len(tries), 2, code)       # a day later, once more

    def test_pressing_connect_in_setup_asks_the_tv_again_at_once(self):
        tries = []
        ok = {"on": False}
        tv = WakeTv("google")

        def connect(e):
            tries.append(w.clk.t)
            if ok["on"]:
                return tv
            raise TvError("no", "not_allowed", refused=True)
        w = watcher(tv, connect=connect)
        w.step()
        self.assertEqual(w.state, "rejected")
        ok["on"] = True
        w.clk.t += 60
        w.step()
        self.assertEqual(len(tries), 1)
        w.retry()
        w.step()
        self.assertEqual(len(tries), 2)
        self.assertEqual(w.state, "watching")

    def test_an_unreachable_tv_backs_off_to_a_minute_at_most(self):
        tries = []

        def connect(e):
            tries.append(w.clk.t)
            raise TvError("no", "lost")
        w = watcher(WakeTv("google"), connect=connect)
        while w.clk.t < 1800:
            w.step()
            w.clk.t += 1
        gaps = [b - a for a, b in zip(tries, tries[1:])]
        self.assertEqual(max(gaps), wakewatch.RETRY_MAX)
        self.assertEqual(wakewatch.RETRY_MAX, 60)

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

    def test_the_menu_tells_the_real_state_of_each_link(self):
        rows = [{"name": "A", "state": "watching"}, {"name": "B", "state": "reconnecting"}, {"name": "C", "state": "rejected"},
                {"name": "D", "state": "asleep"}]
        items = menu.build({"running": True, "tvs": [], "wake": rows, "awake": {"needed": True, "allow_sleep": False}})
        labels = menu.labels(items)
        self.assertIn("A: opens Couch TV when it switches on", labels)
        self.assertIn("B: waiting for the TV to answer", labels)
        self.assertIn("C: open Couch TV Setup and press Find the TV", labels)
        self.assertNotIn("B: opens Couch TV when it switches on", labels)
        self.assertNotIn("C: opens Couch TV when it switches on", labels)
        for label in labels:
            self.assertNotRegex(label or "", r"[–—]")
            self.assertLessEqual(len((label or "").split()) - 1, 14)

    def test_the_menu_says_which_tv_opens_by_itself(self):
        items = menu.build({"running": True, "tvs": [], "wake": [{"name": "Lounge"}], "awake": {"needed": True, "allow_sleep": False}})
        self.assertIn("Lounge: opens Couch TV when it switches on", menu.labels(items))
        for label in menu.labels(items):
            self.assertNotRegex(label or "", r"[–—]")


if __name__ == "__main__":
    unittest.main()
