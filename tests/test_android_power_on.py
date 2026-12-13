"""open_on_power_on for a Google TV or Android TV in the bridge: Couch TV opens when the TV is switched on, only when the front is
positively the TV's own home twice in a row, never over an input or an app, and only after a restart has finished."""
import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "bridge"))
import tv  # noqa: E402

CFG = {"id": "lounge", "name": "Lounge", "ip": "192.0.2.10"}
HOME = "com.google.android.apps.tv.launcherx"


class Fake(tv.TV):
    """The TV class with ADB replaced by a script: `fronts` is what each look at the screen says, in order (the last repeats)."""

    def __init__(self, cfg, fronts=(), boot=("1",), packages=(tv.HOME_PKG,), start_out="Starting: Intent { cmp=app.couchtv.launcher/.MainActivity }",
                 link=True, switch=""):
        super().__init__(cfg)
        self.fronts, self.boots, self.pkgs, self.start_out = list(fronts), list(boot), set(packages), start_out
        self.sent = []
        self.link = link
        self.adb_ok = link
        self.switch = switch
        self.connects = 0
        self.connected = True
        self.POWER_POLL_S = 0
        self.POWER_CONNECT_DELAY_S = 0

    _on = None

    @property
    def is_on(self):
        return self._on if self.connected else None

    async def adb_connect(self):
        self.connects += 1
        self.adb_ok = self.link
        return self.link

    async def adb_ready(self):
        return self.adb_ok or await self.adb_connect()

    async def installed_packages(self):
        return self.pkgs

    async def adb(self, *args, timeout=15, binary=False):
        cmd = " ".join(args)
        self.sent.append(cmd)
        if "couchtv_open_on_switch_on" in cmd:
            return self.switch + "\n"
        if "mCurrentFocus" in cmd:
            f = self.fronts.pop(0) if len(self.fronts) > 1 else (self.fronts[0] if self.fronts else "")
            if f == tv.OURS[0] or f == tv.OURS[1]:
                self._opened = True
            return f"  mCurrentFocus=Window{{abc u0 {f}/.Main}}" if f else "  mCurrentFocus=null"
        if "mResumedActivity" in cmd:
            return ""
        if "sys.boot_completed" in cmd:
            return (self.boots.pop(0) if len(self.boots) > 1 else self.boots[0]) + "\n"
        if cmd.endswith("android.intent.category.HOME"):
            return f"priority=0 preferredOrder=0\n{HOME}/.MainActivity\n"
        if cmd.startswith("shell am start"):
            if self.start_out.startswith("Starting"):
                self.fronts = [tv.HOME_PKG]
            return self.start_out
        return ""

    def opened(self):
        return any(c.startswith("shell am start") for c in self.sent)


def run(coro):
    return asyncio.run(coro)


class Off(unittest.TestCase):
    def test_off_unless_set(self):
        self.assertFalse(tv.TV(CFG).open_on_power_on)
        self.assertFalse(tv.TV(dict(CFG, open_on_power_on="yes")).open_on_power_on)
        self.assertTrue(tv.TV(dict(CFG, open_on_power_on=True)).open_on_power_on)


class Rule(unittest.TestCase):
    def go(self, fronts, **kw):
        t = Fake(dict(CFG, open_on_power_on=True), fronts=fronts, **kw)
        run(t._open_on_wake())
        return t

    def test_opens_when_home_settles_twice(self):
        t = self.go([HOME, HOME])
        self.assertTrue(t.opened())
        self.assertIn("--ez couchtv_own_open true", " ".join(t.sent))
        self.assertIn("app.couchtv.launcher/.MainActivity", " ".join(t.sent))

    def test_once_is_not_enough(self):
        t = self.go([HOME, "com.netflix.ninja"])
        self.assertFalse(t.opened())

    def test_never_over_an_input(self):
        t = self.go(["com.mediatek.tvinput", "com.mediatek.tvinput"])
        self.assertFalse(t.opened())

    def test_never_over_an_app(self):
        t = self.go(["com.netflix.ninja", "com.netflix.ninja"])
        self.assertFalse(t.opened())

    def test_never_over_hdmi(self):
        t = self.go(["com.google.android.tvtuner", "com.google.android.tvtuner"])
        self.assertFalse(t.opened())

    def test_empty_front_is_still_changing(self):
        t = self.go(["", "", "", ""])
        self.assertFalse(t.opened())

    def test_fallback_home_is_still_changing_then_home_opens(self):
        t = self.go(["com.android.settings", "com.android.settings", HOME, HOME])
        self.assertTrue(t.opened())
        t2 = self.go(["com.android.settings"])
        self.assertFalse(t2.opened())

    def test_couch_tv_already_in_front_is_left(self):
        t = self.go([tv.HOME_PKG])
        self.assertFalse(t.opened())

    def test_waits_for_boot_complete(self):
        t = self.go([HOME, HOME], boot=["", "0", "1"])
        self.assertEqual(sum("sys.boot_completed" in c for c in t.sent), 3)
        self.assertTrue(t.opened())
        # the front is not read until the boot is done
        first_front = next(i for i, c in enumerate(t.sent) if "mCurrentFocus" in c)
        last_boot = max(i for i, c in enumerate(t.sent) if "sys.boot_completed" in c)
        self.assertLess(last_boot, first_front)

    def test_never_finished_boot_opens_nothing(self):
        t = self.go([HOME, HOME], boot=["0"])
        self.assertFalse(t.opened())

    def test_no_link_opens_nothing_and_connects_once_per_wake(self):
        t = self.go([HOME, HOME], link=False)
        self.assertFalse(t.opened())
        self.assertEqual(t.connects, 1)
        run(t._open_on_wake())            # the next wake tries once more (the port is often shut right after a wake)
        self.assertEqual(t.connects, 2)

    def test_a_refused_key_is_not_asked_again(self):
        t = Fake(dict(CFG, open_on_power_on=True), fronts=[HOME, HOME], link=False)
        t._adb_auth_refused_at = tv.time.monotonic()
        t.POWER_ADB_POLLS = 3
        run(t._open_on_wake())
        self.assertEqual(t.connects, 0)

    def test_a_first_refusal_then_the_link_comes_up_still_opens(self):
        t = Fake(dict(CFG, open_on_power_on=True), fronts=[HOME, HOME], link=False)
        orig = t.adb_connect

        async def connect():
            await orig()
            t.adb_ok = True          # the TV opened its port a moment later
            return False
        t.adb_connect = connect
        run(t._open_on_wake())
        self.assertTrue(t.opened())

    def test_known_down_link_is_not_connected_to(self):
        t = Fake(dict(CFG, open_on_power_on=True), fronts=[HOME, HOME], link=False)
        t._adb_lost_at = tv.time.monotonic()
        t.POWER_ADB_POLLS = 3
        run(t._open_on_wake())
        self.assertEqual(t.connects, 0)
        self.assertFalse(t.opened())

    def test_the_tvs_own_switch_off_means_nothing_opens(self):
        self.assertFalse(self.go([HOME, HOME], switch="0").opened())
        self.assertTrue(self.go([HOME, HOME], switch="1").opened())
        self.assertTrue(self.go([HOME, HOME], switch="null").opened())   # missing counts as on

    def test_the_switch_is_read_after_boot_not_before(self):
        t = self.go([HOME, HOME], boot=["0", "1"])
        sw = next(i for i, c in enumerate(t.sent) if "couchtv_open_on_switch_on" in c)
        last_boot = max(i for i, c in enumerate(t.sent) if "sys.boot_completed" in c)
        self.assertGreater(sw, last_boot)

    def test_an_adb_error_reading_the_switch_skips_the_wake(self):
        t = Fake(dict(CFG, open_on_power_on=True), fronts=[HOME, HOME])
        orig = t.adb

        async def adb(*a, **k):
            if "couchtv_open_on_switch_on" in " ".join(a):
                raise RuntimeError("adb: dropped")
            return await orig(*a, **k)
        t.adb = adb
        run(t._open_on_wake())
        self.assertFalse(t.opened())

    def test_the_front_is_read_again_right_before_the_start(self):
        t = Fake(dict(CFG, open_on_power_on=True), fronts=[HOME, HOME, "com.netflix.ninja", "com.netflix.ninja"])
        run(t._open_on_wake())
        self.assertFalse(t.opened())         # it moved to an app after the home settled: never opened over it

    def test_after_a_lost_link_waits_four_minutes_and_looks_for_two(self):
        t = Fake(dict(CFG, open_on_power_on=True), fronts=[HOME, HOME], boot=["0"])
        t._wake_after_loss = True
        run(t._open_on_wake())
        self.assertEqual(sum("sys.boot_completed" in c for c in t.sent), 120)
        t2 = Fake(dict(CFG, open_on_power_on=True), fronts=[HOME, HOME], boot=["0"])
        run(t2._open_on_wake())
        self.assertEqual(sum("sys.boot_completed" in c for c in t2.sent), 40)

    def test_slow_boot_after_loss_still_opens(self):
        t = Fake(dict(CFG, open_on_power_on=True), fronts=["com.android.settings"] * 50 + [HOME, HOME], boot=["0"] * 90 + ["1"])
        t._wake_after_loss = True
        run(t._open_on_wake())
        self.assertTrue(t.opened())

    def test_falls_back_to_the_phone_remote_app(self):
        t = self.go([HOME, HOME], packages=(tv.ONTV_PKG,))
        self.assertIn("dev.couchtv.ontv/.SetupActivity", " ".join(t.sent))

    def test_nothing_to_open_when_neither_app_is_installed(self):
        t = self.go([HOME, HOME], packages=())
        self.assertFalse(t.opened())

    def test_a_start_the_tv_refused_is_not_counted(self):
        t = self.go([HOME, HOME], start_out="Error: Activity class does not exist")
        self.assertTrue(t.opened())          # it tried
        self.assertTrue(any("left alone" in w or "did not settle" in w for _, w in t.power_hook_log))


class Wake(unittest.TestCase):
    def setUp(self):
        self.t = Fake(dict(CFG, open_on_power_on=True), fronts=[HOME])
        self.starts = 0
        self.t._start_power_task = lambda: setattr(self, "starts", self.starts + 1)

    def power(self, on, connected=True):
        self.t.connected = connected
        self.t._on = on
        self.t._note_power()

    def test_bridge_starting_with_tv_on_is_not_a_wake(self):
        self.power(True)
        self.power(True)
        self.assertEqual(self.starts, 0)

    def test_standby_then_on_is_a_wake(self):
        self.power(True)
        self.power(False)
        self.power(True)
        self.assertEqual(self.starts, 1)
        self.power(True)
        self.assertEqual(self.starts, 1)

    def test_link_lost_for_a_while_and_back_is_a_wake(self):
        self.t.POWER_LOSS_MIN_S = 0
        self.power(True)
        self.power(True, connected=False)
        self.power(True)
        self.assertEqual(self.starts, 1)
        self.assertTrue(self.t._wake_after_loss)

    def test_a_short_link_blip_is_not_a_wake(self):
        self.power(True)
        self.power(True, connected=False)
        self.power(True)
        self.assertEqual(self.starts, 0)

    def test_off_setting_does_nothing(self):
        t = Fake(CFG)
        t._start_power_task = lambda: self.fail("must not start")
        t._changed()


if __name__ == "__main__":
    unittest.main()
