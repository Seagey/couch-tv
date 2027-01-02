"""LG power-on from the phone: a stale connection ends in Wake-on-LAN, a power-on from the phone
opens couch-tv even inside the quiet time, and a second "off" just after the TV went off turns it on."""
import asyncio
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "bridge"))
import lg
import server

CFG = {"id": "test", "name": "Test", "kind": "lg", "ip": "192.0.2.1", "mac": "",
       "wake_on_lan": True, "extend_devmode": False}


def make_tv():
    t = lg.LGTV(dict(CFG))
    t.devmode_file = str(Path(tempfile.mkdtemp()) / "devmode.json")
    return t


class TurnOn(unittest.TestCase):
    def test_stale_connection_ends_in_wake_on_lan(self):
        t = make_tv()
        tried, woke = [], []

        async def request(uri, payload=None, timeout=6, pairing_wait=30):
            tried.append(uri)
            raise ConnectionResetError("Cannot write to closing transport")

        async def wake():
            woke.append(True)

        t._request, t.wake = request, wake
        asyncio.run(t._turn_on())
        self.assertEqual(tried, ["system/turnOn", "com.webos.service.tvpower/power/turnOnScreen"])
        self.assertEqual(woke, [True])

    def test_turn_on_that_takes_stops_there(self):
        t = make_tv()
        woke = []

        async def request(uri, payload=None, timeout=6, pairing_wait=30):
            return {}

        async def wake():
            woke.append(True)

        t._request, t.wake = request, wake
        asyncio.run(t._turn_on())
        self.assertEqual(woke, [])


class Hook(unittest.TestCase):
    def run_hook(self, t):
        launched = []

        async def read_visible():
            return "com.webos.app.home"

        async def launch(app_id, content_id=None, quiet=True):
            launched.append(app_id)

        t._read_visible, t._launch = read_visible, launch
        real_sleep = asyncio.sleep
        with patch("asyncio.sleep", new=lambda *_: real_sleep(0)):
            asyncio.run(t._hook())
        return launched

    def test_quiet_time_leaves_the_tv_alone(self):
        t = make_tv()
        t.quiet_until = time.monotonic() + 20   # Home was pressed just before it went off
        self.assertEqual(self.run_hook(t), [])

    def test_power_on_from_the_phone_opens_couch_tv_inside_the_quiet_time(self):
        t = make_tv()
        t.quiet_until = time.monotonic() + 20
        t.home_on_wake_until = time.monotonic() + 90
        self.assertEqual(self.run_hook(t), [t.app_id])
        self.assertEqual(t.home_on_wake_until, 0.0)

    def test_home_helper_starts_at_every_power_on_even_in_the_quiet_time(self):
        t = lg.LGTV(dict(CFG, home_helper=True))
        t.devmode_file = make_tv().devmode_file
        t.quiet_until = time.monotonic() + 20
        self.assertEqual(self.run_hook(t), ["app.couchtv.helper"])

    def test_no_home_helper_by_default(self):
        self.assertEqual(self.run_hook(make_tv()), ["app.couchtv.home"])

    def test_power_key_while_off_marks_a_wake(self):
        t = make_tv()

        async def launch(*a, **k):
            pass

        async def button(name):
            pass

        t._launch, t._button, t._turn_on = launch, button, (lambda: asyncio.sleep(0))
        asyncio.run(t.key("power"))
        self.assertGreater(t.home_on_wake_until, time.monotonic())


class SecondOff(unittest.TestCase):
    def test_off_again_right_after_off_turns_on(self):
        class FakeLG:
            connected = True
            is_on = False
            home_on_wake_until = 0.0

            async def _read_power(self):
                pass

        fake = FakeLG()
        asked = []

        async def power_on():
            asked.append("on")

        class Req:
            remote = "127.0.0.1"

            async def json(self):
                return {"state": "off"}

        # another test file in the same run may have left _current on a TV it made and took away:
        # point it at a TV this server has, and put it back afterwards
        tv_id = server._current.get() if server._current.get() in server.TVS else next(iter(server.TVS))
        token = server._current.set(tv_id)
        self.addCleanup(server._current.reset, token)
        with patch.object(server, "tv", fake), patch.object(server, "power_on", power_on), \
                patch.object(server, "body", lambda r: r.json()), \
                patch.object(server, "record_action", lambda *a, **k: None), \
                patch.object(server, "push_now", lambda *a, **k: None), \
                patch.object(server, "_home_after_wake", lambda t: asyncio.sleep(0)), \
                patch.dict(server.power_off_at, {tv_id: time.monotonic() - 5}):
            asyncio.run(server.h_power(Req()))
        self.assertEqual(asked, ["on"])


class StandbyPowerOn(unittest.IsolatedAsyncioTestCase):
    async def test_webos26_standby_connection_drop_then_register_triggers_hook(self):
        t = make_tv()
        t.key_file = str(Path(tempfile.mkdtemp()) / "key.txt")
        Path(t.key_file).write_text("client-key-123")

        hook_called = []

        async def fake_hook():
            hook_called.append(True)

        async def fake_port_open():
            return True   # TV stays on network in standby

        t._hook = fake_hook
        t.port_open = fake_port_open

        # Phase 1: in standby, SSAP drops / connection closes immediately
        state = {"on": False}

        async def fake_remote(pairing_wait=120):
            if not state["on"]:
                t._ws = None
                raise lg.TVUnavailable("connection refused in standby")
            t._ws = type("FakeWS", (), {"closed": False})()

        async def fake_read_power():
            t.power = "Active"

        async def fake_read_visible():
            return "com.webos.app.home"

        async def fake_refresh_installed():
            pass

        async def fake_read_volume():
            pass

        t._remote = fake_remote
        t._read_power = fake_read_power
        t._read_visible = fake_read_visible
        t.refresh_installed = fake_refresh_installed
        t._read_volume = fake_read_volume

        real_sleep = asyncio.sleep
        with patch("asyncio.sleep", new=lambda *_: real_sleep(0.01)), \
                patch.object(t, "_wait_app_change", new=lambda *a, **kw: real_sleep(0.01)), \
                patch.object(t, "_resolve", new=lambda: real_sleep(0)):
            watch_task = asyncio.create_task(t._watch())
            await real_sleep(0.05)
            self.assertEqual(hook_called, [])
            self.assertFalse(t.registered)

            # Phase 2: TV wakes up and accepts registration
            state["on"] = True
            await real_sleep(0.05)

            watch_task.cancel()
            try:
                await watch_task
            except asyncio.CancelledError:
                pass

        self.assertEqual(hook_called, [True])

    async def test_webos26_on_then_standby_then_on_triggers_hook(self):
        t = make_tv()
        t.key_file = str(Path(tempfile.mkdtemp()) / "key.txt")
        Path(t.key_file).write_text("client-key-123")

        hook_called = []

        async def fake_hook():
            hook_called.append(True)

        async def fake_port_open():
            return True

        t._hook = fake_hook
        t.port_open = fake_port_open

        state = {"on": True}

        async def fake_remote(pairing_wait=120):
            if not state["on"]:
                t._ws = None
                raise lg.TVUnavailable("connection refused in standby")
            t._ws = type("FakeWS", (), {"closed": False})()

        async def fake_read_power():
            t.power = "Active" if state["on"] else None

        async def fake_read_visible():
            return "com.webos.app.home"

        async def fake_refresh_installed():
            pass

        async def fake_read_volume():
            pass

        t._remote = fake_remote
        t._read_power = fake_read_power
        t._read_visible = fake_read_visible
        t.refresh_installed = fake_refresh_installed
        t._read_volume = fake_read_volume

        real_sleep = asyncio.sleep
        with patch("asyncio.sleep", new=lambda *_: real_sleep(0.01)), \
                patch.object(t, "_wait_app_change", new=lambda *a, **kw: real_sleep(0.01)), \
                patch.object(t, "_resolve", new=lambda: real_sleep(0)):
            watch_task = asyncio.create_task(t._watch())
            # Start on: hook does not run initially because was_on is not False yet
            await real_sleep(0.05)
            self.assertTrue(t.registered)
            self.assertEqual(hook_called, [])

            # TV enters standby: SSAP drops
            state["on"] = False
            t._ws = None
            await real_sleep(0.05)
            self.assertEqual(hook_called, [])

            # TV turns back on: SSAP reconnects, hook must fire!
            state["on"] = True
            await real_sleep(0.05)

            watch_task.cancel()
            try:
                await watch_task
            except asyncio.CancelledError:
                pass

        self.assertEqual(hook_called, [True])


class ConnectionDrop(unittest.TestCase):
    """Each script lists what the TV answers on each look: the app on screen, STANDBY when it says
    it is off, or GONE when it does not answer at all."""
    HDMI, HOME, STANDBY, GONE = "com.webos.app.hdmi1", "com.webos.app.home", "standby", "gone"

    def run_watch(self, tv, script):
        answers, now, launched = iter(script), {"answer": None}, []

        async def port_open():
            now["answer"] = next(answers, None)
            if now["answer"] is None:
                raise asyncio.CancelledError
            return now["answer"] != self.GONE

        async def remote(pairing_wait=30):
            tv._ws = type("FakeWS", (), {"closed": False, "close": lambda ws: real_sleep(0)})()

        async def read_power():
            tv.power = "Active Standby" if now["answer"] == self.STANDBY else "Active"

        async def read_visible():
            return now["answer"] or script[-1]

        async def launch(app_id, content_id=None, params=None, quiet=True):
            launched.append(app_id)

        async def watch_then_finish_the_hook():
            with self.assertRaises(asyncio.CancelledError):
                await tv._watch()
            await asyncio.gather(*(asyncio.all_tasks() - {asyncio.current_task()}))

        real_sleep = asyncio.sleep
        tv.port_open, tv._remote, tv._key = port_open, remote, lambda: "client-key"
        tv._read_power, tv._read_visible, tv._launch = read_power, read_visible, launch
        tv._resolve = tv.refresh_installed = tv._read_volume = lambda: real_sleep(0)
        tv._wait_app_change = lambda *a, **k: real_sleep(0)
        with patch("asyncio.sleep", new=lambda *_: real_sleep(0)):
            asyncio.run(watch_then_finish_the_hook())
        return launched

    def test_short_drop_on_an_input_leaves_the_input_alone(self):
        launched = self.run_watch(make_tv(), [self.HDMI, self.GONE, self.HDMI])
        self.assertEqual(launched, [])

    def test_long_drop_on_an_input_opens_couch_tv(self):
        with patch.object(lg, "DROP_SECONDS", 0):
            launched = self.run_watch(make_tv(), [self.HDMI, self.GONE, self.HDMI])
        self.assertEqual(launched, ["app.couchtv.home"])

    def test_standby_on_an_input_opens_couch_tv(self):
        launched = self.run_watch(make_tv(), [self.HDMI, self.STANDBY, self.HDMI])
        self.assertEqual(launched, ["app.couchtv.home"])

    def test_short_drop_that_comes_back_in_lg_home_opens_couch_tv(self):
        launched = self.run_watch(make_tv(), [self.HDMI, self.GONE, self.HOME])
        self.assertEqual(launched, ["app.couchtv.home"])

    def test_short_drop_that_comes_back_on_another_input_opens_couch_tv(self):
        launched = self.run_watch(make_tv(), [self.HDMI, self.GONE, "com.webos.app.hdmi2"])
        self.assertEqual(launched, ["app.couchtv.home"])

    def test_short_drop_in_lg_home_opens_couch_tv(self):
        launched = self.run_watch(make_tv(), [self.HOME, self.GONE, self.HOME])
        self.assertEqual(launched, ["app.couchtv.home"])

    def test_standby_soon_after_a_short_drop_opens_couch_tv(self):
        script = [self.HDMI, self.GONE, self.STANDBY, self.HDMI]
        self.assertEqual(self.run_watch(make_tv(), script), ["app.couchtv.home"])

    def test_power_on_from_the_phone_after_a_short_drop_opens_couch_tv(self):
        tv = make_tv()
        tv.home_on_wake_until = time.monotonic() + 90
        launched = self.run_watch(tv, [self.HDMI, self.GONE, self.HDMI])
        self.assertEqual(launched, ["app.couchtv.home"])


if __name__ == "__main__":
    unittest.main()
