"""Connect everything: finding devices (couchtv_setup/connectall). Fake mDNS answers only; nothing touches the network."""
import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from couchtv_setup import connectall  # noqa: E402
from couchtv_setup.connectall import finder as scanmod  # noqa: E402

NONE = lambda: None        # noqa: E731
NOAT = lambda: []          # noqa: E731
NOCONN = lambda: {}        # noqa: E731


def H(svc, inst, ip, port=1, **txt):
    return {"service": svc + ".local", "instance": inst, "ip": ip, "port": port, "name": inst, "txt": txt}


def run(heard, **kw):
    kw.setdefault("airtouch", NOAT)
    kw.setdefault("ha_guess", NONE)
    kw.setdefault("connected", NOCONN)
    return connectall.scan(2, browse=lambda services, wait: heard, **kw)


def by(things):
    return {t["kind"]: t for t in things}


class Found(unittest.TestCase):
    def test_each_kind(self):
        heard = [
            H("_home-assistant._tcp", "Home", "192.0.2.5", 8123, location_name="Sampletown House"),
            H("_hue._tcp", "Hue Bridge", "192.0.2.6", 80),
            H("_sonos._tcp", "RINCON_A", "192.0.2.7"), H("_sonos._tcp", "RINCON_B", "192.0.2.8"),
            H("_googlecast._tcp", "Chromecast-1", "192.0.2.9", 8009, fn="Den TV", id="abc"),
            H("_airplay._tcp", "Kitchen", "192.0.2.10", 7000),
            H("_matterc._udp", "ABCD", "192.0.2.11"),
        ]
        t = by(run(heard))
        self.assertEqual(list(t), ["home_assistant", "hue", "sonos", "chromecast", "airplay", "matter"])
        self.assertEqual(t["home_assistant"]["state"], "needs_step")
        self.assertEqual(t["home_assistant"]["step"]["label"], "Sign in once")
        self.assertEqual(t["hue"]["step"]["label"], "Press the button on the Hue bridge")
        self.assertEqual(t["sonos"]["count"], 2)
        self.assertEqual(t["sonos"]["state"], "ready")
        self.assertIsNone(t["sonos"]["step"])
        self.assertEqual(t["chromecast"]["devices"], ["Den TV"])
        self.assertEqual(t["airplay"]["devices"], ["Kitchen"])
        self.assertEqual(t["matter"]["state"], "needs_step")
        self.assertEqual(t["home_assistant"]["address"], "http://192.0.2.5:8123")
        self.assertEqual(t["hue"]["address"], "192.0.2.6")

    def test_matter_already_joined_is_ready(self):
        t = by(run([H("_matter._tcp", "node1", "192.0.2.11")]))
        self.assertEqual(t["matter"]["state"], "ready")
        self.assertIsNone(t["matter"]["step"])

    def test_connected_state(self):
        heard = [H("_hue._tcp", "Hue", "192.0.2.6")]
        t = by(run(heard, connected=lambda: {"hue": True}))
        self.assertEqual(t["hue"]["state"], "connected")
        self.assertIsNone(t["hue"]["step"])

    def test_nothing_found(self):
        self.assertEqual(run([]), [])

    def test_browse_error_gives_empty(self):
        def boom(s, w):
            raise OSError("blocked")
        self.assertEqual(connectall.scan(1, browse=boom, airtouch=NOAT, ha_guess=NONE, connected=NOCONN), [])

    def test_timeout_returns_in_time_with_what_finished(self):
        def slow(s, w):
            time.sleep(5)
            return [H("_hue._tcp", "Hue", "192.0.2.6")]
        t0 = time.monotonic()
        got = connectall.scan(0.6, browse=slow, airtouch=lambda: ["192.0.2.20"], ha_guess=NONE, connected=NOCONN)
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual([t["kind"] for t in got], ["airtouch"])   # the slow one is left out, the quick one kept

    def test_looks_run_in_parallel(self):
        def nap(v):
            def f(*a):
                time.sleep(0.5)
                return v
            return f
        t0 = time.monotonic()
        connectall.scan(3, browse=nap([]), airtouch=nap([]), ha_guess=nap(None), connected=NOCONN)
        self.assertLess(time.monotonic() - t0, 1.2)

    def test_duplicates_merged(self):
        heard = [
            H("_sonos._tcp", "RINCON_A", "192.0.2.7"), H("_sonos._tcp", "RINCON_A", "192.0.2.7"),
            H("_googlecast._tcp", "x", "192.0.2.9", fn="Den TV", id="abc"),
            H("_googlecast._tcp", "x", "192.0.2.9", fn="Den TV", id="abc"),
            H("_airplay._tcp", "Kitchen", "192.0.2.10"), H("_raop._tcp", "AABBCCDDEEFF@Kitchen", "192.0.2.10"),
            H("_airplay._tcp", "Sam's MacBook Pro", "192.0.2.12"),       # not a speaker
        ]
        t = by(run(heard))
        self.assertEqual(t["sonos"]["count"], 1)
        self.assertEqual(t["chromecast"]["count"], 1)
        self.assertEqual(t["airplay"]["count"], 1)
        self.assertEqual(t["airplay"]["devices"], ["Kitchen"])

    def test_ha_name_guess_only_when_mdns_missed_it(self):
        t = by(run([], ha_guess=lambda: "http://homeassistant.local:8123"))
        self.assertEqual(t["home_assistant"]["address"], "http://homeassistant.local:8123")
        t = by(run([H("_home-assistant._tcp", "Home", "192.0.2.5", 8123)], ha_guess=lambda: "http://homeassistant.local:8123"))
        self.assertEqual(t["home_assistant"]["count"], 1)

    def test_public_ip_in_name_dropped(self):
        t = by(run([H("_googlecast._tcp", "x", "192.0.2.9", fn="192.0.2.9", id="q")]))
        self.assertEqual(t["chromecast"]["devices"], [])


class Private(unittest.TestCase):
    def test_address_never_in_public_copy(self):
        heard = [H("_home-assistant._tcp", "Home", "192.0.2.5", 8123), H("_hue._tcp", "Hue", "192.0.2.6"),
                 H("_sonos._tcp", "R", "192.0.2.7"), H("_googlecast._tcp", "c", "192.0.2.9", fn="Den TV", id="a"),
                 H("_airplay._tcp", "Kitchen", "192.0.2.10")]
        things = run(heard, airtouch=lambda: ["192.0.2.30"])
        self.assertIn("192.0.2.5", json.dumps(things))           # kept locally
        out = json.dumps(connectall.public(things))
        for ip in ("192.0.2.", "8123", "http", "address", "local"):
            self.assertNotIn(ip, out)

    def test_connect_open_url_stripped(self):
        class SM:
            def ha_start(self, base, port):
                return base + "/auth/authorize?x=1"
        thing = by(run([H("_home-assistant._tcp", "Home", "192.0.2.5", 8123)]))["home_assistant"]
        r = connectall.connect(thing, port=5000, smarthome=SM())
        self.assertIn("192.0.2.5", r["open_url"])
        self.assertNotIn("192.0.2", json.dumps(connectall.public_result(r)))


class Connect(unittest.TestCase):
    def test_ha_needs_sign_in(self):
        class SM:
            def ha_start(self, base, port):
                return base + "/auth"
        r = connectall.connect({"kind": "home_assistant", "state": "needs_step", "address": "http://192.0.2.5:8123", "local": {"base": "http://192.0.2.5:8123"}}, port=1, smarthome=SM())
        self.assertEqual((r["status"], r["person"]), ("needs_step", "Sign in once"))

    def test_hue_press_then_finish(self):
        calls = []

        class SM:
            def hue_pair(self, a):
                calls.append(a)
        thing = {"kind": "hue", "state": "needs_step", "address": "192.0.2.6"}
        r = connectall.connect(thing, smarthome=SM())
        self.assertEqual(r["person"], "Press the button on the Hue bridge")
        self.assertEqual(calls, [])
        r = connectall.connect(thing, finish=True, smarthome=SM())
        self.assertEqual((r["status"], calls), ("connected", ["192.0.2.6"]))

    def test_matter_needs_code_then_commissions(self):
        calls = []

        class SM:
            def matter_add(self, code):
                calls.append(code)

        step = {"label": "Enter pairing code", "action": "matter_code"}
        thing = {"kind": "matter", "state": "needs_step", "step": step}
        r = connectall.connect(thing, smarthome=SM())
        self.assertEqual((r["status"], r["person"], calls), ("needs_step", "Enter pairing code", []))
        r = connectall.connect(thing, code="1234-567-8901", smarthome=SM())
        self.assertEqual((r["status"], r["person"], calls), ("connected", None, ["1234-567-8901"]))

    def test_speakers_are_found_never_connected(self):
        for k in ("sonos", "chromecast", "airplay"):
            r = connectall.connect({"kind": k, "state": "ready", "devices": []}, smarthome=object())
            self.assertEqual((r["status"], r["person"]), ("found", None))

    def test_airtouch_is_connected_only_when_its_zones_are_read(self):
        class Ok:
            def airtouch_use(self, a): return {"zones": []}

        class Bad:
            def airtouch_use(self, a): raise OSError("no answer")
        t = {"kind": "airtouch", "state": "ready", "address": "192.0.2.30"}
        self.assertEqual(connectall.connect(t, smarthome=Ok())["status"], "connected")
        self.assertEqual(connectall.connect(t, smarthome=Bad())["status"], "found")

    def test_labels_have_no_dashes(self):
        words = json.dumps([scanmod.STEPS, scanmod.LABEL])
        self.assertNotIn("—", words)
        self.assertNotIn("–", words)


class Account(unittest.TestCase):
    def test_account_items(self):
        acct = {"calendars": ["Family"], "calendar_events": 12, "calendar_link": "https://secret.example/a.ics",
                "town": {"name": "Sampletown"}, "people": [{"name": "Mia"}, "Sam"], "guest_wifi": {"password": "hunter2"},
                "tv_name": "Spare bedroom"}
        items = connectall.from_account(acct)
        self.assertEqual([i["kind"] for i in items], ["calendar", "town", "people", "guest_wifi", "tv"])
        self.assertTrue(all(i["state"] == "connected" and i["step"] is None and i["address"] is None for i in items))
        self.assertEqual(items[0]["detail"], "12 events")
        self.assertEqual(items[1]["name"], "Your town: Sampletown")
        self.assertEqual(items[2]["name"], "People: Mia, Sam")
        out = json.dumps(connectall.public(items))
        self.assertNotIn("secret.example", out)
        self.assertNotIn("hunter2", out)

    def test_empty_and_bad_account(self):
        self.assertEqual(connectall.from_account(None), [])
        self.assertEqual(connectall.from_account({}), [])

    def test_no_network(self):
        import socket
        orig = socket.socket
        socket.socket = lambda *a, **k: (_ for _ in ()).throw(AssertionError("network used"))
        try:
            connectall.from_account({"town": "Sampletown"})
        finally:
            socket.socket = orig


if __name__ == "__main__":
    unittest.main()
