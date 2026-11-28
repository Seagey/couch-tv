"""POST /api/tap will not press a button that resets, erases or removes something on the TV, and
still presses ordinary ones."""
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ["COUCH_DATA"] = tempfile.mkdtemp(prefix="couchtv-tap-")
sys.path.insert(0, str(Path(__file__).parents[1] / "bridge"))
import agentic  # noqa: E402


class ApiError(Exception):
    def __init__(self, status, message, key=None, vars=None):
        super().__init__(message)
        self.status, self.key = status, key


def tap(label):
    taps = []

    async def adb(*args, **kw):
        taps.append(args)
        return ""

    async def body(request):
        return {"label": label}

    async def items():
        return [{"label": label, "x": 10, "y": 20, "clickable": True, "focused": False}]

    s = SimpleNamespace(body=body, tv=SimpleNamespace(adb=adb), ApiError=ApiError,
                        ok=lambda **kw: {"ok": True, **kw}, record_action=lambda *a, **k: None)
    async def no_wait(*_):
        pass

    with patch.object(agentic, "S", s), patch.object(agentic, "ui_items", items), \
            patch.object(agentic.asyncio, "sleep", no_wait):
        try:
            return asyncio.run(agentic.h_tap(None)), taps
        except ApiError as e:
            return e, taps


class TapGuard(unittest.TestCase):
    def test_harmful_buttons_are_not_pressed(self):
        for label in ("Factory reset", "Factory data reset", "Reset", "Erase everything", "Clear data",
                      "Clear storage", "Uninstall", "Disable", "Developer options", "Delete account",
                      "Format as device storage"):
            got, taps = tap(label)
            self.assertIsInstance(got, ApiError, label)
            self.assertEqual((got.status, got.key), (403, "err_not_pressing_harmful"), label)
            self.assertEqual(taps, [], label)

    def test_ordinary_buttons_are_pressed(self):
        for label in ("Restart", "Resume", "Play", "Bluetooth", "Delete", "Network & Internet"):
            got, taps = tap(label)
            self.assertEqual(got.get("tapped"), label)
            self.assertEqual(len(taps), 1, label)

    def test_paying_is_still_its_own_refusal(self):
        got, _ = tap("Subscribe")
        self.assertEqual(got.key, "err_not_pressing_sensitive")


if __name__ == "__main__":
    unittest.main()
