"""The Samsung Home button watch (bridge/samsung.py left_app, "home_button": true in config.json).

The couch-tv app tells the bridge when it goes to the background. The bridge puts it back only when
nothing else is on screen, and never for a key it sent itself from the phone.

Run: python3 -m unittest tests/test_samsung_home_button.py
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


def make(home_button=True, front=None, on=True):
    with patch.object(config, "DATA", tempfile.mkdtemp()):
        tv = samsung.SamsungTV({"id": "lounge", "name": "Lounge", "ip": "192.0.2.5",
                                "home_button": home_button})
    tv.connected, tv.power = on, "on" if on else "standby"
    opened = []

    async def _front():
        return front

    async def _open_couch(why="TV came on"):
        opened.append(why)
    tv._front, tv._open_couch = _front, _open_couch

    async def nosleep(_):
        return None
    tv.opened = opened
    return tv, nosleep


def run(tv, nosleep):
    with patch.object(samsung.asyncio, "sleep", nosleep):
        return asyncio.run(tv.left_app())


class HomeButtonTests(unittest.TestCase):
    def test_reopens_when_nothing_else_is_on_screen(self):
        tv, ns = make()
        self.assertEqual(run(tv, ns), "reopened")
        self.assertEqual(tv.opened, ["Home pressed"])

    def test_off_by_default(self):
        tv, ns = make(home_button=False)
        self.assertEqual(run(tv, ns), "off")
        self.assertEqual(tv.opened, [])

    def test_leaves_another_app_alone(self):
        tv, ns = make(front="3201907018807")
        self.assertEqual(run(tv, ns), "app")
        self.assertEqual(tv.opened, [])

    def test_does_nothing_when_tv_is_off(self):
        tv, ns = make(on=False)
        self.assertEqual(run(tv, ns), "off")
        self.assertEqual(tv.opened, [])

    def test_phone_key_that_leaves_is_respected(self):
        tv, ns = make()
        async def send(*a, **k): return None
        tv._key = send
        with patch.object(samsung.asyncio, "sleep", ns):
            asyncio.run(tv.key("source"))
        self.assertEqual(run(tv, ns), "phone")
        self.assertEqual(tv.opened, [])

    def test_repeat_within_five_seconds_is_ignored(self):
        tv, ns = make()
        run(tv, ns)
        self.assertEqual(run(tv, ns), "again")
        self.assertEqual(tv.opened, ["Home pressed"])


if __name__ == "__main__":
    unittest.main()
