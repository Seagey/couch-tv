"""Samsungs that leave PowerState out of /api/v2/ (bridge/samsung.py _read_device, and the switch on
hook's grace period in bridge/samsung_frame.py).

A 2018 UN75NU8000 (Tizen 4.0), December 2026: after being switched off it kept answering on 8001 for
up to about 2 minutes, so the bridge said "power: on" all that time. Its UPnP port 9197 closed with
the screen and opened with the picture. About 30 s after switch off it also opened 9197 for a while
by itself, and the hook took that for a switch on and opened couch-tv, which woke the screen.

Run: python3 -m unittest tests/test_samsung_no_powerstate.py
"""
import asyncio
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "bridge"))
import config  # noqa: E402
import samsung  # noqa: E402
import samsung_frame  # noqa: E402


def make(port_answers, frame=False, power_state=None, cls=samsung.SamsungTV):
    """A TV whose 8001 always answers; port_answers are 9197 per read (None: 8001 gone too)."""
    with patch.object(config, "DATA", tempfile.mkdtemp()):
        tv = cls({"id": "lounge", "name": "Lounge", "ip": "192.0.2.5"})
    answers = list(port_answers)
    state = {"now": None, "connects": 0}

    async def get_json(path, timeout=3):
        state["now"] = answers.pop(0)
        if state["now"] is None:
            raise OSError("no answer")
        dev = {"FrameTVSupport": "true" if frame else "false"}
        if power_state:
            dev["PowerState"] = power_state
        return {"device": dev}

    async def port_open():
        state["connects"] += 1
        return state["now"]
    tv._get_json = get_json
    tv._screen_port_open = port_open
    tv.connects = lambda: state["connects"]
    return tv


def powers(tv, n):
    async def run():
        out = []
        for _ in range(n):
            await tv._read_device()
            out.append(tv.power)
        return out
    return asyncio.run(run())


class NoPowerStateTests(unittest.TestCase):
    def test_closed_screen_port_means_standby_after_two_misses(self):
        tv = make([True, True, False, False, False, True])
        self.assertEqual(powers(tv, 6), ["on", "on", "on", "standby", "standby", "on"])

    def test_one_missed_connect_while_watching_stays_on(self):
        # an HDMI input on screen: one slow connect must not look like a switch on
        tv = make([True, False, True, True])
        self.assertEqual(powers(tv, 4), ["on", "on", "on", "on"])

    def test_back_on_the_network_before_the_picture_is_standby(self):
        # the boot: 8001 answers before 9197; the hook waits for the picture
        tv = make([True, None, False, False, True])
        self.assertEqual(powers(tv, 5), ["on", None, "standby", "standby", "on"])

    def test_a_tv_whose_screen_port_never_opened_is_on_when_it_answers(self):
        tv = make([False, False, False])
        self.assertEqual(powers(tv, 3), ["on", "on", "on"])

    def test_the_class_the_bridge_runs_uses_it_too(self):
        # server.py makes samsung_frame.SamsungTV for every Samsung; it had its own reading before
        tv = make([True, False, False, True], cls=samsung_frame.SamsungTV)
        with patch.object(config, "DATA", tempfile.mkdtemp()):
            self.assertEqual(powers(tv, 4), ["on", "on", "standby", "on"])

    def test_power_state_from_the_tv_wins(self):
        tv = make([False, False], power_state="on")
        self.assertEqual(powers(tv, 2), ["on", "on"])
        self.assertEqual(tv.connects(), 0)

    def test_a_frame_without_power_state_never_connects_to_the_screen_port(self):
        for cls in (samsung.SamsungTV, samsung_frame.SamsungTV):
            tv = make([False, False, False], frame=True, cls=cls)
            with patch.object(config, "DATA", tempfile.mkdtemp()):
                self.assertEqual(powers(tv, 3), ["on", "on", "on"])
            self.assertEqual(tv.connects(), 0, cls.__module__)


class AfterSwitchOffTests(unittest.TestCase):
    """11 Dec 2026: about 30 s after switch off the UN75NU8000 came back with 9197 open, the hook
    opened couch-tv, and that switched the screen back on."""

    def hook_result(self, seconds_since_off, port_seen=True):
        tv = make([True], cls=samsung_frame.SamsungTV)
        tv.open_on_power_on = True
        tv._screen_port_seen = port_seen
        tv._went_off_at = samsung_frame.time.monotonic() - seconds_since_off
        notes, opened = [], []
        tv._note = notes.append

        async def settled():
            return True

        async def front():
            return None

        async def open_couch():
            opened.append(True)
        tv._settled_on, tv._front, tv._open_couch = settled, front, open_couch
        asyncio.run(tv._hook())
        return notes, opened

    def test_coming_back_just_after_switch_off_opens_nothing(self):
        notes, opened = self.hook_result(40)
        self.assertEqual(opened, [])
        self.assertIn("switched off", notes[0])

    def test_a_switch_on_later_still_opens_couch_tv(self):
        _, opened = self.hook_result(600)
        self.assertEqual(opened, [True])

    def test_a_tv_with_power_state_has_no_grace_period(self):
        # the screen port is only read without PowerState, so it is never "seen" on those TVs
        _, opened = self.hook_result(40, port_seen=False)
        self.assertEqual(opened, [True])

    def test_going_off_is_remembered(self):
        tv = make([True, None])
        powers(tv, 2)
        self.assertIsNotNone(tv._went_off_at)


if __name__ == "__main__":
    unittest.main()
