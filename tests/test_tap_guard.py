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


def tap(label, xy=None, boxes=()):
    taps = []

    async def adb(*args, **kw):
        taps.append(args)
        return ""

    async def body(request):
        return {"x": xy[0], "y": xy[1]} if xy else {"label": label}

    async def items():
        if xy:
            return [{"label": l, "x": 0, "y": 0, "box": b} for l, b in boxes]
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

    def test_tap_by_xy_gets_the_same_checks(self):
        for label, key in (("Factory reset", "err_not_pressing_harmful"),
                           ("Subscribe", "err_not_pressing_sensitive"),
                           ("$9.99", "err_not_pressing_sensitive")):
            got, taps = tap(None, (50, 50), [(label, (0, 0, 100, 100))])
            self.assertIsInstance(got, ApiError, label)
            self.assertEqual((got.status, got.key), (403, key), label)
            self.assertEqual(taps, [], label)

    def test_tap_by_xy_smallest_box_wins(self):
        boxes = [("Reset options", (0, 0, 500, 500)), ("Play", (40, 40, 60, 60))]
        got, taps = tap(None, (50, 50), boxes)
        self.assertEqual((got.get("tapped"), got["x"], got["y"], len(taps)), ("Play", 50, 50, 1))

    def test_tap_by_xy_on_empty_space_is_pressed(self):
        got, taps = tap(None, (400, 400), [("Factory reset", (0, 0, 100, 100))])
        self.assertEqual((got.get("tapped"), len(taps)), (None, 1))


if __name__ == "__main__":
    unittest.main()
