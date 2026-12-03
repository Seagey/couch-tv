"""3 Dec 2026 owner test: one helper at a time, links that always reach the main window (-600), Setup deep links,
Send straight to the TV, Update Couch TV from the account, the Move to Applications line.
No real TV, no network: a fake TV object and the loopback server on a test port."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
import urllib.error
import urllib.request
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ.setdefault("COUCHTV_SETUP_HOME", tempfile.mkdtemp())

from couchtv_setup import direct, placement, server  # noqa: E402
from couchtv_setup.helper import deeplink, single, urlforward  # noqa: E402
from couchtv_setup.tv import TvError  # noqa: E402


class OneHelper(unittest.TestCase):
    def test_second_helper_is_refused_until_the_first_lets_go(self):
        d = Path(tempfile.mkdtemp())
        first = single.acquire(d)
        self.assertIsNotNone(first)
        self.assertIsNone(single.acquire(d))      # a second and a third copy find it held
        self.assertIsNone(single.acquire(d))
        first.release()
        again = single.acquire(d)
        self.assertIsNotNone(again)
        again.release()

    def test_helper_run_quits_when_one_is_running(self):
        from couchtv_setup.helper import app, config
        d = Path(tempfile.mkdtemp())
        config.turn_on(False, d)
        held = single.acquire(d)
        try:
            with mock.patch.object(app.time, "sleep", lambda s: None):
                self.assertEqual(app.run(d, no_tray=True), 0)   # looks twice, then quits quietly, starts nothing
        finally:
            held.release()

    def test_turn_on_does_not_start_a_second_helper(self):
        with mock.patch.object(server.hsingle, "running", lambda *a: True):
            self.assertFalse(server._start_helper())


class Links(unittest.TestCase):
    def test_background_copy_starts_a_main_window_with_the_link(self):
        seen = []
        ok = urlforward.forward("couchtv://smart?kind=hue", popen=lambda cmd, **k: seen.append(cmd), frozen=True, exe="/App/Couch")
        self.assertTrue(ok)
        self.assertEqual(seen, [["/App/Couch", "couchtv://smart?kind=hue"]])
        seen.clear()
        urlforward.forward("couchtv-setup://find", popen=lambda cmd, **k: seen.append(cmd), frozen=False, exe="py")
        self.assertEqual(seen, [["py", "-m", "couchtv_setup", "couchtv-setup://find"]])

    def test_only_our_links_are_forwarded(self):
        seen = []
        for bad in ("https://evil.example/", "file:///etc/passwd", "couchtv://x\n--helper", "", None):
            self.assertFalse(urlforward.forward(bad, popen=lambda cmd, **k: seen.append(cmd)))
        self.assertEqual(seen, [])

    def test_mac_handler_says_false_off_a_mac_or_without_the_libraries(self):
        if sys.platform != "darwin":
            self.assertFalse(urlforward.install_mac_handler(lambda u: None))

    def test_step_links(self):
        self.assertEqual(deeplink.parse_step("couchtv://find"), "find")
        self.assertEqual(deeplink.parse_step("couchtv-setup://watch"), "watch")
        self.assertEqual(deeplink.parse_step("couchtv://now-playing"), "watch")
        self.assertEqual(deeplink.parse_step("couchtv://open?step=watch"), "watch")
        self.assertIsNone(deeplink.parse_step("couchtv://smart"))
        self.assertIsNone(deeplink.parse_step("couchtv://open?step=bogus"))
        self.assertIsNone(deeplink.parse_step("https://x/find"))
        self.assertEqual(deeplink.open_smart_from_open("couchtv://open?step=smart&kind=ha"), ("smart", "ha"))
        self.assertEqual(deeplink.open_smart_from_open("couchtv://open?step=helper"), ("helper", ""))
        self.assertEqual(deeplink.find_step(["app", "couchtv://find"]), "find")

    def test_running_setup_takes_find_and_watch_intents(self):
        for want in ("find", "watch"):
            r = server.helper_api("intent", {"intent": want})
            self.assertTrue(r["ok"])
            self.assertEqual(server.S.intent, want)
            server.helper_api("intent", {"intent": "clear"})
            self.assertIsNone(server.S.intent)


class Placement(unittest.TestCase):
    def test_translocated_or_downloads_asks_for_a_move(self):
        mac = dict(platform="darwin", home="/mac/a")
        self.assertTrue(placement.needs_move("/private/var/folders/x/AppTranslocation/ABC/d/Couch TV Setup.app/Contents/MacOS/c", **mac))
        self.assertTrue(placement.needs_move("/mac/a/Downloads/Couch TV Setup.app/Contents/MacOS/c", **mac))
        self.assertTrue(placement.needs_move("/Volumes/Couch TV Setup/Couch TV Setup.app/x", disk_image=lambda v: True, **mac))
        self.assertFalse(placement.needs_move("/Volumes/USB drive/Couch TV Setup.app/x", disk_image=lambda v: False, **mac))   # a drive is not a disk image
        self.assertFalse(placement.needs_move("/Applications/Couch TV Setup.app/Contents/MacOS/c", **mac))
        self.assertFalse(placement.needs_move("/mac/a/Downloads/x", platform="win32"))
        self.assertNotIn("—", placement.LINE)


class FakeTv:
    def __init__(self, version="0.13.21", said="couchtv-check asked"):
        self.version, self.said, self.cmds, self.closed, self.installed = version, said, [], False, []

    def shell(self, cmd, timeout_s=60):
        self.cmds.append(cmd)
        if "dumpsys package" in cmd:
            return f"    versionName={self.version}\n" if self.version else ""
        if cmd.startswith("pidof"):
            return "4242\n"
        if cmd.startswith("am start"):
            return "Starting: Intent { cmp=app.couchtv.launcher/.MainActivity }\n"
        if cmd.startswith("am broadcast"):
            return f'Broadcast completed: result=1, data="{self.said}"\n'
        return ""

    def install(self, path, progress=lambda f: None):
        self.installed.append(path)
        progress(1)

    def close(self):
        self.closed = True


KNOWN = {"192.0.2.50": {"room": "Spare bedroom", "route": "tcp", "key": "K1"}, "192.0.2.51": {"room": "Lounge", "route": "tcp"}}


def make(tv):
    ctx = {"known": lambda: KNOWN, "identity": lambda: None, "opener": lambda ip, rec: tv,
           "get": lambda name, progress=None: {"path": "/tmp/home.apk", "version": "0.13.22"}}
    return direct.Direct(ctx, sleep=lambda s: None)


class SendNow(unittest.TestCase):
    def test_match_by_name_and_never_guess(self):
        self.assertEqual(direct.match(KNOWN, "spare bedroom"), "192.0.2.50")
        self.assertIsNone(direct.match(KNOWN, "Kitchen"))
        two = {"1.1.1.1": {"room": "TV"}, "1.1.1.2": {"room": "tv"}}
        self.assertIsNone(direct.match(two, "TV"))

    def test_asks_the_tv_to_look_now(self):
        tv = FakeTv()
        r = make(tv).send_now({"tv_name": "Spare bedroom"})
        self.assertEqual((r["ok"], r["state"], r["version"]), (True, "asked", "0.13.21"))
        cmds = " | ".join(tv.cmds)
        self.assertIn("am start", cmds)
        self.assertIn("--ez check_inbox true", cmds)
        self.assertLess(cmds.index("am start"), cmds.index("am broadcast"))   # in front first
        self.assertTrue(tv.closed)

    def test_each_failure_has_a_state_message_and_steps(self):
        r = make(FakeTv()).send_now({"tv_name": "Kitchen"})
        self.assertEqual((r["ok"], r["state"]), (False, "tv_unknown"))
        self.assertEqual(len(r["steps"]), 2)
        r = make(FakeTv(version="0.13.19")).send_now({"tv_name": "Lounge"})
        self.assertEqual(r["state"], "tv_old")
        r = make(FakeTv(version=None)).send_now({"tv_name": "Lounge"})
        self.assertEqual(r["state"], "not_installed")
        r = make(FakeTv(said="couchtv-check closed")).send_now({"tv_name": "Lounge"})
        self.assertEqual(r["state"], "tv_unreached")

        def down(ip, rec):
            raise TvError("The TV did not answer.", "lost")
        d = direct.Direct({"known": lambda: KNOWN, "identity": lambda: None, "opener": down}, sleep=lambda s: None)
        self.assertEqual(d.send_now({"tv_name": "Lounge"})["state"], "tv_unreached")

    def test_update_installs_the_newest_and_reports(self):
        tv = FakeTv(version="0.13.19")
        d = make(tv)
        self.assertEqual(d.start_update({"tv_name": "Spare bedroom"})["state"], "updating")
        import time
        for _ in range(50):
            st = d.status({"tv_name": "Spare bedroom"})
            if st["state"] != "updating":
                break
            time.sleep(0.05)
        self.assertEqual(st["state"], "updated")
        self.assertEqual(tv.installed, ["/tmp/home.apk"])
        # a TCL drops Couch TV as the home after any install (3 Dec 2026): the update must say it again, before opening it
        homes = [i for i, c in enumerate(tv.cmds) if "set-home-activity" in c and "app.couchtv.launcher/.MainActivity" in c]
        self.assertTrue(homes, tv.cmds)
        starts = [i for i, c in enumerate(tv.cmds) if c.startswith("am start") or " am start" in c]
        if starts:
            self.assertLess(homes[-1], starts[-1])
        self.assertEqual(d.status({"tv_name": "Kitchen"})["state"], "tv_unknown")


class Loopback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tv = FakeTv()
        ctx = {"known": lambda: KNOWN, "identity": lambda: None, "opener": lambda ip, rec: cls.tv}
        cls.srv, cls.port = direct.start(ctx, "0.13.20", ports=(0,))

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def call(self, path, body=None, origin="https://couchtv.joshuaseage.com", method=None, host=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_address[1]}{path}", method=method or ("POST" if body is not None else "GET"),
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Origin": origin} if origin else {}), **({"Host": host} if host else {})})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read() or b"{}"), r.headers
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}"), e.headers

    def test_hello_and_send_from_the_site(self):
        code, j, h = self.call("/v1/hello")
        self.assertEqual((code, j["setup"]), (200, True))
        self.assertEqual(h["Access-Control-Allow-Origin"], "https://couchtv.joshuaseage.com")
        code, j, _ = self.call("/v1/send-now", {"tv_name": "Spare bedroom"})
        self.assertEqual((code, j["state"]), (200, "asked"))

    def test_preflight_allows_private_network(self):
        code, _, h = self.call("/v1/send-now", method="OPTIONS")
        self.assertEqual(code, 204)
        self.assertEqual(h["Access-Control-Allow-Private-Network"], "true")

    def test_other_sites_and_no_origin_are_refused(self):
        for o in ("https://evil.example", "https://couchtv.joshuaseage.com.evil.example", None):
            code, j, _ = self.call("/v1/send-now", {"tv_name": "Lounge"}, origin=o)
            self.assertEqual((code, j["state"]), (403, "refused"))

    def test_a_rebinding_host_is_refused(self):
        code, _, _ = self.call("/v1/hello", host="evil.example")
        self.assertEqual(code, 403)

    def test_local_dev_site_is_refused_without_the_dev_env(self):
        code, j, _ = self.call("/v1/hello", origin="http://localhost:8787")
        self.assertEqual(code, 403)


if __name__ == "__main__":
    unittest.main()
