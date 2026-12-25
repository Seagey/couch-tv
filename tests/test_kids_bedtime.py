"""Tests for Kids Bedtime Wind-Down (bridge/kids.py and tv-home/web/kids.js)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bridge"))
import config  # noqa: E402
import kids  # noqa: E402


class KidsBedtimeRules(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_kids_file = kids.KIDS_FILE
        self._old_people_ids = config.PEOPLE_IDS
        self._old_config_people = config.CONFIG.get("people")
        kids.KIDS_FILE = os.path.join(self._tmp.name, "kids.json")
        config.PEOPLE_IDS = ["ruby"]
        config.CONFIG["people"] = [{"id": "ruby", "name": "Ruby", "kids_mode": {"pin": "2580", "shows": [], "apps": []}}]

    def tearDown(self):
        kids.KIDS_FILE = self._old_kids_file
        config.PEOPLE_IDS = self._old_people_ids
        if self._old_config_people is None:
            config.CONFIG.pop("people", None)
        else:
            config.CONFIG["people"] = self._old_config_people
        self._tmp.cleanup()

    def test_clean_bedtime(self):
        bt = kids.clean_bedtime({
            "enabled": True, "time": "20:30", "wake_time": "06:45",
            "wind_down_minutes": 10, "blocked_apps": ["youtube"],
        })
        self.assertTrue(bt["enabled"])
        self.assertEqual(bt["time"], "20:30")
        self.assertEqual(bt["wake_time"], "06:45")
        self.assertEqual(bt["wind_down_minutes"], 10)
        # default wake_time
        self.assertEqual(kids.clean_bedtime({"enabled": True, "time": "21:00"})["wake_time"], "07:00")
        with self.assertRaises(ValueError):
            kids.clean_bedtime({"enabled": True, "time": "25:99"})
        with self.assertRaises(ValueError):
            kids.clean_bedtime({"enabled": True, "time": "20:00", "wake_time": "bad"})
        with self.assertRaises(ValueError):
            kids.clean_bedtime({"enabled": True, "time": "20:00", "wind_down_minutes": "five"})

    def test_bedtime_stays_active_past_midnight_until_wake_time(self):
        m = {"bedtime": {"enabled": True, "time": "20:00", "wake_time": "07:00", "wind_down_minutes": 5,
                         "blocked_apps": ["com.google.android.youtube.tv"], "grace_until": 0}}
        t_ok = time.mktime((2026, 12, 25, 19, 50, 0, 4, 359, -1))
        self.assertEqual(kids.bedtime_status(m, now=t_ok)["state"], "ok")
        t_wd = time.mktime((2026, 12, 25, 19, 57, 0, 4, 359, -1))
        st_wd = kids.bedtime_status(m, now=t_wd)
        self.assertEqual(st_wd["state"], "wind_down")
        self.assertEqual(st_wd["seconds_left"], 180)
        self.assertEqual(st_wd["wake_time"], "07:00")
        t_bt = time.mktime((2026, 12, 25, 20, 0, 0, 4, 359, -1))
        self.assertEqual(kids.bedtime_status(m, now=t_bt)["state"], "bedtime")
        # After midnight, still before 07:00 wake time -> still bedtime
        t_mid = time.mktime((2026, 12, 26, 0, 30, 0, 5, 360, -1))
        self.assertEqual(kids.bedtime_status(m, now=t_mid)["state"], "bedtime")
        t_pre_wake = time.mktime((2026, 12, 26, 6, 59, 0, 5, 360, -1))
        self.assertEqual(kids.bedtime_status(m, now=t_pre_wake)["state"], "bedtime")
        # At wake time -> ok again
        t_wake = time.mktime((2026, 12, 26, 7, 0, 0, 5, 360, -1))
        self.assertEqual(kids.bedtime_status(m, now=t_wake)["state"], "ok")

    def test_same_day_window_and_midnight_wind_down(self):
        # Nap window 13:00 -> 15:00
        nap = {"bedtime": {"enabled": True, "time": "13:00", "wake_time": "15:00", "wind_down_minutes": 5, "blocked_apps": [], "grace_until": 0}}
        self.assertEqual(kids.bedtime_status(nap, now=time.mktime((2026, 12, 25, 12, 57, 0, 4, 359, -1)))["state"], "wind_down")
        self.assertEqual(kids.bedtime_status(nap, now=time.mktime((2026, 12, 25, 13, 30, 0, 4, 359, -1)))["state"], "bedtime")
        self.assertEqual(kids.bedtime_status(nap, now=time.mktime((2026, 12, 25, 15, 0, 0, 4, 359, -1)))["state"], "ok")
        # Late-night bedtime 00:02 -> 07:00, wind-down starts at 23:57
        late = {"bedtime": {"enabled": True, "time": "00:02", "wake_time": "07:00", "wind_down_minutes": 5, "blocked_apps": [], "grace_until": 0}}
        st = kids.bedtime_status(late, now=time.mktime((2026, 12, 25, 23, 59, 0, 4, 359, -1)))
        self.assertEqual(st["state"], "wind_down")
        self.assertEqual(st["seconds_left"], 180)

    def test_grace_requires_enabled_bedtime(self):
        # No bedtime configured at all -> error, does not create an 8 pm bedtime
        with self.assertRaises(ValueError):
            kids.grant_grace("ruby", 15)
        self.assertIsNone(kids.mode("ruby").get("bedtime"))
        # Bedtime configured but disabled -> error
        kids.set_bedtime("ruby", {"enabled": False, "time": "20:00", "wake_time": "07:00"})
        with self.assertRaises(ValueError):
            kids.grant_grace("ruby", 15)
        self.assertFalse(kids.mode("ruby")["bedtime"]["enabled"])

    def test_grace_before_bedtime_extends_past_bedtime(self):
        kids.set_bedtime("ruby", {"enabled": True, "time": "20:00", "wake_time": "07:00", "wind_down_minutes": 5})
        # Granted 20 minutes before bedtime: 15 minutes must extend to 20:15, not 19:55
        t_before = time.mktime((2026, 12, 25, 19, 40, 0, 4, 359, -1))
        bt = kids.grant_grace("ruby", 15, now=t_before)
        t_2005 = time.mktime((2026, 12, 25, 20, 5, 0, 4, 359, -1))
        t_2012 = time.mktime((2026, 12, 25, 20, 12, 0, 4, 359, -1))
        t_2015 = time.mktime((2026, 12, 25, 20, 15, 0, 4, 359, -1))
        self.assertEqual(bt["grace_until"], int(t_2015 * 1000))
        self.assertEqual(kids.bedtime_status({"bedtime": bt}, now=t_2005)["state"], "ok")
        self.assertEqual(kids.bedtime_status({"bedtime": bt}, now=t_2012)["state"], "wind_down")
        self.assertEqual(kids.bedtime_status({"bedtime": bt}, now=t_2015)["state"], "bedtime")

    def test_grace_during_bedtime_and_stacking(self):
        kids.set_bedtime("ruby", {"enabled": True, "time": "20:00", "wake_time": "07:00", "wind_down_minutes": 5})
        t_bt = time.mktime((2026, 12, 25, 20, 10, 0, 4, 359, -1))
        bt1 = kids.grant_grace("ruby", 15, now=t_bt)
        self.assertEqual(bt1["grace_until"], int((t_bt + 900) * 1000))
        # Granting again while grace is active stacks on top of existing grace_until
        bt2 = kids.grant_grace("ruby", 10, now=t_bt + 60)
        self.assertEqual(bt2["grace_until"], int((t_bt + 1500) * 1000))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_tv_home_kids_js_bedtime_ui_and_blocking(self):
        script = r"""
const fs = require('fs');
const vm = require('vm');
function el() {
  return {
    innerHTML: '', textContent: '', style: { setProperty() {} }, children: [],
    setAttribute() {}, addEventListener() {},
    querySelector(sel) { return sel === '.knote' ? noteEl : null; },
    querySelectorAll() { return []; },
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
  };
}
const noteEl = el();
let fakeNow = new Date(2026, 11, 25, 19, 57, 0).getTime();
function FakeDate(v) { return arguments.length ? new Date(v) : new Date(fakeNow); }
FakeDate.now = () => fakeNow;
let lastRoot = null;
const sandbox = {
  window: {},
  document: {
    body: { appendChild() {} },
    createElement: () => { lastRoot = el(); return lastRoot; },
    documentElement: { classList: { add() {}, remove() {} } },
  },
  setInterval() {}, setTimeout() {}, clearTimeout() {}, Date: FakeDate, JSON, Math, String, Array, Object, parseInt, parseFloat,
};
sandbox.window.document = sandbox.document;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync('tv-home/web/kids.js', 'utf8'), sandbox);
const K = sandbox.window.KidsMode;
const launched = [];
const apiCalls = [];
const salt = 'aabbccddeeff00112233';
const kid = {
  id: 'ruby', name: 'Ruby',
  kids_mode: {
    shows: [
      { id: 'bluey', title: 'Bluey', package: 'au.net.abc.iview', app: { name: 'ABC iview', package: 'au.net.abc.iview' } },
      { id: 'yt', title: 'YT Show', package: 'com.google.android.youtube.tv', app: { name: 'YouTube', package: 'com.google.android.youtube.tv' } },
    ],
    apps: ['au.net.abc.iview', 'com.google.android.youtube.tv'],
    pin_hash: K.pinHash('2580', salt, 4000), pin_salt: salt, pin_rounds: 4000,
    bedtime: { enabled: true, time: '20:00', wake_time: '07:00', wind_down_minutes: 5, blocked_apps: ['com.google.android.youtube.tv'], grace_until: 0 },
  },
};
const ARROWS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
K.init({
  t: (k, v) => k + (v ? JSON.stringify(v) : ''), esc: (v) => String(v), iconUrl: () => null,
  TV: null, api: (m, p, b) => { apiCalls.push([m, p, b]); return { then(ok) { if (ok) ok({ note: '' }); } }; },
  clock24: () => true, online: () => true, colour: () => '#ff9f0a', avatar: () => '',
  appName: (p) => p, installed: () => true, launch: (p) => launched.push(p),
  isOk: (e) => e.key === 'Enter', isBack: (e) => e.key === 'Escape', isMenu: () => false,
  isSettings: () => false, arrowOf: (e) => ARROWS[e.key] || null, unlocked() {},
});
const press = (key) => K.key({ type: 'keydown', key, keyCode: 0, repeat: false });
const out = {};
// Wind-down at 19:57
K.sync(kid);
out.windDownBanner = lastRoot.innerHTML.includes('kbedtime-warn') && lastRoot.innerHTML.includes('kids_bedtime_wind_down');
// Bedtime at 01:00 (after midnight, before 07:00 wake_time)
fakeNow = new Date(2026, 11, 26, 1, 0, 0).getTime();
K.rerender();
out.bedtimeBanner = lastRoot.innerHTML.includes('kbedtime-on') && lastRoot.innerHTML.includes('07:00');
out.ytMarkedBlocked = /class="ktile kblocked"[^>]*data-row="1" data-i="1"/.test(lastRoot.innerHTML);
// Launching blocked show YT does not call /api/play and shows blocked note
press('ArrowRight'); press('Enter');
out.blockedApiCalls = apiCalls.length;
out.blockedNote = noteEl.textContent;
// Launching non-blocked show Bluey still works
press('ArrowLeft'); press('Enter');
out.allowedApiCalls = apiCalls.length;
// After wake time (07:00), banner disappears and nothing is blocked
fakeNow = new Date(2026, 11, 26, 7, 0, 0).getTime();
K.rerender();
out.afterWakeBanner = lastRoot.innerHTML.includes('kbedtime');
out.afterWakeBlocked = lastRoot.innerHTML.includes('kblocked');
console.log(JSON.stringify(out));
"""
        proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True,
                              cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
        out = json.loads(proc.stdout)
        self.assertTrue(out["windDownBanner"])
        self.assertTrue(out["bedtimeBanner"])
        self.assertTrue(out["ytMarkedBlocked"])
        self.assertEqual(out["blockedApiCalls"], 0)
        self.assertEqual(out["blockedNote"], "kids_bedtime_blocked")
        self.assertEqual(out["allowedApiCalls"], 1)
        self.assertFalse(out["afterWakeBanner"])
        self.assertFalse(out["afterWakeBlocked"])

    def test_kids_list_includes_bedtime_fields(self):
        import asyncio
        import server
        kids.set_bedtime("ruby", {
            "enabled": True,
            "time": "20:00",
            "wake_time": "07:00",
            "wind_down_minutes": 10,
            "blocked_apps": ["com.google.android.youtube.tv"],
        })
        with patch.object(config, "PEOPLE", [{"id": "ruby", "name": "Ruby"}]), \
             patch.object(server, "settle_builds", AsyncMock()), \
             patch.object(server.finder, "find", AsyncMock(return_value=(None, []))), \
             patch.object(server, "tv_build", side_effect=lambda p: p):
            listed = asyncio.run(server.kids_list())
        ruby = next(k for k in listed if k["id"] == "ruby")
        self.assertEqual(ruby["bedtime"]["time"], "20:00")
        self.assertEqual(ruby["bedtime"]["wake_time"], "07:00")
        self.assertEqual(ruby["bedtime"]["wind_down_minutes"], 10)
        self.assertTrue(ruby["bedtime"]["enabled"])
        self.assertIn("state", ruby["bedtime_status"])


if __name__ == "__main__":
    unittest.main()
