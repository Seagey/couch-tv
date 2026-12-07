# The page server's shape (127.0.0.1 only, a secret per run, a background job the page asks about,
# stopping by itself when the page is closed) is adapted from couch-tv-setup by killy10o10
# (couchtv_setup/server.py). MIT License, Copyright (c) 2026 killy10o10. See setup-app/THIRD-PARTY.md.
"""A small web server on this computer only (127.0.0.1, a random port) that serves the setup page
and runs the steps. Nothing else on the network can reach it.

Three locks on the API, because a web page in another tab could otherwise try to call it:
- a secret made fresh each run, put into the page and required in an X-Setup-Key header (another
  site cannot read the page to learn it, and cannot send that header without a CORS preflight,
  which this server never allows);
- the Host header must be this server's own 127.0.0.1 or localhost address, which stops a DNS
  rebinding page from reading the secret out of the page;
- an Origin header, when there is one, must be this server too.
"""
import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import errors, finder, guide, health, linkin, live, pairing, paths, release, scanlog, smarthome, steps, studio, tidy, tvprofile
from . import airplay_find
from .helper import autostart as hautostart, config as hconfig, deeplink, single as hsingle
from . import placement, direct, connectall, connectview, homeinfo
from .identity import Identity
from .tv import Tv, TvError

WEB = (Path(sys._MEIPASS) / "couchtv_setup" if getattr(sys, "frozen", False) else Path(__file__).parent) / "web"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp", ".woff2": "font/woff2"}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
SECRET = secrets.token_urlsafe(24)
OS = "mac" if sys.platform == "darwin" else "windows" if sys.platform == "win32" else "linux"
# What this Setup can do beyond the basics. The page shows a feature's button only when it is listed, so a
# build without it hides it. "link-tv" (link a TV that is already set up) is on in every build (account linking).
FEATURES = ["reset-tv", "link-tv", "live"]   # live: the finish screen's Ask AI, own AI, apps and Live cards (live.py)
ALLOW_WAIT_S = 45     # how long one try waits for Allow on the TV; the page counts it down
IDLE_S = 180         # the page asks every 20 s; this long without it means the tab is closed
FIRST_S = 600


class State:
    def __init__(self):
        self.tv = None
        self.ip = None
        self.route = None
        self.facts = None
        self.identity = None
        self.lock = threading.Lock()
        self.job = {"running": False}
        self.httpd = None
        self.port = None
        self.seen = None
        self.tv_seen = finder.Seen()    # TVs the last scans found (kept ~30 s, never shown Ready once missed)
        self.started = time.time()
        self.link = studio.Link()      # the Couch TV account, in memory only
        self.handoff = None            # a code from couchtv://setup?handoff=..., not used yet
        self.device_silent = False     # the device sign in was started by "Link this TV": no second question
        self.offer = None              # an account shown as "Link as X?", waiting for Yes (nothing used yet)
        self.device = None             # the website's Allow, being waited for
        self.health = None
        self.account_error = None      # why the account part of an install did not happen, for the last screen
        self.tv_key = None             # which TV is connected (steps.tv_key), not its address
        self.profile = None            # tvprofile of the connected TV
        self.intent = None             # "helper" when opened by couchtv://helper/on, "smart" by couchtv://smart
        self.smart_kind = ""           # the card couchtv://smart?kind=... asked for
        self.direct = None             # the loopback server the website's Send reaches (direct.py)
        self.direct_port = None
        self.connect_things = {}       # the full result of the last Connect everything scan, by kind (addresses stay here)
        self.live_apps = None          # the TV's apps as last read on the Apps on this TV sheet (live.py)


S = State()


def identity():
    if not S.identity:
        S.identity = Identity()
    return S.identity


def error_payload(e):
    """What the page gets for any error: plain words, a code, and the technical part only as `detail`
    (the page keeps it behind Details). Never a raw exception name in the words."""
    if isinstance(e, TvError):
        return e.payload()
    if isinstance(e, pairing.PairingError):
        root = e.__cause__ or e.__context__
        if root is not None and errors.is_local_network_block(root, dest=getattr(root, "dest", None)):
            msg, code, det = errors.explain(root)
            return {"error": msg, "code": code, "detail": det}
        out = {"error": str(e), "code": e.code}
        if root is not None:
            out["detail"] = errors.detail(root)
        return out
    traceback.print_exc()
    msg, code, det = errors.explain(e)
    return {"error": msg, "code": code, "detail": det}


class Httpd(ThreadingHTTPServer):
    """The page server. A browser opens six or more connections at once to load the page and its scripts; the default queue of five
    let macOS reset the extra ones, so a script (tidy.js, live.js) sometimes never loaded and the page was left half working.
    A longer queue lets them all wait their turn (28 Nov 2026: why the Setup page tests failed now and then)."""
    request_queue_size = 128


def run_job(name, fn):
    with S.lock:
        if S.job.get("running"):
            if name == "scan" and S.job.get("name") == "scan":
                return {"started": name}   # the page asked again while a scan is running: it joins that one
            raise TvError("Still busy with the last step.", "busy")
        job = S.job = {"name": name, "running": True, "progress": 0, "message": ""}

    # this job's own record, not whatever S.job is by then: a job that ends late (a step still running when a test
    # or a restart replaced S.job) must never write its result or its "done" into the next job's record
    def progress(frac, msg=None):
        job["progress"] = round(frac, 3)
        if msg:
            job["message"] = msg

    progress.job = job

    def work():
        # one thing at a time to one TV: a job on the connected TV waits out a Send or an Update that is talking to it (direct.py)
        lock = direct.lock_for(S.ip) if S.ip and name not in ("scan", "connect", "pair") else None
        try:
            if lock is not None and not lock.acquire(blocking=False):
                raise TvError("Setup is busy with that TV for a moment. Try again.", "busy")
            try:
                job["result"] = fn(progress)
            finally:
                if lock is not None and lock.locked():
                    try:
                        lock.release()
                    except RuntimeError:
                        pass
        except Exception as e:
            job.update(error_payload(e))
        finally:
            job["running"] = False

    threading.Thread(target=work, daemon=True).start()
    return {"started": name}


def need_tv():
    if not S.tv:
        raise TvError(errors.ASLEEP, "no_tv")
    return S.tv


def home_ip(body):
    ip = str(body.get("ip") or "").strip()
    if not finder.is_home_address(ip):
        raise TvError("That does not look like a TV's address on a home network (it looks like 192.0.2.10, "
                      "with your own numbers).", "bad_ip")
    return ip


def _attach(tv, ip, route):
    if S.tv:
        S.tv.close()
    S.tv, S.ip, S.route = tv, ip, route
    # another TV, or the same one again: what was said about the one before (its My TVs row, its health report)
    # never goes out under this one's name
    S.link.tv, S.health = None, None
    S.facts = steps.facts(tv)
    S.tv_key = steps.tv_key(tv)
    S.profile = tvprofile.read(tv, S.facts)
    _remember(ip, S.facts, route=route, key=S.tv_key, **_names(tv))
    try:
        if _wake_on(tv):                 # a TV the helper opens Couch TV on is connected again: the helper asks it again at once
            hconfig.add_wake_tv(_wake_entry(tv))
    except Exception:
        pass
    return {"facts": S.facts, "route": route, "profile": S.profile}


def _known():
    try:
        return json.loads((paths.data() / "known-tvs.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _names(tv):
    """How the TV is known again wherever its address moves: the name it announces on the Wi-Fi (Settings, About,
    Device name, which Cast and the Android TV Remote both use) and a hash of its serial (finder.serial_id)."""
    out = {}
    try:
        heard = tv.shell("settings get global device_name").strip()
        out["heard"] = heard if heard and heard.lower() != "null" else None
    except Exception:
        pass
    try:
        out["sid"] = finder.serial_id(tv.prop("ro.serialno"))
    except Exception:
        pass
    return out


def _save_known(k):
    try:
        (paths.data() / "known-tvs.json").write_text(json.dumps(k), encoding="utf-8")
    except OSError:
        pass


def _remember(ip, f=None, route=None, room=None, key=None, heard=None, sid=None, tv_id=None):
    """What the TV at this address turned out to be, so the list and the kind question know it next time: its model,
    kind, the way in that worked ("tls" means Wireless debugging is paired with this computer), the
    room name the person gave it ("Living room TV"), the name it announces and a hash of its serial. Addresses
    move: when another TV answers here, the room name of the one before is dropped; when this TV (same key or
    serial) was saved under another address, that record moves here with its room name."""
    k = _known()
    old = k.get(ip) or {}
    if f and (old.get("key") != key if old.get("key") else old.get("name") != f.get("name")):
        if old.get("key") and (old.get("room") or old.get("heard")):
            k["?" + old["key"]] = old   # another TV had this address: keep its record until it is found again
        old = {}
    if not old and (key or sid):
        for was in [a for a, r in k.items() if a != ip and isinstance(r, dict)
                    and ((key and r.get("key") == key) or (sid and r.get("sid") == sid))]:
            old = k.pop(was)   # the same TV on a new address: carry its room and the way in (pairing is by key)
    k[ip] = {"name": (f or {}).get("name") or old.get("name"), "kind": (f or {}).get("kind") or old.get("kind"),
             "route": route or old.get("route"), "room": room if room is not None else old.get("room"),
             "key": key or old.get("key"), "heard": heard or old.get("heard"), "sid": sid or old.get("sid"),
             "tv_id": tv_id or old.get("tv_id"), "at": time.time()}
    _save_known(k)


def _moved(rows):
    """TVs the scan found by name at a new address: their records move with them (finder.known_for)."""
    moves = [(t["moved_from"], t["ip"]) for t in rows if t.get("moved_from")]
    if not moves:
        return
    k = _known()
    for was, now in moves:
        if was in k and now not in k:
            k[now] = dict(k.pop(was), at=time.time())
    _save_known(k)


def _rows():
    try:
        return json.loads((paths.data() / "linked-tvs.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _row_name():
    """This TV in this account (a hash of both): where its My TVs row id is kept, on this computer only."""
    mail = (S.link.account or {}).get("email")
    return hashlib.sha256(f"{S.tv_key}|{mail}".encode()).hexdigest()[:32] if S.tv_key and mail else None


def _keep_row(tv_id):
    name = _row_name()
    if not name or not tv_id:
        return
    rows = _rows()
    rows[name] = tv_id
    try:
        (paths.data() / "linked-tvs.json").write_text(json.dumps(rows), encoding="utf-8")
    except OSError:
        pass


def _town_weather(town):
    """The account's town ({name, lat, lon}) as the home's weather setting, which also needs the time
    zone: the nearest Open-Meteo match for the town's name. None when it cannot be looked up."""
    if not town:
        return None
    try:
        places = place_search(town["name"])["places"]
    except TvError:
        return None
    near = sorted(places, key=lambda p: (p["lat"] - town["lat"]) ** 2 + (p["lon"] - town["lon"]) ** 2)
    if not near or abs(near[0]["lat"] - town["lat"]) > 0.5 or abs(near[0]["lon"] - town["lon"]) > 0.5:
        return None
    return {"lat": town["lat"], "lon": town["lon"], "place": town["name"], "timezone": near[0]["timezone"]}


def _register(strict=False):
    """Tells the account about the connected TV. strict: a failure is raised (the link step on the last screen
    shows it); otherwise None (a setup goes on without the account parts)."""
    known = _known().get(S.ip) or {}
    name = known.get("room") or (S.facts or {}).get("name") or "TV"
    try:
        if S.tv_key and steps.tv_key(need_tv()) != S.tv_key:
            # the connection came back by itself and another TV has the address now
            raise TvError("This computer is not connected to the TV. Find the TV again.", "no_tv")
        reg = _account(lambda: studio.register_tv(S.link, tvprofile.clean(S.profile), name, _rows().get(_row_name() or "")))
    except TvError as e:
        if strict:
            raise
        S.account_error = str(e)
        return None
    _keep_row(reg.get("tv_id"))
    if S.ip and reg.get("tv_id"):
        _remember(S.ip, tv_id=reg.get("tv_id"))   # the account's row id, kept with the TV: Send finds it by this with no sign in
    return reg


def _smart_choice(tv):
    """S7: ask only when this computer has a Home Assistant to send to this TV AND the TV already has Couch TV (a set up again, where the
    TV may hold a Home Assistant made on the TV itself, which neither Setup nor the account can see). A TV with none of our apps is sent it
    without asking. Never raises: no answer means no question, and the safe side (keep what the TV has) holds in make_home."""
    try:
        tv_id = (S.link.tv or {}).get("tv_id") or _rows().get(_row_name() or "")
        if not tv_id or smarthome.tv_section(tv_id) is None or not steps.had_couch_app(tv):
            return {"ask": False}
        return {"ask": True}
    except Exception:
        return {"ask": False}


def _account(fn):
    """A call with the account's sign in. When that ran out (2 hours, signed out on the website, a TV unlinked there)
    Setup is signed out here too and says so, so the page can offer the code again instead of failing for ever."""
    try:
        return fn()
    except TvError as e:
        if e.code == "expired":
            S.link = studio.Link()
            raise TvError("Your sign in ended. Link again with a new code from the website.", "signed_out") from e
        raise


def _offer(acct, code=None, link=None):
    """Shows an account as "Link as X?". Nothing is used up and Setup's own sign in is untouched until Yes."""
    if not (acct or {}).get("email"):
        raise TvError(studio.OLD_SITE, "studio_old")
    _drop_offer()
    S.offer = {"id": secrets.token_urlsafe(12), "account": acct, "code": code, "link": link}
    return {"ask": _offer_view()}


def _offer_view():
    if not S.offer:
        return None
    now = S.link.account if S.link.token else None
    return {"id": S.offer["id"], "account": S.offer["account"], "instead_of": now}


def _drop_offer():
    if S.offer and S.offer.get("link"):
        studio.end(S.offer["link"])
    S.offer = None


def _say_yes(offer_id):
    o = S.offer
    if not o or not secrets.compare_digest(str(offer_id or "").encode(), o["id"].encode()):
        raise TvError("That question is no longer open. Use the code again.", "no_offer")
    if S.job.get("running"):
        raise TvError("Still busy with the last step.", "busy")
    new = o["link"]
    if new is None:
        new = studio.Link()
        S.offer = None            # used once, whatever comes back
        acct = studio.handoff(new, o["code"])
        if S.job.get("running"):       # a step that began meanwhile keeps the account it began with
            studio.end(new)
            raise TvError("Still busy with the last step.", "busy")
        if acct.get("email") != o["account"]["email"]:
            studio.end(new)
            raise TvError("That code is for another account now. Use a new code.", "other_account")
    S.offer = None
    if S.link.token:
        studio.end(S.link)
    S.link, S.health, S.account_error = new, None, None
    # AirPlay 2 speakers heard on the Wi-Fi, by name only, so the editor and Rooms can pick them (lane C; in the background)
    airplay_find.report_soon(S.link.token)
    return {"account": S.link.account}


def _link_now(progress):
    """The last screen's "Link this TV": Couch TV is already on the TV, so nothing is installed. The account
    gives the TV its link (and its design), the link goes into the app over ADB, and Setup tells the account
    the TV is ready. One step for a person who finished the install before they signed in."""
    tv = need_tv()
    if not S.link.token:
        raise TvError("Sign in to your Couch TV account first.", "no_account")
    ver = steps.need_link_version(tv)          # before anything about the TV is sent
    progress(0.2, "Linking the TV to your Couch TV account")
    reg = _register(strict=True)
    progress(0.6, "Sending the link to the TV")
    new = {"link": reg["link"], "code": reg["code"]}
    try:
        took = steps.link_account(tv, new)
    except TvError:
        studio.report_done(S.link, False, ver, tvprofile.clean(S.profile), linked=new.get("said", False))
        raise
    progress(0.9, "Telling your account the TV is ready")
    reported = studio.report_done(S.link, True, ver, tvprofile.clean(S.profile), linked=took)
    return {"account": dict(_link_words(took, reported), design=reg["design"], reported=reported)}


def _link_words(took, reported, wait_s=20):
    """linked: only once it is known. The TV answered (True) and the account heard it, or the account saw the TV use
    the link. "sent": it went to the TV and the account waits for the TV to check in."""
    if took is True and reported:
        return {"linked": True, "sent": False}
    if not took:
        return {"linked": False, "sent": False}
    end = time.monotonic() + wait_s
    while reported and time.monotonic() < end:
        if studio.tv_seen(S.link):
            return {"linked": True, "sent": False}
        threading.Event().wait(4)
    return {"linked": False, "sent": True}


def _from_account(progress):
    """Registers the connected TV with the signed in account and gets what goes onto it. A failure
    here never stops the setup: Couch TV still goes on, without the account parts."""
    progress(0.26, "Linking the TV to your Couch TV account")
    reg = _register()
    if reg is None:
        return None
    people, town = studio.setup_inputs(reg["home"])
    return {"people": people, "weather": _town_weather(town), "design": reg["design"], "tv_id": reg.get("tv_id"),
            "extras": {"link": reg["link"], "code": reg["code"]}}


def place_search(q):
    """Suburb or city to latitude, longitude and time zone, with Open-Meteo's free geocoding (no key,
    no account). Only the words typed are sent."""
    q = str(q or "").strip()[:60]
    if len(q) < 2:
        return {"places": []}
    url = "https://geocoding-api.open-meteo.com/v1/search?count=5&format=json&language=en&name=" + urllib.parse.quote(q)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "couch-tv-setup"}),
                                    timeout=10, context=release._context()) as r:
            data = json.load(r)
    except Exception as e:
        raise TvError("Could not look that place up. Check the internet, or skip the weather.", "offline") from e
    out = []
    for p in data.get("results") or []:
        try:
            out.append({"place": str(p["name"])[:60], "area": ", ".join(str(x) for x in (p.get("admin1"), p.get("country")) if x)[:80],
                        "lat": float(p["latitude"]), "lon": float(p["longitude"]), "timezone": str(p.get("timezone") or "")[:60]})
        except (KeyError, TypeError, ValueError):
            continue
    return {"places": [p for p in out if p["timezone"]]}


def _studio_url():
    """Where Open Couch TV Studio goes (only a link the person opens; nothing is sent there)."""
    try:
        return studio.base()
    except TvError:
        return studio.DEFAULT_STUDIO


def helper_state():
    cfg = hconfig.load()
    return {"mode": cfg["mode"], "autostart": hautostart.is_enabled(), "intent": S.intent, "smart_kind": S.smart_kind,
            "can_autostart": True, "tvs": cfg["tvs"], "wake_tvs": cfg["wake_tvs"],
            "wake_lost": [t.get("name") or "TV" for t in cfg["wake_tvs"] if t.get("link") == "rejected"],
            "watch_off": [t.get("name") or "TV" for t in cfg["wake_tvs"] if t.get("watch_off")]}


def helper_api(name, body):
    """Extra features (Couch TV Helper): turn on, turn off, add a TV that needs it, start it now."""
    if name == "state":
        return helper_state()
    if name == "intent":
        want = body.get("intent")
        if want == "helper":
            S.intent = "helper"
        elif want == "smart":    # couchtv://smart handed to this running Setup
            kind = str(body.get("kind") or "")
            S.intent, S.smart_kind = "smart", kind if kind in deeplink.SMART_KINDS else ""
        elif want in ("find", "watch"):   # couchtv://find or couchtv://watch handed to this running Setup
            S.intent, S.smart_kind = want, ""
        elif want == "clear":    # the page took it
            S.intent, S.smart_kind = None, ""
        return {"ok": True}
    if name == "add-tv":
        ip, kind = home_ip(body), str(body.get("kind") or "")
        if not hconfig.needs_helper(kind):
            raise TvError("That TV does not need the helper.", "bad_kind")
        hconfig.add_tv(ip, kind, str(body.get("name") or ""))
        return {"ok": True}
    if name == "pair":
        return _helper_pair(body)
    if name == "wake":
        # "Keep this computer on so Couch TV opens every time the TV turns on": this TV is added to the helper (and the helper turned on),
        # or taken out. The one choice on the last screen; no technical step.
        tv = S.tv
        if tv is None:
            raise TvError("Connect to the TV first.", "no_tv")
        if body.get("on") is False:
            hconfig.remove_wake_tv(ip=S.ip, key=S.tv_key)
            hconfig.remember_untick(S.tv_key)         # their own choice for this TV: setup does not switch it on again by itself
            hconfig.remember_untick(S.ip)
            _wake_release()
            return {"on": False}
        return _apply_wake(tv, body.get("allow_helper") is True)
    if name == "on":
        want = body.get("autostart") is True
        moved = want and placement.needs_move()   # a start with the computer that points at a temporary copy would break
        if moved:
            want = False
        hconfig.turn_on(want)
        if body.get("by") != "wake":
            _helper_has_other_need()      # the person (or a link, or Connect everything) wants the helper: never the tick alone
        if want:
            hautostart.enable()
        else:
            hautostart.disable()
        S.intent = None
        if body.get("start") is not False and not os.environ.get("COUCHTV_SETUP_NO_HELPER_START"):
            _start_helper()
        out = helper_state()
        if moved:
            out["move_first"] = placement.LINE
        return out
    if name == "auto":
        return _auto_helper()
    if name == "off":
        hautostart.disable()
        hconfig.turn_off()
        return helper_state()
    raise TvError("No such step.", "404")


PIN_KINDS = ("vidaa", "panasonic", "philips", "vizio")


def _helper_pair(body):
    """A TV that shows a PIN (VIDAA, Panasonic, Philips, VIZIO): the helper's bridge asks the TV to show it ({}), then takes it back
    ({"pin": ...}), so the person types the PIN on the same screen. Answers {"step": "pin" | "none"} or {"paired": true}. The bridge is
    on this computer only; Setup sends its own pairing key."""
    ip, kind = home_ip(body), str(body.get("kind") or "")
    if kind not in PIN_KINDS:
        raise TvError("That TV does not ask for a PIN.", "bad_kind")
    cfg = hconfig.load()
    state = hconfig.read_bridge_state()
    if state["external"]:
        raise TvError("A bridge that is not the helper's runs on this computer, so the helper's own TVs are not served. Stop that bridge, "
                      "then open Couch TV Setup again.", "bridge_not_ours")
    port = state["port"] or cfg["port"]
    tv_id = hconfig.bridge_tv_id(_known(), cfg, ip)
    if not tv_id:
        raise TvError("Set up the helper for this TV first.", "no_helper_tv")
    payload = {}
    pin = body.get("pin")
    if pin is not None:
        pin = str(pin).strip()
        if not re.fullmatch(r"[0-9]{3,8}", pin):
            raise TvError("Type the digits the TV shows.", "bad_pin")
        payload["pin"] = pin
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/{kind}/pair?tv={urllib.parse.quote(tv_id)}",
                                 data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + (cfg.get("pairing_key") or "")})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            out = json.loads(r.read(20000).decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as e:
        try:
            said = json.loads(e.read(5000).decode("utf-8", "replace"))
        except Exception:
            said = {}
        raw = str(said.get("error") or said.get("message") or "").lower()
        if "unknown tv" in raw or e.code in (404, 502, 503):
            raise TvError("The helper is still starting. Try again in a moment.", "helper_starting") from None     # it reads its TVs at start
        if "pin" in raw and ("digit" in raw or "4" in raw):
            raise TvError("Type the digits the TV shows.", "bad_pin") from None
        raise TvError("The TV did not take that. Look at the PIN on the TV and type it again.", "pair_refused") from None
    except Exception:
        raise TvError("The helper is still starting. Try again in a moment.", "helper_starting") from None
    if out.get("paired"):
        return {"paired": True}
    return {"step": out.get("step") or "pin"}


def _apply_wake(tv, allow_helper=False):
    """The Keep this computer on tick, applied: this TV is added to the helper's watch list and the helper is turned on (with start
    with the computer on). Used by the tick on every screen and by the end of setup itself (autostart.wake_default), so the helper
    watches this TV without anyone pressing Done. A person who turned the helper off is left alone unless they tick it again."""
    if hconfig.load()["declined"]:
        if allow_helper is not True:
            return {"on": False, "declined": True}      # the person turned the helper off: only an explicit tick turns it back on
        hconfig.turn_on(False)
    hconfig.add_wake_tv(_wake_entry(tv))
    before = hconfig.load()
    had = before["mode"] == "helper" and before["autostart"]
    out = _auto_helper(by_wake=True)
    if not had and hconfig.load()["autostart"]:
        cfg = hconfig.load()
        cfg["wake_autostart"] = True            # this tick made the start up item: unticking, Undo and Remove take it away
        hconfig.save(cfg)
    # the helper may already be running from before: it takes the new TV from helper.json on its next half minute
    return {"on": True, "helper": out}


def _wake_release():
    """The last TV the helper opens Couch TV on is gone (unticked, or Undo): take away the start up item the tick made, unless
    the helper is wanted for something else (a Samsung, LG or Roku TV, or the person turned start with the computer on themselves)."""
    try:
        cfg = hconfig.load()
        if cfg["wake_tvs"] or cfg["tvs"] or not cfg.get("wake_autostart"):
            return False
        hautostart.disable()                    # ~/Library/LaunchAgents/app.couchtv.helper.plist on a Mac, the same on other systems
        cfg["autostart"], cfg["mode"], cfg["wake_autostart"] = False, "once", False
        hconfig.save(cfg)
        # the running helper (and its bridge child) sees mode "once" with no TV left on its next look and quits
        return True
    except Exception:
        return False


def _wake_entry(tv):
    """What the helper needs to find this TV again: the address, the way in, and how it is known by name."""
    k = _known().get(S.ip) or {}
    entry = {"ip": S.ip, "route": S.route, "port": getattr(tv, "port", 5555), "name": k.get("room") or k.get("name") or "TV",
             "key": S.tv_key or k.get("key"), "sid": k.get("sid"), "heard": k.get("heard")}
    try:                                       # set up with the Home button watch: the helper puts it back if Android drops it
        if steps.WATCH.split("/")[0] in steps._packages(tv) and re.search(r"app\.couchtv\.launcher/[A-Za-z0-9_.]*FireWatch",
                                                                         tv.shell("settings get secure enabled_accessibility_services") or ""):
            entry["watch"] = True
    except Exception:
        pass
    return entry


def _wake_on(tv):
    """Is this TV already one the helper opens Couch TV on?"""
    try:
        return any(t["ip"] == S.ip or (S.tv_key and t.get("key") == S.tv_key) for t in hconfig.load()["wake_tvs"])
    except Exception:
        return False


def _helper_has_other_need():
    """Something besides the Keep this computer on tick wants the helper running: the start up item is no longer the tick's alone."""
    try:
        cfg = hconfig.load()
        if cfg.get("wake_autostart"):
            cfg["wake_autostart"] = False
            hconfig.save(cfg)
    except Exception:
        pass


def _auto_helper(by_wake=False):
    """Turns the helper on by itself, with start with the computer on, so nobody has to hunt for it. Called only after a TV is linked,
    when Connect everything is pressed, or when the website's connect or send-now finds only this window running: never before.
    Not when the person turned it off themselves. From a temporary copy (Downloads) the helper still starts for this session and
    the answer carries the one line about moving the app (the login item needs the move). Never raises."""
    try:
        if not by_wake:
            _helper_has_other_need()          # a linked TV's designs, Connect everything, the website's send now
        cfg = hconfig.load()
        if cfg["declined"]:
            return {"on": False, "declined": True}
        if cfg["mode"] == "helper" and cfg["autostart"] and hsingle.running():
            return {"on": True, "already": True}
        keep = (S.intent, S.smart_kind)      # a link waiting for the page is not lost
        out = helper_api("on", {"autostart": True, "by": "wake"} if by_wake else {"autostart": True})
        S.intent, S.smart_kind = keep
        return {"on": out.get("mode") == "helper", "autostart": out.get("autostart"), "move_first": out.get("move_first")}
    except Exception:
        return {"on": False}


def _start_helper():
    """The helper is the same program started with --helper, apart from this page."""
    import subprocess
    if hsingle.running():
        return False   # one helper at a time: the one running keeps going
    exe = [sys.executable, "--helper"] if getattr(sys, "frozen", False) else [sys.executable, "-m", "couchtv_setup", "--helper"]
    subprocess.Popen(exe, stdin=subprocess.DEVNULL)
    return True


def api(method, path, body):
    S.seen = time.time()
    if path == "/api/ping":
        return {"ok": True}
    if path.startswith("/api/helper/"):
        return helper_api(path[len("/api/helper/"):], body)
    if path == "/api/info":
        return {"os": OS, "connected": bool(S.tv), "facts": S.facts, "route": S.route, "ip": S.ip, "profile": S.profile,
                "helper": helper_state(), "placement": placement.info(), "features": FEATURES, "studio": _studio_url()}
    if path == "/api/reset-tv":
        # "Set up another TV": forget everything that belongs to the TV just done (the connection, its facts,
        # its health report, its row in the account). The sign in and the helper stay as they are.
        if S.job.get("running"):
            raise TvError("Still busy with the last step. Wait for it to finish, then set up another TV.", "busy")
        if S.tv:
            try:
                S.tv.close()
            except Exception:
                pass
        S.tv = S.ip = S.route = S.facts = S.profile = S.live_apps = None
        S.health = None
        S.link.tv = None
        S.job = {"running": False}
        return {"ok": True}
    if path == "/api/quit":
        if S.job.get("running"):
            raise TvError("Still busy with the last step. Wait for it to finish, then close.", "busy")
        threading.Timer(0.5, S.httpd.shutdown).start()
        return {"ok": True}
    if path == "/api/job":
        return S.job
    if path == "/api/known-tvs":
        # The TVs this computer has set up before, with no network scan: Take Couch TV off a TV offers these first.
        out = []
        for ip, k in _known().items():
            if isinstance(k, dict) and finder.is_home_address(str(ip)):
                name = re.sub(r"[\x00-\x1f\x7f<>]", "", str(k.get("room") or k.get("name") or "TV"))[:40] or "TV"
                out.append({"ip": str(ip), "name": name})
        return {"tvs": out}
    if path == "/api/scan":
        def scan(p):
            fake = os.environ.get("COUCHTV_SETUP_FAKE_SCAN")

            def enrich(tvs):
                for t in tvs:
                    t["profile"] = tvprofile.guess(t)
                    t["route"] = guide.route_for(t)
                return tvs

            def early(rows):
                # the TVs' own announcements are in: show them while the knocking goes on
                p.job["partial"] = {"tvs": S.tv_seen.apply(enrich(rows), partial=True)}
            diag = {}
            if fake:
                # development and screenshots: recorded answers ({"heard", "knocks", "dial", "confirmed"}),
                # merged exactly as a real scan would be, and nothing is sent on the network
                with open(fake, encoding="utf-8") as f:
                    rec = json.load(f)
                time.sleep(float(rec.get("delay", 0.5)))
                tvs = finder.merge(rec.get("heard", []), [tuple(k) for k in rec.get("knocks", [])], rec.get("dial", {}),
                                   _known(), rec.get("confirmed", {}))
                diag["networks"] = []
            else:
                try:
                    tvs = finder.scan(known=_known(), on_partial=early, diag=diag, hints=S.tv_seen.ips())
                except Exception as e:
                    diag.setdefault("error", str(getattr(e, "code", "") or "scan_failed"))
                    scanlog.write(diag)
                    raise
            tvs = S.tv_seen.apply(enrich(tvs))
            known = _known()
            if not fake:
                _moved(tvs)
                known = _known()
                diag["shown"] = [{"ip": t["ip"], "status": t["status"], "stale": bool(t.get("stale"))} for t in tvs]
                scanlog.write(diag)
            # TVs set up from here before that cannot be seen now: the page names them and says how to wake them
            return {"tvs": tvs, "networks": diag.get("networks", []), "asleep": finder.asleep(tvs, known)}
        return run_job("scan", scan)
    if path == "/api/guide":
        row = body.get("row") if isinstance(body.get("row"), dict) else {}
        wireless = body.get("wireless") if isinstance(body.get("wireless"), bool) else None
        kind = "fire" if body.get("kind") == "fire" else None
        android = row.get("android_version") or body.get("android")
        route = str(body.get("route") or "") or guide.route_for(row, android, kind, wireless)
        if route not in ("ready", "pair", "allow", "fire", "choose"):
            route = "choose"
        return {"route": route, "steps": guide.steps(route, android, bool(body.get("google_tv")))}
    if path == "/api/name-tv":
        ip = home_ip(body)
        room = str(body.get("room") or "").strip()[:30]
        _remember(ip, room=room or None)
        return {"ok": True}
    if path == "/api/account":
        return {"mode": studio.mode(), "studio": studio.base() if studio.mode() == "live" else None,
                "account": S.link.account if S.link.token else None, "ask": _offer_view(),
                "intent": S.intent, "smart_kind": S.smart_kind, "screen": screen_for_intent(S.intent),
                "handoff": bool(S.handoff), "tv": S.link.tv and {k: S.link.tv.get(k) for k in ("tv_id", "design")}}
    if path == "/api/link-tv":
        return run_job("link", _link_now)
    if path in ("/api/handoff", "/api/handoff-in"):
        code = studio.read_code(body.get("code"))
        if path == "/api/handoff-in":
            S.handoff = code or S.handoff   # from a second copy opened by a link: the page picks it up
            return {"ok": bool(code)}
        code = code or S.handoff
        S.handoff = None
        c, acct = studio.who(code)          # looked at, not used: the page asks "Link as X?"
        return _offer(acct, code=c)
    if path == "/api/link-yes":
        return _say_yes(body.get("id"))
    if path == "/api/link-no":
        _drop_offer()
        return {"ok": True}
    if path == "/api/device/start":
        S.device = studio.Link()
        # silent: the person pressed "Link this TV" here and says Yes on the website ("Is this your TV?"), so
        # Setup does not ask again when the website answers (no codes, mockup 1 of 27 Nov 2026)
        S.device_silent = body.get("silent") is True
        return studio.device_start(S.device, body.get("tv_name"))
    if path == "/api/device/poll":
        if not S.device:
            raise TvError("Start signing in first.", "no_device")
        got = studio.device_poll(S.device)
        if got.get("pending"):
            return got
        link, S.device = S.device, None
        if S.device_silent:
            S.device_silent = False
            if S.job.get("running"):
                studio.end(link)
                raise TvError("Still busy with the last step. Try Link this TV again in a moment.", "busy")
            if S.link.token:
                studio.end(S.link)
            S.link, S.health, S.account_error = link, None, None
            return {"account": S.link.account}
        try:
            return _offer(link.account, link=link)
        except TvError:
            studio.end(link)
            raise
    if path == "/api/sign-out":
        if S.job.get("running"):
            raise TvError("Still busy with the last step.", "busy")
        studio.end(S.link)
        _drop_offer()
        S.link, S.health = studio.Link(), None
        return {"ok": True}
    if path == "/api/profile":
        need_tv()
        return {"profile": S.profile}
    if path == "/api/compatibility/preview":
        from . import compatibility
        with S.lock:
            if S.job.get("running"):
                raise TvError("Still busy with the last step. Try saving the report when it finishes.", "busy")
            tv = need_tv()
            lock = direct.lock_for(S.ip)
            if not lock.acquire(blocking=False):
                raise TvError("Setup is busy with that TV for a moment. Try again.", "busy")
            facts = S.facts
        try:
            report = compatibility.collect(tv, facts)
            with S.lock:
                if S.tv is not tv:
                    raise TvError("The connected TV changed. Read the report again.", "tv_changed")
                return {"report": report}
        finally:
            lock.release()
    if path == "/api/health/preview":
        # what a health report would hold, shown in full before the person says yes
        tv = need_tv()
        S.health = health.health_report(tv, (S.facts or {}).get("installed") or {})
        return {"report": S.health, "can_send": bool(S.link.token and S.link.tv)}
    if path == "/api/health/send":
        if body.get("yes") is not True or not S.health:
            raise TvError("Look at the report first, then press Send.", "no_ok")
        out = _account(lambda: studio.send_health(S.link, S.health))
        S.health = None
        return out
    if path == "/api/look":
        ip = home_ip(body)
        r = finder.look(ip)
        r["known"] = _known().get(ip)
        return r
    if path == "/api/pairing-port":
        ip = home_ip(body)
        return {"port": finder.pairing_port(ip, 2.0)}
    if path == "/api/pair":
        ip = home_ip(body)
        code, port = str(body.get("code") or ""), int(body.get("port") or 0)
        if not 0 < port < 65536:
            raise TvError("Type the port: the numbers after the colon under \"IP address & Port\" on the TV.", "bad_port")

        def pair(progress):
            ident = identity()
            progress(0.1, "Pairing with the code")
            pairing.pair(ip, port, code, ident.cert, ident.key, ident.public_text)
            progress(0.5, "Paired. Looking for the TV's Wireless debugging port")
            cport = None
            for _ in range(5):
                cport = finder.connect_port(ip, 2.0)
                if cport:
                    break
            if not cport:
                return {"paired": True, "need_port": True}
            progress(0.8, "Connecting")
            return _attach(Tv(ip, ident, route="tls", port=cport), ip, "tls")
        return run_job("pair", pair)
    if path == "/api/connect-tls":
        ip = home_ip(body)
        port = int(body.get("port") or 0)
        if not 0 < port < 65536:
            raise TvError("Type the port shown under \"IP address & Port\" on the Wireless debugging screen.", "bad_port")
        return run_job("connect", lambda p: _attach(Tv(ip, identity(), route="tls", port=port), ip, "tls"))
    if path == "/api/connect":
        ip = home_ip(body)

        kind = str(body.get("kind") or "")
        try:
            tried = max(0, int(body.get("tried") or 0))
            wait = min(max(int(body.get("wait") or ALLOW_WAIT_S), 10), 60)
        except (TypeError, ValueError):
            tried, wait = 0, ALLOW_WAIT_S

        def connect(progress):
            progress(0.2, "Waiting for you to press Allow on the TV")
            r = finder.knock(ip, 5555, 2.0)
            if r and errors.is_local_network_block(r, dest=ip):
                raise finder.blocked(r)
            if r and finder.went_quiet(r):
                # no answer at all: a TV asleep in standby (or gone to a new address), not a switch left off
                raise TvError(errors.ASLEEP, "timeout", errors.detail(r))
            if r:
                raise TvError("The TV is not letting computers in. Check USB debugging (on Fire TV: ADB debugging) "
                              "is switched on, as in the steps, then try again.", "closed", errors.detail(r),
                              fix=steps.next_fix(kind, ip in _known(), tried, closed=True))
            try:
                return _attach(Tv(ip, identity(), route="tcp", port=5555, allow_wait_s=wait), ip, "tcp")
            except TvError as e:
                if e.code == "not_allowed":
                    # Never a dead end: the page walks through the real fixes, then the phone route.
                    e.extra["fix"] = steps.next_fix(kind, ip in _known(), tried)
                raise
        return run_job("connect", connect)
    if path == "/api/plan":
        tv = need_tv()
        return {"items": steps.plan(tv, S.facts, ambient_off=bool(body.get("ambient_off", False)),
                                    ontv_home_off=bool(body.get("ontv_home_off", True))), "facts": S.facts,
                "smart_choice": _smart_choice(tv)}
    if path.startswith("/api/live/"):
        return live.route(path[len("/api/live/"):], body, S, need_tv)
    if path.startswith("/api/perms/"):
        from . import widgetperms
        return widgetperms.route(path[len("/api/perms/"):], body, need_tv(), run_job)
    if path.startswith("/api/tidy/"):
        return tidy.route(path[len("/api/tidy/"):], body, need_tv(), run_job)
    if path == "/api/place":
        return place_search(body.get("q"))
    if path == "/api/setup":
        tv = need_tv()
        people = [str(x) for x in (body.get("people") or []) if isinstance(x, str)]
        weather = body.get("weather") if isinstance(body.get("weather"), dict) else None
        ambient_off = bool(body.get("ambient_off", False))   # off unless asked (the Tidy up step owns this switch)
        ontv_off = bool(body.get("ontv_home_off", True))
        restart_test = body.get("restart_test") is True      # asked in the plan screen, off unless ticked
        sleep_test = body.get("sleep_test") is not False     # asked in the plan screen, ticked unless the person unticked it

        def setup(progress):
            from . import autostart
            autostart.wake_if_asleep(tv, to_home=False)    # a TV in standby (still answering ADB) is woken before anything else
            if not ontv_off and steps.ontv_home(tv)["takes_home"]:
                r = steps.make_home(tv, "", ontv_home_switch_off=False)
                r["apk"] = {"version": "none", "sha256": "", "checked": "nothing installed"}
                return r
            apk = release.get(release.HOME_APK, lambda f, m=None: progress(0.25 * f, m))
            S.account_error = None
            acct = _from_account(progress) if S.link.token else None
            ppl, wx = people, weather
            if acct:
                a_people, a_weather = acct["people"], acct["weather"]
                ppl = a_people or people          # the account's people win over names typed here
                wx = a_weather or weather
            try:
                r = steps.make_home(tv, apk["path"], ambient_off=ambient_off, people=ppl, weather=wx,
                                    ontv_home_switch_off=ontv_off, progress=lambda f, m=None: progress(0.27 + 0.73 * f, m),
                                    account=acct and acct["extras"],
                                    smart=smarthome.tv_section(acct and acct.get("tv_id")),
                                    replace_ha=body.get("replace_ha") is True)   # N12: only this TV's room, only a TV set up here
            except Exception:
                if acct:
                    studio.report_done(S.link, False, None, tvprofile.clean(S.profile), linked=acct["extras"].get("said", False))
                raise
            r["apk"] = {k: apk[k] for k in ("version", "sha256", "checked")}
            if r.get("front"):
                from . import autostart       # the real test: a sleep and wake, with the repair if Couch TV did not come back
                progress(0.985, "Testing a sleep and wake")
                r.setdefault("autostart", {})["test"] = autostart.test_and_repair(tv, agree=sleep_test)
                if restart_test:
                    progress(0.99, "Testing a full restart")
                    r["autostart"]["restart"] = autostart.restart_test(tv, True)
                r["autostart"]["wake_default"] = autostart.wake_default(tv, r["autostart"]["test"], r["autostart"].get("restart"))
                r["autostart"]["helper_declined"] = bool(hconfig.load()["declined"])
                r["autostart"]["unticked"] = hconfig.was_unticked(S.tv_key, S.ip)      # the person's own choice for this TV, kept
                if (r["autostart"]["wake_default"] and not r["autostart"]["helper_declined"] and not _wake_on(tv)
                        and not r["autostart"]["unticked"]):
                    # Switch-on by the Helper is part of setup (4 Dec 2026): applied here, not when someone presses Done
                    try:
                        said = _apply_wake(tv)
                        r["autostart"]["move_first"] = ((said or {}).get("helper") or {}).get("move_first")    # run from Downloads: no start-up item yet
                    except Exception:
                        pass
                r["autostart"]["wake_on"] = _wake_on(tv)
            if r.get("front"):
                progress(0.99, "Measuring how smoothly this TV draws Couch TV")
                try:
                    S.profile = dict(S.profile or {}, speed=health.speed_test(tv), couchtv=apk.get("version"))
                    r["speed"] = S.profile["speed"]
                except Exception:
                    r["speed"] = None
            if acct:
                took = r.get("link") or False
                reported = studio.report_done(S.link, r.get("front"), apk.get("version"), tvprofile.clean(S.profile),
                                              linked=took or acct["extras"].get("said", False))
                r["account"] = dict(_link_words(took, reported), design=acct["design"] if took else None,
                                    people=len(ppl or []), town=(acct["weather"] or {}).get("place"), reported=reported,
                                    error=(r.get("link_error") or {}).get("error"))
            elif S.account_error:
                r["account_error"] = S.account_error
            return r
        return run_job("setup", setup)
    if path == "/api/power/open":
        # the One thing to do on the TV screen: open the closest settings screen (autostart.open_power_screen); Couch TV must be in front
        from . import autostart
        return autostart.open_power_screen(need_tv())
    if path == "/api/check":
        tv = need_tv()
        return run_job("check", lambda p: steps.check_home(tv))
    if path == "/api/remote":
        tv = need_tv()

        def remote(progress):
            apk = release.get(release.ONTV_APK, lambda f, m=None: progress(0.3 * f, m))
            return steps.phone_remote(tv, apk["path"], S.facts, lambda f, m=None: progress(0.3 + 0.7 * f, m))
        return run_job("remote", remote)
    if path == "/api/remote/code":
        need_tv()
        req = urllib.request.Request(f"http://{S.ip}:5400/api/pair/start", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            # the TV answered: say what it said (429 after too many wrong codes: "Wait 10 min, then try again.")
            try:
                said = (json.loads(e.read().decode("utf-8", "replace")) or {}).get("error")
            except Exception:
                said = None
            if said:
                raise TvError(str(said)[:200], "remote_locked" if e.code == 429 else "remote_said") from e
            raise TvError("The phone remote app on the TV is not answering. Open Couch TV on the TV once, then try again.",
                          "remote_down") from e
        except Exception as e:
            raise TvError("The phone remote app on the TV is not answering. Open Couch TV on the TV once, then try again.",
                          "remote_down") from e
    if path == "/api/debug-off":
        tv = need_tv()
        steps.debugging_off(tv, S.route)
        S.tv, S.health = None, None
        return {"ok": True}
    if path == "/api/undo/plan":
        return steps.undo_plan(need_tv())
    if path == "/api/undo":
        tv = need_tv()
        ip, key = S.ip, S.tv_key

        def undo_job(p):
            try:
                hconfig.remove_wake_tv(ip=ip, key=key)   # first: the helper stops looking after this TV, so it cannot answer a Fix it for me while Undo runs
            except Exception:
                pass
            try:
                return steps.undo(tv, p)
            finally:
                try:
                    hconfig.remove_wake_tv(ip=ip, key=key)   # the helper stops opening Couch TV on this TV, even if an uninstall failed
                except Exception:
                    pass
                _wake_release()
        return run_job("undo", undo_job)
    if path == "/api/connect/scan":
        return run_job("connect-scan", _connect_scan)
    if path == "/api/connect/run":
        return _connect_run(body)
    if path == "/api/connect/hue":
        return run_job("connect-hue", _connect_hue)
    if path == "/api/home":
        return run_job("home-status", _home_status)
    if path == "/api/update":
        tv = need_tv()
        return run_job("update", lambda p: _update_tv(tv, p))
    if path.startswith("/api/smart/"):
        return smart_api(path[len("/api/smart/"):], body)
    raise TvError("No such step.", "404")


# ---- Connect everything (connectall engine, INTEGRATE.md) and the home screen's TV card. The full scan stays here; only public() leaves.
def _connect_account():
    name = ((_known().get(S.ip) or {}).get("room") if S.ip else None) or (S.facts or {}).get("name")
    return connectview.account_dict(S.link.tv if S.link.token else None, name)


def _connect_scan(progress):
    progress(0.1, "Looking on your Wi-Fi")
    found = connectall.scan()
    S.connect_things = {t["kind"]: t for t in found}
    return {"things": connectview.rows(connectview.combine(found, _connect_account()))}


def _connect_run(body):
    kind = str(body.get("kind") or "")
    thing = S.connect_things.get(kind)
    if not thing:
        raise TvError("Look on your Wi-Fi again first.", "no_scan")
    r = connectall.connect(thing, port=S.port)
    url = r.get("open_url")
    if url and not os.environ.get("COUCHTV_SETUP_NO_BROWSER"):
        webbrowser.open(url)       # the sign in address stays on this computer; the page never gets it
    out = connectall.public_result(r)
    out["opened"] = bool(url)
    return out


def _connect_hue(progress):
    thing = S.connect_things.get("hue")
    if not thing:
        raise TvError("Look on your Wi-Fi again first.", "no_scan")
    progress(0.2, "Waiting for the button")
    r = connectall.connect(thing, finish=True)
    if r.get("status") == "connected":
        thing["state"] = "connected"
    return connectall.public_result(r)


def _home_status(progress):
    """The TV card: Couch TV's version on the connected TV against the newest release (homeinfo.status)."""
    if not S.tv:
        return homeinfo.status(None, None)
    try:
        have = steps.app_version(S.tv, steps.HOME_PKG)
    except Exception:
        have = None
    out = homeinfo.status(have, homeinfo.latest_tag(), direct.CHECK_INBOX_MIN)
    out["name"] = ((_known().get(S.ip) or {}).get("room") if S.ip else None) or (S.facts or {}).get("name")
    return out


def _update_tv(tv, progress):
    r = direct.update_tv(tv, None, progress)
    return {"ok": True, **r}


def _connect_everything():
    """Connect everything for /v1/connect: connected only when something is truly connected and nothing waits for the person;
    only speakers found is "found" (they play through Home Assistant); nothing found is an error."""
    found = connectall.scan()
    S.connect_things = {t["kind"]: t for t in found}
    waiting, got, seen = [], 0, 0
    for t in found:
        r = connectall.connect(t, port=S.port)
        if r["status"] == "needs_step":
            waiting.append((t["kind"], r.get("person")))
        elif r["status"] == "connected":
            got += 1
        elif r["status"] == "found":
            seen += 1
    if waiting:
        k = waiting[0][0]
        _open_step("smart", {"home_assistant": "ha", "hue": "hue", "matter": "matter"}.get(k, ""))
        return {"state": "needs_you", "step": {"label": waiting[0][1] or "Finish", "screen": "smart"}}
    if got:
        return {"state": "connected"}
    if seen:
        return {"state": "found"}
    raise direct.Said("error", "Nothing found on your Wi-Fi.")


def _direct_connect(kind, tv):
    return direct.connect_for(kind, tv, _open_step, everything=_connect_everything)


SCREENS = {"smart": "smart", "find": "find", "watch": "find", "helper": "extras"}


def screen_for_intent(intent):
    """The Setup screen a website button lands on, with no home screen in between (smart home step, TV search, extra features)."""
    return SCREENS.get(intent or "")


# ---- the Smart home step (smarthome.py; lane B, 28 Nov 2026). Nothing here touches a TV: it is all the home Wi-Fi and the account.
def smart_api(name, body):
    if name == "state":
        out = {**smarthome.view(), "choices": smarthome.choices(), "account": None}
        if S.link.token:
            try:
                out["account"] = _account(lambda: smarthome.account(S.link))
            except TvError as e:
                out["account_error"] = str(e)
        out["air_from_ha"] = smarthome.air_from_ha(out.get("account"))
        return out
    if name == "find":
        return run_job("smart-find", smarthome.find)
    if name == "ha-start":
        url = smarthome.ha_start(body.get("base"), S.port)
        if not os.environ.get("COUCHTV_SETUP_NO_BROWSER"):
            webbrowser.open(url)
        return {"opened": True}
    if name == "ha-token":
        base, token = body.get("base"), body.get("token")
        return run_job("smart-ha", lambda p: smarthome.ha_use(base, token))
    if name == "ha-trust-new":
        return {"ok": smarthome.forget_tls_pin(body.get("base"))}
    if name == "hue":
        addr = body.get("address")
        return run_job("smart-hue", lambda p: smarthome.hue_pair(addr))
    if name == "airtouch":
        addr = body.get("address")
        return run_job("smart-airtouch", lambda p: smarthome.airtouch_use(addr))
    if name == "matter":
        code = body.get("code")
        tv = S.tv

        def add(progress):
            # the TV this Setup is connected to, when it has the on-TV app (it is then the Matter controller); else this computer's Helper
            if tv is not None and body.get("on") != "computer":
                try:
                    has = steps.ONTV_PKG in steps._packages(tv)
                except Exception:
                    has = False
                if has:
                    progress(0.2, "Adding it on the TV")
                    return smarthome.matter_add_tv(tv, code)
            progress(0.2, "Adding it on this computer")
            return smarthome.matter_add(code, progress)
        return run_job("smart-matter", add)
    if name == "save":
        tvs = body.get("tvs")

        def save(progress):
            progress(0.2, "Saving to your account")
            _account(lambda: smarthome.report(S.link))
            return _account(lambda: smarthome.save(S.link, tvs))
        return run_job("smart-save", save)
    if name == "forget":
        smarthome.SM.reset()
        return smarthome.view()
    raise TvError("No such step.", "404")


class Handler(BaseHTTPRequestHandler):
    server_version = "couch-tv-setup"
    sys_version = ""

    def log_message(self, fmt, *args):
        if os.environ.get("COUCHTV_SETUP_DEBUG"):
            super().log_message(fmt, *args)

    def _send(self, code, data, ctype="application/json"):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy", CSP)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _host_ok(self):
        allowed = {f"127.0.0.1:{S.port}", f"localhost:{S.port}"}
        if (self.headers.get("Host") or "") not in allowed:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in {f"http://{h}" for h in allowed}

    def _api(self, method):
        if not self._host_ok() or not secrets.compare_digest(self.headers.get("X-Setup-Key") or "", SECRET):
            return self._send(403, {"error": "not this page"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > 65536:
            return self._send(413, {"error": "too big"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            if not isinstance(body, dict):
                body = {}
        except ValueError:
            body = {}
        try:
            self._send(200, api(method, self.path.split("?")[0], body))
        except (TvError, pairing.PairingError) as e:
            self._send(400, error_payload(e))
        except Exception as e:
            self._send(500, error_payload(e))

    def do_POST(self):
        if not self.path.startswith("/api/"):
            return self._send(404, b"not found", "text/plain")
        self._api("POST")

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, b"not this page", "text/plain")
        path = self.path.split("?")[0]
        if path.startswith("/api/"):
            return self._send(405, {"error": "POST only"})
        if path == "/ha/back":   # Home Assistant's own sign in page sends the browser back here (smarthome.ha_start)
            ok, words = smarthome.ha_back(self.path.partition("?")[2])
            page = ('<!doctype html><html lang="en-AU"><head><meta charset="utf-8"><title>Couch TV Setup</title><link rel="stylesheet" href="/style.css"></head>'
                    '<body><main><section class="sheet"><h1>%s</h1><p class="lead">%s</p></section></main></body></html>'
                    % ("Connected" if ok else "Not connected", words.replace("<", "")))
            return self._send(200, page.encode(), "text/html; charset=utf-8")
        name = "index.html" if path in ("", "/") else path.lstrip("/")
        f = (WEB / name).resolve()
        if WEB.resolve() not in f.parents or not f.is_file():
            return self._send(404, b"not found", "text/plain")
        raw = f.read_bytes()
        if name == "index.html":
            raw = raw.replace(b"__SETUP_KEY__", SECRET.encode()).replace(b"__SETUP_OS__", OS.encode())
        self._send(200, raw, TYPES.get(f.suffix, "application/octet-stream"))


def intent_from_argv(argv):
    """(intent, smart_kind) for a couchtv:// link in the program's arguments, or None. On a Mac a link that starts Setup arrives as an Apple event, which
    the built app turns into this argument (the build's --argv-emulation); a link given to Setup while it runs is handed over by /api/helper/intent."""
    smart = deeplink.find_smart(argv)
    step = deeplink.find_step(argv)
    for a in argv[1:]:   # couchtv://open?step=smart|helper is the long way of the two links above
        long = deeplink.open_smart_from_open(a)
        if long and long[0] == "smart" and smart is None:
            smart = long[1]
        if long and long[0] == "helper":
            step = step or "helper"
    if not (deeplink.find(argv) or smart is not None or step):
        return None
    if smart is not None:
        return "smart", smart
    if step in ("find", "watch"):
        return step, ""
    return "helper", ""


def _open_step(step, kind=""):
    """The website asked this running Setup to open a step (direct.py /v1/open). The page takes it when it next asks (every few seconds)."""
    if step == "smart":
        S.intent, S.smart_kind = "smart", kind if kind in deeplink.SMART_KINDS else ""
    elif step in ("find", "watch"):
        S.intent, S.smart_kind = step, ""
    elif step == "helper":
        S.intent = "helper"
    else:
        return False
    return True


def _start_direct():
    """The website's Send, Update and open-a-step calls reach this Setup here (direct.py). When the helper runs it owns the ports (it is
    always on); otherwise this Setup page does, while it is open. A busy port just means no direct send: the website shows its steps."""
    from . import __version__
    if hsingle.running():
        return
    ctx = {"auto_helper": lambda: _auto_helper() if not hsingle.running() else None, "connect": _direct_connect, "known": _known, "identity": identity, "rows": _rows, "open": _open_step,
           "key_of": lambda key: hashlib.sha256(f"{key}|{(S.link.account or {}).get('email')}".encode()).hexdigest()[:32]}
    try:
        S.direct, S.direct_port = direct.start(ctx, __version__)[:2]
    except Exception:
        S.direct = S.direct_port = None


def main(argv=None):
    # Opened by the website's "Set up my TV" link: hand the code to a Setup that is already running
    # (then just show its page), or keep it for this run's page.
    argv = argv if argv is not None else sys.argv
    if "--bridge" in argv:      # the helper's child process: the bridge, inside this program
        from .helper import bridge_proc
        return bridge_proc.run_bridge()
    if "--mcp" in argv:         # your own AI's way to the TV (live.py agent_lines): the TV's MCP server, on stdio
        from .helper import bridge_proc
        return bridge_proc.run_mcp()
    if "--helper" in argv:      # Couch TV Helper: the bridge and the menu bar item, no setup page
        from .helper import app as helper_app
        return sys.exit(helper_app.run())
    want = intent_from_argv(argv)
    if want:   # a link from the account page or designer: open Setup on that step
        S.intent, S.smart_kind = want
        note = json.dumps({"intent": want[0], "kind": want[1]} if want[0] == "smart" else {"intent": want[0]}).encode()
        try:
            info = json.loads((paths.data() / linkin.RUNNING).read_text(encoding="utf-8"))
            req = urllib.request.Request(f"http://127.0.0.1:{int(info['port'])}/api/helper/intent", data=note,
                                         method="POST", headers={"Content-Type": "application/json", "X-Setup-Key": str(info["key"])})
            with urllib.request.urlopen(req, timeout=3):
                if not os.environ.get("COUCHTV_SETUP_NO_BROWSER"):
                    webbrowser.open(f"http://127.0.0.1:{int(info['port'])}/")
                return
        except Exception:
            pass
    link = studio.url_in(argv)
    code = studio.parse_url(link) if link else ""
    if code:
        running = linkin.hand_to_running(code)
        if running:
            if not os.environ.get("COUCHTV_SETUP_NO_BROWSER"):
                webbrowser.open(running)
            print("Couch TV Setup was already open, so the code went to it.")
            return
        S.handoff = code
    try:
        linkin.register_windows()
    except OSError:
        pass   # the link button then falls back to the typed code
    port = int(os.environ.get("COUCHTV_SETUP_PORT") or 0)
    httpd = Httpd(("127.0.0.1", port), Handler)
    S.httpd, S.port = httpd, httpd.server_address[1]
    linkin.write_running(S.port, SECRET)
    _start_direct()
    url = f"http://127.0.0.1:{S.port}/"
    print(f"Couch TV Setup is open in your browser: {url}")
    print("Keep this running until you are done. Press Close setup on the page, or Ctrl+C here, to stop.")
    if not os.environ.get("COUCHTV_SETUP_NO_BROWSER"):
        webbrowser.open(url)

    def stop_when_closed():
        while True:
            time.sleep(10)
            now = time.time()
            working = S.job.get("running") or (S.direct is not None and S.direct.direct.busy())   # an update to a TV keeps Setup up
            if (S.seen is None and now - S.started > FIRST_S) or \
                    (S.seen is not None and now - S.seen > IDLE_S and not working):
                print("The setup page was closed, so Couch TV Setup has stopped.")
                httpd.shutdown()
                return
    threading.Thread(target=stop_when_closed, daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        linkin.clear_running()
        if S.direct:
            S.direct.shutdown()
        if S.tv:
            S.tv.close()
