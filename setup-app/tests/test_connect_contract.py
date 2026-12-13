"""The editor <-> Setup connect contract (coord/CONNECT-CONTRACT.md, 3 Dec 2026).

Every widget kind the editor uses (read from the CONNECT map in tv-designer/app/editor-1203.js) goes through Direct.connect_kind,
once as the Setup window answers it and once as the always-on helper answers it, and the answer must be exactly one of the
contract's shapes. All fake: no TV, no network, no browser window."""
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("COUCHTV_SETUP_HOME", tempfile.mkdtemp())

from couchtv_setup import connectall, direct, live, server, smarthome  # noqa: E402

# the editor's CONNECT map: TVD_EDITOR, else the designer app next to this repo (tools/tv-designer/app/editor-1203.js); skipped if missing
EDITOR = os.environ.get("TVD_EDITOR") or os.path.join(HERE, "..", "..", "..", "..", "tv-designer", "app", "editor-1203.js")


def editor_kinds():
    with open(EDITOR, encoding="utf-8") as f:
        src = f.read()
    block = re.search(r"var CONNECT = \{(.*?)\n  \};", src, re.S).group(1)
    return sorted(set(re.findall(r"([a-z_]+):\s*\[", block)))


STATES = ("connected", "needs_you", "found")
FAILS = ("bad_request", "tv_unknown", "busy", "error")
TV_KINDS = {"nowplaying", "upnext", "picks", "keep", "keeprow", "keep_watching"}
SPEAKERS = {"speakers", "sonos", "chromecast", "airplay"}


class FakeTv:
    def close(self):
        pass


def check_shape(t, r, kind):
    t.assertIn("ok", r, kind)
    if r["ok"]:
        t.assertIn(r["state"], STATES, kind)
        if r["state"] == "needs_you":
            t.assertTrue(r["step"]["label"] and r["step"]["screen"] in ("smart", "helper", "find"), (kind, r))
        else:
            t.assertNotIn("step", r, kind)
    else:
        t.assertIn(r["state"], FAILS, (kind, r))


@unittest.skipUnless(os.path.exists(EDITOR), "the editor file is not here (set TVD_EDITOR)")
class Contract(unittest.TestCase):
    def setUp(self):
        smarthome.SM.reset()
        self.addCleanup(smarthome.SM.reset)
        self.opened = []
        known = {"192.0.2.9": {"room": "Lounge", "route": "tcp", "tv_id": "tv_1"}}
        self.known = known
        self.patches = [mock.patch.object(live, "music_on", lambda tv: {"on": True}),
                        mock.patch.object(live, "music_is_on", lambda tv: True),
                        mock.patch.object(live, "live_state", lambda tv, facts: {"keep": {"ok": True}}),
                        mock.patch.object(smarthome, "find", lambda progress=None: {}),
                        mock.patch.object(smarthome, "airtouch_use", lambda a: (_ for _ in ()).throw(OSError("none"))),
                        mock.patch.object(connectall, "scan", lambda *a, **k: [
                            {"kind": "sonos", "name": "Sonos speakers", "count": 2, "devices": [], "address": None, "local": {}, "state": "ready", "step": None}])]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def open_step(self, step, kind=""):
        self.opened.append((step, kind))
        return True

    def window(self):
        ctx = {"known": lambda: self.known, "identity": lambda: None, "open": self.open_step,
               "opener": lambda ip, rec: FakeTv(),
               "connect": lambda kind, tv: direct.connect_for(kind, tv, self.open_step, everything=server._connect_everything)}
        with mock.patch.object(server, "_open_step", self.open_step):
            return direct.Direct(ctx, sleep=lambda s: None)

    def helper(self, forwards=True):
        ctx = direct.file_ctx(lambda step, kind="": self.open_step(step, kind) and forwards)
        ctx.update(known=lambda: self.known, rows=lambda: {}, opener=lambda ip, rec: FakeTv())
        return direct.Direct(ctx, sleep=lambda s: None)

    def each(self, make):
        out = {}
        for kind in editor_kinds():
            d = make()
            body = {"kind": kind, "tv_name": "Lounge", "tv_id": "tv_1"}
            r = d.connect_kind(body)
            check_shape(self, r, kind)
            out[kind] = r
        return out

    def test_editor_map_is_read_and_has_the_widget_kinds(self):
        kinds = editor_kinds()
        for k in ("nowplaying", "keep", "agent", "aircon", "speakers", "pool"):
            self.assertIn(k, kinds)

    def test_every_editor_kind_answers_a_contract_shape_in_the_window(self):
        with mock.patch.object(server, "_open_step", self.open_step):
            got = self.each(self.window)
        for k in TV_KINDS & set(got):
            self.assertEqual(got[k], {"ok": True, "state": "connected"}, k)
        for k in SPEAKERS & set(got):
            self.assertEqual(got[k], {"ok": True, "state": "found"}, k)
        for k in ("aircon", "scenes", "controls", "camera", "doorbell", "energy", "sensor", "pool"):
            self.assertEqual(got[k]["state"], "needs_you", k)
            self.assertEqual(got[k]["step"]["screen"], "smart")
        self.assertIn(("smart", "ha"), self.opened)

    def test_every_editor_kind_answers_a_contract_shape_from_the_helper(self):
        got = self.each(self.helper)
        for k in TV_KINDS & set(got):
            self.assertEqual(got[k]["state"], "connected", k)       # no window needed: the helper does it
        self.assertEqual(got["agent"], {"ok": True, "state": "connected"})    # the helper is running, so it is on
        for k in SPEAKERS & set(got):
            self.assertEqual(got[k]["state"], "found", k)
        for k in ("aircon", "scenes", "doorbell", "pool"):
            self.assertEqual(got[k]["state"], "needs_you", k)
        self.assertTrue(self.opened, "the helper handed the window the step")

    def test_helper_hands_off_the_right_link(self):
        d = self.helper()
        self.assertEqual(d.connect_kind({"kind": "hue"})["step"]["label"], "Press the button on the Hue bridge")
        self.assertEqual(d.connect_kind({"kind": "matter"})["step"]["label"], "Type its code")
        self.assertEqual(self.opened[-2:], [("smart", "hue"), ("smart", "matter")])
        self.assertEqual(d.connect_kind({"kind": "everything"})["state"], "needs_you")

    def test_helper_that_cannot_open_the_window_says_error_not_needs_you(self):
        r = self.helper(forwards=False).connect_kind({"kind": "aircon"})
        self.assertEqual((r["ok"], r["state"]), (False, "error"))

    def test_tv_kinds_need_a_known_tv_and_errors_use_only_contract_states(self):
        for make in (self.window, self.helper):
            d = make()
            r = d.connect_kind({"kind": "nowplaying", "tv_name": "Nowhere"})
            self.assertEqual((r["ok"], r["state"]), (False, "tv_unknown"))
            self.assertEqual(d.connect_kind({"kind": "toaster"})["state"], "bad_request")
            self.assertEqual(d.connect_kind({})["state"], "bad_request")
        with mock.patch.object(live, "music_on", lambda tv: (_ for _ in ()).throw(direct.TvError("The TV did not answer.", "lost"))):
            r = self.helper().connect_kind({"kind": "nowplaying", "tv_id": "tv_1"})
        self.assertEqual((r["ok"], r["state"]), (False, "error"))
        self.assertTrue(r["reason"])

    def test_tv_id_picks_the_tv_without_a_name(self):
        r = self.helper().connect_kind({"kind": "keep", "tv_id": "tv_1"})
        self.assertEqual(r, {"ok": True, "state": "connected"})

    def test_everything_is_never_connected_when_only_speakers_were_found(self):
        r = self.window().connect_kind({"kind": "everything"})
        self.assertEqual(r, {"ok": True, "state": "found"})

    def test_everything_is_connected_when_something_really_is(self):
        thing = {"kind": "airtouch", "name": "AirTouch", "count": 1, "devices": [], "address": "192.0.2.30", "local": {}, "state": "ready", "step": None}
        with mock.patch.object(connectall, "scan", lambda *a, **k: [thing]), mock.patch.object(smarthome, "airtouch_use", lambda a: {"zones": []}):
            r = self.window().connect_kind({"kind": "everything"})
        self.assertEqual(r, {"ok": True, "state": "connected"})

    def test_everything_with_a_step_waiting_is_needs_you(self):
        ha = {"kind": "home_assistant", "name": "Home Assistant", "count": 1, "devices": [], "address": "http://192.0.2.50:8123",
              "local": {"base": "http://192.0.2.50:8123"}, "state": "needs_step", "step": {"label": "Sign in once", "action": "ha_sign_in"}}
        with mock.patch.object(connectall, "scan", lambda *a, **k: [ha]), mock.patch.object(smarthome, "ha_start", lambda b, p: "http://x"), \
                mock.patch.object(server, "_open_step", self.open_step):
            r = self.window().connect_kind({"kind": "everything"})
        self.assertEqual(r["state"], "needs_you")
        self.assertEqual(r["step"], {"label": "Sign in once", "screen": "smart"})

    def test_already_connected_smart_kinds_need_no_window(self):
        smarthome.SM.ha = {"base": "http://192.0.2.50:8123", "token": "x", "entities": []}
        for make in (self.window, self.helper):
            self.opened.clear()
            r = make().connect_kind({"kind": "aircon"})
            self.assertEqual(r, {"ok": True, "state": "connected"})
            self.assertEqual(self.opened, [])

    def test_now_playing_is_connected_only_when_the_tv_reports_it_working(self):
        for make in (self.window, self.helper):
            with mock.patch.object(live, "music_is_on", lambda tv: False):
                r = make().connect_kind({"kind": "nowplaying", "tv_name": "Lounge"})
            self.assertEqual((r["ok"], r["state"]), (False, "error"), "no read-back, no Connected")
            with mock.patch.object(live, "live_state", lambda tv, facts: {"keep": {"ok": False}}):
                r = make().connect_kind({"kind": "keep", "tv_name": "Lounge"})
            self.assertEqual((r["ok"], r["state"]), (False, "error"))

    def test_a_tv_this_computer_does_not_know_is_tv_unknown_not_connected(self):
        self.known = {}
        for make in (self.window, self.helper):
            r = make().connect_kind({"kind": "nowplaying", "tv_name": "spare bedroom"})
            self.assertEqual(r["state"], "tv_unknown")
            self.assertFalse(r["ok"])

    def test_the_window_starts_the_helper_on_connect_and_send_now_the_helper_does_not(self):
        calls = []
        d = self.window()
        d.ctx["auto_helper"] = lambda: calls.append(1)
        d.connect_kind({"kind": "speakers"})
        d.send_now({"tv_name": "Nowhere"})
        self.assertEqual(len(calls), 2)
        h = self.helper()
        self.assertNotIn("auto_helper", h.ctx)

    def test_hello_lists_connect(self):
        src = open(direct.__file__, encoding="utf-8").read()
        self.assertIn('"can": ["send-now", "update-tv", "open", "connect"]', src)


if __name__ == "__main__":
    unittest.main()
