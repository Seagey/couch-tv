"""Send to TV, straight to the TV (3 Dec 2026, owner test 4.1) and Update Couch TV on the TV (4.3).

The website's Send button puts the design in the TV's inbox in the account, as it always did. What was missing: the TV
only looks in its inbox when it wakes, so the person had to press Get design. Now, when Setup is open on a computer on
the same Wi-Fi, the website tells it "send now" and Setup asks that one TV to look at once (a broadcast over ADB, the
same door the account link uses). The TV is not polled: it looks only because Setup said a design is waiting.

How the website reaches Setup: a small server on 127.0.0.1 only, on a fixed port (PORTS), that answers one website
origin (the Couch TV site, or a local dev site). A browser may call it from an https page because 127.0.0.1 is trusted
for that. Nothing on the network can reach it, a page from any other origin is refused, and it does nothing the person
did not click: it asks a TV of theirs to look at their own account's inbox, or to update Couch TV.

The answers have a `state` the page turns into words and steps:
  asked        the TV was told to look (the page then confirms from the account that it took the design)
  updated      Couch TV on the TV is now the newest
  tv_unknown   this computer does not know that TV (set up on another computer)
  tv_unreached the TV did not answer (asleep, or on another Wi-Fi)
  tv_old       Couch TV on the TV is too old for this; update it first
  not_installed Couch TV is not on that TV
  busy         Setup is already doing something for that TV
POST /v1/connect {kind} (3 Dec 2026, owner rule: a click just does the connection): connects the thing with
no screen of steps and answers {state: "connected"} or {state: "needs_you", step: {label}} (Setup's window opens then, on that step:
Home Assistant sign in, the Hue button, a Matter code).
For the editor, the answers of POST /v1/connect {kind, tv_name?, tv_id?} are:
  {ok: true, state: "connected"}                      done, nothing more for the person (show "Connected")
  {ok: true, state: "needs_you", step: {label}}       Setup's window is open on that one step (show the label, then wait)
  {ok: true, state: "found"}                          Sonos, Chromecast, AirPlay (and similar): found on the Wi-Fi, NOT connected.
                                                      Couch TV cannot play to them yet without Home Assistant, so the editor must show
                                                      "Found" for them, never "Connected" and never a green tick.
  {ok: false, state: tv_unknown | tv_unreached | tv_old | not_installed | busy | bad_request, message, steps}
The server is hosted by the helper when it runs (the always-on process), else by the open Setup page; the first to start owns the ports.
"""
import json
import os
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import finder, release, steps
from .tv import Tv, TvError

PORTS = (47641, 47642, 47643, 47644, 47645)
CHECK_INBOX_MIN = (0, 13, 21)    # the first Couch TV that answers "look now" (SetupLink check_inbox)
SITE_ORIGINS = ("https://couchtv.joshuaseage.com", "https://tvdesigner.sites.underseage.studio")
DEV_ORIGIN = re.compile(r"^http://(localhost|127\.0\.0\.1)(:\d{1,5})?$")   # only when COUCHTV_SETUP_DEV=1 (a dev build)
STEPS = ["Turn the TV on and open Couch TV.", "Open Couch TV Setup on this computer. Keep it open, on the same Wi-Fi as the TV."]


class Said(Exception):
    def __init__(self, state, message):
        super().__init__(message)
        self.state, self.message = state, message


_LOCKS = {}
_GUARD = threading.Lock()


def lock_for(ip):
    """One lock per TV address, shared by Send, Update and the Setup page's own ADB work, so two of them never talk to one TV at once."""
    with _GUARD:
        return _LOCKS.setdefault(ip, threading.Lock())


def _norm(s):
    """A TV's name as people write it: lower case, one space, and no trailing " TV" ("Spare bedroom TV" is "Spare bedroom")."""
    t = re.sub(r"\s+", " ", str(s or "")).strip().lower()
    return re.sub(r"\s+tv$", "", t).strip()


def match(known, name, tv_id=None, rows=None, key_of=None):
    """The address of the TV the website means, from what this computer knows. In order: the account's row id stored with the
    TV when it was set up here (works with no sign in), the row id kept by hash (rows/key_of), then the name the person gave it
    (case, spaces and a " TV" ending ignored). None when it is not here. Two TVs with the same name: None (never guess)."""
    hits = []
    for ip, rec in (known or {}).items():
        if not isinstance(rec, dict) or ip.startswith("?"):
            continue
        if tv_id and rec.get("tv_id") == tv_id:
            return ip
        if tv_id and rows and key_of and rec.get("key") and rows.get(key_of(rec["key"])) == tv_id:
            return ip
        n = _norm(name)
        if n and n in (_norm(rec.get("room")), _norm(rec.get("heard"))):
            hits.append(ip)
    return hits[0] if len(hits) == 1 else None


def connect(ip, rec, identity, opener=None):
    """An ADB connection the way this TV was set up. TvError when it does not answer."""
    if opener:
        return opener(ip, rec)
    if (rec or {}).get("route") == "tls":
        port = finder.connect_port(ip, 2.0)
        if not port:
            raise TvError("The TV did not answer.", "lost")
        return Tv(ip, identity, route="tls", port=port)
    return Tv(ip, identity, route="tcp", port=5555, allow_wait_s=10)


def ask_tv_to_look(tv, sleep=time.sleep):
    """Brings Couch TV to the front, waits until it is running (not a fixed pause), and asks it to look in the account's inbox now.
    The TV answers "asked" (its page is up and was told) or "queued" (the page was not ready: it looks as soon as it is). Returns the
    TV's version. Raises Said with the state the page shows."""
    ver = steps.app_version(tv, steps.HOME_PKG)
    if not ver:
        raise Said("not_installed", "Couch TV is not on that TV yet.")
    if not steps.version_at_least(ver, CHECK_INBOX_MIN):
        raise Said("tv_old", "Couch TV on that TV is " + ver + " and needs an update before Send can go straight to it.")
    steps.start_activity(tv, steps.HOME_ACT)   # in front: a TV does not look while another app is on
    for _ in range(20):                          # up to about 10 seconds for the app to be running
        if (tv.shell("pidof " + steps.HOME_PKG) or "").strip():
            break
        sleep(0.5)
    for attempt in range(3):
        out = tv.shell(f"am broadcast --include-stopped-packages -n {steps.SETUP_LINK} --ez check_inbox true") or ""
        said = re.search(r'data="couchtv-check (asked|queued)"', out)
        if said:
            return ver
        sleep(1)
    raise Said("tv_unreached", "The TV did not answer when asked to look. Open Couch TV on it and try again.")


def update_tv(tv, get=None, progress=lambda f, m=None: None):
    """Installs the newest Couch TV over the one on the TV (same signing key, so its settings stay) and opens it."""
    before = steps.app_version(tv, steps.HOME_PKG)
    if not before:
        raise Said("not_installed", "Couch TV is not on that TV yet. Run the setup first.")
    apk = (get or release.get)(release.HOME_APK, lambda f, m=None: progress(0.4 * f, m))
    progress(0.4, "Copying Couch TV to the TV")
    tv.install(apk["path"], lambda f: progress(0.4 + 0.5 * f, "Copying Couch TV to the TV" if f < 1 else "Installing it"))
    # some TVs (a TCL, 3 Dec 2026 test of 0.13.22) drop Couch TV as the preferred home when any app is installed: say it again
    try:
        tv.shell(f"cmd package set-home-activity {steps.HOME_ACT}")
    except Exception:
        pass
    steps.start_activity(tv, steps.HOME_ACT)
    return {"from": before, "to": steps.app_version(tv, steps.HOME_PKG) or apk.get("version")}


def _said(e):
    """A TvError (the TV did not answer, did not allow this computer) as the state the page shows."""
    return Said("tv_unreached", str(e) or "The TV did not answer.")


WIDGET_KINDS = {   # the editor's widget kinds (tv-designer/app/editor-1203.js CONNECT) to the kinds Setup connects
    "nowplaying": "now_playing", "upnext": "now_playing", "picks": "now_playing", "now_playing": "now_playing",
    "keep": "keep_watching", "keeprow": "keep_watching", "keep_watching": "keep_watching",
    "agent": "helper", "helper": "helper",
    "aircon": "home_assistant", "scenes": "home_assistant", "controls": "home_assistant", "camera": "home_assistant",
    "doorbell": "home_assistant", "energy": "home_assistant", "sensor": "home_assistant", "pool": "pool", "home_assistant": "home_assistant",
    "speakers": "speakers", "hue": "hue", "matter": "matter", "airtouch": "airtouch", "sonos": "sonos", "chromecast": "chromecast",
    "airplay": "airplay", "everything": "everything",
}
FAIL_STATES = ("bad_request", "tv_unknown", "busy", "error")


def setup_kind(kind):
    return WIDGET_KINDS.get(str(kind or "").strip().lower())


def _failed(s):
    out = {"ok": False, "state": s.state if s.state in FAIL_STATES else "error", "message": s.message, "steps": STEPS}
    if out["state"] != s.state:
        out["reason"] = s.state
    return out


def connect_for(kind, tv, open_step, everything=None, helper_running=False):
    """What /v1/connect does for a Setup kind, in the Setup window and in the helper alike. open_step(step, kind) opens the main window
    on one step (in the helper that is a new window through urlforward). Returns the contract's state dict; raises Said when it cannot."""
    from . import smarthome

    def needs(label, screen, skind=""):
        if not open_step(screen, skind):
            raise Said("error", "Couch TV Setup could not open its window. Open it from your apps.")
        return {"state": "needs_you", "step": {"label": label, "screen": screen}}
    sm = smarthome.SM
    if kind == "now_playing":
        from . import live
        live.music_on(tv)
        if not live.music_is_on(tv):      # connected only when the TV itself reports it working (CONNECT-CONTRACT.md)
            raise Said("error", "The TV did not let Couch TV see what is playing. Update Couch TV on the TV, then try again.")
        return {"state": "connected"}
    if kind == "keep_watching":
        from . import live
        if not live.live_state(tv, None)["keep"]["ok"]:
            raise Said("error", "The TV did not answer for Keep watching. Update Couch TV on the TV, then try again.")
        return {"state": "connected"}
    if kind == "helper":
        from .helper import config as hconfig, single as hsingle
        if helper_running or hsingle.running() or hconfig.load().get("mode") == "helper":
            return {"state": "connected"}
        return needs("Turn on extra features", "helper")
    if kind in ("sonos", "chromecast", "airplay", "speakers"):
        return {"state": "found"}      # found on the Wi-Fi; Couch TV cannot play to them yet without Home Assistant
    if kind == "home_assistant":
        return {"state": "connected"} if (sm.ha or sm.hue or sm.airtouch) else needs("Sign in once", "smart", "ha")
    if kind == "pool":
        return {"state": "connected"} if sm.ha else needs("Sign in once", "smart", "pool")
    if kind == "hue":
        return {"state": "connected"} if sm.hue else needs("Press the button on the Hue bridge", "smart", "hue")
    if kind == "matter":
        return needs("Type its code", "smart", "matter")
    if kind == "airtouch":
        if not sm.airtouch:
            try:
                smarthome.find()
                if sm.airtouch_found:
                    smarthome.airtouch_use(sm.airtouch_found[0])
            except TvError:
                pass
        return {"state": "connected"} if sm.airtouch else needs("Add by address", "smart", "airtouch")
    if kind == "everything":
        return everything() if everything else needs("Connect everything", "smart")
    raise Said("bad_request", "No such thing to connect.")


class Direct:
    """What the loopback server does. ctx supplies known(), identity(), rows(), key_of(), open(step, kind), opener and get (tests)."""

    def __init__(self, ctx, sleep=time.sleep):
        self.ctx, self.sleep = ctx, sleep
        self.update = {}     # ip -> {"state": "updating" | "updated" | "failed", ...}

    def busy(self):
        """True while an update is running: Setup does not stop itself then."""
        return any(u.get("state") == "updating" for u in list(self.update.values()))

    def _target(self, body):
        ip = match(self.ctx["known"](), body.get("tv_name"), body.get("tv_id"), self.ctx.get("rows", lambda: {})(), self.ctx.get("key_of"))
        if not ip:
            raise Said("tv_unknown", "This computer does not know that TV. Set it up with Couch TV Setup on this computer first.")
        return ip, self.ctx["known"]().get(ip)

    def _tv(self, ip, rec):
        try:
            return connect(ip, rec, self.ctx["identity"](), self.ctx.get("opener"))
        except TvError as e:
            raise _said(e) from e

    def _helper_up(self):
        """Only the Setup window is answering: start the always-on helper now (it answers from then on, with the window closed)."""
        fn = self.ctx.get("auto_helper")
        if fn:
            try:
                fn()
            except Exception:
                pass

    def send_now(self, body):
        self._helper_up()
        lock = None
        try:
            ip, rec = self._target(body)
            lock = lock_for(ip)
            if not lock.acquire(blocking=False):
                lock = None
                raise Said("busy", "Setup is busy with that TV. Try again in a moment.")
            tv = self._tv(ip, rec)
            try:
                ver = ask_tv_to_look(tv, self.sleep)
            except TvError as e:
                raise _said(e) from e
            finally:
                tv.close()
            return {"ok": True, "state": "asked", "version": ver}
        except Said as s:
            return {"ok": False, "state": s.state, "message": s.message, "steps": STEPS}
        finally:
            if lock:
                lock.release()

    def start_update(self, body):
        try:
            ip, rec = self._target(body)
        except Said as s:
            return {"ok": False, "state": s.state, "message": s.message, "steps": STEPS}
        lock = lock_for(ip)
        if not lock.acquire(blocking=False):   # check and take in one step: a second press while one runs just joins it
            return {"ok": True, "state": "updating"} if self.update.get(ip, {}).get("state") == "updating" else \
                {"ok": False, "state": "busy", "message": "Setup is busy with that TV. Try again in a moment.", "steps": STEPS}
        self.update[ip] = {"state": "updating", "progress": 0}
        threading.Thread(target=self._update, args=(ip, rec, lock), daemon=True).start()
        return {"ok": True, "state": "updating"}

    def _update(self, ip, rec, lock):
        job = self.update[ip]
        try:
            tv = self._tv(ip, rec)
            try:
                r = update_tv(tv, self.ctx.get("get"), lambda f, m=None: job.update(progress=round(f, 2)))
            finally:
                tv.close()
            job.update(state="updated", **r)
        except Said as s:
            job.update(state="failed", reason=s.state, message=s.message)
        except TvError as e:
            job.update(state="failed", reason="tv_unreached", message=str(e) or "The TV did not answer.")
        except Exception:
            job.update(state="failed", reason="failed", message="The update did not finish. Try again.")
        finally:
            lock.release()

    def status(self, body):
        try:
            ip, _ = self._target(body)
        except Said as s:
            return {"ok": False, "state": s.state, "message": s.message, "steps": STEPS}
        return {"ok": True, **self.update.get(ip, {"state": "idle"})}

    TV_KINDS = ("now_playing", "keep_watching")

    def connect_kind(self, body):
        """POST /v1/connect {kind, tv_id?, tv_name?} (coord/CONNECT-CONTRACT.md). The editor sends its widget kind; WIDGET_KINDS maps it.
        Answers only: {ok:true,state:"connected"}, {ok:true,state:"needs_you",step:{label,screen}}, {ok:true,state:"found"}, or
        {ok:false,state: bad_request | tv_unknown | busy | error} (message and steps added; `reason` keeps the finer cause)."""
        kind = setup_kind(body.get("kind"))
        fn = self.ctx.get("connect")
        if not kind or not fn:
            return {"ok": False, "state": "bad_request"}
        self._helper_up()
        lock = tv = None
        try:
            if kind in self.TV_KINDS:
                ip, rec = self._target(body)
                lock = lock_for(ip)
                if not lock.acquire(blocking=False):
                    lock = None
                    raise Said("busy", "Setup is busy with that TV. Try again in a moment.")
                tv = self._tv(ip, rec)
            return {"ok": True, **fn(kind, tv)}
        except Said as s:
            return _failed(s)
        except TvError as e:
            return _failed(_said(e))
        except Exception:
            return _failed(Said("error", "That did not work. Try again."))
        finally:
            if tv:
                tv.close()
            if lock:
                lock.release()

    def open_step(self, body):
        """The website asks this running Setup to open a step (find, watch, smart, helper) instead of launching couchtv://."""
        step = str(body.get("step") or "")
        kind = str(body.get("kind") or "")
        if step not in ("find", "watch", "smart", "helper") or not self.ctx.get("open"):
            return {"ok": False, "state": "bad_request"}
        if step == "watch" and self.ctx.get("connect") and (body.get("tv_id") or body.get("tv_name")):
            # Now playing needs nothing from the person: just do it and report back, no window
            done = self.connect_kind(dict(body, kind="now_playing"))
            if done.get("ok") and done.get("state") == "connected":
                return {"ok": True, "state": "connected"}
        try:
            ok = bool(self.ctx["open"](step, kind))
        except Exception:
            ok = False
        return {"ok": ok, "state": "opened" if ok else "failed"}


def file_ctx(open_step=None, email=lambda: None):
    """The loopback server's context for a process that has no Setup page of its own (the helper): what Setup kept on disk."""
    import hashlib
    from . import paths

    def load(name):
        try:
            v = json.loads((paths.data() / name).read_text(encoding="utf-8"))
            return v if isinstance(v, dict) else {}
        except Exception:
            return {}
    idn = []

    def identity():
        if not idn:
            from .identity import Identity
            idn.append(Identity())
        return idn[0]
    return {"known": lambda: load("known-tvs.json"), "rows": lambda: load("linked-tvs.json"), "identity": identity,
            "key_of": lambda key: hashlib.sha256(f"{key}|{email()}".encode()).hexdigest()[:32], "open": open_step, "helper": True,
            "connect": lambda kind, tv: connect_for(kind, tv, open_step, helper_running=True)}


def origin_ok(origin):
    o = str(origin or "")
    return o in SITE_ORIGINS or (os.environ.get("COUCHTV_SETUP_DEV") == "1" and bool(DEV_ORIGIN.match(o)))


def make_handler(direct, version, extra_origins=()):
    class H(BaseHTTPRequestHandler):
        server_version = "CouchTVSetup"

        def log_message(self, *a):
            pass

        def _origin(self):
            o = self.headers.get("Origin")
            return o if (origin_ok(o) or o in extra_origins) else None

        def _host_ok(self):
            host = (self.headers.get("Host") or "").split(":")[0].lower()
            return host in ("127.0.0.1", "localhost")

        def _send(self, code, obj, origin=None):
            raw = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Private-Network", "true")
            self.end_headers()
            self.wfile.write(raw)

        def do_OPTIONS(self):
            o = self._origin()
            if not o or not self._host_ok():
                return self._send(403, {"ok": False, "state": "refused"})
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", o)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Max-Age", "600")
            self.end_headers()

        def _gate(self):
            o = self._origin()
            if not o or not self._host_ok():
                self._send(403, {"ok": False, "state": "refused"})
                return None
            return o

        def do_GET(self):
            o = self._gate()
            if not o:
                return
            path = urllib.parse.urlsplit(self.path).path
            if path == "/v1/hello":
                return self._send(200, {"ok": True, "setup": True, "helper": bool(direct.ctx.get("helper")), "version": version, "can": ["send-now", "update-tv", "open", "connect"]}, o)
            self._send(404, {"ok": False, "state": "not_found"}, o)

        def do_POST(self):
            o = self._gate()
            if not o:
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n < 0:
                    raise ValueError("negative length")
                body = json.loads(self.rfile.read(min(n, 4096)).decode("utf-8") or "{}")
                body = body if isinstance(body, dict) else {}
            except (ValueError, OSError, RecursionError):   # RecursionError: a body nested thousands deep
                return self._send(400, {"ok": False, "state": "bad_request"}, o)
            path = urllib.parse.urlsplit(self.path).path
            fn = {"/v1/send-now": direct.send_now, "/v1/update-tv": direct.start_update, "/v1/update-status": direct.status, "/v1/open": direct.open_step, "/v1/connect": direct.connect_kind}.get(path)
            if not fn:
                return self._send(404, {"ok": False, "state": "not_found"}, o)
            self._send(200, fn(body), o)
    return H


def start(ctx, version, ports=PORTS, extra_origins=()):
    # returns (server, port, direct)
    """Starts the loopback server on the first free port. Returns (server, port) or (None, None) when none is free
    (then the website falls back to its steps panel)."""
    d = Direct(ctx)
    h = make_handler(d, version, extra_origins)
    for port in ports:
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), h)
        except OSError:
            continue
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        srv.direct = d
        return srv, port
    return None, None
