"""Fire TV on Fire OS (adb_only): the bridge switches HDMI inputs with the TV's HDMI keys, because the
passthrough link only reaches Amazon's Live TV app, which opens its channel scan. Other TVs keep the
passthrough link. Also: the TV home's input tiles can name the exact input id, and the launcher hands
a Fire TV input back to the page when only Live TV would take it."""
import asyncio
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "bridge"))

import agentic  # noqa: E402

# What dumpsys reports on a Fire TV smart TV (AFTHA004, Fire OS 7.7.1.8): HDMI 1 to 3 are HW5 to HW7,
# and a CEC device behind HDMI 3 shows up as its own input with no HW number.
FIRE_INPUTS = [
    {"id": "com.droidlogic.tvinput/.services.Hdmi1InputService/HW5", "state": "connected", "label": None,
     "hidden": False, "port": 1, "name": "HDMI 1", "devices": []},
    {"id": "com.droidlogic.tvinput/.services.Hdmi2InputService/HW6", "state": "connected", "label": None,
     "hidden": False, "port": 2, "name": "HDMI 2", "devices": []},
    {"id": "com.droidlogic.tvinput/.services.Hdmi3InputService/HW7", "state": "connected", "label": None,
     "hidden": False, "port": 3, "name": "HDMI 3", "devices": []},
    {"id": "com.droidlogic.tvinput/.services.Hdmi3InputService/HDMI300004", "state": "connected", "label": None,
     "hidden": False, "port": 4, "name": "HDMI 4", "devices": []},
]


class FakeTV:
    def __init__(self, adb_only):
        self.kind = "android"
        self.adb_only = adb_only
        self.calls = []

    async def adb(self, *args, timeout=None):
        self.calls.append(args)
        return ""

    async def front_package(self):
        return "com.amazon.tv.inputpreference.service"

    async def key(self, name):
        self.calls.append(("key", name))


class ApiError(Exception):
    def __init__(self, status, message, key=None, vars=None):
        super().__init__(message)
        self.status, self.key = status, key


def fake_server(tv, data):
    async def body(_request):
        return data
    return types.SimpleNamespace(
        tv=tv, body=body, ApiError=ApiError, ok=lambda **kw: kw,
        record_action=lambda *a, **k: None,
        apps=types.SimpleNamespace(HOME_PACKAGES={"com.amazon.tv.launcher", "app.couchtv.launcher"}))


async def fire_inputs():
    return FIRE_INPUTS


async def no_sleep(_seconds):
    return None


def run(tv, data):
    async def go():
        with patch.object(agentic, "S", fake_server(tv, data)), \
             patch.object(agentic, "list_inputs", fire_inputs), \
             patch.object(agentic, "_save_name"), patch.object(agentic.asyncio, "sleep", no_sleep):
            return await agentic.h_input(None)
    return asyncio.run(go())


class FireHdmiKey(unittest.TestCase):
    def test_key_from_service_name(self):
        self.assertEqual(agentic.fire_hdmi_key(FIRE_INPUTS[0]), "KEYCODE_TV_INPUT_HDMI_1")
        self.assertEqual(agentic.fire_hdmi_key(FIRE_INPUTS[2]), "KEYCODE_TV_INPUT_HDMI_3")
        # the CEC device's input is on HDMI 3 by its service name, not the "HDMI 4" its order gives
        self.assertEqual(agentic.fire_hdmi_key(FIRE_INPUTS[3]), "KEYCODE_TV_INPUT_HDMI_3")

    def test_key_from_port_when_the_id_names_none(self):
        self.assertEqual(agentic.fire_hdmi_key({"id": "com.example/.Input/HW15", "port": 2}),
                         "KEYCODE_TV_INPUT_HDMI_2")

    def test_no_key_past_hdmi_4(self):
        self.assertIsNone(agentic.fire_hdmi_key({"id": "com.example/.Input/HW9", "port": 5}))
        self.assertIsNone(agentic.fire_hdmi_key({"id": "com.example/.Input/HW9"}))


class HInput(unittest.TestCase):
    def test_fire_tv_presses_the_hdmi_key(self):
        tv = FakeTV(adb_only=True)
        res = run(tv, {"name": "hdmi 3"})
        self.assertEqual(tv.calls, [("shell", "input", "keyevent", "KEYCODE_TV_INPUT_HDMI_3")])
        self.assertEqual(res["input"], "HDMI 3")
        self.assertTrue(res["switched"])

    def test_exact_id_from_a_tile_wins(self):
        tv = FakeTV(adb_only=True)
        res = run(tv, {"id": FIRE_INPUTS[1]["id"], "name": "Switch 2"})
        self.assertEqual(tv.calls, [("shell", "input", "keyevent", "KEYCODE_TV_INPUT_HDMI_2")])
        self.assertEqual(res["how"], "listed")

    def test_unknown_id_falls_back_to_the_name(self):
        tv = FakeTV(adb_only=True)
        run(tv, {"id": "com.example/.Gone/HW1", "name": "hdmi 1"})
        self.assertEqual(tv.calls, [("shell", "input", "keyevent", "KEYCODE_TV_INPUT_HDMI_1")])

    def test_other_tvs_keep_the_passthrough_link(self):
        tv = FakeTV(adb_only=False)
        run(tv, {"name": "hdmi 3"})
        self.assertEqual(len(tv.calls), 1)
        self.assertEqual(tv.calls[0][:6], ("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d"))
        self.assertIn("passthrough/com.droidlogic.tvinput%2F.services.Hdmi3InputService%2FHW7", tv.calls[0][6])


class LauncherAndPage(unittest.TestCase):
    def test_launcher_hands_live_tv_back(self):
        src = (ROOT / "tv-home/android/app/src/main/java/app/couchtv/launcher/MainActivity.kt").read_text(encoding="utf-8")
        start = src.index("fun openInput(id: String): Boolean")
        body = src[start:src.index("fun openSettingsScreen(which: String): Boolean", start)]
        self.assertIn("FIRE_LIVE_TV) return false", body)
        self.assertIn('FIRE_LIVE_TV = "com.amazon.tv.livetv"', src)

    def test_page_asks_the_bridge(self):
        js = (ROOT / "tv-home/web/app.js").read_text(encoding="utf-8")
        self.assertIn("function bridgeInput(id, label, fallback)", js)
        self.assertIn('api("POST", "/api/input", { id: known ? id : ""', js)
        self.assertGreaterEqual(js.count("bridgeInput("), 3)   # the function, the dock tile and the Input menu


if __name__ == "__main__":
    unittest.main()
