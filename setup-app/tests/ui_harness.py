"""Runs the real Setup page server (couchtv_setup.server) on 127.0.0.1 with everything outside the computer
faked, for the browser tests and the screenshots: the finder returns the rows it is given, the TV is
tests/faketv.py, the release download and the smoothness check answer at once, Couch TV Studio is a stub
file. No TV, no adb, no network scan and no download is touched.

    h = Harness(rows=[...]); h.start(); ... h.url ... h.stop()
"""
import json
import os
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from time import sleep as real_sleep   # steps.time.sleep is patched below, and that is the same time module
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ.setdefault("COUCHTV_SETUP_HOME", tempfile.mkdtemp())

from couchtv_setup import autostart, connectall, health, homeinfo, server, steps  # noqa: E402
from faketv import FakeTv  # noqa: E402

LINK = "L" * 40


def thing(kind, name, state="ready", step=None, count=1, devices=(), address="http://192.0.2.50:8123"):
    """One thing as connectall.scan gives it (the address is the kind that must never reach the page)."""
    return {"kind": kind, "name": name, "count": count, "devices": list(devices), "address": address, "local": {"base": address},
            "state": state, "step": step}


FOUND = [thing("home_assistant", "Home Assistant", "needs_step", {"label": "Sign in once", "action": "ha_sign_in"}),
         thing("hue", "Philips Hue", "needs_step", {"label": "Press the button on the Hue bridge", "action": "hue_press_button"}, address="192.0.2.51"),
         thing("sonos", "Sonos speakers", "ready", count=3, devices=("Kitchen", "Lounge", "Study")),
         thing("chromecast", "Chromecast", "ready")]


def row(ip, label, status="ready", model=None, **kw):
    """One TV row as the finder gives it (finder.merge)."""
    t = {"ip": ip, "name": label, "model": model, "ports": [], "wireless_debugging": None, "pairing_port": None,
         "serial": None, "remote": True, "cast": False, "other": None, "adb_5555": status == "ready", "adb_unconfirmed": False,
         "android": True, "known": None, "label": label, "status": status, "android_version": "12"}
    t.update(kw)
    return t


THREE = [row("192.0.2.21", "Lounge TV 2", "ready", "AI PONT"), row("192.0.2.22", "Guest Room TV", "ready"),
         row("192.0.2.23", "Garage TV", "switch", adb_5555=False)]


class Harness:
    def __init__(self, rows=None, stub=None, kind="google", slow=0.0, features=None, partial=0.0, known=None, installed=(), found=None, latest="v0.13.15", power_manual=False):
        self.found = list(FOUND) if found is None else found   # what the Connect everything scan finds (fake)
        self.latest = latest                                   # the newest release's tag (fake), or None for offline
        self.installed = installed     # packages the pretend TV already has (an earlier Couch TV)
        self.known = known or {}       # known-tvs.json as Setup has it (the asleep cards come from it)
        self.partial = partial         # seconds the full scan takes after the TVs' own announcements are in
        self.rows = rows if rows is not None else list(THREE)
        self.stub = stub               # Couch TV Studio's answers, or None for "no account on this Setup"
        self.kind = kind
        self.slow = slow               # seconds the "download" takes, so the progress screen can be seen
        self.features = features
        self.power_opened = []             # one entry each time Setup opened the TV's power screen
        self.power_manual = power_manual   # True: the Power on step is one to do by hand (its own screen). Off, it is already Home screen.
        self.patches = []
        self.tvs = []
        self.scans = 0
        self.log = []                  # api paths the page called

    def start(self):
        # an isolated data folder per page server: the helper's config, lock and "turned off" flag are never another test's
        env = {"COUCHTV_SETUP_HOME": tempfile.mkdtemp(), "COUCHTV_SETUP_NO_BROWSER": "1", "COUCHTV_SETUP_NO_HELPER_START": "1", "COUCHTV_SETUP_STUDIO": ""}
        if self.stub is not None:
            f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
            json.dump(self.stub, f)
            f.close()
            env["COUCHTV_SETUP_STUDIO_STUB"] = f.name
        else:
            env["COUCHTV_SETUP_STUDIO_STUB"] = ""
            env["COUCHTV_SETUP_STUDIO"] = "off"      # linking is on in every build now; these pages test the page with it off
        self.patches = [mock.patch.dict(os.environ, env)]
        h = self

        def scan(**kw):
            h.scans += 1
            if h.partial and kw.get("on_partial"):
                kw["on_partial"]([dict(r) for r in h.rows[:1]])     # the announcements are in; the knocking goes on
                real_sleep(h.partial)
            return [dict(r) for r in h.rows]

        def make_tv(ip, ident, route="tcp", port=5555, allow_wait_s=45):
            tv = FakeTv(h.kind, installed=h.installed)
            tv.ip = ip
            tv.close = lambda: None
            h.tvs.append(tv)
            return tv

        def get(name, progress=lambda f, m=None: None):
            n = 10
            for i in range(n + 1):
                progress(i / n, "Downloading Couch TV (v0.13.14)")
                real_sleep(h.slow / n)
            return {"path": "/tmp/couch-tv-home.apk", "version": "0.13.14", "sha256": "a" * 64, "checked": "the release's checksum list"}

        class Said:
            def __init__(self, data): self.data = data
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n=-1): return self.data

        def urlopen(req, timeout=None, **kw):
            # the TV's phone remote app (port 5400) answers; nothing else may be asked
            url = getattr(req, "full_url", str(req))
            if ":5400/api/pair/start" in url:
                return Said(b'{"ok": true}')
            raise AssertionError("the page server asked the network for " + url)

        self.patches += [
            mock.patch.object(server.urllib.request, "urlopen", urlopen),
            mock.patch.object(server.finder, "scan", scan),
            mock.patch.object(server.finder, "knock", lambda ip, port, t=0.5: 0),   # 0 = the port answered
            mock.patch.object(server.finder, "pairing_port", lambda ip, t=2.0: None),
            mock.patch.object(server.finder, "look", lambda ip: {"kind": "android", "adb_5555": True, "android_remote": True,
                                                                 "route": "allow", "ip": ip}),
            mock.patch.object(server, "Tv", make_tv),
            mock.patch.object(server, "identity", lambda: None),
            mock.patch.object(server.release, "get", get),
            mock.patch.object(health, "speed_test", lambda tv: {"cls": "c"}),
            mock.patch.object(steps.time, "sleep", lambda s: None),
            mock.patch.object(server, "_known", lambda: dict(h.known)),
            mock.patch.object(connectall, "scan", lambda *a, **k: [dict(t) for t in h.found]),
            mock.patch.object(homeinfo, "latest_tag", lambda *a, **k: h.latest),
            mock.patch.object(server, "_remember", lambda *a, **k: None),
            mock.patch.object(server.hsingle, "running", lambda *a, **k: False),      # no real helper, no real lock
            mock.patch.object(server, "_start_helper", lambda: False),
            mock.patch.object(server.hautostart, "enable", lambda *a, **k: None),     # the helper turns itself on after a link: never a real login item
            mock.patch.object(server.hautostart, "disable", lambda *a, **k: None),
            mock.patch.object(autostart, "power_on", lambda tv, fire=None: (
                {"status": "manual", "words": "On the TV: Settings, System, Power and energy, Power on behaviour, then choose Home screen."}
                if h.power_manual else {"status": "already", "words": "The TV's Power on behaviour is already Home screen."})),
            mock.patch.object(autostart, "open_power_screen", lambda tv: (h.power_opened.append(1) or
                {"opened": True, "screen": "power", "words": autostart.SHORT_POWER, "again": autostart.OPEN_AGAIN})),
        ]
        if self.features is not None:
            self.patches.append(mock.patch.object(server, "FEATURES", self.features))
        for p in self.patches:
            p.start()
        server.S.tv = server.S.ip = server.S.route = server.S.facts = server.S.profile = None
        server.S.job = {"running": False}
        server.S.connect_things = {}
        server.S.link = server.studio.Link()
        server.S.tv_seen = server.finder.Seen()   # what an earlier test's scans found must not show here
        self.httpd = server.Httpd(("127.0.0.1", 0), server.Handler)
        server.S.httpd, server.S.port = self.httpd, self.httpd.server_address[1]
        orig = server.api

        def spy(method, path, body):
            if path not in ("/api/ping", "/api/job"):
                h.log.append(path)
            return orig(method, path, body)
        self.patches.append(mock.patch.object(server, "api", spy))
        self.patches[-1].start()
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{server.S.port}/"
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        for p in reversed(self.patches):
            p.stop()


def stub_account(name="Sam", design="Couch Original", home=None):
    """Couch TV Studio's answers for a signed in account, a TV that registers, and a finished setup."""
    return {"/v1/setup/who": {"account": {"email": "s***@example.test", "name": name}},
            "/v1/setup/handoff": {"token": "T" * 40, "account": {"email": "s***@example.test", "name": name, "design": design}},
            "/v1/setup/tv": {"tv_id": "tv_abc123", "link": LINK, "code": "CTV1-ABCD", "design": design, "home": home},
            "/v1/setup/done": {"ok": True},
            "/v1/setup/device": {"device_code": "d" * 43, "user_code": "ABCD-EFGH", "interval": 2,
                                 "verify": "https://couchtv.joshuaseage.com/link-setup"},
            "/v1/setup/device/poll": {"token": "T" * 40, "account": {"email": "s***@example.test", "name": name, "design": design}}}


def reach_done(pg, timeout=30000):
    """The Setup home. A linked TV passes Connect everything on the way (Skip for now goes to the home): skip it."""
    pg.wait_for_selector('section[data-step="done"]:not([hidden]), section[data-step="connect"]:not([hidden])', timeout=timeout)
    if pg.evaluate("(document.querySelector('section:not([hidden])') || {dataset: {}}).dataset.step") == "connect":
        pg.click("#cn-skip")
    pg.wait_for_selector('section[data-step="done"]:not([hidden])', timeout=timeout)


def open_more(pg):
    """The Setup home's More menu, open."""
    if not pg.evaluate("document.getElementById('more-menu').open"):
        pg.click("#more-menu > summary")


_SHARED = []


def chromium():
    """A browser for the tests, or None. Uses Playwright's own copy. One per process: test_ui and test_live_ui
    both ask at import, and a second sync_playwright().start() in the same thread dies with "Sync API inside the
    asyncio loop", which is why the Setup tests only failed in a full discover run (28 Nov 2026)."""
    if not _SHARED:
        _SHARED.append(_chromium())
    return _SHARED[0]


def _chromium():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None, None
    pw = sync_playwright().start()
    try:
        return pw, pw.chromium.launch()
    except Exception:
        import glob
        for path in sorted(glob.glob(os.path.expanduser("~/Library/Caches/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"))
                           + glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")), reverse=True):
            try:
                return pw, pw.chromium.launch(executable_path=path)
            except Exception:
                continue
        pw.stop()
        return None, None
