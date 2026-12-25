"""Tests for Guest Mode (bridge/guest.py, GET/POST /api/guest-mode)."""
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bridge"))
import config  # noqa: E402
import guest  # noqa: E402
import server  # noqa: E402


class GuestModeRules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = guest.GUEST_FILE
        guest.GUEST_FILE = os.path.join(self.tmp.name, "guest.json")

    def tearDown(self):
        guest.GUEST_FILE = self.orig
        self.tmp.cleanup()

    def test_toggle_and_apps(self):
        self.assertFalse(guest.state()["enabled"])
        st = guest.set_state(enabled=True, guest_apps=["netflix", "com.google.android.youtube.tv", "com.android.tv.settings"])
        self.assertTrue(st["enabled"])
        self.assertIn("com.google.android.youtube.tv", st["apps"])
        self.assertNotIn("com.android.tv.settings", st["apps"])
        st2 = guest.set_state(enabled=False)
        self.assertFalse(st2["enabled"])
        self.assertEqual(st2["apps"], st["apps"])

    def test_invalid_payloads(self):
        with self.assertRaises(ValueError):
            guest.set_state(enabled="yes")
        with self.assertRaises(ValueError):
            guest.set_state(guest_apps="netflix")


class GuestModeHttp(AioHTTPTestCase):
    async def get_application(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = guest.GUEST_FILE
        guest.GUEST_FILE = os.path.join(self.tmp.name, "guest.json")
        app = web.Application(middlewares=[server.middleware])
        app.router.add_get("/api/guest-mode", server.h_guest_mode_get)
        app.router.add_post("/api/guest-mode", server.h_guest_mode_set)
        return app

    async def tearDownAsync(self):
        guest.GUEST_FILE = self.orig
        self.tmp.cleanup()
        await super().tearDownAsync()

    async def test_guest_endpoints(self):
        with patch.object(config, "PAIRING_KEY", ""):
            j = await (await self.client.get("/api/guest-mode")).json()
            self.assertIn("enabled", j, f"unexpected response: {j}")
            self.assertFalse(j["enabled"])
            r = await self.client.post("/api/guest-mode", json={"enabled": True, "apps": ["youtube"]})
            self.assertEqual(r.status, 200)
            j = await r.json()
            self.assertTrue(j["enabled"])
            r = await self.client.post("/api/guest-mode", json={"enabled": "nope"})
            self.assertEqual(r.status, 400)


if __name__ == "__main__":
    unittest.main()
