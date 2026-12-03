"""Round 2 of the 3 Dec 2026 fixes (review findings A1 to A12): the stored account id, waiting for the app, one lock per TV, a running
update keeps Setup up, the helper hosts the loopback server, dev origins only with an env var, bad bodies, translocated refusal.
No real TV: a fake TV object and temp folders."""
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ.setdefault("COUCHTV_SETUP_HOME", tempfile.mkdtemp())

from couchtv_setup import direct, placement, server  # noqa: E402
from couchtv_setup.helper import single, urlforward  # noqa: E402
from test_fix_1203 import FakeTv  # noqa: E402

TVID = "11111111-1111-4111-8111-111111111111"
KNOWN = {"192.0.2.50": {"room": "Spare bedroom", "route": "tcp", "key": "K1", "tv_id": TVID},
         "192.0.2.51": {"room": "Lounge TV", "route": "tcp"}}


def make(tv, **extra):
    ctx = {"known": lambda: KNOWN, "identity": lambda: None, "opener": lambda ip, rec: tv, **extra}
    return direct.Direct(ctx, sleep=lambda s: None)


class Matching(unittest.TestCase):
    def test_stored_account_id_needs_no_sign_in(self):
        self.assertEqual(direct.match(KNOWN, "anything", tv_id=TVID), "192.0.2.50")

    def test_name_variants(self):
        self.assertEqual(direct.match(KNOWN, "  LOUNGE "), "192.0.2.51")
        self.assertEqual(direct.match(KNOWN, "Lounge TV"), "192.0.2.51")
        self.assertEqual(direct.match(KNOWN, "spare bedroom tv"), "192.0.2.50")

    def test_the_id_is_kept_with_the_tv_and_survives_a_later_remember(self):
        import json
        from couchtv_setup import paths
        (paths.data() / "known-tvs.json").write_text(json.dumps({"192.0.2.60": {"name": "x", "room": "Den"}}))
        server._remember("192.0.2.60", tv_id="22222222-2222-4222-8222-222222222222")
        server._remember("192.0.2.60", room="Den")
        self.assertEqual(server._known()["192.0.2.60"]["tv_id"], "22222222-2222-4222-8222-222222222222")
        self.assertEqual(direct.match(server._known(), "", tv_id="22222222-2222-4222-8222-222222222222"), "192.0.2.60")


class Asking(unittest.TestCase):
    def test_queued_counts_and_a_dead_answer_is_unreached(self):
        self.assertEqual(make(FakeTv(said="couchtv-check queued")).send_now({"tv_name": "Lounge"})["state"], "asked")
        self.assertEqual(make(FakeTv(said="couchtv-check nope")).send_now({"tv_name": "Lounge"})["state"], "tv_unreached")

    def test_waits_for_the_app_to_run_not_a_fixed_pause(self):
        class Slow(FakeTv):
            n = 0

            def shell(self, cmd, timeout_s=60):
                if cmd.startswith("pidof"):
                    Slow.n += 1
                    return "" if Slow.n < 4 else "77\n"
                return super().shell(cmd, timeout_s)
        sleeps = []
        d = direct.Direct({"known": lambda: KNOWN, "identity": lambda: None, "opener": lambda ip, rec: Slow()}, sleep=sleeps.append)
        self.assertEqual(d.send_now({"tv_name": "Lounge"})["state"], "asked")
        self.assertEqual(sleeps, [0.5, 0.5, 0.5])


class Locks(unittest.TestCase):
    def test_one_lock_per_tv(self):
        lk = direct.lock_for("192.0.2.51")
        self.assertTrue(lk.acquire(blocking=False))
        try:
            self.assertEqual(make(FakeTv()).send_now({"tv_name": "Lounge"})["state"], "busy")
            self.assertEqual(make(FakeTv()).start_update({"tv_name": "Lounge"})["state"], "busy")
        finally:
            lk.release()

    def test_a_running_update_keeps_setup_up_and_a_second_press_joins(self):
        gate = threading.Event()
        installs = []

        class Held(FakeTv):
            def install(self, path, progress=lambda f: None):
                installs.append(path)
                gate.wait(5)
        d = make(Held(version="0.13.19"), get=lambda name, progress=None: {"path": "/tmp/x.apk", "version": "0.13.21"})
        self.assertEqual(d.start_update({"tv_name": "Spare bedroom"})["state"], "updating")
        self.assertTrue(d.busy())
        self.assertEqual(d.start_update({"tv_name": "Spare bedroom"})["state"], "updating")
        gate.set()
        for _ in range(60):
            if not d.busy():
                break
            time.sleep(0.05)
        self.assertFalse(d.busy())
        self.assertEqual(installs, ["/tmp/x.apk"])     # never a second install

    def test_a_setup_page_job_on_the_connected_tv_waits_for_a_send(self):
        server.S.ip = "192.0.2.99"
        lk = direct.lock_for("192.0.2.99")
        lk.acquire()
        try:
            r = server.run_job("plan-test", lambda progress: {"ok": True})
            self.assertEqual(r, {"started": "plan-test"})
            for _ in range(60):
                if not server.S.job.get("running"):
                    break
                time.sleep(0.05)
            self.assertEqual(server.S.job.get("code"), "busy")
        finally:
            lk.release()
            server.S.ip = None
            server.S.job = {"running": False}


class Hosting(unittest.TestCase):
    def test_open_step_goes_to_the_owner_of_the_ports(self):
        seen = []
        d = direct.Direct({"known": lambda: KNOWN, "identity": lambda: None, "open": lambda step, kind="": seen.append((step, kind)) or True})
        self.assertEqual(d.open_step({"step": "watch"})["state"], "opened")
        self.assertTrue(d.open_step({"step": "smart", "kind": "hue"})["ok"])
        self.assertEqual(d.open_step({"step": "bogus"})["state"], "bad_request")
        self.assertEqual(seen, [("watch", ""), ("smart", "hue")])

    def test_the_page_takes_an_open_step_as_an_intent(self):
        server._open_step("find")
        self.assertEqual(server.S.intent, "find")
        server._open_step("smart", "pool")
        self.assertEqual((server.S.intent, server.S.smart_kind), ("smart", "pool"))
        server.helper_api("intent", {"intent": "clear"})

    def test_the_helper_hosts_the_loopback_server_and_opens_links_through_a_new_main_window(self):
        from couchtv_setup.helper import app as happ
        started = []
        with mock.patch.object(direct, "start", lambda ctx, version, **k: started.append(ctx) or (None, None)):
            happ._start_direct()
        self.assertEqual(len(started), 1)
        seen = []
        with mock.patch.object(urlforward, "forward", lambda url, **k: seen.append(url) or True):
            started[0]["open"]("watch")
            started[0]["open"]("smart", "hue")
            self.assertFalse(started[0]["open"]("bogus"))
        self.assertEqual(seen, ["couchtv://watch", "couchtv://smart?kind=hue"])

    def test_the_page_does_not_host_when_the_helper_runs(self):
        with mock.patch.object(server.hsingle, "running", lambda: True), mock.patch.object(direct, "start", side_effect=AssertionError("must not start")):
            server._start_direct()


class Safety(unittest.TestCase):
    def test_dev_origins_only_with_the_env_var(self):
        with mock.patch.dict(os.environ, {"COUCHTV_SETUP_DEV": ""}):
            self.assertFalse(direct.origin_ok("http://localhost:8787"))
            self.assertTrue(direct.origin_ok("https://couchtv.joshuaseage.com"))
        with mock.patch.dict(os.environ, {"COUCHTV_SETUP_DEV": "1"}):
            self.assertTrue(direct.origin_ok("http://localhost:8787"))

    def test_bad_bodies_are_400(self):
        srv, _port = direct.start({"known": lambda: KNOWN, "identity": lambda: None}, "0", ports=(0,))[:2]
        try:
            port = srv.server_address[1]
            head = b"POST /v1/send-now HTTP/1.1\r\nHost: 127.0.0.1\r\nOrigin: https://couchtv.joshuaseage.com\r\n"
            for raw in (head + b"Content-Length: -5\r\n\r\n", head + b"Content-Length: 4000\r\n\r\n" + b"[" * 4000):
                s = socket.create_connection(("127.0.0.1", port), timeout=5)
                s.sendall(raw)
                self.assertIn(b" 400 ", s.recv(200).split(b"\r\n")[0] + b" ")
                s.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_translocated_refuses_start_with_the_computer_and_says_why(self):
        with mock.patch.object(placement, "needs_move", lambda *a, **k: True), mock.patch.dict(os.environ, {"COUCHTV_SETUP_NO_HELPER_START": "1"}):
            r = server.helper_api("on", {"autostart": True})
        self.assertEqual(r["move_first"], placement.LINE)
        self.assertFalse(r["autostart"])
        server.helper_api("off", {})

    def test_helper_running_reads_the_pid_and_never_takes_the_lock(self):
        d = Path(tempfile.mkdtemp())
        self.assertFalse(single.running(d))
        held = single.acquire(d)
        self.assertFalse(single.running(d))      # our own pid is not another helper
        held.release()
        self.assertEqual((d / single.NAME).read_text(), "", "the pid is cleared when the helper exits")
        (d / single.NAME).write_text(str(os.getppid()))   # a live process that is not us
        helper_line = lambda pid: "/Applications/Couch TV Setup.app/Contents/MacOS/couch-tv-setup --helper"
        self.assertTrue(single.running(d, cmdline=helper_line))
        self.assertFalse(single.running(d, cmdline=lambda pid: "/usr/bin/vim notes.txt"), "a reused pid is not a helper")
        self.assertTrue(single.running(d, cmdline=lambda pid: None), "an unreadable command line is trusted only as alive")
        (d / single.NAME).write_text("999999")
        self.assertFalse(single.running(d, cmdline=helper_line))


if __name__ == "__main__":
    unittest.main()
