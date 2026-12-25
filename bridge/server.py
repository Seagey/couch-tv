"""Couch TV bridge: the HTTP API in API.md, on port 5400 by default.

Run: .venv/bin/python bridge/server.py   (settings come from config.json, see config.example.json)
"""
import asyncio
import contextlib
import contextvars
import hashlib
import hmac
import ipaddress
import json
import math
import logging
import mimetypes
import os
import re
import secrets
import socket
import time
import urllib.parse
from collections.abc import MutableMapping
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from aiohttp import ClientError, web

import apps
import config
import agenda
import custom_cards
import finder
import history_import
import kids
import messages
import move
import store
import taste
from tv import TV, TVUnavailable, intent_to_link, check_package, UnsafeInput
import samsung
import samsung_frame
import lg
import roku
import appletv
import vidaa
import philips
import vega
import vizio
import panasonic
import tivo
import spotify_now
import webdata
import plex
import smarthome
import haphone
import bookings
import direct
import rooms
import matter
import airplay
import pool
import say
import phonepage
import appicons
import captures

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REMOTE_DIR = os.path.join(ROOT, "remote", "dist")
LAUNCHER_DIR = os.path.join(ROOT, "tv-home", "web")
TITAN_DIR = os.path.join(ROOT, "titan")   # the start page a Titan OS app opens (docs/PHILIPS-TITAN.md), and a TiVo OS tile
SHIM_PATH = os.path.join(HERE, "web", "shim.js")
PHONE_PAGE_DIR = os.path.join(ROOT, "on-tv", "web")   # the phone's Home settings page (setup.html, shim.js)
PORT = int(os.environ.get("PORT") or config.BRIDGE["port"])
CAPTURES_KEY = web.AppKey("captures", captures.Captures)
CAPTURE_SCOPED = web.RequestKey("capture_scoped", bool)
HOME_TZ = ZoneInfo(config.TIMEZONE)   # the home's time zone (weather.timezone in config.json)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("bridge")

# ---------- which TV ----------
# Every request runs for one TV: ?tv= or "tv" in the body, default the living room. The names
# below (tv, playing, media_now, ...) always mean "the TV this request or loop is for".
TV_CONFIG = {"default": config.DEFAULT_TV, "tvs": config.TVS}


def make_tv(cfg):
    """A Samsung ("kind": "samsung", bridge/samsung.py), an LG ("kind": "lg", bridge/lg.py), a Roku
    ("kind": "roku", bridge/roku.py), a Hisense VIDAA ("kind": "vidaa", bridge/vidaa.py), a Philips on
    Titan OS or Saphi ("kind": "philips", bridge/philips.py), an Amazon Fire TV on Vega OS ("kind": "vega",
    bridge/vega.py), a VIZIO ("kind": "vizio", bridge/vizio.py), a Panasonic Viera ("kind": "panasonic",
    bridge/panasonic.py), a TiVo OS TV built by Vestel ("kind": "tivo", bridge/tivo.py), an Apple TV
    ("kind": "appletv", bridge/appletv.py) or an Android or Google TV (tv.py)."""
    if cfg.get("kind") == "samsung":
        return samsung_frame.SamsungTV(cfg)   # samsung.SamsungTV plus Frame on and off (bridge/samsung_frame.py)
    if cfg.get("kind") == "lg":
        return lg.LGTV(cfg)
    if cfg.get("kind") == "roku":
        return roku.RokuTV(cfg)
    if cfg.get("kind") == "vidaa":
        return vidaa.VidaaTV(cfg)
    if cfg.get("kind") == "philips":
        return philips.PhilipsTV(cfg)
    if cfg.get("kind") == "vega":
        return vega.VegaTV(cfg)
    if cfg.get("kind") == "vizio":
        return vizio.VizioTV(cfg)
    if cfg.get("kind") == "panasonic":
        return panasonic.PanasonicTV(cfg)
    if cfg.get("kind") == "tivo":
        return tivo.TivoTV(cfg)
    if cfg.get("kind") == "appletv":
        return appletv.AppleTV(cfg)
    return TV(cfg)


TVS = {c["id"]: make_tv(c) for c in TV_CONFIG["tvs"]}
# Start from the installed list last read, so a bridge restarted while a TV is off does not offer
# the whole catalogue as maybe-installed; it is read again (and saved) once the TV answers.
for _id, _t in TVS.items():
    _t.state["installed"]["packages"] = store.installed_packages(_id)
DEFAULT_TV = TV_CONFIG["default"]
_current = contextvars.ContextVar("tv", default=DEFAULT_TV)


class _TVProxy:
    def __getattr__(self, name):
        return getattr(TVS[_current.get()], name)


class _StateProxy(MutableMapping):
    def __init__(self, key):
        self._key = key

    def _d(self):
        return TVS[_current.get()].state[self._key]

    def __getitem__(self, k):
        return self._d()[k]

    def __setitem__(self, k, v):
        self._d()[k] = v

    def __delitem__(self, k):
        del self._d()[k]

    def __iter__(self):
        return iter(self._d())

    def __len__(self):
        return len(self._d())


def with_tv(tv_id, fn, *args):
    token = _current.set(tv_id)
    try:
        return fn(*args)
    finally:
        _current.reset(token)


def for_tv(tv_id, coro_fn):
    """A task that runs coro_fn() for one TV."""
    async def runner():
        _current.set(tv_id)
        await coro_fn()
    return asyncio.create_task(runner())


tv = _TVProxy()
installed = _StateProxy("installed")
playing = _StateProxy("playing")
media_now = _StateProxy("media_now")
seen_playing = _StateProxy("seen_playing")
sleep = _StateProxy("sleep")
waking = _StateProxy("waking")
picture_state = _StateProxy("picture")
asks = {}  # ask id -> list of actions Claude took through the MCP tools

# Extra screens the TV can open (for example a computer through Moonlight). Empty by default;
# see "screens" in config.example.json. Each: {"id", "name", "kind": "moonlight", "package"}.
SCREENS = [dict({"package": "com.limelight", "kind": "moonlight"}, **s) for s in config.SCREENS]


def now_iso():
    return datetime.now(HOME_TZ).isoformat(timespec="seconds")


def settings_stamp():
    """Home settings' "updated": to the millisecond, so a phone change in the same second as the TV's
    last copy still counts as newer (the seen merge, h_settings_set)."""
    return datetime.now(HOME_TZ).isoformat(timespec="milliseconds")


def cur_who():
    """Who is on the couch at the TV this request or loop is for (each TV keeps its own)."""
    return store.current_who(_current.get())


class ApiError(Exception):
    def __init__(self, status, message, key=None, vars=None, retry_after=None):
        super().__init__(message)
        self.status, self.message = status, message
        self.key, self.vars = key, vars
        self.retry_after = retry_after   # seconds, for a 429: the Retry-After header and retry_after field


def ok(**fields):
    return web.json_response({"ok": True, **fields})


def lan_ipv4():
    """This computer's home network IPv4 (a UDP connect sends nothing, it only picks the route)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))   # a documentation address: never sent, only routed
        return s.getsockname()[0]
    except OSError:
        return ""
    finally:
        s.close()


def host_name(value):
    """The name or address in a Host header or a config entry, lower case, without the port, the
    IPv6 brackets or a trailing dot ("My-Computer.local:5400" -> "my-computer.local", "[::1]:5400" -> "::1")."""
    value = str(value or "").strip().lower()
    if "://" in value:
        value = value.split("://", 1)[1]
    value = value.split("/", 1)[0]
    try:
        return (urllib.parse.urlsplit(f"//{value}").hostname or "").rstrip(".")
    except ValueError:
        return ""


def is_ip(name):
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


def allowed_hosts():
    """Names and addresses the bridge answers to (Host header check and CORS)."""
    hosts = {"127.0.0.1", "localhost", "::1"}
    for h in [config.BRIDGE.get("host")] + list(config.BRIDGE.get("fallback_hosts") or []):
        h = host_name(h)
        if h:
            hosts.add(h)
    ip = lan_ipv4()
    if ip:
        hosts.add(ip)
    try:
        h = host_name(socket.gethostname())
        if h:
            hosts.add(h)
            hosts.add(h if h.endswith(".local") else f"{h}.local")
    except OSError:
        pass
    return hosts


def is_allowed_host(request):
    """DNS rebinding guard (couch-tv#73). A rebinding page reaches the bridge under the attacker's own
    name, so a Host the bridge does not know is refused. Any IP address passes (rebinding needs a
    name; this also covers a computer with two network connections, and Docker), and so does any
    .local name (only the home network answers for those). No Host header at all is a script, not a
    browser, so it passes too."""
    raw = request.headers.get("Host")
    if raw is None:
        return True
    name = host_name(raw)
    if not name:
        return False
    return is_ip(name) or name.endswith(".local") or name in allowed_hosts()


def is_allowed_origin(request, origin):
    """Origin allowlist for CORS (couch-tv#73): the bridge's own origins and TV front-end origins."""
    if not origin:
        return False
    clean = origin.rstrip("/").lower()
    # 1. Front-end origins used by the TV apps:
    # "null" is sent by browsers for local file:// WebViews (Android WebView, webOS, Tizen).
    # NOTE: Because any website can emit Origin: null (e.g. from a sandboxed iframe),
    # Origin: null is allowed for the TV apps, but only the pairing key (config.PAIRING_KEY)
    # protects against malicious websites sending Origin: null.
    # "file://" is sent literally by some embedded Chromium / WebViews.
    # "http(s)://home.tvos.invalid" is used by couch-tv's Android TV offline launcher.
    if clean == "null" or clean.startswith("file:") or clean in ("http://home.tvos.invalid", "https://home.tvos.invalid"):
        return True
    if clean.startswith(("widget:", "wgt:", "tizen:")):
        return True

    # 2. Bridge's own origins: the page came from the very address this request went to (the Host
    # header passed the DNS rebinding check), or one of the bridge's known names.
    hosts = allowed_hosts()
    try:
        parsed = urllib.parse.urlsplit(clean)
        host_hdr = (request.headers.get("Host") or "").strip().lower() if request is not None else ""
        if parsed.scheme in ("http", "https") and host_hdr and parsed.netloc == host_hdr and is_allowed_host(request):
            return True
        if parsed.scheme in ("http", "https"):
            parsed_host = (parsed.hostname or "").lower()
            parsed_port = parsed.port or (443 if parsed.scheme == "https" else 80)
            allowed_ports = {PORT, 5173, 5400}
            if request and hasattr(request, "url") and request.url.port:
                allowed_ports.add(request.url.port)
            if parsed_host in hosts and parsed_port in allowed_ports:
                return True
    except Exception:
        pass

    return False


def extract_auth_key(request):
    """Extract pairing/API key from Authorization header, X-API-Key, or ?key= / ?token=."""
    auth = request.headers.get("Authorization") or ""
    if auth.startswith("Bearer "):
        token = auth[7:].strip()
        if token:
            return token
    api_key = (request.headers.get("X-API-Key") or "").strip()
    if api_key:
        return api_key
    # A key in the link is for reads only. The one exception: web TV homes installed before this rule
    # send their account photos with ?key=, and must keep working against a newer bridge.
    if request.method in ("GET", "HEAD") or (request.method == "POST" and request.path == "/api/photos"):
        q_key = (request.query.get("key") or request.query.get("token") or "").strip()
        if q_key:
            return q_key
    # (no cookie: the phone's Home settings page fetches its photos with the header, so the key is never in
    # a cookie, which every other web service on this computer would be sent too)
    return None


def is_authed(request):
    if not config.PAIRING_KEY:
        return True
    key = extract_auth_key(request)
    if not key:
        return False
    return key_matches(key)


def key_matches(given):
    # bytes, so a key with non-ASCII characters is simply wrong instead of a 500
    return hmac.compare_digest(str(given).encode(), config.PAIRING_KEY.encode())


def capture_base():
    """Only trusted home-network addresses go in an image-only link, never a request's Host."""
    for candidate in [config.BRIDGE.get("host"), lan_ipv4(), *(config.BRIDGE.get("fallback_hosts") or [])]:
        name = host_name(candidate)
        try:
            address = ipaddress.ip_address(name)
            usable = address.is_private and not (address.is_loopback or address.is_unspecified or address.is_link_local)
        except ValueError:
            usable = name.endswith(".local")
        if usable:
            host = f"[{name}]" if ":" in name else name
            return f"http://{host}:{PORT}"
    return None


# Wrong pairing keys, per client address: {ip: [(time, fingerprint of the wrong key), ...]}.
# Only DIFFERENT wrong keys count, so a phone or TV still holding an old key after the key changed
# (polling every few seconds) never locks itself out, while guessing is limited to 5 keys a minute.
# The address is the TCP peer (aiohttp's request.remote); X-Forwarded-For is never read.
_failed_attempts = {}
RATE_LIMIT_MAX = 5
RATE_LIMIT_WINDOW = 60.0
RATE_LIMIT_ADDRESSES = 1000   # memory bound: at most this many addresses are remembered


# The Apple TV's six digit codes (21 Nov 2026), the same rules as the on-TV app's Auth.kt and the phone
# page (phonepage.py, PhoneAuth.kt): at /api/appletv/claim, while a code is live, one address may make 5
# different wrong tries in 10 minutes, then it waits (429, Wait N min) and nobody else does; the same wrong
# code again from that address is not a new try. 15 wrong tries in 10 minutes across every address (so 3
# addresses or more) lock the claim for everyone for 10 minutes. An IPv6 caller counts by its /64. Only
# while a code is live, so nobody can keep it locked when no Apple TV is pairing. The pairing key
# (/api/pair) and the VIDAA and Panasonic claim codes are long, so they keep only the per address limit
# above: a lock there would let one caller shut the owner out. The clock is monotonic, so a clock change
# can't open it.
PAIR_LOCK_MAX = 15            # across every address
PAIR_ADDRESS_MAX = 5          # different wrong codes from one address in the window
PAIR_LOCK_WINDOW = 600.0
PAIR_LOCK_SECS = 600.0
PAIR_LOCK_ADDRESSES = 1000    # memory bound (as RATE_LIMIT_ADDRESSES): the oldest address goes first


class _PairLock:
    def __init__(self, most):
        self.most, self.tries, self.until = most, [], 0.0

    def left(self, now):
        left = self.until - now
        return int(-(-left // 1)) if left > 0 else 0

    def wrong(self, now):
        cutoff = now - PAIR_LOCK_WINDOW
        while self.tries and self.tries[0] <= cutoff:
            self.tries.pop(0)
        self.tries.append(now)
        if len(self.tries) >= self.most:
            self.until, self.tries = now + PAIR_LOCK_SECS, []
            return True
        return False


_pair_all = _PairLock(PAIR_LOCK_MAX)
_pair_by_address = {}     # address key -> [(time, guess)] in the window, oldest address first


def pair_address_key(ip):
    """What a caller's wrong tries count under: its IPv4 address, or the /64 of an IPv6 one."""
    s = (ip or "").strip()
    try:
        a = ipaddress.ip_address(s.split("%")[0])
    except ValueError:
        return s
    if a.version == 6 and a.ipv4_mapped:
        return str(a.ipv4_mapped)
    if a.version == 6:
        return str(ipaddress.ip_network(f"{a}/64", strict=False))
    return str(a)


def _address_tries(k, now):
    return [t for t in _pair_by_address.get(k, []) if now - t[0] < PAIR_LOCK_WINDOW]


def pair_locked_for(now=None, ip=None):
    """Seconds pairing stays locked for this caller (0: open): its own wait or the lock for everyone. With no
    address (ip None: the computer itself, or a caller that passes none) only the lock for everyone applies."""
    now = time.monotonic() if now is None else now
    mine = _address_tries(pair_address_key(ip), now) if ip is not None else []
    wait = 0
    if len(mine) >= PAIR_ADDRESS_MAX:
        wait = max(1, int(-(-(mine[0][0] + PAIR_LOCK_WINDOW - now) // 1)))
    return max(_pair_all.left(now), wait)


def pair_wrong(now=None, ip=None, guess=None):
    """Counts one wrong pairing try from this caller (the same wrong guess again from it is not counted);
    True when it has just locked pairing for everyone."""
    now = time.monotonic() if now is None else now
    if ip is None:   # no address: counts only toward the lock for everyone, never a shared "" address
        return _pair_all.wrong(now)
    k = pair_address_key(ip)
    mine = _address_tries(k, now)
    if guess is not None and any(g == guess for _, g in mine):
        return False
    _pair_by_address.pop(k, None)
    _pair_by_address[k] = mine + [(now, guess if guess is not None else object())]   # newest last
    while len(_pair_by_address) > PAIR_LOCK_ADDRESSES:
        _pair_by_address.pop(next(iter(_pair_by_address)))
    return _pair_all.wrong(now)


def pair_lock_reset():
    _pair_all.tries, _pair_all.until = [], 0.0
    _pair_by_address.clear()


def check_pair_lock(ip=None):
    left = pair_locked_for(ip=ip)
    if left > 0:
        mins = max(1, -(-left // 60))
        raise ApiError(429, f"Too many wrong codes. Wait {mins} min, then try again.",
                       key="err_pairing_locked", vars={"minutes": mins}, retry_after=left)


def client_ip(request):
    """The address to rate limit, or None for the computer itself (the MCP server, Claude, scripts:
    anything on the bridge computer can read config.json anyway, and a local reverse proxy would
    otherwise let one wrong key lock everyone out)."""
    ip = (getattr(request, "remote", None) or "").removeprefix("::ffff:")
    if not ip:
        return None
    try:
        if ipaddress.ip_address(ip).is_loopback:
            return None
    except ValueError:
        pass
    return ip


def _recent(ip, now):
    cutoff = now - RATE_LIMIT_WINDOW
    return [a for a in _failed_attempts.get(ip, []) if a[0] > cutoff]


def is_rate_limited(ip, now=None):
    if not ip:
        return False
    now = time.time() if now is None else now
    recent = _recent(ip, now)
    if recent:
        _failed_attempts[ip] = recent
    else:
        _failed_attempts.pop(ip, None)
    return len(recent) >= RATE_LIMIT_MAX


def record_failed_attempt(ip, key, now=None):
    if not ip:
        return
    now = time.time() if now is None else now
    fp = hashlib.sha256(str(key).encode("utf-8", "replace")).hexdigest()[:16]
    recent = _recent(ip, now)
    if any(a[1] == fp for a in recent):
        return                      # the same wrong key again: an old key, not a guess
    recent.append((now, fp))
    _failed_attempts.pop(ip, None)
    _failed_attempts[ip] = recent   # newest last, so the oldest go first below
    if len(_failed_attempts) > RATE_LIMIT_ADDRESSES:
        for k in list(_failed_attempts):
            if not _recent(k, now):
                _failed_attempts.pop(k, None)
        while len(_failed_attempts) > RATE_LIMIT_ADDRESSES:
            _failed_attempts.pop(next(iter(_failed_attempts)))


async def body(request):
    if not request.body_exists:
        return {}
    if "_parsed_json" in request:
        data = request["_parsed_json"]  # read once by the middleware, "null" included
    else:
        try:
            data = await request.json()
        except Exception:
            raise ApiError(400, "body must be JSON", key="err_body_must_be_json")
        request["_parsed_json"] = data
    if not isinstance(data, dict):
        raise ApiError(400, "body must be a JSON object", key="err_body_must_be_json_object")
    return data


def record_action(request, tool, args, success):
    headers = getattr(request, "headers", None)
    if headers and hasattr(headers, "get"):
        ask_id = headers.get("X-Ask-Id")
        if isinstance(ask_id, str) and ask_id in asks:
            asks[ask_id].append({"tool": tool, "args": args, "ok": success})


# ---------- middleware: CORS + errors ----------
# /api/vidaa/claim swaps a one time code for the key (below), so it cannot need the key itself.
# The Spotify login (bridge/spotify_now.py) is opened in a browser on the bridge computer, and Spotify's
# redirect back can't carry the pairing key: it is guarded by _loopback_only and a one-time state instead.
OPEN_PATHS = {"/api/health", "/api/pair", "/api/vidaa/claim", "/api/appletv/claim",
              "/api/spotify/login", "/api/spotify/callback", "/api/pair/start"}
# POSTs whose body is not JSON: a photo from the phone's Home settings page (the picture itself, read as a
# stream after the key is checked) and "Show a code on the TV" (no body at all)
RAW_POSTS = {"/api/photos", "/api/pair/start"}


@web.middleware
async def middleware(request, handler):
    # 1. Host header validation against DNS rebinding (couch-tv#73)
    if not is_allowed_host(request):
        return web.Response(status=403, text=(
            "forbidden host: the couch-tv bridge does not know the name this page was opened by. "
            "Open it by the computer's number address or its .local name, or add this name to "
            "bridge.fallback_hosts in config.json and restart the bridge."))

    # 2. Origin check: requests from disallowed origins must not run (couch-tv#73)
    origin = request.headers.get("Origin")
    origin_ok = is_allowed_origin(request, origin) if origin else False
    capture_api = (request.path in ("/api/captures", "/api/screenshot", "/api/screen-small")
                   or request.path.startswith("/api/captures/"))
    # A sandboxed page can send a null origin; no-key capture APIs must refuse it.
    if capture_api and not config.PAIRING_KEY and origin and origin.rstrip("/").lower() == "null":
        origin_ok = False
    if origin and not origin_ok:
        return web.Response(status=403, text="forbidden origin")

    if request.method == "OPTIONS":
        resp = web.Response(status=204)
    else:
        try:
            # 3. Refuse POST without application/json (couch-tv#73)
            if request.method == "POST" and request.content_type != "application/json" and request.path not in RAW_POSTS:
                raise ApiError(415, "Content-Type must be application/json", key="err_content_type_json")

            # 4. Check pairing key authentication & rate limiting for protected API endpoints (couch-tv#73)
            path = request.path
            is_api = path.startswith("/api/")
            capture_auth = request.headers.get("Authorization", "")
            scoped = capture_auth.partition(" ")[0].lower() == "capture"
            if scoped:
                match = re.fullmatch(r"/api/captures/([A-Za-z0-9_-]{20,80})(/image|/finish)?", path)
                method = "POST" if match and match[2] == "/finish" else "GET"
                if not match or request.method != method or CAPTURES_KEY not in request.app:
                    raise ApiError(401, "Screenshot links only open or finish their picture.", key="err_capture_unauthorized")
                capture_tv = request.query.get("tv")
                if not capture_tv and request.method == "POST":
                    capture_tv = (await body(request)).get("tv")
                capture_tv = capture_tv or DEFAULT_TV
                if capture_tv not in TVS:
                    raise ApiError(401, "Invalid screenshot link.", key="err_capture_unauthorized")
                request.app[CAPTURES_KEY].authorize(capture_tv, match[1], capture_auth.partition(" ")[2])
                request[CAPTURE_SCOPED] = True
            elif is_api and path not in OPEN_PATHS and config.PAIRING_KEY:
                ip = client_ip(request)
                if is_rate_limited(ip):
                    raise ApiError(
                        429,
                        "Too many wrong pairing keys. Please wait a minute.",
                        key="err_too_many_pairing_keys",
                    )
                key = extract_auth_key(request)
                if key:
                    if not key_matches(key):
                        record_failed_attempt(ip, key)
                        await asyncio.sleep(0.3)
                        raise ApiError(401, "invalid pairing key", key="err_invalid_pairing_key")
                else:
                    raise ApiError(401, "pairing key required", key="err_pairing_key_required")

            tv_id = request.query.get("tv")
            if not tv_id and request.method == "POST" and request.body_exists and request.path not in RAW_POSTS:
                try:
                    data = await request.json()
                    request["_parsed_json"] = data
                    tv_id = data.get("tv") if isinstance(data, dict) else None
                # LookupError: a made up charset. RecursionError: very deep nesting. body() then
                # reads it again and answers 400, so neither turns into a 500 here
                except (ValueError, LookupError, RecursionError) as e:
                    log.debug("ignoring invalid JSON while reading tv_id for %s: %s", request.path, e)
                    tv_id = None
            tv_id = tv_id or DEFAULT_TV
            if tv_id not in TVS:
                raise ApiError(
                    400,
                    f"unknown tv: {tv_id} (try {', '.join(TVS)})",
                    key="err_unknown_tv",
                    vars={"tv": tv_id, "choices": ", ".join(TVS)},
                )
            _current.set(tv_id)
            resp = await handler(request)
        except captures.CaptureError as e:
            resp = web.json_response({"ok": False, "error": str(e), "error_key": e.key}, status=e.status)
        except ApiError as e:
            extra = {"retry_after": e.retry_after} if e.retry_after else {}
            resp = web.json_response({"ok": False, "error": e.message, **messages.err_fields(e), **extra}, status=e.status)
            if e.retry_after:
                resp.headers["Retry-After"] = str(e.retry_after)
        except TVUnavailable as e:
            resp = web.json_response({"ok": False, "error": str(e), **messages.err_fields(e)}, status=503)
        except ValueError as e:
            resp = web.json_response({"ok": False, "error": str(e), **messages.err_fields(e)}, status=400)
        except web.HTTPException:
            raise
        except Exception:
            log.exception("handler failed")
            resp = web.json_response({"ok": False, "error": "bridge error"}, status=500)

    if request.path == "/capture" or request.path.startswith("/api/captures"):
        resp.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                             "X-Content-Type-Options": "nosniff"})

    # Set CORS headers only when origin is allowed (couch-tv#73)
    if origin and origin_ok:
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Ask-Id, Authorization, X-API-Key"
        resp.headers["Vary"] = "Origin"
    return resp


# ---------- state ----------
async def _refresh_installed():
    try:
        pk = await tv.installed_packages()
    except Exception:
        pk = None
    if pk:
        pk = set(pk)
        if pk != installed["packages"]:
            store.save_installed(_current.get(), pk)
        installed["packages"], installed["checked"] = pk, time.time()


async def installed_packages(max_age=1800, wait=True):
    """Installed apps from ADB, cached. wait=False never blocks a request: it answers from the
    cache (or None) and refreshes in the background."""
    stale = installed["packages"] is None or time.time() - installed["checked"] > max_age
    if stale:
        if wait or installed["packages"] is None and not installed.get("task"):
            task = installed.get("task")
            if not task or task.done():
                task = installed["task"] = asyncio.ensure_future(_refresh_installed())
            if wait:
                await task
        elif not installed.get("task") or installed["task"].done():
            installed["task"] = asyncio.ensure_future(_refresh_installed())
    return installed["packages"]


def pkg_of(app):
    """The package that opens this app on this TV: the one apps.py names or, when the TV has not got
    that one but has another build of the app ("packages": Amazon's YouTube, Prime Video and HBO Max
    on a Fire TV), that build. Before the installed list is read, the one apps.py names. Every launch,
    link and Keep watching card goes through here, so on a Fire TV a card's app.package is the
    package the TV home's tile has."""
    canonical = app["package"]
    try:
        pk = installed["packages"]
    except KeyError:   # a TV the bridge keeps no state for (a card read for an unknown TV id)
        pk = None
    if pk is None or canonical in pk:
        return canonical
    return next((p for p in app.get("packages") or () if p in pk), canonical)


def is_installed(app):
    pk = installed["packages"]
    if app["id"] in ("home", "settings"):
        return True
    return None if pk is None else pkg_of(app) in pk


async def settle_builds():
    """Read the installed list (the cached read play() does) before pkg_of picks a build: until the
    first read it can only name the package apps.py names, so the first launch, link or card after the
    bridge starts (or the TV reconnects) would go to Google's YouTube on a Fire TV that has Amazon's.
    Only a TV with ADB has a list to read; the others are left alone."""
    if tv.adb_ok:
        await installed_packages()


def tv_build(pkg):
    """A package as this TV has it: an app the bridge knows goes through pkg_of (Amazon's build on a
    Fire TV), any other package is itself."""
    app = apps.BY_PACKAGE.get(pkg)
    return pkg_of(app) if app else pkg


def now_payload():
    pkg = tv.current_package
    item = playing["item"]
    if item and pkg and pkg != item.get("package"):
        playing["item"] = item = None
    out_playing = None
    if item:
        out_playing = {k: v for k, v in item.items() if k not in ("package", "ts", "who")} | {"source": "bridge"}
    if media_now and media_now.get("package") == pkg:
        live = {"state": media_now["state"], "position_ms": media_now["position_ms"],
                "updated": datetime.fromtimestamp(media_now["read_at"], HOME_TZ).isoformat(
                    timespec="milliseconds")}
        if out_playing:
            out_playing |= live
            out_playing.setdefault("duration_ms", None)
            out_playing.setdefault("duration_source", None)
            if media_now.get("title_from") == "app" and media_now.get("season"):
                # The app now reports a matched episode (it may have moved on from ours).
                out_playing |= {k: media_now[k] for k in ("season", "episode", "episode_title",
                                                          "duration_ms", "duration_source")}
        elif media_now.get("title") or media_now["state"] in ("playing", "paused", "buffering"):
            out_playing = {"title": media_now.get("title"),
                           "episode_title": media_now.get("episode_title"),
                           "season": media_now.get("season"), "episode": media_now.get("episode"),
                           "duration_ms": media_now.get("duration_ms"),
                           "duration_source": media_now.get("duration_source"),
                           "service": (apps.describe_package(pkg) or {}).get("id"),
                           "poster": media_now.get("poster"), "backdrop": media_now.get("backdrop"),
                           "source": "tv"} | live
    on = tv.is_on
    idle_st = _paused_idle_state()
    return {
        "tv_connected": tv.connected,
        "adb": tv.adb_ok,
        "power": "unknown" if on is None else ("on" if on else "off"),
        "app": apps.describe_package(pkg),
        "volume": tv.volume,
        "playing": out_playing,
        "sleep": {"ends": sleep["ends"]},
        "idle": {"ends": idle_st["ends"], "reason": "paused"} if idle_st.get("ends") else None,
        "waking": waking["on"],
        "who": cur_who(),
        "picture": picture_state.get("mode"),
    }


# ---------- handlers ----------
def serves_phone_page(app):
    """Whether this computer serves the phone's Home settings page (/setup): the phone remote shows
    Home settings on this phone, and Widgets on this TV, only then."""
    try:
        return any((r.resource.get_info().get("path") == "/setup") for r in app.router.routes() if r.resource is not None)
    except Exception:
        return False


async def h_health(request):
    authed = is_authed(request)
    return ok(
        tv_connected=tv.connected,
        adb=tv.adb_ok,
        version="1",
        auth="ok" if authed else "required",
        paired=authed,
        phone_page=serves_phone_page(request.app),
    )


async def h_pair(request):
    b = await body(request)
    if "pin" in b and "key" not in b:
        return await pair_with_code(request, b.get("pin"))
    given = str(b.get("key") or "").strip()
    if not config.PAIRING_KEY:
        return ok(paired=True, note="no pairing key required",
                  **messages.note_fields("note_no_pairing_key_required"))
    # Checked after the body is read, with no await before the key is compared and the miss is
    # recorded: checked before it, parallel requests could all pass while their bodies arrive.
    ip = client_ip(request)
    if is_rate_limited(ip):
        raise ApiError(429, "Too many wrong pairing keys. Please wait a minute.", key="err_too_many_pairing_keys")
    if not given:
        raise ApiError(400, "pairing key is required", key="err_pairing_key_required")
    if not key_matches(given):
        record_failed_attempt(ip, given)
        await asyncio.sleep(0.3)
        raise ApiError(401, "That pairing key is not right. Check config.json.", key="err_pairing_key_wrong")
    return ok(paired=True, token=config.PAIRING_KEY, note="paired",
              **messages.note_fields("note_paired"))


async def h_bridge_shim(request):
    if not os.path.isfile(SHIM_PATH):
        raise web.HTTPNotFound()
    return web.FileResponse(SHIM_PATH, headers={"Cache-Control": "no-cache", "Content-Type": "application/javascript"})


async def h_now(request):
    return ok(**now_payload())


events_clients = set()


def push_now():
    """Send /api/now to everyone watching the current TV's events."""
    tv_id = _current.get()
    payload = "event: now\ndata: " + json.dumps({"ok": True, **now_payload()}) + "\n\n"
    for entry in list(events_clients):
        q, qtv = entry
        req = getattr(q, "_request", None)
        if req is not None:
            transport = getattr(req, "transport", None)
            if transport is not None and hasattr(transport, "is_closing") and transport.is_closing():
                events_clients.discard(entry)
                continue
        if qtv == tv_id:
            if q.qsize() < 20:
                q.put_nowait(payload)
            else:
                events_clients.discard(entry)


async def h_events(request):
    headers = {"Content-Type": "text/event-stream", "Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    origin = request.headers.get("Origin")
    if origin and is_allowed_origin(request, origin):   # sent before the middleware sees it (#73)
        headers.update({"Access-Control-Allow-Origin": origin, "Vary": "Origin"})
    resp = web.StreamResponse(headers=headers)
    await resp.prepare(request)
    q = asyncio.Queue()
    q._request = request
    entry = (q, _current.get())
    events_clients.add(entry)
    try:
        await resp.write(("event: now\ndata: " + json.dumps({"ok": True, **now_payload()}) + "\n\n").encode())
        while True:
            try:
                msg = await asyncio.wait_for(q.get(), timeout=20)
            except asyncio.TimeoutError:
                msg = ": keepalive\n\n"
            transport = getattr(request, "transport", None)
            if transport is not None and hasattr(transport, "is_closing") and transport.is_closing():
                break
            await resp.write(msg.encode())
    except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, asyncio.CancelledError):
        pass
    except Exception:
        pass
    finally:
        events_clients.discard(entry)
    return resp


async def h_key(request):
    data = await body(request)
    key = data.get("key")
    if not key:
        raise ApiError(400, "key is required", key="err_key_required")
    _reset_paused_idle()
    await tv.key(str(key), hold=bool(data.get("hold")))
    record_action(request, "key", {"key": key}, True)
    return ok(key=key)


async def h_pointer(request):
    """LG only: move the TV's pointer ({"dx", "dy"}), click ({"click": true}) or scroll ({"scroll": dy})."""
    data = await body(request)
    if not hasattr(tv, "pointer"):
        raise ApiError(400, "only an LG TV has a pointer", key="err_lg_only_pointer")
    tv.require()
    clamp = lambda v: max(-400, min(400, int(v or 0)))
    await tv.pointer(clamp(data.get("dx")), clamp(data.get("dy")), bool(data.get("click")), clamp(data.get("scroll")))
    return ok()


async def h_text(request):
    data = await body(request)
    text = data.get("text")
    if not isinstance(text, str) or not text:
        raise ApiError(400, "text is required", key="err_text_required")
    # "enter" and "clear" (Android TV only, issue #409) are only passed when asked for, so every
    # other TV's text() keeps its one argument.
    opts = {k: True for k in ("enter", "clear") if data.get(k) is True}
    if opts and getattr(tv, "kind", "") != "android":
        raise ApiError(400, "enter and clear work on an Android TV only", key="err_text_options_android")
    await tv.text(text, **opts)
    record_action(request, "text", {"text": text}, True)
    return ok()


async def h_apps(request):
    await installed_packages(wait=False)
    out = []
    for a in apps.APPS:
        inst = is_installed(a)
        out.append(apps.public(a, inst) | {"installed": inst})
    return ok(apps=out)


async def launch_app(app):
    await settle_builds()   # the build this TV has, not the one apps.py names, from the first launch on
    pkg = pkg_of(app)
    method = await tv.launch_package(pkg)
    got = await tv.wait_for_app({pkg}, timeout=8)
    if not got and app["id"] == "home":
        await tv.key("home")
        got = pkg
    return got, method


async def h_launch(request):
    data = await body(request)
    target = data.get("app")
    if not target or not isinstance(target, str):
        raise ApiError(400, "app is required", key="err_app_required")
    if "://" in target:
        await tv.start_intent(target)
        await asyncio.sleep(2)
        record_action(request, "launch", {"app": target}, True)
        return ok(app=apps.describe_package(tv.current_package))
    if target in ("bluetooth", "network") and hasattr(tv, "open_settings_screen"):
        try:
            await tv.open_settings_screen(target)
            record_action(request, "launch", {"app": target}, True)
            return ok(app=target)
        except TVUnavailable as e:
            raise ApiError(503, str(e), key=getattr(e, "key", None), vars=getattr(e, "vars", None))
        except Exception as e:
            raise ApiError(
                500,
                f"could not open {target} settings: {e}",
                key="err_settings_open_failed",
                vars={"target": target, "error": str(e)},
            )
    app = apps.BY_ID.get(target) or apps.BY_PACKAGE.get(target)
    if app is None:
        if "." not in target:
            raise ApiError(400, f"unknown app: {target}", key="err_unknown_app", vars={"app": target})
        app = {"id": None, "name": target, "package": target}
    if app.get("id") == "home":
        await tv.key("home")
        record_action(request, "launch", {"app": "home"}, True)
        return ok(app=apps.describe_package(pkg_of(app)))
    got, _ = await launch_app(app)
    record_action(request, "launch", {"app": target}, bool(got))
    if not got:
        await installed_packages(max_age=0)
        # Only a list read just now counts: one saved before a restart may predate an install.
        fresh = time.time() - installed["checked"] < 60
        if fresh and installed["packages"] is not None and pkg_of(app) not in installed["packages"]:
            raise ApiError(
                404,
                f"{app['name']} is not installed on the TV",
                key="err_app_not_installed",
                vars={"app": app["name"]},
            )
        raise ApiError(
            504,
            f"asked the TV to open {app['name']} but it did not come up",
            key="err_app_did_not_come_up",
            vars={"app": app["name"]},
        )
    return ok(app=apps.describe_package(got))


async def h_find(request):
    title = request.query.get("title", "").strip()
    if not title:
        raise ApiError(400, "title is required", key="err_title_required")
    await installed_packages()
    best, others = await finder.find(title, request.query.get("type"))
    if not best:
        raise ApiError(404, f"could not find {title}", key="err_title_not_found", vars={"title": title})
    return ok(result=public_result(best), others=others)


def public_result(best):
    provs = []
    for p in best["providers"]:
        app = apps.BY_ID.get(p["service"])
        inst = is_installed(app) if app else False
        provs.append({"service": p["service"], "name": p["name"], "kind": p["kind"],
                      "playable": bool(p["playable"] and inst is not False)})
    return {k: best[k] for k in ("title", "year", "type", "poster", "backdrop", "overview")} | {"providers": provs}


SEARCH_LINKS = {
    # App search pages that open by link, tested on this TV (DEEPLINKS.md).
    "netflix": "https://www.netflix.com/search?q={q}",
    "youtube": "https://www.youtube.com/results?search_query={q}",
}

# The same, for a build of the app that wants another link: Amazon's YouTube on a Fire TV takes the
# web results link but shows its home, and opens its results page for the link Alexa's own voice
# search sends it (youtube://search?query=..., with or without &isVoice=true, with or without the
# BROWSABLE category; its results page takes about ten seconds to draw). Tested on a Fire TV Cube,
# Fire OS 7.7, YouTube 24.40, cold and already open.
SEARCH_LINKS_BY_PACKAGE = {
    "com.amazon.firetv.youtube": "youtube://search?query={q}",
}


def search_link(app, pkg):
    """The search link for this app as this TV has it: the build's own if it needs one, else the app's."""
    return SEARCH_LINKS_BY_PACKAGE.get(pkg) or SEARCH_LINKS.get(app["id"])


# Apps not on JustWatch that open a title's page by its IMDb id, tested on this TV (DEEPLINKS.md).
# Nuvio takes only the show or film: "nuvio://series/tt22202452:1:8" is read as one id and fails.
TITLE_LINKS = {
    "nuvio": "nuvio://{type}/{imdb}",
}


def title_link(app, best):
    """The app's own link to the title's page, or None."""
    link = TITLE_LINKS.get(app["id"])
    imdb = (best or {}).get("imdb") or ""
    if not link or not re.fullmatch(r"tt\d+", imdb):
        return None
    return link.format(type="series" if best.get("type") == "tv" else "movie", imdb=imdb)


async def search_in_app(app, title, best=None):
    """Open the app on the title's page or its search with the title typed in, or just the app."""
    from urllib.parse import quote
    await settle_builds()
    pkg = pkg_of(app)
    link = title_link(app, best) if tv.kind == "android" else None
    # Only over ADB, which pins the link to the app's own package (-p). The remote-link fallback
    # in start_intent would hand a nuvio:// link to whichever app claims it.
    if link and not await tv.adb_ready():
        link = None
    if link:
        try:
            await tv.start_intent(link, pkg)
            if await tv.wait_for_app({pkg}, timeout=8):
                return "deeplink", f"Opened the {title} page in {app['name']}."
        except Exception as e:
            log.warning("title link failed for %s: %s", app["id"], e)
    link = search_link(app, pkg) if tv.kind == "android" else None
    if link:
        await tv.start_intent(link.format(q=quote(title)), pkg)
        if await tv.wait_for_app({pkg}, timeout=8):
            return "search", f"Opened {app['name']} search for {title}."
    # Google TV's own search (GLOBAL_SEARCH) only shows a stuck search bar on this TV, so the
    # fallback is the app itself (DEEPLINKS.md).
    got, _ = await launch_app(app)
    return "app", f"Opened {app['name']}. Search for {title} on the TV."


def _search_note_fields(method, app, title):
    if method == "deeplink":
        return "note_opened_title_page", {"title": title, "app": app["name"]}
    if method == "search":
        return "note_opened_app_search", {"app": app["name"], "title": title}
    return "note_opened_app_manual_search", {"app": app["name"], "title": title}


def resume_link(app_id, link, title):
    """The show's own page instead of an episode. JustWatch's show links for some apps point at
    season 1 episode 1 (Apple TV "failures-contagious", Paramount+ "stick-or-twist", Prime
    "watch...time=0"), so a Keep watching card started the show over. The
    app's show page knows where each person is up to and offers Resume on that episode."""
    import re
    from urllib.parse import parse_qs, urlparse
    slug = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-") or "show"
    if app_id == "apple-tv":
        m = re.search(r"[?&]showId=([^&#]+)", link or "")
        if m:
            return f"intent://tv.apple.com/{config.COUNTRY.lower()}/show/{slug}/{m.group(1)}#Intent;launchFlags=0x00800000;scheme=https;end"
    if app_id == "paramount-plus":
        m = re.search(r"www\.paramountplus\.com/shows/([^/#?]+)/video/", link or "")
        if m:
            return f"intent://www.paramountplus.com/shows/{m.group(1)}/#Intent;scheme=pplusintl;end"
    if app_id == "prime-video" and "app.primevideo.com/watch?" in (link or ""):
        gti = parse_qs(urlparse(link.replace("intent://", "https://", 1)).query).get("gti")
        if gti:
            return (f"intent://app.primevideo.com/detail?gti={gti[0]}&territory={config.COUNTRY}"
                    "#Intent;package=com.amazon.amazonvideo.livingroom;scheme=https;end")
    return link


LINK_LOST = "Couch TV lost its link to this TV. On the TV, switch Network debugging off and on in Developer options."


def _adb_lost():
    """The TV's adb is known to be down right now (tv.py adb_known_down; never a network probe)."""
    return bool(getattr(tv, "adb_known_down", False))


def _link_lost():
    return ApiError(503, LINK_LOST, key="err_tv_link_lost")


def _retry_adb_soon():
    """One background adb reconnect, never waited on (tv.py retry_adb_soon)."""
    retry = getattr(tv, "retry_adb_soon", None)
    if retry:
        try:
            retry()
        except Exception as e:
            log.info("adb reconnect not started: %s %s", type(e).__name__, e)


async def _open_link_by_remote(link):
    """adb is down: hand the show's link to the TV over the remote protocol (port 6466), which
    answers at once. A TV that is off or out of reach says so (TVUnavailable, err_tv_not_connected,
    unchanged); any other failure of that link is err_tv_link_lost."""
    try:
        await tv.open_link(intent_to_link(str(link).replace("'", "")))
    except TVUnavailable:
        raise
    except Exception as e:
        log.warning("remote protocol could not open the link either: %s %s", type(e).__name__, e)
        raise _link_lost()


async def play(title, season=None, episode=None, service=None, who=None, resume=False, exact=False,
               same=None):
    """`exact`: only a result with this title will do (finder.same_title, or `same` when given); the
    search's best guess for a name it does not know is a 404 instead of another show.

    When the TV's adb is known to be down (adb_lost), nothing waits on adb: the show's link goes over
    the remote protocol at once, without checking that it plays, or err_tv_link_lost comes back
    (err_tv_not_connected when the TV is off or out of reach). One adb reconnect starts in the
    background, so the next play uses adb again once the link is back."""
    adb_lost = _adb_lost()
    if adb_lost:
        _retry_adb_soon()   # so the next play uses adb again once the link is back
    await installed_packages(wait=not adb_lost)
    best, _ = await finder.find(title)
    if not best or (exact and not (same or finder.same_title)(best["title"], title)):
        raise ApiError(404, f"could not find {title}", key="err_title_not_found", vars={"title": title})
    providers = best["providers"]
    ep_info = None
    if season and best["type"] == "tv":
        try:
            ep_info = await finder.episode_providers(best["jw_id"], int(season),
                                                     int(episode) if episode else None)
        except Exception as e:
            log.warning("episode lookup failed: %s", e)

    def usable(p):
        app = apps.BY_ID.get(p["service"])
        return app and p["playable"] and is_installed(app) is not False

    candidates = [p for p in providers if usable(p)]
    if service:
        candidates = [p for p in candidates if p["service"] == service]
        if not candidates:
            app = apps.BY_ID.get(service)
            if not app:
                raise ApiError(400, f"unknown service: {service}", key="err_unknown_service", vars={"service": service})
            # Not listed by JustWatch on that service: open it and search.
            if adb_lost:
                tv.require()   # a TV that is off or out of reach says so, not "lost its link"
                raise _link_lost()
            method, note = await search_in_app(app, best["title"], best)
            note_key, note_vars = _search_note_fields(method, app, best["title"])
            return finish_play(best, app, method, note, season, episode, who, ep_info,
                               note_key=note_key, note_vars=note_vars)
    if not candidates:
        where = ", ".join(p["name"] for p in providers) or f"nowhere in {config.COUNTRY_NAME} right now"
        raise ApiError(
            404,
            f"{best['title']} is not on any app on this TV (streams on: {where})",
            key="err_not_on_any_app",
            vars={"title": best["title"], "where": where},
        )

    pick = candidates[0]
    app = apps.BY_ID[pick["service"]]
    link = pick["deeplink"]
    if pick["kind"] in ("rent", "buy") and (pick.get("web") or "").startswith("https://"):
        # Never jump straight into a paid "watch" link: open the store page so a person decides.
        link = pick["web"]
    if app.get("use_web") and pick.get("web"):
        import re
        m = re.match(app["use_web"], pick["web"])
        if m:
            link = m.group(1)
    note, note_key, note_vars = "Opened the show page.", "note_opened_show_page", None
    if ep_info:
        ep_link = next((p["deeplink"] for p in ep_info["providers"] if p["service"] == app["id"]), None)
        if ep_link:
            link, note = ep_link, f"Opened season {season} episode {ep_info['episode']}."
            note_key, note_vars = "note_opened_episode", {"season": season, "episode": ep_info["episode"]}
        else:
            note = f"Opened the show page. Season {season} is picked on the TV."
            note_key, note_vars = "note_opened_show_season_picked", {"season": season}
    elif season:
        note = f"Opened the show page. Season {season} is picked on the TV."
        note_key, note_vars = "note_opened_show_season_picked", {"season": season}
    elif resume and best["type"] == "tv":
        link = resume_link(app["id"], link, best["title"])

    if adb_lost:
        if not (app["deeplink"] == "jw" and link and tv.can_deeplink(app)):
            tv.require()   # a TV that is off or out of reach says so, not "lost its link"
            raise _link_lost()
        await _open_link_by_remote(link)
        log.info("play %s in %s: opened over the remote protocol (adb is down), not checked", best["title"], app["name"])
        return finish_play(best, app, "deeplink", f"Opened the {best['title']} page in {app['name']}.",
                           season, episode, who, note_key="note_opened_title_page",
                           note_vars={"title": best["title"], "app": app["name"]})

    method, started = None, None
    pkg = pkg_of(app)
    if app["deeplink"] == "jw" and link and tv.can_deeplink(app):
        cold = app.get("cold")
        if cold == "background":
            cold = await tv.front_package() != pkg
        try:
            extra = {"media_type": "series" if best["type"] == "tv" else "movie"} if tv.kind == "roku" else {}
            await tv.start_intent(link, pkg, cold=bool(cold), **extra)
            if await tv.wait_for_app({pkg}, timeout=10):
                method = "deeplink"
        except Exception as e:
            log.warning("deep link failed for %s: %s", app["id"], e)
        if method and tv.can_read_media:
            started, picked = await get_it_playing(app, link, who or cur_who())
            log.info("play %s in %s: %s%s", best["title"], app["name"],
                     "playing" if started else "not playing yet", f" (profile {picked})" if picked else "")
            if started:
                note = f"{best['title']} is playing in {app['name']}" + (f", on {picked}'s profile." if picked else ".")
                if picked:
                    note_key, note_vars = "note_playing_in_app_profile", {
                        "title": best["title"], "app": app["name"], "profile": picked,
                    }
                else:
                    note_key, note_vars = "note_playing_in_app", {"title": best["title"], "app": app["name"]}
            else:
                note = (f"{app['name']} is open on {best['title']}, but it has not started playing. "
                        "Press OK on the remote to start it.")
                note_key, note_vars = "note_open_not_playing", {"app": app["name"], "title": best["title"]}
    if method and tv.kind == "samsung" and app["id"] == "netflix":
        note = f"Opened {best['title']} in Netflix and pressed Play. If it is not playing, press OK on the remote."
        note_key, note_vars = "note_opened_samsung_pressed_play", {"title": best["title"], "app": "Netflix"}
    if method is None and tv.kind == "samsung" and pick.get("tizen"):
        # Samsung's own title link, handed over by the couch-tv app on the TV (samsung.py open_title)
        try:
            if await tv.open_title(app, pick["tizen"]):
                method = "deeplink"
                note = (f"Opened {best['title']} in {app['name']} and pressed Play. If it is not playing, "
                        "press OK on the remote.")
                note_key, note_vars = "note_opened_samsung_pressed_play", {"title": best["title"], "app": app["name"]}
        except Exception as e:
            log.warning("samsung title link failed for %s: %s", app["id"], e)
    if method is None:
        method, note = await search_in_app(app, best["title"], best)
        note_key, note_vars = _search_note_fields(method, app, best["title"])
    result = finish_play(best, app, method, note, season, episode, who,
                         note_key=note_key, note_vars=note_vars)
    if started is not None:
        result["started"] = started
    return result


async def h_tizen_icon(request):
    """A Samsung app's icon, looked up by its name (bridge/appicons.py): the TV hands couch-tv no
    other app's icon."""
    data = await appicons.icon(request.query.get("name"))
    if not data:
        raise ApiError(404, "no icon for that app", key="err_not_found")
    return web.Response(body=data, content_type="image/png", headers={"Cache-Control": "max-age=604800"})


async def h_tizen_next(request):
    """The couch-tv app on a Samsung TV asks here (long poll) for jobs only it can do."""
    if tv.kind != "samsung":
        raise ApiError(400, "only for Samsung TVs", key="err_only_samsung")
    return ok(job=await tv.tizen_next())


async def h_tizen_left(request):
    """The couch-tv app on a Samsung says it went to the background (Home pressed, most likely).
    With "home_button": true on that TV the bridge puts it back (bridge/samsung.py left_app)."""
    if tv.kind != "samsung":
        raise ApiError(400, "only for Samsung TVs", key="err_only_samsung")
    asyncio.ensure_future(tv.left_app())
    return ok()


async def h_webos_apps(request):
    """The couch-tv app on an LG TV asks here for the TV's apps (webOS may not tell the app)."""
    if tv.kind != "lg":
        raise ApiError(400, "only for LG TVs", key="err_only_lg")
    return ok(apps=await tv.apps_on_tv())


async def h_webos_icon(request):
    """An LG app's icon: the TV serves it only on its self-signed port, which the couch-tv page refuses."""
    if tv.kind != "lg":
        raise ApiError(400, "only for LG TVs", key="err_only_lg")
    try:
        data, kind = await tv.icon(request.match_info["id"])
    except (ValueError, TVUnavailable, ClientError, asyncio.TimeoutError) as e:
        raise ApiError(404, str(e), key=getattr(e, "key", None) or "err_lg_no_icon",
                       vars=getattr(e, "vars", None) or {"id": request.match_info["id"]})
    return web.Response(body=data, content_type=kind.split(";")[0], headers={"Cache-Control": "max-age=86400"})


async def h_roku_apps(request):
    """The couch-tv channel on a Roku asks here for the Roku's channels, in the order arranged from the
    phone (the Roku has no app list a channel may read). Each has "icon", the bridge's copy of the Roku's
    own icon, and "logo", true when the channel has a bundled one named after "package"."""
    if tv.kind != "roku":
        raise ApiError(400, "only for Roku TVs", key="err_only_roku")
    tv.require()
    listed = await tv.apps_on_tv()
    saved, _, was_saved = effective_order()
    rank = {a["package"]: i for i, a in enumerate(saved)} if was_saved else {}
    known = {a["package"]: i for i, a in enumerate(apps.APPS)}
    listed.sort(key=lambda c: (rank.get(c["package"], 9999), known.get(c["package"], 9999), c["title"].lower()))
    tv_q = "" if _current.get() == DEFAULT_TV else "?tv=" + _current.get()
    return ok(apps=[{"id": c["id"], "title": c["title"], "package": c["package"],
                     "icon": f"/api/roku/icon/{c['id']}{tv_q}"} for c in listed])


async def h_roku_icon(request):
    if tv.kind != "roku":
        raise ApiError(400, "only for Roku TVs", key="err_only_roku")
    try:
        data, kind = await tv.icon(request.match_info["id"])
    except (roku.RokuError, ValueError, TVUnavailable) as e:
        raise ApiError(404, str(e), key=getattr(e, "key", None), vars=getattr(e, "vars", None))
    return web.Response(body=data, content_type=kind.split(";")[0], headers={"Cache-Control": "max-age=86400"})


async def h_vega_keys(request):
    """The couch-tv app on a Vega stick asks here for the phone remote's keys (a long poll: it waits up to
    20 seconds for a key, and the asking is how the bridge knows the page is in front). Vega has no way
    for the network to press a key, so the page presses them on itself (tv-home/web/vega.js)."""
    if tv.kind != "vega":
        raise ApiError(400, "only for Fire TV on Vega OS", key="err_only_vega")
    try:
        after = int(request.query.get("after") or 0)
    except ValueError:
        raise ApiError(400, "after must be a number", key="err_after_must_be_number")
    keys, last = await tv.next_keys(after, timeout=20.0)
    return ok(keys=keys, last=last)


async def h_vidaa_pair(request):
    """VIDAA pairing: {} asks the TV to show its PIN, {"pin": "1234"} sends it back (docs/VIDAA.md)."""
    if tv.kind != "vidaa":
        raise ApiError(400, "only for VIDAA TVs", key="err_only_vidaa")
    data = await body(request)
    pin = data.get("pin")
    if pin is None:
        await tv.pair_start()
        return ok(step="pin", note="The TV should now show a 4 digit PIN. Send it as {\"pin\": \"1234\"}.",
                  **messages.note_fields("note_pair_pin_4_digits"))
    if not isinstance(pin, (str, int)) or not vidaa.PIN.match(str(pin).strip()):
        raise ApiError(400, "pin is the 4 digits the TV shows", key="err_pin_4_digits")
    try:
        await tv.pair_finish(str(pin).strip())
    except vidaa.VidaaError as e:
        raise ApiError(409, str(e), key=getattr(e, "key", None), vars=getattr(e, "vars", None))
    return ok(paired=True)


async def h_appletv_pair(request):
    """Apple TV pairing: {} asks the Apple TV to show its PIN, {"pin": "1234"} sends it back (docs/APPLE-TV.md)."""
    if tv.kind != "appletv":
        raise ApiError(400, "only for Apple TVs", key="err_only_appletv")
    data = await body(request)
    pin = data.get("pin")
    try:
        if pin is None:
            await tv.pair_start()
            return ok(step="pin", note="The Apple TV should now show a 4 digit PIN. Send it as {\"pin\": \"1234\"}.",
                      **messages.note_fields("note_appletv_pair_pin_4_digits"))
        if not isinstance(pin, (str, int)) or not re.fullmatch(r"\d{4}", str(pin).strip()):
            raise ApiError(400, "pin is the 4 digits the Apple TV shows", key="err_pin_4_digits_appletv")
        await tv.pair_finish(str(pin).strip())
    except appletv.AppleTVError as e:
        raise ApiError(409, str(e), key=getattr(e, "key", None), vars=getattr(e, "vars", None))
    return ok(paired=True)


# ---------- couch-tv's own app on an Apple TV (tvos/, docs/APPLE-TV.md) ----------
# The app finds the bridge on the network by itself (Bonjour, _couchtv._tcp). When the bridge has a pairing
# key, the app asks for it once: someone gets a six digit code (scripts/appletv-home-code.py, or POST
# /api/appletv/code from the phone remote) and types it on the Apple TV, which swaps it here for the key.
APPLETV_CODE_SECS = 600
appletv_codes = {}          # code -> (runs out at, monotonic; tv id)


def _need_appletv():
    if tv.kind != "appletv":
        raise ApiError(400, "only for Apple TVs (add ?tv=<the Apple TV's id>)", key="err_only_appletv_with_hint")


async def h_appletv_code(request):
    """A six digit code for couch-tv's Apple TV app, good once, for ten minutes. Needs the pairing key."""
    _need_appletv()
    now = time.monotonic()
    for c, (exp, _) in list(appletv_codes.items()):
        if exp <= now:
            appletv_codes.pop(c, None)
    while True:
        code = f"{secrets.randbelow(10 ** 6):06d}"
        if code not in appletv_codes:
            break
    appletv_codes[code] = (now + APPLETV_CODE_SECS, _current.get())
    return ok(code=code, expires_in=APPLETV_CODE_SECS, tv=_current.get())


async def h_appletv_claim(request):
    """Open path: the Apple TV app swaps a six digit code for the pairing key, once. Wrong codes count
    towards the same rate limit as a wrong key."""
    data = await body(request)
    code = str(data.get("code") or "").strip()
    ip = client_ip(request)
    check_pair_lock(ip)
    if is_rate_limited(ip):
        raise ApiError(429, "Too many wrong codes. Please wait a minute.", key="err_too_many_codes")
    found = appletv_codes.pop(code, None) if re.fullmatch(r"\d{6}", code) else None
    if not found or found[0] <= time.monotonic() or found[1] not in TVS:
        record_failed_attempt(ip, code)
        if any(exp > time.monotonic() for exp, _ in appletv_codes.values()):
            pair_wrong(ip=ip, guess=code[:12])   # only while a code is live: nobody can keep the claim locked
        await asyncio.sleep(0.3)
        raise ApiError(401, "that code is not valid (a code works once, for ten minutes)", key="err_invalid_code_10m")
    t = TVS[found[1]]
    return ok(key=config.PAIRING_KEY, tv=found[1], name=t.name)


def appletv_for(named, ip):
    """Which Apple TV a request is about: the one named (?tv=), else the one at the address the request
    came from, else the first in config.json. None when config.json has no Apple TV."""
    tvs = [i for i, t in TVS.items() if t.kind == "appletv"]
    if named in tvs:
        return named
    for i in tvs:
        if ip and ip in (TVS[i].ip, TVS[i].fallback_ip):
            return i
    return tvs[0] if tvs else None


async def h_appletv_hello(request):
    """The Apple TV app's first question: which TV am I. It needs the key, so it also checks the key."""
    tv_id = appletv_for(request.query.get("tv"), (getattr(request, "remote", None) or "").removeprefix("::ffff:"))
    if not tv_id:
        raise ApiError(404, "no Apple TV in config.json (docs/APPLE-TV.md)", key="err_no_appletv_in_config")
    t = TVS[tv_id]
    return ok(tv=tv_id, name=t.name, home_bundle=t.home_bundle(), dock_max=DOCK_MAX)


async def h_appletv_apps(request):
    """The apps on this Apple TV for couch-tv's app, in the order arranged from the phone, without couch-tv
    itself. "id" is the bundle id; "package" names the bundled logo when couch-tv knows the app."""
    _need_appletv()
    tv.require()
    listed = await tv.apps_on_tv()
    saved, line, was_saved = effective_order()
    rank = {a["package"]: i for i, a in enumerate(saved)} if was_saved else {}
    known = {a["package"]: i for i, a in enumerate(apps.APPS)}
    listed = sorted(listed, key=lambda c: (rank.get(c["package"], 9999), known.get(c["package"], 9999), c["title"].lower()))
    return ok(apps=[{"id": c["id"], "title": c["title"], "package": c["package"]} for c in listed],
              line=line if was_saved else DOCK_MAX, dock_max=DOCK_MAX)


async def h_appletv_open(request):
    """Open an app on the Apple TV by its bundle id. A tvOS app cannot open another app by its id, so
    couch-tv's app asks here and the bridge asks the Apple TV over the Companion link."""
    _need_appletv()
    data = await body(request)
    bundle = data.get("bundle")
    if not isinstance(bundle, str) or not appletv.BUNDLE_RE.fullmatch(bundle):
        raise ApiError(
            400,
            "bundle is an app's bundle id, for example com.netflix.Netflix",
            key="err_invalid_bundle_id",
        )
    tv.require()
    kid = _kid_on_appletv(None)
    if kid:
        # kids mode: only the apps on that child's list, whatever the app on the Apple TV asks for
        await tv.refresh_installed()
        if bundle not in {a["id"] for a in appletv_kids_apps(kids.mode(kid))}:
            raise ApiError(
                403,
                "Kids mode is on: that app is not on this child's list.",
                key="err_kids_app_not_allowed",
            )
    try:
        await tv.open_bundle(bundle)
    except appletv.AppleTVError as e:
        raise ApiError(
            502,
            f"the Apple TV would not open {bundle}: {e}",
            key="err_appletv_open_bundle_failed",
            vars={"bundle": bundle, "error": str(e)},
        )
    record_action(request, "launch", {"app": bundle}, True)
    return ok(opened=bundle)


# ---------- kids mode in couch-tv's Apple TV app (bridge/kids.py, docs/APPLE-TV.md "Kids mode") ----------
def _kid_on_appletv(named):
    """The kids profile named (or, with none named, the person watching this Apple TV), or None."""
    pid = store.norm_who(named) if named else cur_who()
    return pid if pid and pid != "both" and kids.is_kid(pid) else None


def appletv_kids_apps(m):
    """A kids profile's allowed apps as apps on this Apple TV: [{id: bundle id, title, package}]. Apps the
    Apple TV does not have are left out, and so are Settings, the App Store and couch-tv itself."""
    names = {c["id"]: c["title"] for c in tv.channels}
    mine = tv.home_bundle()
    out = []
    for pkg in (m or {}).get("apps") or []:
        b = tv.bundle_for(pkg)
        if not b or b in appletv.NOT_FOR_KIDS or b == mine or b.startswith(appletv.HOME_BUNDLE) \
                or any(a["id"] == b for a in out):
            continue
        app = apps.BY_PACKAGE.get(pkg) or apps.BY_ID.get(pkg)
        out.append({"id": b, "title": names.get(b) or (app["name"] if app else b),
                    "package": tv.ids.get(b) or (app["package"] if app else f"appletv.{b}")})
    return out[:kids.MAX_APPS]


async def h_appletv_kids(request):
    """Kids mode for couch-tv's Apple TV app. For the person watching this Apple TV (or ?who=): when they are a
    kids profile, their shelf (with posters and each show's app on this Apple TV), the apps they may open and
    the parent PIN's salted hash, which the app checks a typed PIN against. Never the PIN. Anyone else:
    {"kids": false}."""
    _need_appletv()
    pid = _kid_on_appletv(request.query.get("who"))
    if not pid:
        return ok(kids=False, who=store.norm_who(request.query.get("who")) or cur_who())
    m = kids.mode(pid)
    await kids.enrich(m["shows"], finder.find)
    pub = kids.public_mode(m)
    await tv.refresh_installed()
    shows = []
    for s in pub["shows"]:
        show = {k: s[k] for k in ("id", "title", "season", "episode", "poster", "backdrop") if k in s}
        app = s.get("app")
        if app:
            show["app"] = {**app}
            bundle = tv.bundle_for(app["package"])
            if bundle:
                show["app"]["bundle"] = bundle
        shows.append(show)
    name = next((p["name"] for p in config.PEOPLE if p["id"] == pid), pid)
    return ok(kids=True, who=pid, name=name, shows=shows, apps=appletv_kids_apps(m),
              pin_hash=pub["pin_hash"], pin_salt=pub["pin_salt"], pin_rounds=pub["pin_rounds"],
              grown_ups=[p["id"] for p in config.PEOPLE if not kids.is_kid(p["id"])])


async def _appletv_show_link(show):
    """(app id, the link to hand the Apple TV or None, whether the link reaches the episode) for a shelf show. The show's own "link" from
    config.json first, when it is not an Android intent; else JustWatch, the way the TV home's shelf
    chooses: a free or subscription app the Apple TV has, never a rent or buy page."""
    title = show["title"]
    app_id = show.get("service") or (kids.art.get(title.lower()) or {}).get("service")
    own = show.get("link")
    if own and not own.startswith("intent://") and appletv.URL_RE.fullmatch(own):
        return app_id, own, True
    try:
        best, _ = await finder.find(title)
    except Exception as e:
        log.warning("kids: could not look up %s: %s", title, e)
        return app_id, None, False
    norm = lambda t: re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()
    if not best or norm(best.get("title")) != norm(title):
        return app_id, None, False   # a near name is another show
    for p in best.get("providers") or []:
        app = apps.BY_ID.get(p.get("service"))
        if not app or p.get("kind") in ("rent", "buy") or (app_id and p["service"] != app_id):
            continue
        if not tv.bundle_for(app["package"]):
            continue
        if show.get("season") and best.get("jw_id") and appletv.SHOW_LINKS.get(app["id"], (0, 0, False))[2]:
            try:
                ep = await finder.episode_providers(best["jw_id"], int(show["season"]), show.get("episode"))
                eps = [x.get(k) for x in (ep or {}).get("providers") or [] if x.get("service") == app["id"]
                       for k in ("web", "deeplink")]
                link = appletv.show_link(app["id"], *eps, episode=True)
                if link:
                    return app["id"], link, True
            except Exception as e:
                log.warning("kids: episode lookup failed for %s: %s", title, e)
        return app["id"], appletv.show_link(app["id"], p.get("web"), p.get("deeplink")), False
    return app_id, None, False


def _season_words(show):
    return f"season {show['season']}" + (f" episode {show['episode']}" if show.get("episode") else "")


async def h_appletv_kids_open(request):
    """Open a show from a kids profile's shelf on this Apple TV: {who, id}. Only a show on that shelf. Straight
    into the show where the app takes a link (appletv.SHOW_LINKS), else its app on its own page."""
    _need_appletv()
    data = await body(request)
    pid = _kid_on_appletv(data.get("who"))
    if not pid:
        raise ApiError(404, "That is not a kids profile.", key="err_not_kids_profile")
    show = next((s for s in kids.mode(pid)["shows"] if s["id"] == data.get("id")), None)
    if not show:
        raise ApiError(404, "That show is not on the shelf.", key="err_show_not_on_shelf")
    tv.require()
    await tv.refresh_installed()
    app_id, link, to_episode = await _appletv_show_link(show)
    if link:
        try:
            await tv.open_url(link)
            record_action(request, "kids_open", {"title": show["title"], "how": "link"}, True)
            pick = "" if to_episode or not show.get("season") else f" Pick {_season_words(show)} there."
            if pick:
                nk, nv = "note_appletv_kids_opening_show_season", {
                    "title": show["title"], "season": _season_words(show),
                }
            else:
                nk, nv = "note_appletv_kids_opening_show", {"title": show["title"]}
            return ok(opened="show", note=f"Opening {show['title']}.{pick}",
                      **messages.note_fields(nk, nv))
        except (appletv.AppleTVError, ValueError) as e:
            log.info("kids: the Apple TV would not open the link for %s: %s", show["title"], e)
    app = apps.BY_ID.get(app_id or "")
    if app:
        try:
            await tv.launch_package(app["package"])
            record_action(request, "kids_open", {"title": show["title"], "how": "app"}, True)
            what = show["title"] + (f", {_season_words(show)}" if show.get("season") else "")
            return ok(opened="app", note=f"{app['name']} is open. Pick {what} there.",
                      **messages.note_fields("note_appletv_kids_app_open", {"app": app["name"], "what": what}))
        except (TVUnavailable, ValueError) as e:
            log.info("kids: could not open %s for %s: %s", app["id"], show["title"], e)
    raise ApiError(
        404,
        f"{show['title']} is not on an app on this Apple TV.",
        key="err_show_not_on_appletv",
        vars={"title": show["title"]},
    )


def _lan_address():
    """This computer's address on the home network (the one its default route uses), or None."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
            sk.connect(("192.0.2.1", 9))            # nothing is sent: it only picks the route
            ip = sk.getsockname()[0]
        return None if ipaddress.ip_address(ip).is_loopback else ip
    except OSError:
        return None


async def advertise_for_appletv():
    """Say on the network that a couch-tv bridge is here (Bonjour, _couchtv._tcp), so couch-tv's Apple TV
    app finds it without anyone typing an address. Only when an Apple TV is in config.json. The record
    carries the address and port, never the key."""
    if not any(t.kind == "appletv" for t in TVS.values()) or os.environ.get("COUCHTV_NO_BONJOUR"):
        return None
    ip = _lan_address()
    if not ip:
        log.info("bonjour: no network address, the Apple TV app needs the bridge's address typed in")
        return None
    try:
        from zeroconf import ServiceInfo
        from zeroconf.asyncio import AsyncZeroconf
        info = ServiceInfo("_couchtv._tcp.local.", "couch-tv bridge._couchtv._tcp.local.",
                           addresses=[socket.inet_aton(ip)], port=PORT,
                           properties={"ip": ip, "port": str(PORT), "v": "1"})
        zc = AsyncZeroconf()
        await zc.async_register_service(info, allow_name_change=True)
        log.info("bonjour: couch-tv bridge at %s:%s for the Apple TV app", ip, PORT)
        return zc, info
    except Exception as e:
        log.info("bonjour: not advertised (%s), the Apple TV app needs the bridge's address typed in", e)
        return None


async def h_vidaa_tile(request):
    """VIDAA: ask the TV to add couch-tv to its app row. Newer firmware may refuse (docs/VIDAA.md)."""
    if tv.kind != "vidaa":
        raise ApiError(400, "only for VIDAA TVs", key="err_only_vidaa")
    added = await tv.install_tile()
    return ok(tile=added, note=None if added else "The TV did not add the tile. The browser stays the way couch-tv opens.",
              **messages.note_fields(None if added else "note_vidaa_tile_not_added"))


async def h_vidaa_claim(request):
    """The page a VIDAA or Panasonic TV opens carries a one time code (?vidaa= or ?once=), not the pairing key, because the
    TV's address bar and history are not private. The page swaps the code for the key here, once.
    Open path: a wrong code counts towards the same rate limit as a wrong key."""
    data = await body(request)
    code = data.get("code")
    ip = client_ip(request)
    if is_rate_limited(ip):
        raise ApiError(429, "Too many wrong codes. Please wait a minute.", key="err_too_many_codes")
    for tv_id, t in TVS.items():
        if t.kind in ("vidaa", "panasonic") and t.claim(code):
            return ok(key=config.PAIRING_KEY, tv=tv_id)
    record_failed_attempt(ip, str(code))
    await asyncio.sleep(0.3)
    raise ApiError(401, "that code is not valid (codes work once, for two minutes)", key="err_invalid_code_2m")


async def h_vizio_pair(request):
    """VIZIO pairing: {} asks the TV to show its PIN, {"pin": "1234"} sends it back (docs/VIZIO.md)."""
    if tv.kind != "vizio":
        raise ApiError(400, "only for VIZIO TVs", key="err_only_vizio")
    data = await body(request)
    pin = data.get("pin")
    try:
        if pin is None:
            await tv.pair_start()
            return ok(step="pin", note="The TV should now show a 4 digit PIN. Send it as {\"pin\": \"1234\"}.",
                      **messages.note_fields("note_pair_pin_4_digits"))
        if not isinstance(pin, (str, int)) or not vizio.PIN.match(str(pin).strip()):
            raise ApiError(400, "pin is the 4 digits the TV shows", key="err_pin_4_digits")
        await tv.pair_finish(str(pin).strip())
    except vizio.VizioError as e:
        raise ApiError(409, str(e), key=getattr(e, "key", None), vars=getattr(e, "vars", None))
    return ok(paired=True)


async def h_vizio_apps(request):
    """The apps couch-tv knows how to open on a VIZIO (the TV itself does not list them)."""
    if tv.kind != "vizio":
        raise ApiError(400, "only for VIZIO TVs", key="err_only_vizio")
    return ok(apps=await tv.apps_on_tv())


async def h_panasonic_pair(request):
    """Panasonic pairing, encrypted sets only: {} asks the TV to show its PIN, {"pin": "1234"} sends it
    back (docs/PANASONIC.md). A set that needs no pairing answers step "none"."""
    if tv.kind != "panasonic":
        raise ApiError(400, "only for Panasonic TVs", key="err_only_panasonic")
    data = await body(request)
    pin = data.get("pin")
    try:
        if pin is None:
            if not await tv.pair_start():
                return ok(step="none", note="This TV takes commands without pairing.",
                          **messages.note_fields("note_no_pairing_needed"))
            return ok(step="pin", note="The TV should now show a PIN. Send it as {\"pin\": \"1234\"}.",
                      **messages.note_fields("note_pair_pin"))
        if not isinstance(pin, (str, int)) or not re.match(panasonic.PROTOCOL["pin"], str(pin).strip()):
            raise ApiError(400, "pin is the digits the TV shows", key="err_pin_digits")
        await tv.pair_finish(str(pin).strip())
    except panasonic.PanasonicError as e:
        raise ApiError(409, str(e), key=getattr(e, "key", None), vars=getattr(e, "vars", None))
    return ok(paired=True)


VIDAA_ICON = os.path.join(ROOT, "lg", "app", "largeIcon.png")


async def h_vidaa_icon(request):
    """couch-tv's icon for the VIDAA tile (the same picture as the LG app's)."""
    if not os.path.isfile(VIDAA_ICON):
        raise web.HTTPNotFound()
    return web.FileResponse(VIDAA_ICON, headers={"Cache-Control": "max-age=86400"})
async def h_philips_pair(request):
    """Philips pairing: {} asks the TV to show its PIN, {"pin": "1234"} sends it back
    (docs/PHILIPS-TITAN.md). Needs the pairing key saved first (scripts/philips-secret.py)."""
    if tv.kind != "philips":
        raise ApiError(400, "only for Philips TVs", key="err_only_philips")
    data = await body(request)
    pin = data.get("pin")
    try:
        if pin is None:
            await tv.pair_start()
            return ok(step="pin", note="The TV should now show a PIN. Send it as {\"pin\": \"1234\"}.",
                      **messages.note_fields("note_pair_pin"))
        if not isinstance(pin, (str, int)) or not philips.PIN.match(str(pin).strip()):
            raise ApiError(400, "pin is the digits the TV shows", key="err_pin_digits")
        await tv.pair_finish(str(pin).strip())
    except philips.PhilipsError as e:
        raise ApiError(409, str(e), key=getattr(e, "key", None), vars=getattr(e, "vars", None))
    return ok(paired=True)


async def h_philips_apps(request):
    """The apps a Philips TV lists, with the one couch-tv opens at power on (if any)."""
    if tv.kind != "philips":
        raise ApiError(400, "only for Philips TVs", key="err_only_philips")
    tv.require()
    listed = await tv.apps_on_tv()
    home = tv._home_entry()
    return ok(apps=listed, home_app=home["label"] if home else None)


async def h_philips_sources(request):
    """A Philips TV's inputs, as the TV lists them."""
    if tv.kind != "philips":
        raise ApiError(400, "only for Philips TVs", key="err_only_philips")
    tv.require()
    try:
        return ok(sources=await tv.read_sources())
    except philips.PhilipsError as e:
        raise ApiError(409, str(e), key=getattr(e, "key", None), vars=getattr(e, "vars", None))


async def h_philips_source(request):
    """Switch a Philips TV to one of the inputs it listed: {"name": "HDMI 2"} (or its id)."""
    if tv.kind != "philips":
        raise ApiError(400, "only for Philips TVs", key="err_only_philips")
    data = await body(request)
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ApiError(400, "name is required (an input the TV lists)", key="err_philips_input_name_required")
    try:
        hit = await tv.switch_source(name)
    except ValueError as e:
        raise ApiError(404, str(e), key=getattr(e, "key", None), vars=getattr(e, "vars", None))
    except philips.PhilipsError as e:
        raise ApiError(409, str(e), key=getattr(e, "key", None), vars=getattr(e, "vars", None))
    record_action(request, "input", {"name": name, "input": hit["name"]}, True)
    return ok(input=hit["name"])


async def h_tizen_answer(request):
    data = await body(request)
    if tv.kind == "samsung" and data.get("id"):
        tv.tizen_answer(data["id"], {"ok": bool(data.get("ok")), "error": data.get("error")})
    return ok()


# ---------- "Who's watching?" ----------
WHO_SCREEN = re.compile(r"who.?s watching|who is watching|choose (?:a |your )?profile|select (?:a )?profile", re.I)
PLAY_BUTTONS = ("play", "watch", "watch now", "resume", "continue watching", "start watching", "play movie",
                "watch movie", "play episode", "start")


def profile_order(who, own_only=False):
    """Profile names to look for, best first: the watcher's own (people[].app_profiles, else their
    name), then app_profile_fallback, then everyone else's (left out with own_only)."""
    def names(p):
        return p.get("app_profiles") or [p["name"]]
    me = next((p for p in config.PEOPLE if p["id"] == who), None)
    order = (names(me) if me else []) + config.APP_PROFILE_FALLBACK
    if not own_only:
        order += [n for p in config.PEOPLE if p is not me for n in names(p)]
    return list(dict.fromkeys(order))


# Words an app may put around a profile's name on its "Who's watching?" screen. Disney+ labels its
# profiles "Access Sam's profile" (seen on a Sony Google TV and a Google TV Streamer).
PROFILE_WRAP = {"access", "profile", "s", "open", "select", "choose", "watch", "as", "the", "user"}
PROFILE_BUTTONS = {"add", "edit", "manage", "create", "new", "delete", "switch"}   # never a name by themselves


def _wrapped_name(label, name):
    """Is this label the name with only such words around it? "Access Sam's profile" is, for Sam.
    "Sign out Sam", "Sam and Jo" and "Access Samantha's profile" are not. A name of one letter, or
    one that is itself such a word or a button's ("Add"), never matches this way."""
    words, want = agentic._norm(label).split(), agentic._norm(name).split()
    if len("".join(want)) < 2 or set(want) <= PROFILE_WRAP | PROFILE_BUTTONS:
        return False
    for at in range(len(words) - len(want) + 1):
        if words[at:at + len(want)] == want:
            rest = words[:at] + words[at + len(want):]
            return bool(rest) and set(rest) <= PROFILE_WRAP
    return False


def profile_item(items, order, own=()):
    """The item on a "Who's watching?" screen for the first name in `order` that is on it. A label has
    to be exactly the name. For the names in `own` (the watcher's own and the fallback) a label that
    wraps the name also counts; another person's name is never matched that loosely, so nobody lands
    on someone else's profile because of it."""
    for n in order:
        hit = next((i for i in items if agentic._norm(i["label"]) == agentic._norm(n)), None)
        if not hit and n in own:
            hit = next((i for i in items if _wrapped_name(i["label"], n)), None)
            hit = hit and dict(hit, profile=n)   # what to call it: "Sam", not "Access Sam's profile"
        if hit:
            return hit
    return None


async def get_it_playing(app, link, who):
    """After a deep link: pass a "Who's watching?" screen with the right profile, open the link
    again, and press Play if the app stops on the title page. Returns (started, profile)."""
    pkg = pkg_of(app)
    # Short waits: a profile screen or a title page never plays by itself, and each screen read
    # costs 3 to 4 s already (first real run, Stan, 29 Oct: 36 s from ask to playing).
    if await wait_until_playing(pkg, timeout=1.5):
        return True, None
    picked = None
    for _ in range(2):
        try:
            items = await agentic.ui_items()
        except Exception:
            break
        if any(WHO_SCREEN.search(i["label"]) for i in items):
            names = [i for i in items if i["label"] and not WHO_SCREEN.search(i["label"])]
            hit = profile_item(names, profile_order(who), own=profile_order(who, own_only=True))
            if not hit:
                log.info("profile screen in %s, none of %s on it", app["name"], profile_order(who))
                return False, None
            await tv.adb("shell", f"input tap {hit['x']} {hit['y']}", timeout=8)
            picked = hit.get("profile") or hit["label"]
            log.info("profile screen in %s: picked %s", app["name"], picked)
            await asyncio.sleep(1.2)
            await tv.start_intent(link, pkg, cold=False)
            await tv.wait_for_app({pkg}, timeout=8)
            if await wait_until_playing(pkg, timeout=1.5):
                return True, picked
            continue   # read the screen again: now it is the title page
        button = agentic._button(items, *PLAY_BUTTONS)
        if button and not agentic.stop_labels([button]):
            await tv.adb("shell", f"input tap {button['x']} {button['y']}", timeout=8)
            log.info("pressed %s in %s", button["label"], app["name"])
            return await wait_until_playing(pkg, timeout=15), picked
        break
    return await wait_until_playing(pkg, timeout=6), picked


async def wait_until_playing(pkg, timeout=30, seen=None):
    """True once the app's media session says PLAYING and its position moves on (a profile
    screen or a stuck page never gets there). Netflix started fresh takes about 20 s.
    `seen`, when given, gets "at": the moment (time.monotonic) it was first read as playing and has
    been ever since; a read that is not playing takes it away again."""
    end = time.monotonic() + timeout
    first = None
    while time.monotonic() < end:
        await asyncio.sleep(1.5)
        try:
            out = await tv.adb("shell", "dumpsys media_session", timeout=8)
        except Exception:
            continue
        s = next((s for s in _sessions(out) if s.get("package") == pkg and s.get("state")), None)
        if not s or s["state"] != "PLAYING" or s.get("position") is None:
            first = None
            if seen is not None:
                seen.pop("at", None)   # it stopped again: it has not been playing since then
            continue
        if first is None:
            first = s["position"]
            if seen is not None:
                seen["at"] = time.monotonic()
        elif s["position"] != first:
            return True
    return False


def finish_play(best, app, method, note, season, episode, who, ep_info=None, note_key=None, note_vars=None):
    extra = {}
    if ep_info and ep_info.get("episode"):
        extra = _episode_fields(ep_info)
        season, episode = extra["season"], extra["episode"]
    elif best["type"] == "movie" and best.get("runtime_min"):
        extra = {"duration_ms": best["runtime_min"] * 60000, "duration_source": "justwatch"}
    item = {"title": best["title"], "year": best["year"], "type": best["type"],
            "poster": best["poster"], "backdrop": best["backdrop"], "service": app["id"],
            "season": season, "episode": episode, "started": now_iso(),
            "package": pkg_of(app), "who": who, "ts": time.time()} | extra
    playing["item"] = item
    store.add_history({"title": best["title"], "year": best["year"], "type": best["type"],
                       "poster": best["poster"], "backdrop": best["backdrop"],
                       "service": app["id"], "who": who, "tv": _current.get(),
                       "season": season, "episode": episode,
                       "episode_title": extra.get("episode_title"),
                       "duration_ms": extra.get("duration_ms"), "when": item["started"],
                       "method": method})
    push_now()
    asyncio.get_running_loop().call_later(5, lambda: asyncio.ensure_future(recs_refresh_soon()))
    return {"title": best["title"], "year": best["year"], "type": best["type"],
            "poster": best["poster"], "backdrop": best["backdrop"], "service": app["id"],
            "app": apps.describe_package(pkg_of(app)), "method": method, "note": note,
            **messages.note_fields(note_key, note_vars)}


async def h_play(request):
    data = await body(request)
    title = (data.get("title") or "").strip()
    if not title:
        raise ApiError(400, "title is required", key="err_title_required")
    _reset_paused_idle()
    # No season asked for: open the show where they are up to, never episode 1.
    result = await play(title, data.get("season"), data.get("episode"), data.get("service"),
                        store.norm_who(data.get("who")) or cur_who(),
                        resume=not data.get("season"))
    record_action(request, "play", {k: data[k] for k in ("title", "season", "episode", "service")
                                    if data.get(k)}, True)
    return ok(**result)


async def h_who_get(request):
    return ok(who=cur_who())


async def h_who_set(request):
    data = await body(request)
    who = store.norm_who(data.get("who"))
    if not who:
        raise ApiError(
            400,
            "who must be " + ", ".join(config.PEOPLE_IDS) + " or both",
            key="err_who_must_be",
            vars={"choices": ", ".join(config.PEOPLE_IDS)},
        )
    # Kids mode: moving this TV away from a kids profile needs the parent PIN (docs/CONFIG.md)
    was = cur_who()
    if was != who and kids.is_kid(was):
        check_kids_pin(request, was, data.get("pin"))
    store.save_who(who, _current.get())
    push_now()
    return ok(who=who)


# ---------- people (profiles): any number, ordered, edited from the phone or the TV remote ----------
async def h_people_get(request):
    return ok(people=config.PEOPLE)


PEOPLE_KEEP = ("kid", "guest", "app_profiles")


def keep_people_marks(new, old):
    """What only this computer knows about each person stays when a list comes in: their id (watch history and
    "who is watching" are kept under it), their kid and guest marks and their profile names inside the apps
    (app_profiles). The phone only edits names and order. A TV that took its account's people (design-code.js
    mergeHome) sends them with the account's ids: a person is matched by id, else by name (case and spaces do not
    matter), and then keeps the id they had here. A key the list does carry (app_profiles: [] to clear) wins.
    app_profile_fallback is the house's own (config.json) and is never touched here."""
    def key(n):
        return " ".join(str(n or "").split()).lower()
    old = [p for p in old if isinstance(p, dict) and p.get("id")]
    by_id = {p["id"]: p for p in old}
    sent_ids = {i.get("id") for i in new if isinstance(i, dict)}
    by_name = {}
    for p in old:
        by_name.setdefault(key(p.get("name")), p)
    out, used = [], set()
    for i in new:
        if not isinstance(i, dict):
            out.append(i)
            continue
        o = by_id.get(i.get("id"))
        if o is not None and o["id"] in used:
            o = None
        if o is None:
            cand = by_name.get(key(i.get("name")))
            # a name match only takes over a person this list does not name by id itself
            if cand is not None and cand["id"] not in used and cand["id"] not in sent_ids:
                o = cand
        if o is None:
            out.append(i)
            continue
        used.add(o["id"])
        out.append({**{k: o[k] for k in PEOPLE_KEEP if k in o}, **i, "id": o["id"]})
    return out


async def h_people_set(request):
    """{"people": [...]} replaces the list (order, names, adds and removes).
    {"order": [ids]} only reorders; ids left out keep their place at the end."""
    data = await body(request)
    if isinstance(data.get("people"), list):
        if len(data["people"]) > config.MAX_PEOPLE:
            raise ApiError(
                400,
                f"at most {config.MAX_PEOPLE} people",
                key="err_too_many_people",
                vars={"max": config.MAX_PEOPLE},
            )
        people = data["people"]
    elif isinstance(data.get("order"), list):
        by = {p["id"]: p for p in config.PEOPLE}
        order = [i for i in dict.fromkeys(data["order"]) if isinstance(i, str) and i in by]
        people = [by[i] for i in order] + [p for p in config.PEOPLE if p["id"] not in order]
    else:
        raise ApiError(
            400,
            "people (a list) or order (a list of ids) is required",
            key="err_people_or_order_required",
        )
    for item in people:
        if isinstance(item, dict) and not " ".join(str(item.get("name") or "").split()):
            raise ApiError(400, "every person needs a name", key="err_person_needs_name")
    people = keep_people_marks(people, config.PEOPLE)
    config.set_people(people)
    for tv_id in TVS:   # the person on the couch at a TV was removed
        if store.current_who(tv_id) not in (None, "both", *config.PEOPLE_IDS):
            store.save_who(None, tv_id)
    record_action(request, "people", {"count": len(config.PEOPLE)}, True)
    for tv_id in TVS:
        with_tv(tv_id, push_now)
    return ok(people=config.PEOPLE)


# ---------- kids mode: a shelf of chosen shows, behind a parent PIN (bridge/kids.py) ----------
def check_kids_pin(request, pid, pin):
    """Raise 403 unless pin is the parent PIN for this kids profile; 429 after too many wrong ones."""
    addr = client_ip(request) or "local"
    if kids.locked_out(addr):
        raise ApiError(429, "Too many wrong PINs. Wait a few minutes and try again.", key="err_too_many_pins")
    if not kids.verify(pid, pin):
        kids.wrong_pin(addr)
        raise ApiError(
            403,
            "That PIN is not right." if pin else "The parent PIN is needed for that.",
            key="err_pin_wrong" if pin else "err_parent_pin_needed",
        )


async def kids_list():
    out = []
    for p in config.PEOPLE:
        m = kids.mode(p["id"])
        if not m:
            continue
        await kids.enrich(m["shows"], finder.find)
        pub = kids.public_mode(m)
        names = {p: a["name"] for p, a in apps.BY_PACKAGE.items()}   # the other builds too
        # kids.py knows no TV, so its packages are the ones apps.py names: here they become the builds
        # this TV has (Amazon's YouTube on a Fire TV), the packages the kids home's tiles and launches use
        await settle_builds()
        shows = []
        for s in pub["shows"]:
            s = dict(s)
            if s.get("package"):
                s["package"] = tv_build(s["package"])
            if isinstance(s.get("app"), dict) and s["app"].get("package"):
                s["app"] = dict(s["app"], package=tv_build(s["app"]["package"]))
            shows.append(s)
        out.append({"id": p["id"], "name": p["name"], "shows": shows,
                    "apps": [{"package": tv_build(k), "name": names.get(k, k)} for k in pub["apps"]],
                    # the same hash config.js carries, so a PIN changed on the phone reaches the TV
                    # without a restart. Never the PIN itself.
                    "pin_hash": pub["pin_hash"], "pin_salt": pub["pin_salt"], "pin_rounds": pub["pin_rounds"]})
    return out


async def h_kids_get(request):
    """The kids profiles, their shelves (with posters) and apps, and each PIN's salted hash (never the PIN)."""
    return ok(kids=await kids_list(),
              people=[{"id": p["id"], "name": p["name"], "kids": kids.is_kid(p["id"])} for p in config.PEOPLE])


async def h_kids_set(request):
    """Change a kids profile, always with its PIN: {who, pin, action, ...}. action is one of
    check, add (show: {title, service, season, episode, poster}), remove (id), apps (apps: [...]),
    pin (new_pin), off, and on (new_pin, for someone who is not a kids profile yet)."""
    data = await body(request)
    pid = store.norm_who(data.get("who"))
    if not pid or pid == "both":
        raise ApiError(400, "who must be one person's id", key="err_who_must_be_one_person")
    action = data.get("action")
    m = kids.mode(pid)
    if action == "on":
        if m:
            raise ApiError(409, "That is a kids profile already.", key="err_already_kids_profile")
        if not kids.good_pin(data.get("new_pin")):
            raise ApiError(400, "The PIN must be 4 to 8 digits.", key="err_pin_4_to_8_digits")
        kids.turn_on(pid, str(data["new_pin"]))
    else:
        if not m:
            raise ApiError(404, "That is not a kids profile.", key="err_not_kids_profile")
        check_kids_pin(request, pid, data.get("pin"))
        if action == "add":
            show = kids.clean_show(data.get("show"))
            if not show:
                raise ApiError(400, "show needs a title", key="err_show_needs_title")
            if len(m["shows"]) >= kids.MAX_SHOWS:
                raise ApiError(
                    400,
                    f"A shelf holds {kids.MAX_SHOWS} shows. Remove one first.",
                    key="err_shelf_full",
                    vars={"max": kids.MAX_SHOWS},
                )
            kids.set_shows(pid, m["shows"] + [show])
        elif action == "remove":
            kids.set_shows(pid, [s for s in m["shows"] if s["id"] != data.get("id")])
        elif action == "apps":
            kids.set_apps(pid, data.get("apps"))
        elif action == "pin":
            if not kids.good_pin(data.get("new_pin")):
                raise ApiError(400, "The PIN must be 4 to 8 digits.", key="err_pin_4_to_8_digits")
            kids.set_pin(pid, str(data["new_pin"]))
        elif action == "off":
            kids.turn_off(pid)
        elif action != "check":
            raise ApiError(
                400,
                "action must be check, add, remove, apps, pin, on or off",
                key="err_invalid_kids_action",
            )
    record_action(request, "kids", {"action": action}, True)
    for tv_id in TVS:
        with_tv(tv_id, push_now)
    return ok(kids=await kids_list())


async def h_history(request):
    return ok(items=store.history()[:200])


# ---------- screens ----------
async def screens_list():
    await installed_packages(wait=False)
    out = []
    for s in SCREENS:
        app = apps.BY_PACKAGE.get(s["package"])
        inst = is_installed(app) if app else None
        ready = inst is True
        out.append({"id": s["id"], "name": s["name"], "kind": s["kind"], "ready": ready,
                    "note": None if ready else "Needs Sunshine on the computer and Moonlight on the TV.",
                    **messages.note_fields(None if ready else "note_screens_need_sunshine")})
    return out


async def h_screens(request):
    return ok(screens=await screens_list())


async def h_screens_open(request):
    data = await body(request)
    sid = data.get("id")
    screen = next((s for s in SCREENS if s["id"] == sid), None)
    if not screen:
        raise ApiError(404, f"unknown screen: {sid}", key="err_unknown_screen", vars={"id": sid})
    listed = next(s for s in await screens_list() if s["id"] == sid)
    if not listed["ready"]:
        raise ApiError(409, listed["note"], key=listed.get("note_key"), vars=listed.get("note_vars"))
    got, _ = await launch_app(apps.BY_PACKAGE[screen["package"]])
    record_action(request, "screens_open", {"id": sid}, bool(got))
    return ok(id=sid, note=f"Opened Moonlight. Pick the {screen['name']} on the TV.",
              **messages.note_fields("note_screens_opened_moonlight", {"screen": screen["name"]}))


# ---------- power and volume ----------
power_off_at = {}   # per TV: when the phone last turned it off


async def _home_after_wake(t):
    """LG, after a power-on from the phone: if the power-on hook did not run (off and on again
    quicker than the watcher reads the TV), open couch-tv anyway. An input is left alone with
    leave_inputs, as the hook does."""
    await asyncio.sleep(6)
    if not (t.is_on and t.home_on_wake_until and t.visible is not None and t.visible != t.app_id):
        return
    if t.leave_inputs and t.INPUT.match(t.visible):
        return
    t.home_on_wake_until = 0.0
    try:
        await t._launch(t.app_id, quiet=False)
        t._note("switched on from the phone, opened couch-tv")
    except Exception as e:
        log.warning("home after wake: %s", e)


async def h_power(request):
    data = await body(request)
    state = data.get("state")
    if state not in ("on", "off", "toggle"):
        raise ApiError(400, "state must be on, off or toggle", key="err_power_state_invalid")
    started = time.monotonic()
    if hasattr(tv, "home_on_wake_until") and tv.connected:
        # LG: the phone's idea of on or off can be seconds behind (Quick Start+ standby still
        # answers). Read the TV now; and a second "off" just after it went off means "on again":
        # the button was pressed to wake it.
        try:
            await tv._read_power()
        except Exception:
            pass
        if state == "off" and tv.is_on is False and time.monotonic() - power_off_at.get(_current.get(), -99) < 20:
            log.info("power off asked again just after it went off: turning it on")
            state = "on"
        elif state == "toggle":
            state = "off" if tv.is_on else "on"
    log.info("power %s requested (connected=%s, is_on=%s)", state, tv.connected, tv.is_on)
    if state == "on":
        waking["on"] = True
        push_now()
        try:
            await power_on()
        finally:
            waking["on"] = False
            push_now()
        if hasattr(tv, "home_on_wake_until"):
            asyncio.create_task(_home_after_wake(TVS[_current.get()]))
    else:
        tv.require()
        cur = tv.is_on
        if state == "toggle" or (state == "off" and cur):
            await tv.key("power")
            target = not cur
            for _ in range(20):
                await asyncio.sleep(0.25)
                if tv.is_on == target:
                    break
    if state == "off":
        power_off_at[_current.get()] = time.monotonic()
    record_action(request, "power", {"state": state}, True)
    on = tv.is_on
    log.info("power %s done in %.1fs (connected=%s, is_on=%s)", state,
             time.monotonic() - started, tv.connected, on)
    return ok(power="unknown" if on is None else ("on" if on else "off"))


POWER_ON_BUDGET = 32  # seconds; the phone app waits 40


async def power_on():
    """Turn the TV on and only return once it says it is on (or the budget runs out).

    When the TV is off it drops off the Wi-Fi, and androidtvremote2 then retries with gaps
    growing to 30 s, so the bridge could miss the TV coming back. So:
    send Wake-on-LAN every 2 s, check the remote port every second, and reconnect the moment it
    opens. Then press POWER if it is still in standby, and press again once if it did not take.
    """
    loop = asyncio.get_running_loop()
    end = loop.time() + POWER_ON_BUDGET
    if not tv.connected:
        last_wake = 0.0
        while loop.time() < end and not tv.connected:
            if loop.time() - last_wake >= 2:
                await tv.wake()
                last_wake = loop.time()
            if await tv.port_open():
                log.info("power on: TV is back on the network, reconnecting now")
                if not await tv.reconnect_now():
                    await asyncio.sleep(1)
            else:
                await asyncio.sleep(1)
        if not tv.connected:
            raise TVUnavailable(
                "the TV did not wake over the network (turn it on with its remote)",
                key="err_tv_did_not_wake",
            )
        await asyncio.sleep(1)  # let the TV report its power state
    # Still in standby but on the network ("light" standby, the first minute or so after off):
    # POWER switches it on in under a second. WAKEUP did nothing. A wake packet
    # is the fallback.
    for step in ("power", "wol"):
        if tv.is_on or loop.time() >= end:
            break
        log.info("power on: TV in standby, trying %s", step)
        try:
            if step == "wol":
                await tv.wake()
            else:
                await tv.key(step)
        except Exception as e:
            # An LG woken by Wake-on-LAN refuses POWER while it is still starting up. Keep waiting
            # for it to say it is on instead of failing the request (#56).
            log.info("power on: %s press failed (%s), still waiting", step, e)
        for _ in range(16):
            await asyncio.sleep(0.25)
            if tv.is_on:
                break
    if not tv.is_on:
        raise TVUnavailable(
            "the TV is on the network but did not switch on; try again",
            key="err_tv_did_not_switch_on",
        )


async def h_volume(request):
    data = await body(request)
    if "level" in data and hasattr(tv, "set_volume"):
        await tv.set_volume(max(0, min(100, int(data["level"]))))   # Panasonic: set over UPnP in one step
        record_action(request, "volume", data, True)
        return ok(volume=tv.volume)
    if "level" in data:
        vol = tv.volume
        if not vol["known"]:
            raise ApiError(
                409,
                "this TV does not report a volume level, use up and down",
                key="err_volume_level_not_reported",
            )
        target = max(0, min(100, int(data["level"])))
        want = round(target * vol["max"] / 100)
        diff = want - (vol["level"] or 0)
        for _ in range(min(abs(diff), 50)):
            await tv.key("volume_up" if diff > 0 else "volume_down")
            await asyncio.sleep(0.08)
    else:
        action = data.get("action")
        keys = {"up": "volume_up", "down": "volume_down", "mute": "mute"}
        if action not in keys:
            raise ApiError(
                400,
                "action must be up, down or mute, or send level",
                key="err_volume_action_invalid",
            )
        steps = 1 if action == "mute" else max(1, min(int(data.get("steps", 1)), 20))
        if action == "mute" and hasattr(tv, "set_mute") and tv.volume["known"]:
            await tv.set_mute(not tv.volume["muted"])   # Samsung: set over UPnP, its mute key is ignored. LG: over SSAP
            steps = 0
        for _ in range(steps):
            await tv.key(keys[action])
            await asyncio.sleep(0.08)
    await asyncio.sleep(0.4)
    record_action(request, "volume", data, True)
    return ok(volume=tv.volume)


async def h_screenshot(request):
    png = await tv.screenshot()
    return web.Response(body=png, content_type="image/png", headers={"Cache-Control": "no-store"})


async def h_captures(request):
    manager = request.app[CAPTURES_KEY]
    tv_id = _current.get()
    if request.method == "GET":
        await manager.prepare(tv_id)
        return ok(**manager.status(tv_id))
    data = await body(request)
    action = data.get("action")
    if action == "cancel":
        return ok(**manager.cancel(tv_id))
    preview = data.get("preview_on_tv", action == "arm")
    if not isinstance(preview, bool):
        raise ApiError(400, "preview_on_tv must be true or false.", key="err_capture_preview")
    if action == "capture":
        arm_id = data.get("arm_id")
        if "arm_id" in data and (not isinstance(arm_id, str) or not 1 <= len(arm_id) <= 128):
            raise ApiError(400, "arm_id must be a non-empty string.", key="err_capture_cancelled")
        return ok(**await manager.capture(tv_id, replace=data.get("replace"), preview_on_tv=preview, arm_id=arm_id))
    if action == "arm":
        if preview:
            await manager.prepare(tv_id, force=True)
        return ok(**manager.arm(tv_id, countdown=data.get("countdown", 0),
                                replace=data.get("replace"), preview_on_tv=preview))
    raise ApiError(400, "action must be capture, arm or cancel.", key="err_capture_action")


async def h_capture(request):
    manager = request.app[CAPTURES_KEY]
    tv_id, capture_id = _current.get(), request.match_info["capture_id"]
    if request.method == "POST":
        await body(request)
        manager.finish(tv_id, capture_id)
        return ok()
    if request.path.endswith("/image"):
        return web.Response(body=manager.image(tv_id, capture_id), content_type="image/png")
    return ok(capture=manager.metadata(tv_id, capture_id, owner=not request.get(CAPTURE_SCOPED, False)))


async def h_capture_page(request):
    return web.FileResponse(os.path.join(LAUNCHER_DIR, "capture.html"))


# ---------- Claude ----------
import claude  # noqa: E402  (needs the helpers above)
import agentic  # noqa: E402  (the ask's eyes, installs, inputs, off after this episode)
import sys as _sys  # noqa: E402

agentic.S = _sys.modules[__name__]


async def recs_refresh_soon():
    await claude.refresh_recs(force=True, lang=home_settings().get("settings", {}).get("lang"))


async def h_ask(request):
    if not config.ASK_ENABLED:
        raise ApiError(
            409,
            "Ask is switched off. Turn it on with ask.enabled, or ask.engine and ask.agent_id in config.json (docs/CONFIG.md).",
            key="err_ask_disabled",
        )
    data = await body(request)
    text = (data.get("text") or "").strip()
    if not text:
        raise ApiError(400, "text is required", key="err_text_required")
    if kids.is_kid(store.norm_who(data.get("who")) or cur_who()):
        raise ApiError(403, "Ask is off for a kids profile.", key="err_ask_off_for_kids")
    result = await claude.ask(text, store.norm_who(data.get("who")) or cur_who(), asks,
                              _current.get(), lang=home_settings().get("settings", {}).get("lang"))
    return ok(**result)


# ---------- Ask AI on the TV, and messages and designs from the person's own AI agent (say.py) ----------
async def h_say(request):
    if request.query.get("home") == "1":   # the TV home itself (ask.js), not an agent reading it
        say.heard(_current.get())
    return ok(**say.snapshot(_current.get(), claude._last.get(_current.get() or "default")))


async def h_say_message(request):
    data = await body(request)
    return ok(message=say.message(_current.get(), data.get("text"), data.get("from"), data.get("seconds")))


async def h_say_design(request):
    data = await body(request)
    # the TV fetches it and always asks "Use this design?" first: someone at the TV says yes
    # listening: the TV home asked in the last 30 s; false means it shows the design when it next opens
    # (within 10 minutes, ask.js), and the phone remote says so instead of "Sent"
    return ok(design=say.design(_current.get(), data.get("code"), data.get("from")), asks_first=True,
              listening=say.listening(_current.get()))


async def h_say_scene(request):
    data = await body(request)
    sc = say.scene(_current.get(), data.get("pick"))   # anything but next or prev: a 400
    # listening false: the TV home is not on screen now, so the phone remote says it changes once it is
    return ok(scene=sc, listening=say.listening(_current.get()))


async def h_recs(request):
    who = store.norm_who(request.query.get("who"))
    picks, updated = await claude.cached_recs(who, lang=home_settings().get("settings", {}).get("lang"))
    return web.json_response({"ok": True, "updated": updated,
                              "continue": continue_items(who, request_base(request)), "picks": picks})


# ---------- the phone's Home settings page (on-tv/web/setup.html), served here for a bridge TV ----------
# Same page and endpoints as the on-TV app's /setup (Server.kt), with the bridge's own key: the 6 digit
# code from the TV's Home settings QR (or "Show a code on the TV") is swapped for the pairing key, the
# key the phone remote pairs with. At home and a design's widget settings stay in the TV home's own
# store: they are handed to it through phonepage.py (the TV home asks GET /api/phone/inbox).
PHONE_KEYS = ("place", "photos")          # Home settings keys the phone's page changes (SettingsMerge.PHONE_KEYS)
PHONE_PATCH_KEYS = {"place"}              # what settings_patch may change (Server.kt PATCH_KEYS)
ATHOME_EDIT_KEYS = {"note", "lists", "wifi", "guide", "cal_url", "stay_url", "checkin", "checkout", "widget_set", "design_apps"}
_TV_ID_SAFE = re.compile(r"[A-Za-z0-9_-]{1,40}")
_pair_start_at = [0.0]
_photo_one = [None]   # (loop, asyncio.Semaphore(1)), made in the running loop: one phone photo decoded at a time


def _same_site_only(request):
    """The code calls answer only the phone's page itself (its own http address) or a client with no
    Origin: never Origin null or file:, which any web page can send from a sandboxed frame (the TV apps
    that send those never pair by code)."""
    origin = (request.headers.get("Origin") or "").strip().lower()
    if origin and not origin.startswith(("http://", "https://")):
        raise ApiError(403, "forbidden origin", key="err_something_wrong")


async def pair_with_code(request, pin):
    """POST /api/pair {"pin": "123456"}: the code shown on the TV, once, for the pairing key."""
    _same_site_only(request)
    check_pair_lock()   # 15 wrong codes in 10 minutes, while a code was live, lock code pairing for 10 minutes
    ip = client_ip(request)
    # one address: 5 different wrong codes in 10 minutes, then it waits (about 720 guesses a day at most)
    if is_rate_limited(ip):
        raise ApiError(429, "Too many wrong codes. Wait a minute, then try again.", key="err_too_many_codes")
    wait = phonepage.address_wait(ip, PAIR_LOCK_WINDOW, time.monotonic())
    if wait:
        mins = max(1, -(-wait // 60))
        raise ApiError(429, f"Too many wrong codes. Wait {mins} min, then try again.",
                       key="err_pairing_locked", vars={"minutes": mins}, retry_after=wait)
    await asyncio.sleep(0.4)   # slows guessing a little more (Server.kt)
    check_pair_lock()   # (a lock made while this one waited)
    was_live = phonepage.current_pin() is not None
    if not phonepage.pair(pin, ip):
        if was_live:
            # only a guess at a live code counts (with no code there is nothing to guess, so nobody can keep
            # pairing locked that way), and the same wrong code again from one address is not a new guess
            record_failed_attempt(ip, "pin:" + str(pin))
            if phonepage.counts_for_lock(ip, pin, PAIR_LOCK_WINDOW, time.monotonic()):
                pair_wrong()
        raise ApiError(401, "That code has expired. Ask the TV for a new one." if not phonepage.current_pin()
                       else "That code is not right. Check the TV.", key="err_code_expired" if not phonepage.current_pin() else "err_code_wrong")
    # no pairing key set: every call is open already, so there is nothing to hand over
    return ok(paired=True, token=config.PAIRING_KEY or "open")


async def h_pair_start(request):
    """"Show a code on the TV" on the phone's pairing screen: the TV's live code (the one in its QR), or a new
    one when it has 90 s or less left, shown as a line on that TV's home. Never swaps a live code."""
    _same_site_only(request)
    check_pair_lock()
    now = time.time()
    if now - _pair_start_at[0] < 5:
        raise ApiError(429, "A code is on the TV already. Wait a moment, then ask again.", key="err_code_on_tv")
    _pair_start_at[0] = now
    phonepage.show_pin(_current.get())
    return ok(digits=6, expires_in=phonepage.pin_seconds_left(), note="The code is on the TV now.", **messages.note_fields("note_code_on_tv"))


def phone_extras():
    """What the phone's Home settings page reads besides the settings: that this is a home computer
    (the page leaves out what only the on-TV app does), the people and the town now."""
    w = config.WEATHER or {}
    kind = next((t.get("kind") for t in TV_CONFIG["tvs"] if t["id"] == _current.get()), None)
    # what draws this TV's home: the couch-tv home page ("web": Samsung, LG, Android TV...), the Roku channel,
    # the Apple TV app, or nothing of couch-tv's (a VIZIO: the phone remote only). Only the web home keeps At
    # home, your photos and a design's widgets; the others take the town and the people from here.
    home = {"roku": "roku", "appletv": "appletv", "vizio": "none"}.get(kind, "web")
    return {"mode": "bridge", "home": home, "people": [{"id": p["id"], "name": p["name"]} for p in config.PEOPLE],
            "weather": {"place": w.get("place")} if w.get("place") else None,
            "tv_name": next((t.get("name") for t in TV_CONFIG["tvs"] if t["id"] == _current.get()), "") or ""}


def _write_settings(settings):
    updated = settings_stamp()
    store._write(_settings_path(), {"settings": settings, "updated": updated})
    phonepage.settings_changed(_current.get(), updated)
    return updated


def settings_patch(p):
    """The phone's change to Home settings: only the keys it names (null takes one out), so a town picked
    on the phone never undoes a look picked on the TV. "place" is the home's town, as the TV saves it (set from the phone, Studio or the account page)."""
    if not isinstance(p, dict) or not p:
        raise ApiError(400, "settings_patch must be an object", key="err_body_must_be_json_object")
    for k in p:
        if k not in PHONE_PATCH_KEYS:
            raise ApiError(400, f"{k} is not changed from the phone", key="err_unknown_key", vars={"key": k})
    pl = p.get("place")
    if pl is not None:
        if not isinstance(pl, dict):
            raise ApiError(400, "place must be an object or null", key="err_body_must_be_json_object")
        if not (_num(pl.get("lat"), -90, 90) and _num(pl.get("lon"), -180, 180)) or not str(pl.get("name") or "").strip():
            raise ApiError(400, "place needs a name, and lat and lon as numbers", key="err_body_must_be_json_object")
    s = dict(home_settings()["settings"])
    for k, v in p.items():
        if v is None:
            s.pop(k, None)
        else:
            s[k] = v
    s = clean_settings(s)
    updated = _write_settings(s)
    return {"settings": s, "updated": updated}


async def h_phone_link(request):
    """For the TV home's Home settings QR and Hold OK, Edit on your phone: this computer's /setup with a
    pairing code inside (#pin=, the phone remote's pairing QR format). Only the TV home asks (it has the
    key); the address is the one the TV reached this computer by, so the phone on the same Wi-Fi can too."""
    host = (request.headers.get("Host") or "").strip()
    name = host_name(host)
    if not name or name in ("localhost", "::1") or name.startswith("127."):
        ip = lan_ipv4()
        if not ip:
            raise ApiError(503, "This computer is not on a network yet.", key="err_something_wrong")
        host = f"{ip}:{PORT}"
    check_pair_lock()   # locked: no QR with a code that cannot work (the TV home hides it and asks again)
    tv = _current.get()
    q = f"?tv={tv}" if tv != DEFAULT_TV and _TV_ID_SAFE.fullmatch(tv) else ""
    pin = phonepage.pin_for_qr(tv)
    return ok(url=f"http://{host}/setup{q}#pin={pin}", pin_expires_in=phonepage.pin_seconds_left())


def _athome_answer(r):
    if r is None:
        return ok(live=False, queued=True)
    if r.get("refused"):
        raise ApiError(409, str(r.get("error") or "Open the Couch TV home on the TV first, then save again."), key="err_tv_home_closed")
    if not r.get("ok"):
        raise ApiError(400, str(r.get("error") or "That did not save."), key="err_something_wrong")
    return ok(live=True, athome=r.get("athome") if isinstance(r.get("athome"), dict) else {})


async def h_athome_get(request):
    view = phonepage.read(_current.get())
    return ok(live=False) if view is None else ok(live=True, athome=view)


async def h_athome_set(request):
    data = await body(request)
    e = data.get("edit")
    if not isinstance(e, dict) or not e:
        raise ApiError(400, "edit is required", key="err_body_must_be_json_object")
    if phonepage.json_size(e) > phonepage.EDIT_MAX:
        raise ApiError(413, "That is too much to send at once.", key="err_too_big")
    bad = [k for k in e if k not in ATHOME_EDIT_KEYS]
    if bad:
        raise ApiError(400, f"{bad[0]} is not changed from the phone", key="err_unknown_key", vars={"key": bad[0]})
    try:
        r = await phonepage.edit(_current.get(), e)
    except phonepage.Refused as x:
        raise ApiError(x.status, str(x), key=x.key)
    return _athome_answer(r)


async def h_phone_inbox(request):
    """The TV home's side: the phone's changes waiting for it, and what else it should know now."""
    return ok(**phonepage.inbox(_current.get()))


async def h_phone_view(request):
    data = await body(request)
    v = data.get("athome")
    if v is not None and not isinstance(v, dict):
        raise ApiError(400, "athome must be an object or null", key="err_body_must_be_json_object")
    if phonepage.json_size(v) > phonepage.VIEW_MAX:
        raise ApiError(413, "too big", key="err_too_big")
    phonepage.take_view(_current.get(), v)
    return ok()


async def h_phone_done(request):
    data = await body(request)
    eid, result = data.get("id"), data.get("result")
    if not isinstance(eid, int) or isinstance(eid, bool) or not isinstance(result, dict):
        raise ApiError(400, "id (a number) and result (an object) are required", key="err_body_must_be_json_object")
    if phonepage.json_size(result) > phonepage.VIEW_MAX:
        raise ApiError(413, "too big", key="err_too_big")
    return ok(taken=phonepage.done(_current.get(), eid, result))


def _photo_count(s):
    return len(s.get("photos") or [])


def _listed_photos():
    names = set()
    for t in TV_CONFIG["tvs"]:
        d = store._read(os.path.join(store.DATA, f"settings.{t['id']}.json"), None)
        for ph in ((d or {}).get("settings") or {}).get("photos") or []:
            if isinstance(ph, dict) and isinstance(ph.get("file"), str):
                names.add(ph["file"])
    return names


async def h_photos_add(request):
    """A photo from the phone's Home settings page: the picture itself is the body (up to 25 MB), read
    only after the key was checked (the middleware). A refused upload closes the connection, so its
    unread bytes are never taken as the next request."""
    def refuse(status, msg):
        resp = web.json_response({"ok": False, "error": msg}, status=status)
        resp.force_close()
        return resp
    length = request.content_length
    if not length:
        return refuse(400, "No photo came through. Try again.")
    if length > phonepage.PHOTO_MAX_UPLOAD:
        return refuse(413, "That photo is too big. Pick one under 25 MB.")
    if _photo_count(home_settings()["settings"]) >= MAX_PHOTOS:
        return refuse(409, f"The TV holds {MAX_PHOTOS} photos. Remove one first.")
    raw = bytearray()
    async for chunk in request.content.iter_chunked(64 * 1024):
        raw.extend(chunk)
        if len(raw) > phonepage.PHOTO_MAX_UPLOAD:
            return refuse(413, "That photo is too big. Pick one under 25 MB.")
    loop = asyncio.get_running_loop()
    if _photo_one[0] is None or _photo_one[0][0] is not loop:
        _photo_one[0] = (loop, asyncio.Semaphore(1))
    try:
        # one photo at a time: decoding a big picture takes a lot of memory, and a small home computer
        # must never decode several at once
        async with _photo_one[0][1]:
            name = await asyncio.get_running_loop().run_in_executor(None, phonepage.make_photo, bytes(raw), store.DATA)
    except phonepage.Refused as x:
        return refuse(x.status, str(x))
    s = dict(home_settings()["settings"])
    photos = list(s.get("photos") or [])
    if len(photos) >= MAX_PHOTOS:
        os.remove(os.path.join(phonepage.photo_dir(store.DATA), name))
        return refuse(409, f"The TV holds {MAX_PHOTOS} photos. Remove one first.")
    pid = format(int(time.time() * 1000), "x")[-8:] + secrets.token_hex(2)
    photo = {"id": pid, "file": name}
    photos.append(photo)
    s["photos"] = photos
    _write_settings(clean_settings(s))
    phonepage.drop_strays(store.DATA, _listed_photos())
    return ok(photo=photo, count=len(photos))


async def h_photos_remove(request):
    data = await body(request)
    pid = data.get("id")
    s = dict(home_settings()["settings"])
    photos = [p for p in (s.get("photos") or []) if isinstance(p, dict)]
    gone = next((p for p in photos if p.get("id") == pid), None) if isinstance(pid, str) and pid else None
    if gone is None:
        raise ApiError(404, "That photo is not on the TV any more.", key="err_not_found")
    s["photos"] = [p for p in photos if p is not gone]
    _write_settings(clean_settings(s))
    path = phonepage.photo_path(store.DATA, gone.get("file"))
    if path and gone.get("file") not in _listed_photos():
        with contextlib.suppress(OSError):
            os.remove(path)
    return ok(count=len(s["photos"]))


async def h_photo_get(request):
    """A photo the phone sent, for the TV home's scenes and the phone page's list (the key is needed)."""
    path = phonepage.photo_path(store.DATA, request.match_info.get("name"))
    if not path:
        raise ApiError(404, "no such photo", key="err_not_found")
    # the name is new for every photo, so the TV may keep it; private: never in a shared cache
    return web.FileResponse(path, headers={"Content-Type": "image/jpeg", "Cache-Control": "private, max-age=86400"})


async def h_setup_page(request):
    return web.FileResponse(os.path.join(PHONE_PAGE_DIR, "setup.html"),
                            headers={"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"})


async def h_setup_shim(request):
    return web.FileResponse(os.path.join(PHONE_PAGE_DIR, "shim.js"),
                            headers={"Content-Type": "application/javascript", "Cache-Control": "no-cache"})


async def h_api_missing(request):
    raise ApiError(404, "no such endpoint", key="err_no_such_endpoint")


async def h_options(request):
    return web.Response(status=204)


# ---------- static front ends ----------
PLACEHOLDER = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>{name}</title><body style="font:16px system-ui;background:#111;color:#eee;padding:24px">
<h1>{name}</h1><p>Not built yet. The bridge API is live at <a style="color:#8cf" href="/api/now">/api/now</a>.</p>"""


# What the static front ends send back with each file. Code and text are compressed on the fly
# (gzip or deflate, whichever the page accepts) and stay "no-cache": the page revalidates them on
# every load and gets a 304 from the ETag unless the file changed, so an edit still lands at once.
# Pictures, fonts and video are cached for an hour (a replaced picture under the same name shows
# within the hour, or after a restart of the home that clears the cache). The phone remote's built
# files carry a content hash in their names, so those are cached for a year. Measured on a Fire TV
# Cube on a weak Wi-Fi link: a reload of the home fetched 920 KB of uncompressed script and style
# and revalidated 21 MB of backgrounds one by one before this.
COMPRESSIBLE_TYPES = {"text/html", "text/css", "text/plain", "application/javascript", "text/javascript",
                      "application/json", "application/manifest+json", "image/svg+xml", "application/xml"}
MEDIA_MAX_AGE = 3600
HASHED_NAME = re.compile(r"-[A-Za-z0-9_-]{8}\.[A-Za-z0-9]+$")


def static_cache_control(folder, rel, ctype):
    """The Cache-Control for one served file (see the note above)."""
    if ctype in COMPRESSIBLE_TYPES:
        return "no-cache"
    if folder == REMOTE_DIR and HASHED_NAME.search(os.path.basename(rel)):
        return "public, max-age=31536000, immutable"
    return "public, max-age=%d" % MEDIA_MAX_AGE


def static_handler(folder, name):
    async def handler(request):
        rel = request.match_info.get("path", "")
        base = os.path.realpath(folder)
        target = os.path.realpath(os.path.join(folder, rel))
        # base + os.sep, so a sibling folder whose name starts the same (dist_old next to dist) is
        # outside too (#179), and realpath blocks symlinks inside folder pointing outside.
        if target != base and not target.startswith(base + os.sep):
            raise web.HTTPForbidden()
        if os.path.isdir(target):
            target = os.path.join(target, "index.html")
        if not os.path.isfile(target):
            # Single page app: unknown paths without a file extension get index.html.
            index = os.path.join(folder, "index.html")
            if "." in os.path.basename(rel) or not os.path.isfile(index):
                if not os.path.isfile(index):
                    return web.Response(text=PLACEHOLDER.format(name=name), content_type="text/html")
                raise web.HTTPNotFound()
            target = index
        if os.path.basename(target) == "index.html":
            # Tell the page this computer's number address (the one the phone reached), so a page
            # opened by the .local name can move to it before the icon is added.
            sock = request.transport.get_extra_info("sockname") if request.transport else None
            ip = (sock[0] if sock else "").removeprefix("::ffff:")
            if ip.count(".") != 3 and not ip.startswith("::1"):
                ip = lan_ipv4()   # the phone came in over IPv6: hand it the IPv4 instead
            with open(target, encoding="utf-8") as f:
                html = f.read()
            tags = []
            if ip.count(".") == 3 and not ip.startswith("127."):
                tags.append('<meta name="lan-ip" content="%s">' % ip)
            if folder == REMOTE_DIR:
                tags.append('<script src="/bridge/shim.js"></script>')
            if tags and "<head>" in html:
                html = html.replace("<head>", "<head>\n  " + "\n  ".join(tags), 1)
            resp = web.Response(text=html, content_type="text/html",
                                headers={"Cache-Control": "no-cache", "Vary": "Accept-Encoding"})
            resp.enable_compression()
            return resp
        ctype = mimetypes.guess_type(target)[0] or "application/octet-stream"
        if target.endswith(".webmanifest"):
            ctype = "application/manifest+json"
        headers = {"Cache-Control": static_cache_control(folder, rel, ctype), "Content-Type": ctype}
        if ctype in COMPRESSIBLE_TYPES:
            headers["Vary"] = "Accept-Encoding"
            # Answer "has it changed?" here, before compression is in play: aiohttp 3.14 writes the
            # compressor's trailer after a 304 when compression is on, which breaks the next answer
            # on the same connection (seen in tests/test_static_handler.py). Same ETag as aiohttp's.
            st = os.stat(target)
            etag = f"{st.st_mtime_ns:x}-{st.st_size:x}"
            if static_not_modified(request, etag, st.st_mtime):
                return web.Response(status=304, headers={**headers, "ETag": '"%s"' % etag})
        # FileResponse answers a Range request by itself (aiohttp 3.14): 206 with Content-Range and
        # Accept-Ranges: bytes for one byte range (a start and end, a suffix, or open ended), 416
        # with "bytes */<size>" for a range past the end, a malformed one or several at once, and
        # HEAD the same way with no body. The Loop look's video (tv-home/web/loop/) depends on it:
        # the WebView's media player seeks with Range, and a seek at the loop's wrap must not fetch
        # the whole file again. Pinned by tests/test_loop_serving.py. Media is never compressed,
        # so a partial answer is always plain bytes.
        # Two corners aiohttp leaves as they are, accepted here: If-Range is honoured only in its
        # date form (an entity tag in it is not compared, so a Range request with a stale tag still
        # gets 206 of the new file; RFC 9110 wants the whole file), and an unknown range unit
        # ("bits=0-9") gets 416 where the RFC says to ignore the header. The tag case needs
        # make-loop.sh re-run while the TV plays, and Chromium's media loader compares each 206's
        # validators and starts the load again when they change, so no splice was seen.
        resp = web.FileResponse(target, headers=headers)
        if ctype in COMPRESSIBLE_TYPES:
            resp.enable_compression()   # only when the page says it accepts it
        return resp
    return handler


def static_not_modified(request, etag, mtime):
    """True when the request's If-None-Match (or, without one, If-Modified-Since) says the copy the
    page holds is this file: the weak marker and the quotes are stripped, as aiohttp does."""
    inm = request.headers.get("If-None-Match")
    if inm:
        tags = [t.strip() for t in inm.split(",")]
        return "*" in tags or any(t.removeprefix("W/").strip('"') == etag for t in tags)
    ims = request.if_modified_since
    return bool(ims) and int(mtime) <= int(ims.timestamp())



# ---------- the TV's offline copy of its home ----------
# The TV app copies these files into its own storage, so its home still works with the computer off.
# The fingerprint changes whenever any file changes; the TV only copies when it does.
OFFLINE_SKIP = ("mock",)


def offline_skips(rel):
    """True for a file the offline copy leaves out: the mock bridge, and the Loop look's video
    (loop/*.mp4, up to 80 MB), which the bridge streams. The rest of loop/ is small and stays in:
    the posters (loop/*.jpg, a few hundred KB in all), so a Loop home with the computer off shows a
    still of its loop, the cut-outs (loop/*-fg.png, tens of KB), so the clock stays behind the
    peak over that still instead of dropping and jumping back up when the picture is missing, and
    loop.json (docs/LOOP.md)."""
    return rel.startswith(OFFLINE_SKIP) or (rel.startswith("loop/") and rel.endswith(".mp4"))


async def h_tv_manifest(request):
    import hashlib
    files, h = [], hashlib.sha256()
    for dirpath, _, names in sorted(os.walk(LAUNCHER_DIR)):
        for n in sorted(names):
            full = os.path.join(dirpath, n)
            rel = os.path.relpath(full, LAUNCHER_DIR).replace(os.sep, "/")
            if n.startswith(".") or offline_skips(rel):
                continue
            st = os.stat(full)
            files.append({"path": rel, "size": st.st_size})
            h.update(f"{rel}:{st.st_size}:{int(st.st_mtime)}\n".encode())
    cj = _config_js().encode()
    files.append({"path": "config.js", "size": len(cj)})
    h.update(cj)
    return web.json_response({"ok": True, "version": h.hexdigest()[:16], "files": files},
                             headers={"Cache-Control": "no-cache"})

def _config_js(tv_id=None):
    return "window.COUCH_CONFIG = " + json.dumps(config.public(tv_id)) + ";\n"


def _tv_of_page(request):
    """Which TV asked for config.js: ?tv= on it, else the ?tv= of the page that loaded it (the launcher adds it on
    any TV that is not the default). None: the default TV."""
    for src in (request.query_string, request.headers.get("Referer", "").partition("?")[2]):
        m = re.search(r"(?:^|[?&])tv=([a-z0-9-]+)", src)
        if m and m.group(1) in TVS:
            return m.group(1)
    return None


async def h_tv_config_js(request):
    """The home page reads its people and weather place from here (and saves a copy offline)."""
    resp = web.Response(text=_config_js(_tv_of_page(request)), content_type="application/javascript",
                        headers={"Cache-Control": "no-cache", "Vary": "Accept-Encoding"})
    resp.enable_compression()
    return resp


async def h_config(request):
    return ok(**config.public(_current.get()))


async def h_tv_redirect(request):
    raise web.HTTPFound("/tv/")


# ---------- sleep timer ----------


def _sleep_set(ends_iso):
    if sleep["handle"]:
        sleep["handle"].cancel()
        sleep["handle"] = None
    sleep["ends"] = ends_iso
    store.save_sleep(ends_iso, _current.get())
    if ends_iso:
        delay = max(0.0, datetime.fromisoformat(ends_iso).timestamp() - time.time())
        sleep["handle"] = asyncio.get_running_loop().call_later(
            delay, lambda: asyncio.ensure_future(_sleep_fire()))
    push_now()


async def _sleep_fire():
    sleep["handle"] = None
    log.info("sleep timer: pausing and turning the TV off")
    try:
        if tv.connected and tv.is_on:
            await tv.key("pause")
            await asyncio.sleep(1.5)
            if tv.is_on:
                await tv.key("power")
    except Exception as e:
        log.warning("sleep timer could not turn the TV off: %s", e)
    sleep["ends"] = None
    store.save_sleep(None, _current.get())
    push_now()


# ---------- smart idle (paused-media auto-off) ----------


def _paused_idle_state():
    return tv.state.setdefault("paused_idle", {"since": None, "pkg": None, "ends": None, "snoozed_until": 0.0})


def _smart_idle_cfg():
    raw = home_settings().get("settings", {}).get("smart_idle")
    return config._smart_idle(raw if isinstance(raw, dict) else config.HOME.get("smart_idle"))


def _in_quiet_hours(qh, now_dt=None):
    if not isinstance(qh, dict) or not qh.get("enabled"):
        return False
    dt = now_dt or datetime.now(HOME_TZ)
    cur = dt.hour * 60 + dt.minute
    sh, sm = (int(x) for x in config._hhmm(qh.get("start"), "23:00").split(":"))
    eh, em = (int(x) for x in config._hhmm(qh.get("end"), "06:00").split(":"))
    start, end = sh * 60 + sm, eh * 60 + em
    if start == end:
        return True
    return (start <= cur < end) if start < end else (cur >= start or cur < end)


def _reset_paused_idle(snooze_seconds=0.0):
    st = _paused_idle_state()
    changed = st.get("ends") is not None
    st["since"] = None
    st["pkg"] = None
    st["ends"] = None
    if snooze_seconds > 0:
        st["snoozed_until"] = time.time() + snooze_seconds
    if changed:
        push_now()


async def _paused_idle_step(state_str, pkg, now_ts=None):
    """Track paused playback and power off the TV when paused_idle_minutes elapses.
    Never triggers when state_str is empty/None (e.g. HDMI inputs or games with no media session)."""
    st = _paused_idle_state()
    cfg = _smart_idle_cfg()
    now_t = time.time() if now_ts is None else now_ts
    if not cfg["enabled"] or not tv.connected or not tv.is_on or not pkg or state_str != "paused":
        if st.get("since") is not None or st.get("ends") is not None:
            _reset_paused_idle()
        return False
    if now_t < st.get("snoozed_until", 0.0):
        return False
    qh = cfg["quiet_hours"]
    mins = qh["idle_minutes"] if _in_quiet_hours(qh) else cfg["paused_idle_minutes"]
    if mins <= 0:
        if st.get("since") is not None or st.get("ends") is not None:
            _reset_paused_idle()
        return False
    if st.get("since") is None or st.get("pkg") != pkg:
        st["since"] = now_t
        st["pkg"] = pkg
    deadline = st["since"] + mins * 60
    new_ends = datetime.fromtimestamp(deadline, HOME_TZ).isoformat(timespec="seconds") if deadline - now_t <= 300 else None
    if new_ends != st.get("ends"):
        st["ends"] = new_ends
        push_now()
    if now_t < deadline:
        return False
    log.info("smart idle: %s paused for %d min, turning TV off", pkg, mins)
    st["since"] = None
    st["pkg"] = None
    st["ends"] = None
    if sleep.get("ends"):
        _sleep_set(None)
    try:
        if tv.is_on:
            await tv.key("power")
    except Exception as e:
        log.warning("smart idle could not turn TV off: %s", e)
    push_now()
    return True


async def h_idle_cancel(request):
    cfg = _smart_idle_cfg()
    qh = cfg["quiet_hours"]
    mins = qh["idle_minutes"] if _in_quiet_hours(qh) else cfg["paused_idle_minutes"]
    _reset_paused_idle(snooze_seconds=max(300, mins * 60))
    return ok(snoozed=True)


# ---------- weather for the home (Open-Meteo: free, no account, no key) ----------
# The place comes from "weather" in config.json. Fetched at most every 30 minutes.
WEATHER_AT = {k: config.WEATHER[k] for k in ("lat", "lon", "place")}
WEATHER_EVERY = 30 * 60
WMO = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog",
       51: "Drizzle", 53: "Drizzle", 55: "Drizzle", 56: "Drizzle", 57: "Drizzle",
       61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Rain", 67: "Rain",
       80: "Showers", 81: "Showers", 82: "Heavy showers", 95: "Storms", 96: "Storms", 99: "Storms"}
weather_cache = {"at": 0.0, "data": None}
_weather_by_town = {}   # a TV whose town was picked in Home settings (the TV or the phone's page): {(lat, lon): cache}


def tv_town():
    """This TV's town from its Home settings (the town set from the phone page, Couch TV Studio or the account page), else None:
    Roku and Apple TV read the weather from here, so a town picked on the phone reaches them too."""
    pl = home_settings()["settings"].get("place")
    if isinstance(pl, dict) and _num(pl.get("lat"), -90, 90) and _num(pl.get("lon"), -180, 180):
        return {"lat": pl["lat"], "lon": pl["lon"], "place": str(pl.get("name") or "")[:40],
                "timezone": str(pl.get("timezone") or "auto")}
    return None


async def get_weather(at=None):
    cache = weather_cache if at is None else _weather_by_town.setdefault((at["lat"], at["lon"]), {"at": 0.0, "data": None})
    if len(_weather_by_town) > 20:
        _weather_by_town.clear()
    where = at or dict(WEATHER_AT, timezone=config.WEATHER["timezone"])
    if cache["data"] and time.time() - cache["at"] < WEATHER_EVERY:
        return cache["data"]
    import aiohttp
    url = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
           "&current=temperature_2m,weather_code,is_day&daily=temperature_2m_max,temperature_2m_min"
           "&timezone={tz}&forecast_days=1").format(tz=str(where["timezone"]).replace("/", "%2F"), lat=where["lat"], lon=where["lon"])
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as s:
            async with s.get(url) as r:
                j = await r.json()
        cur, day = j["current"], j.get("daily", {})
        code = int(cur.get("weather_code", -1))
        cache["data"] = {
            "place": where["place"], "temp": round(cur["temperature_2m"]),
            "code": code, "text": WMO.get(code, ""), "is_day": bool(cur.get("is_day")),
            "high": round(day["temperature_2m_max"][0]) if day.get("temperature_2m_max") else None,
            "low": round(day["temperature_2m_min"][0]) if day.get("temperature_2m_min") else None,
        }
        cache["at"] = time.time()
    except Exception as e:  # keep the last good reading; the home shows the date alone without one
        log.warning("weather: %s", e)
    return cache["data"]


async def h_weather(request):
    w = await get_weather(tv_town())
    if not w:
        raise ApiError(503, "No weather right now.", key="err_no_weather")
    return ok(**w)


# ---------- the web widgets' relay (bridge/webdata.py): news feeds and share prices, by id only ----------
async def h_webdata(request):
    src, ident = request.query.get("src", ""), request.query.get("id", "")
    # only the TV home asks this, and it shows its own words for a failure (widgets.js), so the answer
    # carries no message key for the phone remote
    try:
        text = await webdata.get(src, ident)
    except webdata.BadSource as e:
        return web.json_response({"ok": False, "error": str(e)}, status=400)
    except Exception as e:  # the source is down or slow: the home keeps its last answer and asks again
        log.warning("webdata %s: %s", src, e)
        return web.json_response({"ok": False, "error": "The source could not be read just now."}, status=502)
    return ok(src=src, id=ident, text=text)


# ---------- custom cards (home.custom_cards, bridge/custom_cards.py) ----------
async def h_custom_cards(request):
    """The household's own cards for the TV home: display only, cleaned and capped. Empty when off."""
    force = request.query.get("force") in ("1", "true")
    return ok(cards=await custom_cards.get(config.CUSTOM_CARDS, log, force=force))


# ---------- app order, arranged from the phone ----------
# The TV home reports the apps it has (home-apps.<tv>.json, in its default order); the phone saves
# the order and where the "More apps" line sits (app-order.<tv>.json). Apps above the line show in
# the dock, which holds home.dock_size (10 unless set). Settings is not in the list: it always closes the dock.
DOCK_MAX = config.HOME["dock_size"]   # home.dock_size in config.json, 1 to 10


def _order_paths():
    tv_id = _current.get()
    return (os.path.join(store.DATA, f"home-apps.{tv_id}.json"), os.path.join(store.DATA, f"app-order.{tv_id}.json"))


def _clean_apps(items):
    out, seen = [], set()
    for a in items if isinstance(items, list) else []:
        if isinstance(a, dict) and isinstance(a.get("package"), str) and a["package"] not in seen:
            if a["package"].startswith("capture:") and a["package"] != "capture:screenshot":
                continue
            seen.add(a["package"])
            out.append({"package": a["package"], "name": str(a.get("name") or a["package"])[:60]})
    return out


def effective_order():
    """The apps in the saved order, apps the TV gained since at the end (below the line)."""
    apps_path, order_path = _order_paths()
    known = store._read(apps_path, {})
    apps = list(known.get("apps", []))
    default_line = min(int(known.get("line", DOCK_MAX)), DOCK_MAX, len(apps))
    capture_supported = getattr(TVS.get(_current.get()), "screenshot_supported", False) is True
    apps = [a for a in apps if a["package"] != "capture:screenshot" or capture_supported]
    if capture_supported:
        if not any(a["package"] == "capture:screenshot" for a in apps):
            apps.append({"package": "capture:screenshot", "name": "Screenshot", "kind": "capture"})
        else:
            apps = [{**a, "kind": "capture"} if a["package"] == "capture:screenshot" else a for a in apps]
    saved = store._read(order_path, None)
    if not saved:
        return apps, min(default_line, len(apps)), False
    by = {a["package"]: a for a in apps}
    import apps as _apps_mod
    for p in saved.get("order", []):
        if p and p not in by:
            known_app = _apps_mod.BY_PACKAGE.get(p)
            if known_app:
                by[p] = {"package": p, "name": known_app.get("name", p)}
    listed = [by[p] for p in saved.get("order", []) if p in by]
    above = sum(1 for p in saved.get("order", [])[:saved.get("line", 0)] if p in by)
    listed += [a for a in apps if a["package"] not in set(saved.get("order", []))]
    return listed, min(above, DOCK_MAX), True


async def h_home_apps(request):
    data = await body(request)
    apps = _clean_apps(data.get("apps"))
    if not apps:
        raise ApiError(400, "apps is required", key="err_apps_required")
    line = data.get("line")
    store._write(_order_paths()[0], {"apps": apps, "line": int(line) if isinstance(line, int) else DOCK_MAX,
                                     "at": datetime.now(HOME_TZ).isoformat(timespec="seconds")})
    return ok()


async def h_app_order_get(request):
    apps, line, saved = effective_order()
    return ok(apps=apps, line=line, saved=saved, dock_max=DOCK_MAX)


async def h_app_order_set(request):
    data = await body(request)
    order = data.get("order")
    if not isinstance(order, list) or not all(isinstance(p, str) for p in order):
        raise ApiError(400, "order must be a list of app packages", key="err_order_must_be_packages")
    if any(p.startswith("capture:") and p != "capture:screenshot" for p in order):
        raise ApiError(400, "unknown capture tile", key="err_order_must_be_packages")
    try:
        line = int(data.get("line"))
    except (TypeError, ValueError):
        raise ApiError(400, "line is required", key="err_line_required")
    line = max(0, min(line, DOCK_MAX, len(order)))
    store._write(_order_paths()[1], {"order": order, "line": line,
                                     "at": datetime.now(HOME_TZ).isoformat(timespec="seconds")})
    record_action(request, "app-order", {"line": line, "count": len(order)}, True)
    apps, line, saved = effective_order()
    return ok(apps=apps, line=line, saved=saved, dock_max=DOCK_MAX)


# ---------- Home settings made on the TV (the gear tile on the home) ----------
# The TV home keeps its own settings (language, weather place and units, look, scenes, photos,
# quick buttons, hidden apps) and hands the bridge a copy, so the phone remote and the TV agree and
# a TV whose storage was cleared gets them back. One file per TV: data/settings.<tv>.json. They win
# over config.json on that TV (docs/CONFIG.md). The bridge only checks their shape; it does not act
# on them. Anything it does not know is dropped.
SETTINGS_MAX = 32 * 1024
SETTINGS_LANGS = config.LANGUAGES
# The most personal photos the home keeps. The TV home (tv-home/web/app.js MAX_PHOTOS) and the
# launcher (MainActivity.kt MAX_PHOTOS) use the same number: change all three together.
MAX_PHOTOS = 50
_PHOTO_FILE = re.compile(r"[A-Za-z0-9_-]{1,64}\.jpg")
_PACKAGE = re.compile(r"[A-Za-z0-9_.:-]{1,200}")


def _settings_path():
    return os.path.join(store.DATA, f"settings.{_current.get()}.json")


def home_settings():
    data = store._read(_settings_path(), None)
    if isinstance(data, dict) and isinstance(data.get("settings"), dict):
        return {"settings": data["settings"], "updated": data.get("updated")}
    return {"settings": {}, "updated": None}


def _num(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi


def _ids(v, limit=40):
    if not isinstance(v, list):
        return None
    return [x for x in dict.fromkeys(v) if isinstance(x, str) and 0 < len(x) <= 40][:limit]


def clean_settings(s):
    """The keys the TV home knows, each in the shape it writes them."""
    out = {}
    if s.get("lang") in SETTINGS_LANGS:
        out["lang"] = s["lang"]
    p = s.get("place")
    if isinstance(p, dict) and _num(p.get("lat"), -90, 90) and _num(p.get("lon"), -180, 180):
        # two decimals is the town, never the house
        out["place"] = {"name": str(p.get("name") or "")[:80], "lat": round(p["lat"], 2), "lon": round(p["lon"], 2),
                        "timezone": str(p.get("timezone") or "auto")[:64]}
        if isinstance(p.get("area"), str) and p["area"].strip():   # the region and country the TV shows under the town
            out["place"]["area"] = p["area"].strip()[:80]
    if isinstance(s.get("wx_show"), bool):
        out["wx_show"] = s["wx_show"]
    if s.get("wx_unit") in ("c", "f"):
        out["wx_unit"] = s["wx_unit"]
    if s.get("wx_every") in (15, 30, 60):
        out["wx_every"] = s["wx_every"]
    if s.get("look") in config.LOOKS:
        out["look"] = s["look"]
    idle_photo_seconds = s.get("idle_photo_seconds")
    if type(idle_photo_seconds) is int and idle_photo_seconds in (0, 5, 10, 15, 30, 60):
        out["idle_photo_seconds"] = idle_photo_seconds
    if isinstance(s.get("keep_photo"), bool):   # Classic keeps one photo (#127)
        out["keep_photo"] = s["keep_photo"]
    if isinstance(s.get("keep_photo_pick"), str) and 0 < len(s["keep_photo_pick"]) <= 300:
        out["keep_photo_pick"] = s["keep_photo_pick"]
    if s.get("glass") in ("off", "on", "lite"):
        out["glass"] = s["glass"]
    if isinstance(s.get("glass_icons"), bool):
        out["glass_icons"] = s["glass_icons"]
    if s.get("icon_set") in config.ICON_SETS:   # Home settings, Look, Icon style (g24)
        out["icon_set"] = s["icon_set"]
    if s.get("gear_menu") in ("short", "full"):   # Home settings, Look, Short Settings menu
        out["gear_menu"] = s["gear_menu"]
    if isinstance(s.get("moving_tiles"), bool):   # the focused tile's slow sway (#52)
        out["moving_tiles"] = s["moving_tiles"]
    if s.get("dock") in ("mac", "classic"):   # the Mac-style dock
        out["dock"] = s["dock"]
    if s.get("dock_glass") in ("liquid", "frosted"):   # the Mac dock in liquid glass
        out["dock_glass"] = s["dock_glass"]
    if isinstance(s.get("lighter"), bool):   # lighter home for a slow box (#58)
        out["lighter"] = s["lighter"]
    if isinstance(s.get("show_clock"), bool):   # Look, Show the clock (g17)
        out["show_clock"] = s["show_clock"]
    if s.get("hi_res") in ("auto", "always", "off"):   # Look, Sharp pictures on a 4K TV (g30)
        out["hi_res"] = s["hi_res"]
    if isinstance(s.get("glass_amount"), int) and not isinstance(s.get("glass_amount"), bool) and 1 <= s["glass_amount"] <= 5:
        out["glass_amount"] = s["glass_amount"]
    if s.get("clock_style") in ("frosted", "liquid"):
        out["clock_style"] = s["clock_style"]
    if s.get("digits") in ("latin", "arab"):
        out["digits"] = s["digits"]
    if isinstance(s.get("clock_seconds"), bool):
        out["clock_seconds"] = s["clock_seconds"]
    if isinstance(s.get("football_leagues"), list):
        allowed = {"47", "55", "42", "73", "77", "nations", "54", "87", "53", "523", "141", "138", "132", "209"}
        out["football_leagues"] = list(dict.fromkeys(x for x in s["football_leagues"] if isinstance(x, str) and x in allowed))
    # Now playing on or off (#31), and the navigation sound: the TV's own, soft or off (#32)
    if isinstance(s.get("now_playing"), bool):
        out["now_playing"] = s["now_playing"]
    if isinstance(s.get("keep_watching"), bool):
        out["keep_watching"] = s["keep_watching"]
    if s.get("keep_watching_style") in ("card", "poster"):   # Night: wide cards or poster tiles (#192)
        out["keep_watching_style"] = s["keep_watching_style"]
    sp = s.get("spotify")   # Home settings, Spotify (the local Now playing card): only the known keys
    if isinstance(sp, dict):
        o = {k: sp[k] for k in ("enabled", "show_card", "controls", "show_app", "hide_idle", "wide_card") if isinstance(sp.get(k), bool)}
        if config.spotify_seek(sp.get("seek_seconds")):   # the one rule: config.SPOTIFY_SEEK_STEPS
            o["seek_seconds"] = sp["seek_seconds"]
        if sp.get("title_mode") in ("dots", "pingpong", "continuous"):
            o["title_mode"] = sp["title_mode"]
        if sp.get("align") in ("classic", "center"):
            o["align"] = sp["align"]
        if o:
            out["spotify"] = o
    if isinstance(s.get("ambient_music"), bool):
        out["ambient_music"] = s["ambient_music"]
    if isinstance(s.get("sun_sync"), bool):
        out["sun_sync"] = s["sun_sync"]
    if isinstance(s.get("ambient_weather"), bool) or s.get("ambient_weather") in ("snow", "rain"):
        out["ambient_weather"] = s["ambient_weather"]
    if isinstance(s.get("ambient_sun_grade"), bool):
        out["ambient_sun_grade"] = s["ambient_sun_grade"]
    if isinstance(s.get("shabbat"), bool):
        out["shabbat"] = s["shabbat"]
    if isinstance(s.get("shabbat_look"), bool):
        out["shabbat_look"] = s["shabbat_look"]
    if isinstance(s.get("christmas_look"), bool):
        out["christmas_look"] = s["christmas_look"]
    if s.get("nav_sound") in ("system", "soft", "off"):
        out["nav_sound"] = s["nav_sound"]
    if s.get("start_focus") in ("people", "apps", "keep_watching"):
        out["start_focus"] = s["start_focus"]
    if s.get("glass_focus") in ("colour", "glass"):   # glass app icons: the focused app (#32)
        out["glass_focus"] = s["glass_focus"]
    if isinstance(s.get("video"), bool):
        out["video"] = s["video"]
    # "" means the video link was removed on the TV (it then wins over home.video_url)
    if isinstance(s.get("video_url"), str) and (s["video_url"] == "" or (re.match(r"https?://", s["video_url"]) and len(s["video_url"]) <= 2000)):
        out["video_url"] = s["video_url"]
    for k in ("scene_order", "scenes_off"):
        ids = _ids(s.get(k))
        if ids is not None:
            out[k] = ids
    if _num(s.get("scene_seconds"), 5, 3600):
        out["scene_seconds"] = int(s["scene_seconds"])
    if s.get("clock") in ("12h", "24h"):
        out["clock"] = s["clock"]
    if isinstance(s.get("photos"), list):
        photos = []
        for ph in s["photos"][:MAX_PHOTOS]:
            if not isinstance(ph, dict) or not isinstance(ph.get("id"), str) or not 0 < len(ph["id"]) <= 32:
                continue
            if isinstance(ph.get("file"), str) and _PHOTO_FILE.fullmatch(ph["file"]):
                photos.append({"id": ph["id"], "file": ph["file"]})
            elif isinstance(ph.get("url"), str) and re.match(r"https?://", ph["url"]) and len(ph["url"]) <= 2000:
                photos.append({"id": ph["id"], "url": ph["url"]})
        out["photos"] = photos
    if isinstance(s.get("hidden_apps"), list):
        out["hidden_apps"] = [x for x in dict.fromkeys(s["hidden_apps"]) if isinstance(x, str) and _PACKAGE.fullmatch(x)][:200]
    tiles = clean_app_tiles(s.get("app_tiles"))
    if tiles is not None:
        out["app_tiles"] = tiles
    if isinstance(s.get("quick"), list):
        out["quick"] = [x for x in dict.fromkeys(s["quick"]) if x in config.QUICK_IDS]
    sc = s.get("soundscape")
    if isinstance(sc, dict) and sc.get("type") in config.SOUNDSCAPE_TYPES:
        out["soundscape"] = {"type": sc["type"], "volume": config._float(sc.get("volume"), 0.5, 0.0, 1.0),
                             "fade_with_sleep": sc.get("fade_with_sleep") is not False}
    if isinstance(s.get("smart_idle"), dict):
        out["smart_idle"] = config._smart_idle(s["smart_idle"])
    # the Inputs tile (#154) and the row that follows the app: the TV writes both, so the copy keeps them
    for k in ("input_tile", "shelf_follows_app"):
        if isinstance(s.get(k), bool):
            out[k] = s[k]
    if isinstance(s.get("widgets_design"), str) and re.fullmatch(r"-?[0-9]{1,12}", s["widgets_design"]):   # which design the widget settings were set on
        out["widgets_design"] = s["widgets_design"]
    w = clean_widget_settings(s.get("widgets"))
    if w is not None:
        out["widgets"] = w
    # what the design said for each design-kept widget setting (short hashes), so a resend that changes
    # only one choice drops only that override
    b = clean_widget_settings(s.get("widgets_base"))
    if b is not None:
        out["widgets_base"] = b
    return out


# Your own name and icon for an app tile, from the TV's hold-OK menu (#320): { "<package>": {"name", "icon"} }.
# The icon is one the home draws (app.js TILE_ICONS); the name is one line of up to 40 characters (app.js cleanName).
TILE_ICONS = ("ps5", "xbox", "switch", "hdmi")
_TILE_NAME_BAD = re.compile(r"[\x00-\x1f\x7f  ]")


def clean_app_tiles(tiles):
    """ST.app_tiles as the TV home writes it, or None when it is not there. Bad entries are dropped, never changed,
    so the copy the TV takes back is the one it sent."""
    if not isinstance(tiles, dict):
        return None
    out = {}
    for pkg in list(tiles)[:200]:
        v = tiles[pkg]
        if not isinstance(pkg, str) or not _PACKAGE.fullmatch(pkg) or not isinstance(v, dict):
            continue
        o = {}
        name = v.get("name")
        if isinstance(name, str) and 0 < len(name) <= 40 and name == name.strip() and not _TILE_NAME_BAD.search(name):
            o["name"] = name
        if v.get("icon") in TILE_ICONS:
            o["icon"] = v["icon"]
        if o:
            out[pkg] = o
    return out


_WS_KEY = re.compile(r"[A-Za-z0-9_/-]{1,70}\|[a-z]{1,20}")
_WS_NAME = re.compile(r"[A-Za-z0-9_]{1,30}")


def _ws_value(v):
    """One widget setting's value, in a shape the TV home writes, or None to drop it."""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v if math.isfinite(v) else None
    if isinstance(v, str):
        return v if len(v) <= 600 else None
    if isinstance(v, list):
        if len(v) > 16 or not all((isinstance(x, str) and len(x) <= 600) or (isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)) for x in v):
            return None
        return list(v)
    if isinstance(v, dict) and _num(v.get("lat"), -90, 90) and _num(v.get("lon"), -180, 180):
        # a place: the town, never the house (two decimals)
        p = {"name": str(v.get("name") or "")[:60], "lat": round(v["lat"], 2), "lon": round(v["lon"], 2), "timezone": str(v.get("timezone") or "auto")[:64]}
        if v.get("area"):
            p["area"] = str(v["area"])[:80]
        return p
    return None


def clean_widget_settings(w):
    """Each widget's own settings (ST.widgets in the TV home: docs/WIDGET-SETTINGS-CONTRACT.md):
    { "<object id>|<kind>": { "<setting>": value } }. Kept as the TV wrote them, checked, so the copy
    the bridge hands back never drops them (and the home never starts again for nothing)."""
    if not isinstance(w, dict):
        return None
    out = {}
    for k in list(w)[:60]:
        if not isinstance(k, str) or not _WS_KEY.fullmatch(k) or not isinstance(w[k], dict):
            continue
        vals = {}
        for name in list(w[k])[:16]:
            if not isinstance(name, str) or not _WS_NAME.fullmatch(name):
                continue
            v = _ws_value(w[k][name])
            if v is not None:
                vals[name] = v
        if vals:
            out[k] = vals
    return out


async def h_settings_get(request):
    return ok(**home_settings(), **phone_extras())


async def h_settings_set(request):
    data = await body(request)
    if "settings" not in data and "settings_patch" in data:
        return ok(**settings_patch(data.get("settings_patch")), **phone_extras())
    s = data.get("settings")
    if not isinstance(s, dict):
        raise ApiError(400, "settings (an object) is required", key="err_settings_object_required")
    if len(json.dumps(s)) > SETTINGS_MAX:
        raise ApiError(413, "settings are too big", key="err_settings_too_big")
    cleaned = clean_settings(s)
    # The TV home sends its whole copy with "seen", the "updated" it last read. If the phone's Home
    # settings page changed the town or a photo since, the TV's copy is older: those keys stay as they
    # are here, and "kept" tells the TV home to take them (the on-TV app's SettingsMerge, the same rule).
    kept = []
    seen = data.get("seen")
    now = home_settings()
    if isinstance(seen, str) and seen and now["updated"] and seen != now["updated"]:
        for k in PHONE_KEYS:
            if k in now["settings"]:
                cleaned[k] = now["settings"][k]
            else:
                cleaned.pop(k, None)
            kept.append(k)
    elif not isinstance(seen, str):
        # an older TV home sends no "seen" and knows nothing of the phone's photos: they stay listed
        mine = [p for p in (now["settings"].get("photos") or []) if isinstance(p, dict) and phonepage.PHOTO_NAME.fullmatch(str(p.get("file") or ""))]
        have = {p.get("id") for p in (cleaned.get("photos") or []) if isinstance(p, dict)}
        add = [p for p in mine if p.get("id") not in have]
        if add:
            cleaned["photos"] = (list(cleaned.get("photos") or []) + add)[:MAX_PHOTOS]
            kept.append("photos")
    before = _listed_photos()
    updated = settings_stamp()
    store._write(_settings_path(), {"settings": cleaned, "updated": updated})
    _drop_unlisted_photos(before)
    record_action(request, "settings", {"keys": sorted(cleaned)}, True)
    return ok(settings=cleaned, updated=updated, kept=kept)


def _drop_unlisted_photos(before):
    """A phone photo taken off on the TV: its file goes now (it was listed, so no upload is in flight),
    and any older file nobody lists goes too."""
    after = _listed_photos()
    if before == after:
        return
    for f in before - after:
        path = phonepage.photo_path(store.DATA, f)
        if path:
            with contextlib.suppress(OSError):
                os.remove(path)
    phonepage.drop_strays(store.DATA, after)


# ---------- the guest's name for the Welcome widget, typed on the TV or the phone remote ----------
# One per TV (data/guest.<tv>.json): {"name": "Sarah", "at": ms}. The newest of the TV's copy and this
# one wins (app.js guestSync). Not in the action history or the log: a guest's name is private.
_GUEST_BAD = re.compile(r"[:/@]|www\.", re.I)


def guest_name(v):
    """One line of up to 38 characters: letters, digits, spaces and ' & , . ! - (app.js and athome.js guestFull)."""
    if not isinstance(v, str) or _GUEST_BAD.search(v):
        return ""
    v = re.sub(r"[\x00-\x1f\x7f\u2028\u2029]+", " ", v)
    v = "".join(c if (c.isalnum() or c in " '&,.!-") else " " for c in v)
    return re.sub(r"\s+", " ", v).strip()[:38].strip()


def _guest_path():
    return os.path.join(store.DATA, f"guest.{_current.get()}.json")


async def h_guest_get(request):
    return ok(guest=_guest_now())


def _guest_now():
    g = store._read(_guest_path(), None)
    if not isinstance(g, dict):
        g = {}
    return {"name": guest_name(g.get("name") or ""), "at": int(g.get("at") or 0),
            "stay_url": g.get("stay_url") if isinstance(g.get("stay_url"), str) else "", "stay_at": int(g.get("stay_at") or 0)}


async def h_guest_set(request):
    """The guest's name, and a bookings link sent from the phone (held only until the TV home takes it
    into its own store and clears it here; never logged or put in the action history)."""
    data = await body(request)
    if "name" not in data and "stay_url" not in data:
        raise ApiError(400, "name is required (an empty name clears it)", key="err_guest_name_required")
    g = _guest_now()
    now = int(time.time() * 1000)
    if "stay_url" in data:
        raw = data.get("stay_url") if isinstance(data.get("stay_url"), str) else ""
        if raw.strip():
            try:
                g["stay_url"] = agenda.check_url(raw)
            except agenda.CalendarError:
                raise ApiError(400, "That is not a calendar link. It starts with https://, or is a calendar app's own link.", key="err_not_calendar_link")
            g["stay_at"] = now
        else:
            g["stay_url"] = ""
    if "name" in data:
        g["name"], g["at"] = guest_name(data.get("name")), now
    store._write(_guest_path(), g)
    return ok(guest=g)


async def h_calendar(request):
    """The Agenda widget's calendar for a TV whose home this computer runs (bridge/agenda.py). The
    address is the person's own private link: it is never kept, logged or put in the action history."""
    data = await body(request)
    try:
        text = await agenda.fetch(data.get("url"))
    except agenda.CalendarError as e:
        # the TV words this itself (app.js calRefresh): no phone message key, just the short reason
        return web.json_response({"ok": False, "error": str(e)}, status=400)
    return ok(text=text)


# ---------- smart home for a web TV (bridge/smarthome.py) ----------
# The address and token stay on this computer: the page gets names and readings only. Nothing here
# goes in the action history or the log (a reading or a name is the household's own).
HA = smarthome.Home(config.DATA, config.CONFIG.get("home_assistant"), os.environ.get("HOME_ASSISTANT_TOKEN"))
# Philips Hue and AirTouch 5 with no Home Assistant (bridge/direct.py): their lights and zones join
# the same answers, for every TV this computer serves
HA.direct = direct.Direct(config.DATA, config.CONFIG)


# Endpoints that use a secret kept on this computer (the Home Assistant token, the Hue key, the
# bookings mailbox password) answer only a TV in config.json, this computer itself, or a caller holding
# bridge.pairing_key. Without a pairing key a phone or any other device on the Wi-Fi is refused, so it
# cannot use the kept token or read the guests' names.
_tv_addrs = {"at": 0.0, "ips": set()}


def _tv_ips():
    if time.time() - _tv_addrs["at"] > 300:
        ips = set()
        for c in config.TVS:
            h = config.tv_host(c)
            if not h:
                continue
            try:
                ips.update(a[4][0] for a in socket.getaddrinfo(str(h), None))
            except OSError:
                pass
        _tv_addrs.update(at=time.time(), ips=ips)
    return _tv_addrs["ips"]


_tv_by_addr = {"at": 0.0, "map": {}}


def tv_id_of(request):
    """The id (config.json) of the TV asking, found by its address; None for this computer, a phone or anything else."""
    ip = client_ip(request)
    if not ip:
        return None
    if time.time() - _tv_by_addr["at"] > 300:
        m = {}
        for c in config.TVS:
            h = config.tv_host(c)
            if not h:
                continue
            try:
                for a in socket.getaddrinfo(str(h), None):
                    m.setdefault(a[4][0], c["id"])
            except OSError:
                pass
        _tv_by_addr.update(at=time.time(), map=m)
    return _tv_by_addr["map"].get(ip)


def fixed_room(tv_id):
    """A room set on the TV itself in config.json ("room" on that TV, the bridge/rooms.py shape), or None. It always wins
    over the room the TV's page hands over, so a guest room TV whose account has no room is still capped (7 Dec 2026)."""
    for c in config.TVS if tv_id else []:
        if c.get("id") == tv_id and isinstance(c.get("room"), dict):
            return rooms.clean(c["room"])
    return None


def room_of(request):
    """The room the TV asking is capped to: config.json's (fixed_room), else the one its account gave it (bridge/rooms.py),
    or None: no cap."""
    try:
        tv = tv_id_of(request)
        fr = fixed_room(tv)
        if fr:
            return fr
        return HA.direct.room(tv) if HA.direct else None
    except Exception:
        return None


def secret_caller_ok(request):
    if config.PAIRING_KEY:
        return True   # the middleware has already checked the key on every /api/ call
    ip = client_ip(request)
    return ip is None or ip in _tv_ips()


def tv_or_paired(handler):
    async def guarded(request):
        if not secret_caller_ok(request):
            raise ApiError(403, "Only the TV can do this. To do it from another device, set bridge.pairing_key in config.json.", key="err_tv_only")
        return await handler(request)
    guarded.__name__ = handler.__name__
    return guarded


@tv_or_paired
async def h_direct(request):
    """Set up Hue or AirTouch from the TV: Home settings, Designs, Smart home."""
    data = await body(request)
    what, d = str(data.get("action") or ""), HA.direct
    if what == "status":
        r = {"ok": True}
    elif what == "hue_pair":
        r = await d.hue_pair(data.get("address"))
    elif what == "hue_lights":
        r = {"ok": True, "lights": await d.hue_all(), "picked": (d.hue() or {}).get("lights", [])}
    elif what == "hue_save":
        r = d.hue_save(data.get("lights"))
    elif what == "airtouch_find":
        r = await d.airtouch_find()
    elif what == "airtouch_save":
        r = await d.airtouch_save(data.get("address"), data.get("zones"))
    elif what in ("hue_forget", "airtouch_forget"):
        r = d.forget(what.split("_")[0])
    else:
        r = {"ok": False, "error": "refused"}
    return ok(result=r, status=d.status())


# Guest names from booking emails, the way guest-tv gets them (bridge/bookings.py): Airbnb's calendar
# link has no names, its "reservation confirmed" emails do. Kept on this computer and the TV only.
BOOKINGS = bookings.Reader(config.CONFIG.get("bookings"), os.environ.get("BOOKINGS_PASSWORD"))


@tv_or_paired
async def h_stay_names(request):
    if not BOOKINGS.on():
        return ok(on=False, names=[])
    names = await asyncio.get_running_loop().run_in_executor(None, BOOKINGS.read)
    return ok(on=True, names=names, read=bool(not BOOKINGS.errors))


async def h_ha_info(request):
    # phone: this bridge serves the phone page that sets smart home up (bridge/haphone.py, /ha)
    return ok(info=rooms.info(room_of(request), HA.info()), status=dict(HA.status(), phone=True))


# Smart home set up from a phone: the TV shows a QR code for /ha (bridge/haphone.py). One entry URL,
# /ha/?k=<key>, which another page (a phone Home settings page) may link to through /api/ha/phone.
HA_PHONE = haphone.Phone(HA, LAUNCHER_DIR, PORT, lan_ipv4)


@tv_or_paired
async def h_ha_phone(request):
    return ok(result=HA_PHONE.start())


@tv_or_paired
async def h_ha(request):
    data = await body(request)
    action = str(data.get("action") or "")
    if action not in smarthome.ACTIONS:
        return ok(result={"ok": False, "error": "refused"})
    # per room: a TV whose room the account set never reaches another room's air con, lights or speakers (bridge/rooms.py)
    room = room_of(request)
    if not rooms.ask_ok(room, action, data.get("entity")):
        return ok(result={"ok": False, "error": "refused"})
    return ok(result=rooms.answer(room, action, await HA.answer(action, data.get("entity"), data.get("value"))))


@tv_or_paired
async def h_ha_room(request):
    """The TV's page hands over the room its account gave it ({room}: details.rooms[<account tv id>], or null for none).
    A TV sets its own room only; a paired phone or this computer names the TV with "tv"."""
    data = await body(request)
    tv = tv_id_of(request)
    if not tv:
        want = str(data.get("tv") or "")
        if want and (config.PAIRING_KEY or client_ip(request) is None) and any(c["id"] == want for c in config.TVS):
            tv = want
    if not tv or not HA.direct:
        return ok(result={"ok": False, "error": "refused"})
    fr = fixed_room(tv)
    if fr:
        # config.json sets this TV's room: what the page hands over (often null) never lifts it
        return ok(result={"ok": True, "room": fr, "fixed": True})
    return ok(result={"ok": True, "room": HA.direct.set_room(tv, data.get("room"))})


@tv_or_paired
async def h_ha_check(request):
    data = await body(request)
    return ok(result=await HA.check(data.get("url"), data.get("token")))


@tv_or_paired
async def h_ha_save(request):
    data = await body(request)
    return ok(result=HA.save(data.get("picks")))


@tv_or_paired
async def h_ha_forget(request):
    HA_PHONE.stop()
    return ok(result=await HA.disconnect())


# ---------- Matter devices shared from Google Home, Apple Home, SmartThings or Alexa (bridge/matter.py, docs/MATTER.md)
matter_clients = set()
MATTER_WRITE_WAIT = 30   # seconds a page may take to read one event before it is let go (it reconnects)


def _matter_event():
    return "event: matter\ndata: " + json.dumps({"ok": True, **MATTER.answer()}) + "\n\n"


def push_matter(_devices=None):
    """Every page listening on /api/matter/events (behind the pairing rule, the same as the on-TV app's)
    gets the new device list at once ("event: matter"). Never on /api/events, which has no such rule."""
    payload = _matter_event()
    for q in list(matter_clients):
        while q.qsize() >= 20:   # a slow page: drop the oldest lists, the newest one says it all
            q.get_nowait()
        q.put_nowait(payload)


MATTER = matter.Matter(config.DATA, config.CONFIG.get("matter"), on_change=push_matter)


# ---------- AirPlay 2 speaker groups for the Speakers widget (bridge/airplay.py, lane C 28 Nov 2026) ----------
# A Mac's Music app plays to several AirPlay 2 speakers in sync (home-hub's Whole House). The TV reads the speakers and
# their volume, starts a group, stops it and sets each speaker's volume. Names only: never an address. Only the TV (or a
# paired phone) may start or change anything, the same rule as Home Assistant's /api/ha.
AIRPLAY = airplay.AirPlay(config.DATA, config.CONFIG.get("airplay"))


async def h_airplay_get(request):
    if AIRPLAY.enabled:
        try:
            await AIRPLAY.read_devices()
        except Exception:
            AIRPLAY.error = "music"
    return ok(airplay=AIRPLAY.state())


def _airplay_fail(e):
    if isinstance(e, ValueError):
        return ok(result={"ok": False, "error": "group" if str(e) == "group" else "speakers"})
    if str(e) == "off":
        return ok(result={"ok": False, "error": "off"})
    log.warning("airplay: %s", e)
    return ok(result={"ok": False, "error": "music"})


@tv_or_paired
async def h_airplay_play(request):
    data = await body(request)
    sp = data.get("speakers")
    if sp is not None and (not isinstance(sp, list) or len(sp) > airplay.MAX_SPEAKERS):
        raise ApiError(400, "speakers must be a list of up to 12 names", key="err_body_must_be_json_object")
    try:
        await AIRPLAY.activate(speakers=sp, group=data.get("group"))
    except Exception as e:
        return _airplay_fail(e)
    return ok(result={"ok": True}, airplay=AIRPLAY.state())


@tv_or_paired
async def h_airplay_stop(request):
    try:
        await AIRPLAY.release()
    except Exception as e:
        return _airplay_fail(e)
    return ok(result={"ok": True}, airplay=AIRPLAY.state())


@tv_or_paired
async def h_airplay_volume(request):
    data = await body(request)
    v = data.get("value")
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v <= 100:
        raise ApiError(400, "value must be 0 to 100", key="err_body_must_be_json_object")
    try:
        await AIRPLAY.set_volume(data.get("name"), v)
    except Exception as e:
        return _airplay_fail(e)
    return ok(result={"ok": True}, airplay=AIRPLAY.state())


# ---------- AstralPool Connect 10 for the web TVs this computer runs (bridge/pool.py, lane C) ----------
# The approval code is in .env (CONNECTMYPOOL_CODE), never in config.json and never sent to a TV: the TV gets the readings only.
POOL = pool.Pool(config.CONFIG.get("pool"), os.environ.get("CONNECTMYPOOL_CODE"))


@tv_or_paired
async def h_pool(request):
    data = await body(request)
    if not POOL.enabled:
        return ok(pool={"ok": False, "error": "computer_key"})
    try:
        if data.get("action") is not None:
            await POOL.act(data.get("action"))
        return ok(pool=await POOL.status())
    except pool.PoolError as e:
        return ok(pool={"ok": False, "error": e.code})


@tv_or_paired
async def h_matter_devices(request):
    return ok(**MATTER.answer())


@tv_or_paired
async def h_matter_events(request):
    headers = {"Content-Type": "text/event-stream", "Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    origin = request.headers.get("Origin")
    if origin and is_allowed_origin(request, origin):
        headers.update({"Access-Control-Allow-Origin": origin, "Vary": "Origin"})
    resp = web.StreamResponse(headers=headers)
    await resp.prepare(request)
    q = asyncio.Queue()
    matter_clients.add(q)
    try:
        await asyncio.wait_for(resp.write(_matter_event().encode()), MATTER_WRITE_WAIT)
        while True:
            try:
                msg = await asyncio.wait_for(q.get(), timeout=20)
            except asyncio.TimeoutError:
                msg = ": keepalive\n\n"
            await asyncio.wait_for(resp.write(msg.encode()), MATTER_WRITE_WAIT)
    except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, asyncio.CancelledError, asyncio.TimeoutError):
        pass   # gone, or stuck for 30 seconds: the same, the page reconnects
    finally:
        matter_clients.discard(q)
    return resp


@tv_or_paired
async def h_matter_commission(request):
    data = await body(request)
    r = await MATTER.commission(data.get("code"), data.get("address"))
    return web.json_response(r, status=200 if r.get("ok") else 400)


@tv_or_paired
async def h_matter_command(request):
    data = await body(request)
    return web.json_response(await MATTER.command(data.get("id"), data.get("action"), data.get("value")))


@tv_or_paired
async def h_matter_remove(request):
    data = await body(request)
    return web.json_response(await MATTER.remove(data.get("id")))


@tv_or_paired
async def h_matter_rename(request):
    data = await body(request)
    return web.json_response(MATTER.rename(data.get("id"), data.get("name")))


async def h_sleep_get(request):
    return ok(ends=sleep["ends"])


async def h_sleep_set(request):
    data = await body(request)
    try:
        minutes = float(data.get("minutes"))
    except (TypeError, ValueError):
        raise ApiError(400, "minutes is required (0 cancels)", key="err_minutes_required")
    if minutes < 0 or minutes > 600:
        raise ApiError(400, "minutes must be 0 to 600", key="err_minutes_range")
    agentic.cancel(clear_timer=False)  # a timer set by hand replaces "off when this episode ends"
    ends = None
    if minutes > 0:
        ends = datetime.fromtimestamp(time.time() + minutes * 60, HOME_TZ).isoformat(timespec="seconds")
    _sleep_set(ends)
    record_action(request, "sleep", {"minutes": minutes}, True)
    return ok(ends=sleep["ends"])


# ---------- keep watching (the TV's own Watch Next row + our history) ----------
WATCH_NEXT_COLS = ["_id", "package_name", "title", "episode_title", "season_display_number",
                   "episode_display_number", "poster_art_uri", "thumbnail_uri", "intent_uri",
                   "last_engagement_time_utc_millis", "last_playback_position_millis",
                   "duration_millis", "watch_next_type", "type", "browsable"]
WATCH_NEXT_TYPES = {"0": "continue", "1": "next", "2": "new", "3": "watchlist"}
# Apps kept out of Keep watching (YouTube here: it can bury
# everything else). The history is still recorded, it just is not listed.
CONTINUE_SKIP = {"youtube"}
# Never logged as watched at all: videos, music and streams are not shows to keep watching, and a
# video title matched to a film would put that film in the household's taste (issue #23: a
# Veritasium video logged as "Fear of Rain"). The on-TV app has the same list (Now.NOT_KEPT).
# YouTube alone gets a list of its own: a video that played the minute is written as a history
# line with "type": "video" (the session's title, no finder, no picture), which store.history()
# leaves out, so it reaches nothing but /api/continue "videos" (continue_videos).
NOT_KEPT = {"youtube", "spotify", "twitch", "moonlight"}


def _parse_rows(out, cols):
    """Parse `content query` output. Values can hold ", " so split on the known column names."""
    import re
    rows = []
    pat = re.compile(r"(?:^|, )(" + "|".join(map(re.escape, cols)) + r")=")
    for line in out.splitlines():
        m = re.match(r"Row: \d+ (.*)", line)
        if not m:
            continue
        text, row = m.group(1), {}
        hits = list(pat.finditer(text))
        for i, h in enumerate(hits):
            end = hits[i + 1].start() if i + 1 < len(hits) else len(text)
            val = text[h.end():end]
            row[h.group(1)] = None if val == "NULL" else val
        rows.append(row)
    return rows


async def watch_next():
    """Rows the apps themselves put in Android's Watch Next (what Google's home shows as
    Continue watching). Needs ADB. Empty list if the TV will not share it."""
    if not await tv.adb_ready():
        return []
    out = await tv.adb("shell", "content", "query", "--uri",
                       "content://android.media.tv/watch_next_program",
                       "--projection", ":".join(WATCH_NEXT_COLS), timeout=15)
    items = []
    for r in _parse_rows(out, WATCH_NEXT_COLS):
        if r.get("browsable") == "0" or not r.get("title"):
            continue
        app = apps.describe_package(r.get("package_name"))
        pos, dur = r.get("last_playback_position_millis"), r.get("duration_millis")
        progress = None
        if pos and dur and dur.isdigit() and int(dur) > 0 and pos.isdigit():
            progress = round(min(1.0, int(pos) / int(dur)), 3)
        when = r.get("last_engagement_time_utc_millis")
        items.append({
            "id": f"wn-{r.get('_id')}",
            "title": r["title"],
            "episode_title": r.get("episode_title"),
            "season": r.get("season_display_number"),
            "episode": r.get("episode_display_number"),
            "app": app,
            "service": app["id"] if app else None,
            "poster": r.get("poster_art_uri"),
            "backdrop": r.get("thumbnail_uri") or r.get("poster_art_uri"),
            "progress": progress,
            "kind": WATCH_NEXT_TYPES.get(r.get("watch_next_type") or "", "continue"),
            "last_played": datetime.fromtimestamp(int(when) / 1000, HOME_TZ).isoformat(timespec="seconds")
            if when and when.isdigit() else None,
            "source": "tv",
            "_link": r.get("intent_uri"),
        })
    return items


def _played_at(card):
    """When a Keep watching card was last played, as a timestamp (the oldest when it has none)."""
    t = store._when({"when": card.get("last_played")})
    return t.timestamp() if t else float("-inf")


def continue_items(who=None, base=""):
    """Keep watching for the person on the couch (or `who`) at this TV: one card per show, newest
    first, up to 10, nothing older than 30 days. A card's id is its history line's own id, or
    "plex-<ratingKey>" for a card from the Plex server's own Continue Watching (bridge/plex.py),
    whose pictures the bridge serves from `base` (the bridge as the page reached it)."""
    who = who or cur_who()
    out = []
    rows = _wn_rows()
    tv_id = _current.get()
    for h in store.keep_watching(tv_id, who):
        if h.get("service") in CONTINUE_SKIP:
            continue
        h = wn_fresher(h, rows)   # the app's own row, when it was watched after our line
        app = apps.BY_ID.get(h.get("service"))
        out.append({"id": h["id"], "title": h["title"], "episode_title": h.get("episode_title"),
                    "season": h.get("season"), "episode": h.get("episode"),
                    "app": apps.describe_package(pkg_of(app)) if app else None,
                    "service": h.get("service"), "poster": h.get("poster"),
                    "backdrop": h.get("backdrop"), "progress": None, "kind": "continue",
                    "last_played": h.get("when"), "source": "bridge"})
    plex_cards = plex.cards(who, days=store.KEEP_DAYS)
    if not plex_cards:
        return out
    plex_app = apps.describe_package(pkg_of(apps.BY_ID["plex"]))
    for p in plex_cards:
        out.append({"id": p["id"], "title": p["title"], "episode_title": p.get("episode_title"),
                    "season": p.get("season"), "episode": p.get("episode"), "app": plex_app,
                    "service": "plex",
                    "poster": plex.picture_url(base, p["id"], "poster") if "poster" in p["pictures"] else None,
                    "backdrop": plex.picture_url(base, p["id"], "backdrop") if "backdrop" in p["pictures"] else None,
                    "progress": p.get("progress"), "kind": "continue", "last_played": p["when"],
                    "source": "plex"})
    # One card per show across both lists, the newest: the bridge logs a Plex play as JustWatch
    # names the show ("The Office") and the server as its own ("The Office (US)"), the same title
    # but for the bracket. A show removed by hand under either name stays off until watched again.
    hidden = store.hidden_times(tv_id, who)
    # Sort by the instant, not the text: a history line is written in UTC and a Plex card in the
    # home's time zone, and as strings those sort by the offset, not by when it was watched.
    out.sort(key=_played_at, reverse=True)
    merged = []
    for c in out:
        if any(finder.same_title(c["title"], m["title"]) for m in merged):
            continue
        when = store._when({"when": c["last_played"]})
        if any(finder.same_title(c["title"], t) and when and when <= hid for t, hid in hidden.items()):
            continue
        merged.append(c)
        if len(merged) >= store.KEEP_MAX:
            break
    return merged


def continue_videos(who=None):
    """The YouTube videos this person watched on this TV (store.keep_videos): one card per title, newest
    first, up to 10, within 30 days, minus the ones removed by hand. A list of its own, next to Keep
    watching's "items", so the home can show it for the YouTube tile alone and never in the shared row.
    The card's app is YouTube's installed build (Amazon's on a Fire TV), like any item's.

    A video whose id is known (store.video_id, found by the lookup and kept on disk) carries it as
    "video_id" and YouTube's own thumbnail for it as "backdrop" (video_thumbnail; the page draws the
    backdrop first, and the TV fetches it straight from YouTube's image host, as it does JustWatch's
    posters). Without one, and with the channel or the length to be sure by, the lookup is started
    in the background (_video_lookup, never awaited here: this is a plain function called from the
    handler) unless it said unsure lately or is already running, so the next fetch of the row has the
    picture. A line with neither channel nor length keeps no picture and starts no lookup. A line
    log_seen marked live (a channel and no length) carries "live": true, so the card can say so;
    every other card carries "live": false."""
    who = who or cur_who()
    app = apps.describe_package(pkg_of(apps.BY_ID["youtube"]))
    cards = []
    for h in store.keep_videos(_current.get(), who):
        video_id = None
        if h.get("channel") or h.get("duration_ms"):
            video_id = store.video_id(h["title"], h.get("channel"), h.get("duration_ms"))
            if not video_id and not _video_unsure_lately(h["title"], h.get("channel"), h.get("duration_ms"),
                                                         backoff=True):
                _video_lookup(h["title"], h.get("channel"), h.get("duration_ms"))
        cards.append({"id": h["id"], "title": h["title"], "episode_title": None, "season": None, "episode": None,
                      "app": app, "service": "youtube", "poster": None,
                      "backdrop": video_thumbnail(video_id) if video_id else None, "progress": None,
                      "kind": "video", "live": h.get("live") is True, "last_played": h.get("when"), "source": "bridge",
                      "video_id": video_id})
    return cards


def request_base(request):
    """The bridge's address as this page reached it ("http://your-computer.local:5400"), for links in the
    answer that an <img> fetches: the saved copy of the home runs from the TV's own storage, so a
    bare "/api/..." would not find the bridge."""
    return f"{request.scheme}://{request.host}"


def _wn_num(v):
    """A Watch Next season or episode ("2", 2) as a whole number, or None."""
    if isinstance(v, int) and not isinstance(v, bool):
        return v if v > 0 else None
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip()) or None
    return None


def wn_fresher(h, rows):
    """A history line (Keep watching card or the line a card opens), brought up to date from this
    TV's Watch Next rows. The app knows where a show is up to: a play couch-tv opened records the
    episode it asked for, and then autoplay, the app's own Resume or watching on without couch-tv
    moves on without us (12 Nov: Ozark stuck on season 1 episode 10 while Netflix's own row said
    season 2 episode 3). So when the app's row for the same show, in the same app, was engaged after
    the line was written and names a season and episode, those win, and the card's time is the
    row's. Otherwise the line is returned as it is (apps with no Watch Next row change nothing)."""
    if not h or not rows:
        return h
    try:
        line_ts = datetime.fromisoformat(h.get("when") or "").timestamp()
    except (TypeError, ValueError):
        return h
    title = finder._norm(h.get("title") or "")
    service = h.get("service")
    app = apps.BY_ID.get(service)
    # the row names the build this TV has (Amazon's on a Fire TV), so any of the app's packages counts
    pkgs = {app["package"], *(app.get("packages") or ())} if app else {service}
    best = None
    for r in rows:
        eng = r.get("engaged")
        if not isinstance(eng, (int, float)) or eng <= line_ts:
            continue
        if not title or r.get("package") not in pkgs or finder._norm(r.get("title") or "") != title:
            continue
        season, episode = _wn_num(r.get("season")), _wn_num(r.get("episode"))
        if not (season and episode):
            continue   # a row with no episode says nothing about where the show is up to
        if not best or eng > best[0]:
            best = (eng, season, episode, r.get("episode_title"))
    if not best:
        return h
    eng, season, episode, ep_title = best
    same = (_wn_num(h.get("season")), _wn_num(h.get("episode"))) == (season, episode)
    return {**h, "season": season, "episode": episode,
            "episode_title": h.get("episode_title") if same and not ep_title else ep_title,
            "when": datetime.fromtimestamp(eng, HOME_TZ).isoformat(timespec="seconds"),
            "from_watch_next": True}


# ---------- now playing (#31): music any app is playing, for the home's card ----------
# Read from the same `dumpsys media_session` as Keep watching, but not only the app in front: the
# point is music (Spotify, YouTube Music) carrying on behind the home. A session counts while it
# plays, and stays a while after a pause so the card's play button can start it again.
MUSIC_PAUSE_KEEP = 600          # seconds a paused session stays on the card
OWN_PACKAGES = {"app.couchtv.launcher", "dev.couchtv.ontv"}
music_states = {}             # per TV: {"read_at", "item", "last"}
music_art = {}                  # (artist, title) -> picture url or ""
music_art_pending = set()


async def _music_artwork(artist, title):
    """The album picture from Apple's free iTunes search (no key), once per song."""
    key = ((artist or "").lower(), (title or "").lower())
    try:
        import aiohttp
        q = f"{artist or ''} {title or ''}".strip()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as cs:
            async with cs.get("https://itunes.apple.com/search", params={"term": q, "entity": "song", "limit": "1"},
                              headers={"user-agent": "couch-tv-bridge/1"}) as r:
                j = await r.json(content_type=None)
        hit = (j.get("results") or [None])[0]
        url = hit.get("artworkUrl100") if hit else None
        music_art[key] = url.replace("100x100bb", "600x600bb") if url else ""
    except Exception:
        music_art[key] = ""
    finally:
        music_art_pending.discard(key)


async def music_now():
    """The song on the card: playing now, or paused in the last ten minutes. Cached for 3 s."""
    music_state = music_states.setdefault(_current.get(), {"read_at": 0.0, "item": None, "last": None})
    if time.time() - music_state["read_at"] < 3:
        return music_state["item"]
    music_state["read_at"] = time.time()
    item = None
    if tv.connected and tv.is_on and await tv.adb_ready():
        try:
            out = await tv.adb("shell", "cat /proc/uptime; dumpsys media_session", timeout=8)
        except Exception:
            return music_state["item"]   # ADB busy or away for a moment: keep the card as it was
        found = [x for x in _sessions(out) if x.get("package") not in OWN_PACKAGES and x.get("title")]
        playing = [x for x in found if x.get("state") == "PLAYING"]
        playing.sort(key=lambda x: not x.get("active"))
        last = music_state["last"]
        pick = playing[0] if playing else None
        if not pick and last and time.time() - last["seen"] < MUSIC_PAUSE_KEEP:
            pick = next((x for x in found if x["package"] == last["package"] and x.get("state") in ("PAUSED", "STOPPED")), None)
        if pick:
            app = apps.describe_package(pick["package"]) or {"id": None, "name": pick["package"], "package": pick["package"]}
            if not generic_title(pick["title"], pick["package"], app):
                if pick.get("state") == "PLAYING":
                    music_state["last"] = {"package": pick["package"], "seen": time.time()}
                key = ((pick.get("subtitle") or "").lower(), pick["title"].lower())
                if key not in music_art and key not in music_art_pending:
                    music_art_pending.add(key)
                    asyncio.ensure_future(_music_artwork(pick.get("subtitle"), pick["title"]))
                item = {"title": pick["title"], "artist": pick.get("subtitle"), "album": pick.get("album"),
                        "state": STATES.get(pick.get("state"), "stopped"), "app": app,
                        "art": music_art.get(key) or None}
                if pick.get("pos_s") is not None:
                    item["position"] = pick["pos_s"]
                if pick.get("dur_s") is not None:
                    item["duration"] = pick["dur_s"]
    # Nothing from the TV's own media sessions (no ADB on VIDAA, LG, Samsung or Roku, or the music is
    # playing on a phone): Spotify's Web API, when it has been set up (bridge/spotify_now.py)
    if item is None:
        item = await spotify_now.now_playing()
    music_state["item"] = item
    return item


async def h_music(request):
    return ok(music=await music_now())


# ---------- Spotify local media session integration ----------
SPOTIFY_PACKAGES = {"com.spotify.tv.android", "com.spotify.music"}


async def spotify_session_now():
    """Spotify media session state, read via dumpsys media_session."""
    if not (tv.connected and tv.is_on and await tv.adb_ready()):
        return {"available": False, "state": "stopped"}
    try:
        out = await tv.adb("shell", "cat /proc/uptime; dumpsys media_session", timeout=8)
    except Exception:
        return {"available": False, "state": "stopped"}
    found = [x for x in _sessions(out) if x.get("package") in SPOTIFY_PACKAGES and x.get("title")]
    if not found:
        return {"available": False, "state": "stopped"}
    pick = next((x for x in found if x.get("state") == "PLAYING"), found[0])
    key = ((pick.get("subtitle") or "").lower(), pick["title"].lower())
    if key not in music_art and key not in music_art_pending:
        music_art_pending.add(key)
        asyncio.ensure_future(_music_artwork(pick.get("subtitle"), pick["title"]))
    return {
        "available": True,
        "package": pick.get("package"),
        "title": pick.get("title", ""),
        "artist": pick.get("subtitle", ""),
        "album": pick.get("album", ""),
        "duration": pick.get("duration", 0),
        "state": STATES.get(pick.get("state"), "stopped"),
        "position": pick.get("position", 0),
        "last_update": pick.get("updated", 0),
        "speed": pick.get("speed", 0.0),
        "actions": pick.get("actions", 0),
        "art": music_art.get(key) or None,
    }


async def h_spotify_now(request):
    return ok(spotify=await spotify_session_now())


async def h_spotify_control(request):
    data = await body(request)
    action = data.get("action")
    # a number, a list or nothing is the caller's mistake: 400, never a 500. (Before 0.13.12 these paths called
    # an undefined bad(), so every refusal here came back as a 500.)
    if not isinstance(action, str):
        raise ApiError(400, "unknown key: %s" % str(action)[:40], key="err_unknown_key", vars={"key": str(action)[:40]})
    action = action.lower()
    cmd_map = {
        "play": "play",
        "pause": "pause",
        "play_pause": "play-pause",
        "next": "next",
        "previous": "previous",
        "rewind": "rewind",
        "fast_forward": "fast-forward",
    }
    cmd_key = cmd_map.get(action)
    if not cmd_key:
        raise ApiError(400, "unknown key: %s" % action[:40], key="err_unknown_key", vars={"key": action[:40]})
    if not (tv.connected and tv.is_on and await tv.adb_ready()):
        raise ApiError(503, "TV not connected over ADB", key="err_tv_not_connected")
    try:
        await tv.adb("shell", "cmd", "media_session", "dispatch", cmd_key, timeout=5)
    except Exception:
        key_map = {
            "play": "KEYCODE_MEDIA_PLAY",
            "pause": "KEYCODE_MEDIA_PAUSE",
            "play_pause": "KEYCODE_MEDIA_PLAY_PAUSE",
            "next": "KEYCODE_MEDIA_NEXT",
            "previous": "KEYCODE_MEDIA_PREVIOUS",
            "rewind": "KEYCODE_MEDIA_REWIND",
            "fast_forward": "KEYCODE_MEDIA_FAST_FORWARD",
        }
        await tv.adb("shell", "input", "keyevent", key_map[action], timeout=5)   # every cmd_map action has one
    return ok(success=True)


# ---------- Spotify's now playing for the whole account (bridge/spotify_now.py, optional) ----------
def _bridge_port(request):
    return request.url.port or int(os.environ.get("PORT") or config.BRIDGE.get("port") or 5400)


def _loopback_only(request):
    """The Spotify login is for the bridge computer itself, never another device on the Wi-Fi. (Behind a
    reverse proxy on the same computer every client would look local: couch-tv does not run behind one.)"""
    ip = (request.remote or "").removeprefix("::ffff:")
    try:
        local = ipaddress.ip_address(ip).is_loopback
    except ValueError:
        local = False
    if not local:
        raise web.HTTPForbidden(text="Open this on the bridge computer: http://127.0.0.1:%s%s" % (_bridge_port(request), request.path))


async def h_spotify_login(request):
    _loopback_only(request)
    try:
        url = spotify_now.login_url("http://127.0.0.1:%s/api/spotify/callback" % _bridge_port(request))
    except ValueError as e:
        return web.Response(text=str(e), status=400)
    raise web.HTTPFound(url)


async def h_spotify_callback(request):
    _loopback_only(request)
    q = request.query
    if q.get("error"):
        return web.Response(text="Spotify said: " + q["error"], status=400)
    try:
        await spotify_now.finish_login(q.get("state"), q.get("code"))
    except (ValueError, RuntimeError) as e:
        return web.Response(text=str(e), status=400)
    return web.Response(text="Spotify is connected to couch-tv. You can close this tab.")


async def h_spotify_status(request):
    return ok(**spotify_now.status())


async def h_continue(request):
    who = store.norm_who(request.query.get("who"))
    await settle_builds()   # so a card's app.package is the build this TV has from the first answer on
    return ok(items=continue_items(who, request_base(request)), videos=continue_videos(who))


# How long an OK press on a video card waits for the video's id. The lookup was warmed when the
# line was written, so it is usually remembered; a fresh one goes to YouTube's results page up to
# three times (move.LOOKUP_TRIES, 10 s each), and the card must not sit on that.
OPEN_VIDEO_LOOKUP_S = 15
# How long an unsure answer is remembered. move only remembers a found id, and an unsure lookup
# costs three fetches and 2 s at least (15 s when YouTube is slow), which an OK press must not pay
# again and again for a video the results page does not list the same way.
VIDEO_UNSURE_KEEP_S = 10 * 60
# The row (continue_videos) waits longer each time the same video comes back unsure: twice as long
# as the time before, up to a day. A video the results page never lists the same way, or a home
# whose every fetch meets a consent page, is then asked about a few times a day, not every ten
# minutes for the 30 days it stays in the row. An OK press keeps the short wait above.
VIDEO_UNSURE_MAX_S = 24 * 3600
# YouTube's own thumbnail for a video, public, 320x180 and 16:9 with no black bars (hqdefault.jpg
# is 4:3 with bars, and maxresdefault.jpg is not there for every video). The TV fetches it straight
# from YouTube's image host, as it already fetches JustWatch's posters from theirs.
VIDEO_THUMBNAIL = "https://i.ytimg.com/vi/{id}/mqdefault.jpg"
_video_tasks = {}    # (title, channel, length) -> the lookup task while it runs
_video_unsure = {}   # (title, channel, length) -> (when the lookup last said unsure, how many times in a row)


def _video_key(title, channel, duration_ms=None):
    """A video the way the lookup tells them apart: its title, its channel and its length in whole
    seconds (None without one), since a channel can put out two videos of one title."""
    return (move._norm(title), move._norm(channel), store._length_s(duration_ms))


def video_thumbnail(video_id):
    """The picture a video card shows, YouTube's own thumbnail for the id (VIDEO_THUMBNAIL), or None
    for anything not shaped like an id, so nothing else ever reaches the link."""
    if not move.YOUTUBE_ID.fullmatch(str(video_id or "")):
        return None
    return VIDEO_THUMBNAIL.format(id=video_id)


def _video_unsure_hold(tries):
    """How long the row leaves a video alone after `tries` unsure answers in a row: VIDEO_UNSURE_KEEP_S,
    doubled for each one after the first, up to VIDEO_UNSURE_MAX_S."""
    return min(VIDEO_UNSURE_KEEP_S * 2 ** min(max(tries, 1) - 1, 20), VIDEO_UNSURE_MAX_S)


def _video_unsure_lately(title, channel, duration_ms=None, backoff=False):
    """True while the lookup's last unsure answer for this video is younger than VIDEO_UNSURE_KEEP_S,
    or with `backoff` (the row) younger than _video_unsure_hold of the unsure answers in a row."""
    mark = _video_unsure.get(_video_key(title, channel, duration_ms))
    if not mark:
        return False
    when, tries = mark if isinstance(mark, tuple) else (mark, 1)
    hold = _video_unsure_hold(tries) if backoff else VIDEO_UNSURE_KEEP_S
    return time.time() - when < hold


def _video_lookup(title, channel, duration_ms):
    """The task that finds the video's id (move.youtube_video_id), one per title and channel at a
    time: log_seen starts it as soon as the line is written, continue_videos starts it for a card
    without a picture, and an OK press that comes while it runs waits on the same task instead of
    starting a second lookup. The loop keeps only weak references to tasks, so _video_tasks holds
    it until it is done. The task gives the id, or None when the lookup was unsure or failed (no
    network, a consent page: logged at debug level only), and an unsure answer is remembered in
    _video_unsure with how many came in a row (_video_unsure_lately). A found id is kept on disk
    with the length (store.remember_video_id), and an id already there for that length is given
    back at once as a done future: no task, no network."""
    key = _video_key(title, channel, duration_ms)
    task = _video_tasks.get(key)
    if task is not None and not task.done():
        return task
    known = store.video_id(title, channel, duration_ms)
    if known:
        done = asyncio.get_running_loop().create_future()
        done.set_result(known)
        return done

    async def look():
        try:
            video = await move.youtube_video_id(title, channel, duration_ms)
        except Exception as e:
            log.debug("video lookup for %s failed: %s", title, e)
            video = None
        if video:
            _video_unsure.pop(key, None)
            try:
                store.remember_video_id(title, channel, video, duration_ms)
            except Exception as e:
                log.warning("could not keep the video id for %s: %s", title, e)
        else:
            prior = _video_unsure.get(key)
            _video_unsure[key] = (time.time(), 1 + (prior[1] if isinstance(prior, tuple) else 0))
        log.debug("video lookup for %s: %s", title, video or "unsure")
        return video

    def forget(t):
        if _video_tasks.get(key) is t:
            del _video_tasks[key]

    task = asyncio.ensure_future(look())
    _video_tasks[key] = task
    task.add_done_callback(forget)
    return task


async def _find_video(title, channel, duration_ms, timeout):
    """The video's id for an OK press, or None: at once from disk when an earlier lookup found it
    (store.video_id), at once None when the lookup said unsure in the last VIDEO_UNSURE_KEEP_S (not
    the row's longer wait: a press asks again after that), else from the lookup (the warm up still
    running, or a fresh one) within `timeout`. Past that the lookup runs on by itself, for the next
    press, and this one goes without."""
    known = store.video_id(title, channel, duration_ms)
    if known:
        return known
    if _video_unsure_lately(title, channel, duration_ms):
        return None
    try:
        return await asyncio.wait_for(asyncio.shield(_video_lookup(title, channel, duration_ms)), timeout=timeout)
    except Exception as e:
        log.info("video lookup for %s gave nothing: %s: %s", title, type(e).__name__, e)
        return None


async def open_video(h):
    """A video card opens the exact video when it can, else YouTube's search for its name, else the
    app. Never through play() and the show finder (a video's name matched to a film would open the
    film, issue #23). The media session gives the title, the channel and the length, not the video's
    id, so the id comes from YouTube's public results page (move.youtube_video_id, the move feature's
    lookup, no key and no sign in): a sure match on the title and the channel or the length, or
    "unsure", because a wrong video is worse than none. A sure id goes to the installed build as its
    watch link, and YouTube resumes it from the account's own history (seen on a Fire TV Cube, Amazon's
    build: the link played that very video from where it was left, 420 s in). Unsure, or a link that
    does not take: the search link this build takes (search_link: Amazon's YouTube wants
    youtube://search?query=, the web results link only opens its home), then the app itself. A line
    with neither channel nor length (written before they were kept, or from a session that gave
    neither) goes straight to the search: a title alone cannot be sure of the video."""
    from urllib.parse import quote
    app = apps.BY_ID["youtube"]
    pkg = pkg_of(app)
    title = h["title"]
    method = video_id = None
    if tv.kind == "android":
        if h.get("channel") or h.get("duration_ms"):
            video_id = await _find_video(title, h.get("channel"), h.get("duration_ms"), OPEN_VIDEO_LOOKUP_S)
        if video_id:
            try:
                await tv.start_intent(move.youtube_link(video_id), pkg)
                if await tv.wait_for_app({pkg}, timeout=8):
                    method = "deeplink"
            except Exception as e:
                log.warning("YouTube watch link failed: %s", e)
        if method is None:
            try:
                await tv.start_intent(search_link(app, pkg).format(q=quote(title)), pkg)
                if await tv.wait_for_app({pkg}, timeout=8):
                    method = "search"
            except Exception as e:
                log.warning("YouTube search link failed: %s", e)
    if method == "deeplink":
        note = f"Opened {title} in {app['name']}."
    elif method == "search":
        note = f"Opened {app['name']} search for {title}."
    else:
        await launch_app(app)
        method, note = "app", f"Opened {app['name']}. Search for {title} on the TV."
    note_key, note_vars = _search_note_fields(method, app, title)
    return {"title": title, "service": "youtube", "app": apps.describe_package(pkg), "method": method,
            "video_id": video_id if method == "deeplink" else None,
            "note": note, **messages.note_fields(note_key, note_vars)}


async def open_plex_card(p, who):
    """A Plex card opens the way a Plex history line does: `play` with the service pinned to Plex,
    which opens the show's page when JustWatch knows it and the Plex app otherwise. A title JustWatch
    has never heard of (a home video, a local recording) opens the Plex app the same way instead
    of failing, or of playing the search's best guess at it: the title has to match."""
    try:
        return await play(p["title"], p.get("season"), p.get("episode"), "plex", who, resume=True, exact=True)
    except ApiError as e:
        if e.status != 404:
            raise
    app = apps.BY_ID["plex"]
    method, note = await search_in_app(app, p["title"])
    note_key, note_vars = _search_note_fields(method, app, p["title"])
    return {"title": p["title"], "year": p.get("year"), "type": p.get("type"), "poster": None,
            "backdrop": None, "service": "plex", "app": apps.describe_package(pkg_of(app)),
            "method": method, "note": note, **messages.note_fields(note_key, note_vars)}


async def h_continue_open(request):
    data = await body(request)
    cid = data.get("id")
    if isinstance(cid, str) and cid.startswith("plex-"):
        p = plex.item(cid)
        if not p:
            raise ApiError(404, f"unknown continue item: {cid}", key="err_unknown_continue_item", vars={"id": cid})
        result = await open_plex_card(p, store.norm_who(data.get("who")) or cur_who())
        record_action(request, "continue", {"id": cid}, True)
        return ok(**result)
    h = store.history_item(cid) if cid else None
    if not h:
        raise ApiError(404, f"unknown continue item: {cid}", key="err_unknown_continue_item", vars={"id": cid})
    if h.get("type") == "video":
        result = await open_video(h)
        record_action(request, "continue", {"id": cid}, True)
        return ok(**result)
    # the episode the card shows: the app's own Watch Next row when it is newer than the line, so
    # the play opens (and history records) where the show is really up to, not the stale episode
    h = wn_fresher(h, _wn_rows())
    result = await play(h["title"], h.get("season"), h.get("episode"), h.get("service"),
                        store.norm_who(data.get("who")) or cur_who(), resume=True)
    record_action(request, "continue", {"id": cid}, True)
    return ok(**result)


async def h_continue_hide(request):
    """Remove a Keep watching card (by its id) until the show is played again."""
    data = await body(request)
    cid = data.get("id")
    if isinstance(cid, str) and cid.startswith("plex-"):
        p = plex.item(cid)
        if not p:
            raise ApiError(404, f"unknown continue item: {cid}", key="err_unknown_continue_item", vars={"id": cid})
        # The Plex list is one per account, so the card is removed for the person it was shown to:
        # the one asked for, else the person on this couch, else (nobody picked) everyone, which
        # is each person and the list with nobody picked (hidden_times reads one key per view).
        who = store.norm_who(data.get("who")) or cur_who()
        for w in ([who] if who and who != "both" else [None, "both", *config.PEOPLE_IDS]):
            store.hide_keep_watching({"tv": _current.get(), "who": w, "title": p["title"]})
        record_action(request, "continue_hide", {"id": cid}, True)
        return ok()
    h = store.history_item(cid) if cid else None
    if not h:
        raise ApiError(404, f"unknown continue item: {cid}", key="err_unknown_continue_item", vars={"id": cid})
    store.hide_keep_watching(h)
    record_action(request, "continue_hide", {"id": cid}, True)
    return ok()


async def h_plex_art(request):
    """A Plex card's poster or backdrop, fetched from the server by the bridge with its token, so
    the TV and the phone never hold the token or the server's address."""
    cid, kind = request.query.get("id") or "", request.query.get("kind") or "poster"
    try:
        got = await plex.picture(cid, kind)
    except Exception as e:   # the log gets the reason; the client never the server's address
        log.warning("plex: picture %s %s not given (%s: %s)", cid, kind, type(e).__name__, str(e)[:200])
        raise ApiError(502, "Plex did not give the picture", key="err_plex_picture")
    if not got:
        raise ApiError(404, "no such picture", key="err_no_such_picture")
    data, ctype = got
    return web.Response(body=data, content_type=ctype, headers={"Cache-Control": "public, max-age=%d" % MEDIA_MAX_AGE})


async def h_plex_status(request):
    """What the Plex link is set up as and how the last read went (never the token)."""
    return ok(plex=plex.status())


# ---------- which episode, and how long (only when matched, never a guess) ----------
import re as _re

SXE = [_re.compile(r"\bS(?:eason)?\s*(\d{1,2})\s*[:,.\- ]?\s*E(?:p(?:isode)?)?\s*(\d{1,3})\b", _re.I),
       _re.compile(r"\bSeason\s+(\d{1,2}),?\s+Episode\s+(\d{1,3})\b", _re.I),
       _re.compile(r"\b(\d{1,2})x(\d{1,3})\b")]
episode_cache = {}  # (title, subtitle, year_subtitle) -> result dict


def _sxe(*texts):
    for t in texts:
        for pat in SXE:
            m = pat.search(t or "")
            if m:
                return int(m.group(1)), int(m.group(2))
    return None


def _clean_episode_name(text):
    """'S2:E3 "The Pollywog"' -> 'The Pollywog'."""
    t = text or ""
    for pat in SXE:
        t = pat.sub("", t)
    return t.strip(" :-|\"'\u201c\u201d")


def _episode_fields(ep):
    run = ep.get("runtime_min")
    return {"season": ep["season"], "episode": ep["episode"], "episode_title": ep.get("name"),
            "duration_ms": run * 60000 if run else None,
            "duration_source": "justwatch" if run else None}


# Apps that put a film's release year in the subtitle. A bare number is a year only for these: in
# others (Paramount+) it can be a show's name, "1923" or "1883".
YEAR_SUBTITLE_APPS = {"nuvio"}


async def resolve_episode(title, subtitle, year_subtitle=False):
    """Season, episode, episode title and length for what an app reports. Matches the show by
    exact title on JustWatch, then the episode by an SxE number or an exact episode title.
    Films: the film's runtime when the title matches exactly. {} when nothing matches."""
    key = (title or "", subtitle or "", bool(year_subtitle))
    if key in episode_cache:
        return episode_cache[key]
    result = {}
    try:
        # Either field may be the show. A show that has the other field as one of its episodes
        # settles it, whichever came first: Plex sends the episode first and the show second, and
        # an episode called "The Sting" or "Sex Ed" is also the exact name of a film, which used
        # to win and put the film's poster on The Office.
        films = []
        for show, other in ((title, subtitle), (subtitle, title)):
            # Nuvio sends a film's year as the subtitle, and "2012" is a film: not a show name there
            if not show or (year_subtitle and show is subtitle and str(show).strip().isdigit()):
                continue
            best, _ = await finder.find(show)
            if not best or not finder.same_title(best["title"], show):
                continue
            if best["type"] == "movie":
                films.append((best, other))
                continue
            num = _sxe(other, show)
            ep = None
            if num:
                ep = await finder.episode_providers(best["jw_id"], num[0], num[1])
            elif other:
                ep = await finder.episode_by_name(best["jw_id"], _clean_episode_name(other))
            if ep:
                result = _episode_fields(ep)
                result["show"] = best["title"]   # which of the two fields was the show
                break
        if not result and films:
            best, other = films[0]
            if not other and best.get("runtime_min"):
                result = {"duration_ms": best["runtime_min"] * 60000,
                          "duration_source": "justwatch"}
            result["show"] = best["title"]
    except Exception as e:
        log.info("episode lookup failed: %s", e)
        return {}  # not cached, try again next read
    episode_cache[key] = result
    return result


# ---------- what is playing in any app (logs hand-started viewing too) ----------
NOT_VIEWING = {"home", "settings", None}


def _sessions(out):
    """Pull package, state, position, duration and title out of `cat /proc/uptime; dumpsys media_session`.
    PlaybackState `updated` is the TV's elapsed time since boot in ms, the same clock as the
    first number in /proc/uptime, so the position can be brought up to the moment of reading."""
    import re
    found, cur = [], None
    try:
        first_token = out.split()[0] if out else ""
        uptime_ms = int(float(first_token) * 1000)
    except (ValueError, IndexError):
        uptime_ms = None
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("package="):
            cur = {"package": line.split("=", 1)[1]}
            found.append(cur)
        elif line.startswith("active=") and cur is not None:
            cur["active"] = line.endswith("true")
        elif line.startswith("state=PlaybackState") and cur is not None:
            m = re.search(r"\{state=([A-Z_]+)\(", line)
            cur["state"] = m.group(1) if m else None
            if not m:   # older Android prints a number: PlaybackState {state=3, ...}
                m = re.search(r"\{state=(\d+)[,}]", line)
                n = int(m.group(1)) if m else -1
                cur["state"] = STATE_NAMES[n] if 0 <= n < len(STATE_NAMES) else None
            for key in ("position", "updated"):
                m = re.search(rf"[ {{]{key}=(-?\d+)", line)
                cur[key] = int(m.group(1)) if m else None
            m = re.search(r"speed=([-\d.]+)", line)
            cur["speed"] = float(m.group(1)) if m else 0.0
            m = re.search(r"actions=(\d+)", line)
            if m:
                cur["actions"] = int(m.group(1))
            pos = cur.get("position")
            if pos is not None and pos >= 0:
                if uptime_ms and cur.get("updated") and cur.get("state") == "PLAYING" and cur.get("speed", 0.0) > 0:
                    pos = pos + int((uptime_ms - cur["updated"]) * cur["speed"])
                cur["pos_s"] = round(pos / 1000.0, 1)
        elif line.startswith("metadata:") and cur is not None:
            if "description=" in line:
                parts = [p.strip() for p in line.split("description=", 1)[1].split(", ")]
                cur["title"] = parts[0] if parts and parts[0] != "null" else None
                cur["subtitle"] = parts[1] if len(parts) > 1 and parts[1] != "null" else None
                cur["album"] = parts[2] if len(parts) > 2 and parts[2] != "null" else None
            m_dur = re.search(r"(?:duration|DURATION)=(\d+)", line)
            if m_dur:
                cur["duration"] = int(m_dur.group(1))
                cur["dur_s"] = round(int(m_dur.group(1)) / 1000.0, 1)
        elif cur is not None and ("duration" in line.lower() or "android.media.metadata.duration" in line.lower()):
            m_dur = re.search(r"(?:duration|DURATION)=(\d+)", line)
            if m_dur:
                cur["duration"] = int(m_dur.group(1))
                cur["dur_s"] = round(int(m_dur.group(1)) / 1000.0, 1)
        elif line.startswith("queueTitle=") and cur is not None:
            q = line.split("=", 1)[1].rsplit(", size=", 1)[0].strip()
            cur["queue_title"] = q if q and q != "null" else None
    return found


# What some apps report as the title while a film plays, or on their browse screen: their own
# name ("PrimeVideo" on a Sony, issue #23) or a placeholder. Never a show to keep watching.
GENERIC_TITLES = {"primevideo", "amazonprimevideo", "amazonvideo", "prime", "amazon", "netflix", "youtube", "disney",
                  "advertisement", "ad", "ads", "sponsored", "trailer", "preview", "loading", "nowplaying",
                  "unknown", "null", "untitled", "video", "tv", "live", "home"}


def generic_title(title, pkg=None, app=None):
    n = re.sub(r"[^a-z0-9]", "", (title or "").lower())
    if not n or n in GENERIC_TITLES or n.isdigit():
        return True
    own = {re.sub(r"[^a-z0-9]", "", (x or "").lower())
           for x in ((app or {}).get("name"), (app or {}).get("id"), pkg, (pkg or "").rsplit(".", 1)[-1])}
    return n in own


STATES = {"PLAYING": "playing", "PAUSED": "paused", "BUFFERING": "buffering",
          "CONNECTING": "buffering", "FAST_FORWARDING": "playing", "REWINDING": "playing",
          "SKIPPING_TO_NEXT": "buffering", "SKIPPING_TO_PREVIOUS": "buffering",
          "SKIPPING_TO_QUEUE_ITEM": "buffering", "STOPPED": "stopped", "NONE": "stopped",
          "ERROR": "stopped"}
# PlaybackState's numbers, for older Android that prints state=3 rather than state=PLAYING(3)
STATE_NAMES = ("NONE", "STOPPED", "PAUSED", "PLAYING", "FAST_FORWARDING", "REWINDING", "BUFFERING",
               "ERROR", "CONNECTING", "SKIPPING_TO_PREVIOUS", "SKIPPING_TO_NEXT", "SKIPPING_TO_QUEUE_ITEM")


def _fallback_title(pkg):
    """Apps like Apple TV report no title. Use what the bridge last played in that app (6 h)."""
    item = playing["item"]
    if item and item.get("package") == pkg:
        return item["title"], item.get("episode_title")
    app = apps.BY_PACKAGE.get(pkg)
    for h in store.history()[:20]:
        if app and h.get("service") == app["id"]:
            try:
                age = time.time() - datetime.fromisoformat(h["when"]).timestamp()
            except (KeyError, ValueError):
                continue
            if age < 6 * 3600:
                return h["title"], h.get("episode_title")
            break
    return None, None


art_cache = {}  # title -> {"poster", "backdrop"} from JustWatch
art_pending = set()


def artwork_soon(title):
    """The picture if it is known now, else none, with the lookup started in the background. The
    watch loop uses this, so a slow show finder never holds it up past the minute a show needs."""
    key = (title or "").lower()
    if not key:
        return {}
    if key in art_cache:
        return art_cache[key]
    if key not in art_pending:
        art_pending.add(key)

        async def fetch():
            try:
                await artwork(title)
            finally:
                art_pending.discard(key)
        asyncio.ensure_future(fetch())
    return {}


async def artwork(title):
    if not title:
        return {}
    key = title.lower()
    if key not in art_cache:
        art_cache[key] = {}
        for h in store.history()[:50]:
            if h["title"].lower() == key and h.get("poster"):
                art_cache[key] = {"poster": h["poster"], "backdrop": h.get("backdrop")}
                break
        else:
            try:
                best, _ = await finder.find(title)
                # a near name is another show: no picture beats the wrong one
                if best and finder.same_title(best["title"], title):
                    art_cache[key] = {"poster": best["poster"], "backdrop": best["backdrop"]}
            except Exception:
                pass
    return art_cache[key]


async def media_read(pkg, app):
    out = await tv.adb("shell", "cat /proc/uptime; dumpsys media_session", timeout=10)
    try:
        uptime_ms = int(float(out.split()[0]) * 1000)
    except (ValueError, IndexError):
        uptime_ms = None
    mine = [s for s in _sessions(out) if s.get("package") == pkg and s.get("state")]
    if not mine:
        if media_now:
            media_now.clear()
            push_now()
        return None
    s = sorted(mine, key=lambda x: (not x.get("active"), x.get("state") == "NONE"))[0]
    state = STATES.get(s["state"], "stopped")
    pos = s.get("position")
    if pos is not None and pos >= 0 and uptime_ms and s.get("updated") and state == "playing":
        pos = pos + int((uptime_ms - s["updated"]) * (s.get("speed") or 1.0))
    if pos is not None and pos < 0:
        pos = None
    title, episode_title, source_title = s.get("title"), s.get("subtitle"), "app"
    # the subtitle as the app sent it, before resolve_episode may swap an episode name in: for a
    # YouTube video it is the channel (seen on a Fire TV Cube: description=<title>, <channel>, null)
    s["app_subtitle"] = s.get("subtitle")
    if generic_title(title, pkg, app):   # "PrimeVideo" while a film plays: try the queue's title
        title = s.get("queue_title") if not generic_title(s.get("queue_title"), pkg, app) else None
        if not title:
            episode_title = None
    s["title"] = title
    ep = {}
    if title and (app or {}).get("id") == "youtube":
        # a video never goes to the show finder (issue #23): a channel named like a show and a video
        # named like one of its episodes would come back as that episode, with the show's name swapped
        # into the title, and the video line, its id lookup and a move would all carry the wrong title.
        # The session's title and subtitle (the channel) stay as they are.
        pass
    elif title:
        ep = await resolve_episode(title, episode_title, (app or {}).get("id") in YEAR_SUBTITLE_APPS)
        # Some apps (Paramount+) send the episode name first and the show second: "A Different
        # Corner, Mobland". Use the field that matched the show, or the poster comes from the wrong one.
        if ep.get("show") and not finder.same_title(ep["show"], title):
            title, episode_title = ep["show"], title
        s["title"], s["subtitle"] = title, episode_title
    else:
        title, episode_title = _fallback_title(pkg)
        source_title = "bridge" if title else None
    art = artwork_soon(title)
    new = {"title": title, "episode_title": ep.get("episode_title") or episode_title,
           "season": ep.get("season"), "episode": ep.get("episode"), "package": pkg,
           "state": state, "poster": art.get("poster"), "backdrop": art.get("backdrop"),
           "position_ms": pos, "duration_ms": ep.get("duration_ms"),
           "duration_source": ep.get("duration_source"), "read_at": time.time(),
           "title_from": source_title}
    old = dict(media_now)
    drift = None
    if old.get("position_ms") is not None and pos is not None:
        expected = old["position_ms"] + (int((new["read_at"] - old["read_at"]) * 1000)
                                         if old.get("state") == "playing" else 0)
        drift = abs(expected - pos)
    media_now.clear()
    media_now.update(new)
    if (old.get("title"), old.get("state")) != (title, state):
        log.info("now playing: %s (%s) in %s", title, state, app["name"])
    if (old.get("title"), old.get("state")) != (title, state) or drift is None or drift > 3000:
        push_now()
    return s


# A title counts as watched (Keep watching) once it has played this long, so a trailer that
# autoplays while browsing stays out. COUCHTV_SEEN_AFTER_S lowers it for the emulator tests.
SEEN_AFTER_S = float(os.environ.get("COUCHTV_SEEN_AFTER_S") or 60)


def _blip(cand):
    """A show is being counted: up to two readings in a row with nothing playing (a slow dumpsys, the
    front app read as the home for a moment), within 40 s of the last reading that showed it, are
    forgiven, as the on-TV app does (Now.remember). Only a different title, or nothing for longer,
    starts it again. Counted here, so call it once per reading."""
    if not (cand and cand[0]) or seen_playing.get("_empty_reads", 0) >= 2 \
            or time.time() - seen_playing.get("_playing_last", 0) >= 40:
        return False
    seen_playing["_empty_reads"] = seen_playing.get("_empty_reads", 0) + 1
    return True


def _started_media_pids(out):
    """The pids with a started media track in `dumpsys audio`'s list of current players (the lines
    under "players:", up to the first blank line; the event log further down is history, not now)."""
    pids, inside = set(), False
    for line in (out or "").splitlines():
        if line.strip() == "players:":
            inside = True
            continue
        if not inside:
            continue
        if not line.strip():
            break
        m = re.search(r"u/pid:\d+/(\d+)", line)
        if m and "state:started" in line and "usage=USAGE_MEDIA " in line + " ":
            pids.add(m.group(1))
    return pids


async def front_app_audio(pkg):
    """Whether the app in front (pkg) is the one with a started media track. Jellyfin's media session
    says NONE with no metadata while it plays (#404), but Android's audio service still sees its
    track. The package goes through check_package before it reaches the shell."""
    try:
        pkg = check_package(pkg)
    except UnsafeInput:
        return False
    out = await tv.adb("shell", f"pidof {pkg}; echo @@; dumpsys audio | sed -n '/^  players:/,/^$/p'", timeout=8)
    pids, _, players = (out or "").partition("@@")
    return bool(set(pids.split()) & _started_media_pids(players))


async def media_watch_loop():
    """Every 8 s while an app is in front (checks every 10 s otherwise): read what it says is playing, for
    /api/now (title, state, position) and to log shows started by hand."""
    last_picture = 0.0
    while True:
        busy = False
        try:
            if tv.picture_cfg and tv.connected and tv.is_on and time.time() - last_picture > 30:
                last_picture = time.time()
                await read_picture()  # for `picture` in /api/now; one quick settings read
            pkg = tv.current_package
            app = apps.describe_package(pkg)
            if (tv.connected and tv.is_on and app and app["id"] not in NOT_VIEWING
                    and await tv.adb_ready()):
                busy = True
                s = await media_read(pkg, app)
                key = (pkg, s["title"].lower()) if s and s.get("state") == "PLAYING" and s.get("title") else None
                # the app's own position has to be past the minute too, when it gives one: a preview
                # that autoplays on a browse screen starts at 0 each time
                pos = media_now.get("position_ms")
                young = pos is not None and pos < SEEN_AFTER_S * 1000
                cand = seen_playing.get("_playing")
                if key:
                    seen_playing["_empty_reads"] = 0
                if key and key == (cand and cand[0]):
                    seen_playing["_playing_last"] = time.time()
                if key is None and _blip(cand):
                    pass   # one reading with nothing playing does not start the minute again
                elif key != (cand and cand[0]):
                    seen_playing["_playing"] = (key, time.time())   # something new (or nothing) playing
                    seen_playing["_playing_last"] = time.time()
                elif key and not young and time.time() - cand[1] >= SEEN_AFTER_S and time.time() - seen_playing.get(key + (cur_who(),), 0) >= 1800:
                    seen_playing[key + (cur_who(),)] = time.time()
                    item = playing["item"]
                    # Our own /api/play already logged it if it is the same show, for the same person,
                    # in the last three hours.
                    # Unless the app says it is on another episode than the one that play logged
                    # (a Keep watching card resumed somewhere else, or autoplay moved on).
                    ours = (item and item.get("who") == cur_who() and item.get("ts", 0) > time.time() - 3 * 3600
                            and item["title"].lower() in (s["title"].lower(), (s.get("subtitle") or "").lower()))
                    said = (_wn_num(media_now.get("season")), _wn_num(media_now.get("episode")))
                    moved = ours and all(said) and said != (_wn_num(item.get("season")), _wn_num(item.get("episode")))
                    if not ours or moved:
                        await log_seen(s["title"], s.get("subtitle"), app, dict(media_now),
                                       channel=s.get("app_subtitle"), duration_ms=s.get("duration"))
                        if moved:
                            item["season"], item["episode"] = said
                untitled = bool(s and s.get("state") == "PLAYING" and not s.get("title"))
                if s and s.get("state") == "NONE" and not s.get("title") and await front_app_audio(pkg):
                    untitled, pos = True, None   # a NONE session's position (0) says nothing about the minute
                untitled_step(pkg, app, untitled, pos,
                              titled=bool(s and s.get("state") == "PLAYING" and s.get("title")))
                await _paused_idle_step(media_now.get("state"), pkg)
            else:
                if not _blip(seen_playing.get("_playing")):
                    seen_playing["_playing"] = (None, time.time())   # the minute starts again after a break
                untitled_step(None, None, False, None)
                if media_now and not getattr(tv, "native_media", False):   # a Roku fills media_now itself
                    media_now.clear()
                    push_now()
                await _paused_idle_step(media_now.get("state") if getattr(tv, "native_media", False) else None, pkg)
            await untitled_resolve()
        except Exception as e:
            log.warning("media watch skipped: %s: %s", type(e).__name__, e)
        await asyncio.sleep(8 if busy else 10)


UNTITLED_KEEP_S = 3 * 3600   # how long after an untitled play its Watch Next row may still turn up
OPENED_WINDOW_S = 600        # a show couch-tv opened this long before the play started covers it


def untitled_step(pkg, app, untitled, pos, titled=False):
    """Netflix sends no title while it plays and Prime only its own name (issue #23), so there is
    nothing to log. Remember such a play here, per TV and with the person on the couch, once it has
    played continuously for the minute (and, when the app gives a position, past the minute too).
    untitled_resolve() then names it from Android's Watch Next row for that app."""
    now = time.time()
    u = seen_playing.get("_untitled")
    if not untitled or not app or app["id"] in NOT_KEPT:
        # a break before the minute starts it again; and once the same app names what it plays, a
        # later Watch Next row would be that show, not the earlier unnamed one
        if u and not u["done"] and ((not u["qualified"] and now - u["last"] >= 40) or (titled and pkg == u["pkg"])):
            seen_playing["_untitled"] = None
        return
    if not u or u["pkg"] != pkg or u["who"] != cur_who() or \
            ((u["done"] or u.get("opened")) and now - u["last"] > 600):
        u = {"pkg": pkg, "app": app, "who": cur_who(), "since": now, "last": now,
             "qualified": False, "done": False}
        # A show couch-tv itself opened in this app just before (phone search, Ask, a Keep
        # watching card) was logged when it was opened (play()): that already names the show. The
        # episode it logged is the one it asked for, so untitled_resolve() still reads the app's
        # Watch Next row for that show, and logs the episode the app says, if it is another one.
        item = playing["item"]
        if (item and item.get("package") == pkg and item.get("who") == cur_who()
                and now - OPENED_WINDOW_S <= item.get("ts", 0) <= now + 60):
            u["opened"], u["named_by"] = {"title": item.get("title"), "season": item.get("season"),
                                          "episode": item.get("episode")}, "opened"
    u["last"] = now
    if (not u["qualified"] and now - u["since"] >= SEEN_AFTER_S
            and (pos is None or pos >= SEEN_AFTER_S * 1000)):
        u["qualified"] = True
        log.info("untitled play counted in %s for %s: looking for its Watch Next row",
                 app["name"], u["who"] or "nobody")
    seen_playing["_untitled"] = u


def _wn_rows():
    """Watch Next rows for this TV: from the TV home app (POST /api/watch-next; the launcher holds
    READ_TV_LISTINGS, ADB's shell user cannot read other apps' rows) and from ADB where a TV allows it."""
    return list(seen_playing.get("_wn_rows") or [])


def wn_report(rows, u, now):
    """What the Watch Next matcher is looking at, for the log line and GET /api/watch-next: how many
    rows the home sent, from which apps, and for the app being played how each row failed the match
    (no engagement time, older than the play, or a title that is just the app's name)."""
    pkgs = {}
    for r in rows:
        pkgs[r.get("package")] = pkgs.get(r.get("package"), 0) + 1
    mine = []
    for r in rows:
        if u and r.get("package") == u["pkg"]:
            eng = r.get("engaged")
            if not eng:
                why = "no engagement time"
            elif eng < u["since"] - 120:
                why = f"engaged {round(u['since'] - eng)} s before the play started"
            elif generic_title(r.get("title"), u["pkg"], u["app"]):
                why = "title is only the app's name"
            else:
                why = "matches"
            mine.append({"title": r.get("title"), "engaged": eng, "why": why})
    return {"rows": len(rows), "apps": pkgs, "for_this_app": mine}


def _why_no_row(u, rows, now):
    """One log line a minute while an untitled play still has no Watch Next row, so a TV where it
    never arrives (couch-tv#23, Netflix on an Android 11 Xiaomi) says why instead of staying quiet."""
    if now - u.get("logged_at", 0) < 60:
        return
    u["logged_at"] = now
    rep = wn_report(rows, u, now)
    log.info("untitled play in %s: no Watch Next row yet. The home sent %d rows from %d apps, %d for this app%s",
             u["app"]["name"], rep["rows"], len(rep["apps"]), len(rep["for_this_app"]),
             "".join(f"; '{m['title']}': {m['why']}" for m in rep["for_this_app"][:3]))


async def untitled_resolve():
    u = seen_playing.get("_untitled")
    if not u or u["done"] or not u["qualified"]:
        return
    now = time.time()
    if now - u["last"] > UNTITLED_KEEP_S:
        seen_playing["_untitled"] = None
        return
    rows = _wn_rows()
    if now - seen_playing.get("_wn_adb_at", 0) > 60 and tv.connected and await tv.adb_ready():
        seen_playing["_wn_adb_at"] = now
        try:
            for it in await watch_next():
                pkg = (it.get("app") or {}).get("package")
                when = it.get("last_played")
                rows.append({"package": pkg, "title": it.get("title"), "episode_title": it.get("episode_title"),
                             "season": it.get("season"), "episode": it.get("episode"),
                             "poster": it.get("poster"),
                             "engaged": datetime.fromisoformat(when).timestamp() if when else None})
        except Exception:
            pass
    opened = u.get("opened")
    best = None
    for r in rows:
        if (r.get("package") == u["pkg"] and r.get("engaged") and r["engaged"] >= u["since"] - 120
                and not generic_title(r.get("title"), u["pkg"], u["app"])
                and (not opened or finder._norm(r.get("title") or "") == finder._norm(opened.get("title") or ""))):
            if not best or r["engaged"] > best["engaged"]:
                best = r
    if not best:
        if not opened:   # a play couch-tv opened is already logged: nothing to say while it waits
            _why_no_row(u, rows, now)
        return
    up_next = (apps.BY_PACKAGE.get(u["pkg"]) or {}).get("watch_next_is_up_next")
    if opened:
        season, episode = _wn_num(best.get("season")), _wn_num(best.get("episode"))
        if up_next or not (season and episode) or (season, episode) == (_wn_num(opened.get("season")),
                                                                      _wn_num(opened.get("episode"))):
            u["done"] = True   # the app agrees with what was logged when it was opened (an up next row cannot say)
            seen_playing["_untitled"] = u
            return
        # the app resumed (or moved on to) another episode than the one couch-tv logged
        best = {**best, "season": season, "episode": episode}
    elif up_next:
        # the row already points at the next episode, so the one watched is unknown: the show only
        best = {**best, "season": None, "episode": None, "episode_title": None}
    u["done"], u["named_by"] = True, "watch-next"
    seen_playing["_untitled"] = u
    poster = best.get("poster") if str(best.get("poster") or "").startswith("https://") else None
    await log_seen(best["title"], best.get("episode_title"), u["app"],
                   {"season": best.get("season"), "episode": best.get("episode"),
                    "episode_title": best.get("episode_title")},
                   who=u["who"], method="watch-next", poster=poster)


async def h_watch_next(request):
    """The TV home app's copy of Android's Watch Next rows (it can read them, ADB cannot)."""
    data = await body(request)
    rows = []
    for r in (data.get("rows") or [])[:40]:
        if not isinstance(r, dict) or not isinstance(r.get("title"), str) or not isinstance(r.get("package"), str):
            continue
        try:
            engaged = float(r.get("engaged") or 0) / 1000 or None
        except (TypeError, ValueError):
            engaged = None
        rows.append({"package": r["package"][:200], "title": r["title"][:200],
                     "episode_title": (r.get("episode_title") or None) and str(r["episode_title"])[:200],
                     "season": str(r.get("season") or "")[:6] or None, "episode": str(r.get("episode") or "")[:6] or None,
                     "poster": None, "engaged": engaged})
    seen_playing["_wn_rows"] = rows
    seen_playing["_wn_at"] = time.time()
    await untitled_resolve()
    return ok(rows=len(rows))


async def h_watch_next_get(request):
    """What the home last sent, and how the matcher sees it, for finding out why an app's play never
    gets named (couch-tv#23). Read only."""
    u = seen_playing.get("_untitled")
    rows = _wn_rows()
    at = seen_playing.get("_wn_at")
    return ok(received_s_ago=round(time.time() - at) if at else None,
              untitled=None if not u else {"package": u["pkg"], "qualified": u["qualified"], "done": u["done"],
                                           "named_by": u.get("named_by"),
                                           "started_s_ago": round(time.time() - u["since"])},
              report=wn_report(rows, u, time.time()),
              rows=rows)


async def log_seen(title, subtitle, app, now=None, who=None, method="seen", poster=None,
                   channel=None, duration_ms=None):
    """Log a show seen playing, with the season and episode media_read worked out (`now`, a copy of
    media_now), on this TV for the person on the couch here (or `who`, the person picked when it
    played). Only a show of the same name gets the finder's title and picture; a near miss keeps the
    app's own title and no picture. Music and streams are never logged (NOT_KEPT); a YouTube video
    is written as a video line, by its own name with no show finder (see NOT_KEPT), with the channel
    (`channel`, the session's own subtitle) and the session's length (`duration_ms`, None for a live
    stream) that open_video needs to find the exact video. A session with a channel and no length
    is a live stream, and its line says so ("live": true) for the card. The lookup is warmed in a
    task of its own (_video_lookup) so the card's open finds it remembered; the watch loop never
    waits on it. With neither channel nor length there is nothing to be sure by, so no lookup: the
    card searches."""
    if app.get("id") == "youtube":
        if method != "seen":
            return
        store.add_history({"title": title, "year": None, "type": "video", "poster": None, "backdrop": None,
                           "service": "youtube", "who": who if who is not None else cur_who(),
                           "tv": _current.get(), "season": None, "episode": None, "episode_title": None,
                           "channel": channel or None, "duration_ms": duration_ms or None,
                           **({"live": True} if channel and not duration_ms else {}),
                           "when": now_iso(), "method": method})
        log.info("logged video %s on %s (%s)", title, app["name"], method)
        if channel or duration_ms:
            _video_lookup(title, channel or None, duration_ms or None)
        return
    if app.get("id") in NOT_KEPT:
        return
    now = now or {}
    fallback_poster = poster
    poster = backdrop = year = kind = None
    show = title
    try:
        names = [title] + ([subtitle] if subtitle else [])
        named = lambda b: b and any(finder.same_title(b["title"], n) for n in names)
        best, _ = await finder.find(title)
        if subtitle and not (app.get("id") in YEAR_SUBTITLE_APPS and str(subtitle).strip().isdigit()) and not named(best):
            alt, _ = await finder.find(subtitle)
            if named(alt):
                best = alt
        if named(best):
            show, poster, backdrop, year, kind = (best["title"], best["poster"], best["backdrop"],
                                                  best["year"], best["type"])
    except Exception:
        pass
    store.add_history({"title": show, "year": year, "type": kind, "poster": poster or fallback_poster,
                       "backdrop": backdrop, "service": app["id"] or app["package"],
                       "who": who if who is not None else cur_who(), "tv": _current.get(),
                       "season": now.get("season"), "episode": now.get("episode"),
                       "episode_title": now.get("episode_title") or subtitle,
                       "when": now_iso(), "method": method})
    log.info("logged %s on %s (%s)", show, app["name"], method)


# ---------- picture mode: a switch between the TV's two modes in picture.modes ----------
def _picture_ids():
    return list((tv.picture_cfg.get("values") or {}).keys())[:2]


def _other_mode(cur):
    ids = _picture_ids()
    if len(ids) < 2:
        raise ApiError(409, "picture.modes needs two mode names in config.json", key="err_picture_modes_config")
    return ids[1] if cur == ids[0] else ids[0]

async def read_picture():
    """The TV's picture mode (one of the two mode ids, or "other"), or None when it cannot be read.
    Only for TVs with a "picture" entry in config.json."""
    if not tv.picture_cfg or not (tv.paired and tv.connected and await tv.adb_ready()):
        return None
    if tv.picture_cfg.get("method") == "panel":
        # Reading means opening the panel on screen, so between switches report what we last saw.
        return picture_state.get("mode")
    raw = (await tv.adb("shell", "settings", "get", "global", "picture_mode", timeout=8)).strip()
    values = tv.picture_cfg.get("values") or {}
    mode = next((name for name, v in values.items() if str(v) == raw), "other")
    old = picture_state.get("mode")
    picture_state.update({"mode": mode, "raw": raw, "read_at": time.time()})
    if old != mode:
        push_now()
    return mode


async def h_picture_get(request):
    if not tv.picture_cfg:
        return ok(mode=None, supported=False, can_set=False)
    mode = await read_picture()
    return ok(mode=mode, raw=picture_state.get("raw"), supported=True,
              can_set=bool(tv.picture_cfg.get("can_set")), modes=config.picture_modes(tv.picture_cfg))


async def h_picture_set(request):
    data = await body(request)
    want = data.get("mode")
    if not tv.picture_cfg:
        raise ApiError(
            409,
            f"picture mode is not supported on the {tv.name.lower()} TV",
            key="err_picture_mode_unsupported",
            vars={"tv": tv.name.lower()},
        )
    if want not in (*_picture_ids(), "toggle"):
        raise ApiError(
            400,
            "mode must be " + ", ".join(_picture_ids()) + " or toggle",
            key="err_picture_mode_invalid",
            vars={"choices": ", ".join(_picture_ids())},
        )
    if not tv.picture_cfg.get("can_set"):
        raise ApiError(409, "picture mode switching is not set up on this TV yet", key="err_picture_mode_not_setup")
    tv.require()
    if tv.picture_cfg.get("method") == "panel":
        mode = await set_picture_panel(want)
        record_action(request, "picture", {"mode": mode}, True)
        return ok(mode=mode, can_set=True)
    cur = await read_picture()
    if want == "toggle":
        want = _other_mode(cur)
    if cur != want:
        await set_picture(want)
        for _ in range(12):
            await asyncio.sleep(0.25)
            if await read_picture() == want:
                break
    record_action(request, "picture", {"mode": want}, True)
    return ok(mode=picture_state.get("mode"), can_set=True)


async def h_bluetooth_audio_get(request):
    supported = hasattr(tv, "open_bluetooth_settings") and bool(await tv.adb_ready())
    return ok(supported=supported)


async def h_bluetooth_audio_set(request):
    tv.require()
    if not hasattr(tv, "open_bluetooth_settings"):
        raise ApiError(
            409,
            f"Bluetooth screen is not supported on this {tv.name} TV",
            key="err_bluetooth_unsupported",
            vars={"tv": tv.name},
        )
    try:
        await tv.open_bluetooth_settings()
        record_action(request, "bluetooth_audio", {"action": "open_settings"}, True)
        return ok()
    except TVUnavailable as e:
        raise ApiError(503, str(e), key=getattr(e, "key", None), vars=getattr(e, "vars", None))
    except Exception as e:
        raise ApiError(
            500,
            f"could not open Bluetooth settings: {e}",
            key="err_bluetooth_open_failed",
            vars={"error": str(e)},
        )


async def set_picture(mode):
    """Filled in once the switch method is tested on the TV (see API.md, picture mode)."""
    raise ApiError(409, "picture mode switching is not set up on this TV yet", key="err_picture_mode_not_setup")


# Some TVs only change picture mode inside its own settings app, so we open its
# Picture Mode panel, read the ticked row, move to the wanted row and press OK.
PANEL_DUMP = "uiautomator dump /sdcard/couch-ui.xml >/dev/null && cat /sdcard/couch-ui.xml"


def _panel_rows(xml):
    """Rows of the panel in screen order: title, ticked, focused, enabled."""
    def attr(n, name):
        m = _re.search(f' {name}="([^"]*)"', n)
        return m.group(1) if m else ""
    rows = []
    for n in _re.findall(r"<node [^>]*>", xml):
        cls = attr(n, "class")
        if cls.endswith("LinearLayout") and attr(n, "focusable") == "true":
            rows.append({"title": None, "checked": False, "focused": attr(n, "focused") == "true",
                         "enabled": attr(n, "enabled") == "true"})
        elif rows and cls.endswith("TextView") and rows[-1]["title"] is None:
            rows[-1]["title"] = attr(n, "text")
        elif rows and cls.endswith("RadioButton"):
            rows[-1]["checked"] = attr(n, "checked") == "true"
    return [r for r in rows if r["title"]]


picture_panel_lock = asyncio.Lock()


async def set_picture_panel(want):
    # One switch at a time: two presses driving the same panel mix up the cursor moves, and a
    # queued second press would only switch it back. So a press during a switch is turned away.
    if picture_panel_lock.locked():
        raise ApiError(409, "Still switching the picture, one moment.", key="err_picture_still_switching")
    async with picture_panel_lock:
        return await _set_picture_panel(want)


async def _set_picture_panel(want):
    titles = tv.picture_cfg.get("values") or {}   # {"calibrated": "Calibrated", "dynamic": "Dynamic"}
    names = {t.lower(): name for name, t in titles.items()}
    # One round trip: open the panel, let it draw, read it (the read alone is about 3.5 s).
    rows = _panel_rows(await tv.adb(
        "shell", "am start -a android.settings.PICTURE_MODE_SETTINGS >/dev/null && sleep 1 && "
        + PANEL_DUMP, timeout=15))
    ticked = next((r["title"] for r in rows if r["checked"]), None)
    cur = names.get((ticked or "").lower(), "other")
    if want == "toggle":
        want = _other_mode(cur)
    if cur == want:
        await tv.adb("shell", "input keyevent KEYCODE_BACK", timeout=5)
        picture_state.update({"mode": cur, "raw": ticked, "read_at": time.time()})
        push_now()
        return cur
    usable = [r for r in rows if r["enabled"]]   # the cursor skips greyed rows (Game)
    at = next((i for i, r in enumerate(usable) if r["focused"]), None)
    to = next((i for i, r in enumerate(usable) if r["title"].lower() == titles[want].lower()), None)
    if at is None or to is None:
        await tv.adb("shell", "input keyevent KEYCODE_BACK", timeout=5)
        raise ApiError(
            502,
            f"could not find {titles[want]} in the TV's Picture Mode panel",
            key="err_picture_panel_item_not_found",
            vars={"title": titles[want]},
        )
    log.info("picture panel: ticked %s, want %s, cursor row %s -> %s, rows %s", ticked, want, at, to,
             [r["title"] for r in usable])
    key = "KEYCODE_DPAD_DOWN" if to > at else "KEYCODE_DPAD_UP"
    # One `input` call for the moves and OK: each call costs about 1.5 s on this TV. A second
    # read to check the cursor cost 4 s more and never caught a miss in testing, so it went.
    await tv.adb("shell", "input keyevent " + " ".join([key] * abs(to - at) + ["KEYCODE_DPAD_CENTER"]),
                 timeout=8)
    await asyncio.sleep(0.8)
    front = await tv.adb("shell", "dumpsys activity activities | grep -m1 mResumedActivity", timeout=8)
    if "PictureModeActivity" in front:   # the panel usually closes itself after OK
        await tv.adb("shell", "input keyevent KEYCODE_BACK", timeout=5)
    picture_state.update({"mode": want, "raw": titles[want], "read_at": time.time()})
    push_now()
    return want


# ---------- imported history and taste ----------
_import_lock = asyncio.Lock()


async def run_import():
    """Import whatever is in data/inbox/, then rebuild the taste profile and picks."""
    async with _import_lock:
        report = await asyncio.get_running_loop().run_in_executor(None, history_import.run)
        new = sum(r.get("new") or 0 for r in report)
        if new:
            log.info("imported %s new history items", new)
        if new or not os.path.exists(taste.TASTE):
            await taste.build()
            lang = home_settings().get("settings", {}).get("lang")
            for who in (None, *config.PEOPLE_IDS):
                asyncio.ensure_future(claude.refresh_recs(who, force=True, lang=lang))
        return report


async def history_loop():
    """Hourly: pick up files dropped in data/inbox/. Daily: rebuild the taste profile (new plays
    on the TVs, and "watching now" turning into "dropped")."""
    await asyncio.sleep(30)
    last_build = 0.0
    while True:
        try:
            done = os.path.join(history_import.INBOX, "done")
            waiting = [f for root, _, fs in os.walk(history_import.INBOX)
                       if not root.startswith(done) for f in fs if not f.startswith(".")]
            if waiting:
                await run_import()
            if time.time() - last_build > 24 * 3600:
                await taste.build()
                last_build = time.time()
        except Exception as e:
            log.warning("history import/taste failed: %s: %s", type(e).__name__, e)
        await asyncio.sleep(3600)


async def h_import(request):
    report = await run_import()
    return ok(report=report, imported_total=len(store.imported()))


async def h_taste(request):
    who = store.norm_who(request.query.get("who"))
    data = taste.load()
    if request.query.get("rebuild") or not data:
        data = await taste.build()
    person = who if who in config.PEOPLE_IDS else "everyone"
    return ok(built=data.get("built"), sources=data.get("sources"), who=person,
              profile=(data.get("people") or {}).get(person), summary=taste.summary(who))


# ---------- keep the stock home screen off ----------


# Never switched off by the guard, even when an old keep-disabled file lists them: couch-tv 0.10 and
# older wrote the TV's own homes and the setup wizard there, and with them off some Google TVs loop
# at power on (docs/TROUBLESHOOTING.md, "If your TV loops after a restart").
NEVER_DISABLE = {"com.google.android.apps.tv.launcherx", "com.google.android.tvlauncher",
                 "com.google.android.tungsten.setupwraith"}


stock_home_done = set()


def _keep_disabled_lists(listed, tv_id=""):
    """Split a keep-disabled file into (to switch off, to switch back on). Every name goes to the
    TV's shell, so anything check_package refuses is logged and skipped (#177)."""
    packages, to_enable = [], []
    for p in listed if isinstance(listed, list) else []:
        try:
            p = check_package(p)
        except UnsafeInput as e:
            log.warning("%s: ignoring unsafe package in keep-disabled: %s", tv_id, e)
            continue
        # NEVER_DISABLE ones are only switched back on, and only when couch-tv's own file lists them
        (to_enable if p in NEVER_DISABLE else packages).append(p)
    return packages, to_enable


async def keep_disabled_loop():
    """Daily, per TV: re-disable packages listed in that TV's keep-disabled file (the living
    room's is data/keep-disabled.json, written by apply.sh: ambient mode and any ad tracker). A
    Google TV update can switch them back on. If the TV is off, try again hourly. The TV's own home
    screens and setup wizard are never switched off (NEVER_DISABLE)."""
    await asyncio.sleep(60)
    while True:
        done = False
        path = os.path.join(HERE, tv.keep_disabled_file or "")
        try:
            with open(path) as f:
                listed = json.load(f)
            packages, to_enable = _keep_disabled_lists(listed, tv.id)
        except (FileNotFoundError, IsADirectoryError, json.JSONDecodeError, TypeError):
            packages, to_enable = [], []
        if not packages and not to_enable:
            done = True
        elif tv.paired and await tv.adb_ready():
            try:
                disabled = await tv.adb("shell", "pm", "list", "packages", "-d")
                # One time, per TV: couch-tv 0.10 and older switched the TV's own homes and setup
                # wizard off (that is the boot loop). Switch back on any that are installed and off.
                if tv.id not in stock_home_done:
                    for pkg in to_enable:
                        if f"package:{pkg}" in disabled.split():
                            await tv.adb("shell", "pm", "enable", pkg)
                            log.warning("%s: switched %s back on (couch-tv 0.10 and older had switched it off)", tv.id, pkg)
                    stock_home_done.add(tv.id)
                for pkg in packages:
                    if f"package:{pkg}" not in disabled.split():
                        await tv.adb("shell", "pm", "disable-user", "--user", "0", pkg)
                        log.warning("%s: re-disabled %s (it had been switched back on)", tv.id, pkg)
                done = True
            except Exception as e:
                log.warning("%s: keep-disabled check failed: %s", tv.id, e)
        await asyncio.sleep(24 * 3600 if done else 3600)


def _maybe_refresh_installed():
    if tv.adb_ok and not installed["checked"]:
        asyncio.ensure_future(installed_packages(wait=False))


# ---------- close apps when the TV turns off ----------
# Some apps refresh their sign-in the moment the TV wakes, before its Wi-Fi is back, and sign out
# when that fails (Disney+ 26.20, November 2026: the network returned 1 s after it gave up). Apps
# listed in "close_on_off" for a TV in config.json are force-stopped when that TV turns off, so
# the next time they open they start fresh, with the network already up.
_last_on = {}


def _close_on_off():
    t = TVS[_current.get()]
    on, was = t.is_on, _last_on.get(t.id)
    if on is not None:
        _last_on[t.id] = on
    if was is True and on is False and t.kind == "android":
        cfg = next((c for c in config.TVS if c["id"] == t.id), {})
        packages = [p for p in cfg.get("close_on_off") or [] if isinstance(p, str) and p]
        if packages:
            asyncio.ensure_future(_force_stop(t, packages))


async def _force_stop(t, packages):
    try:
        if not (t.paired and await t.adb_ready()):
            log.info("%s: turned off, could not reach ADB to close %s", t.id, ", ".join(str(p) for p in packages))
            return
        closed = []
        for pkg in packages:
            try:
                safe_pkg = check_package(pkg)
            except UnsafeInput as e:
                log.warning("%s: skipping unsafe package in close_on_off: %s", t.id, e)
                continue
            await t.adb("shell", "am", "force-stop", safe_pkg)
            closed.append(safe_pkg)
        if closed:
            log.info("%s: turned off, closed %s", t.id, ", ".join(closed))
    except Exception as e:
        log.warning("%s: closing apps on turn off failed: %s", t.id, e)


async def h_tvs(request):
    out = []
    for tv_id, t in TVS.items():
        on = t.is_on
        row = {"id": tv_id, "name": t.name, "kind": t.kind, "paired": t.paired, "picture": bool(t.picture_cfg),
               "connected": t.connected, "adb": t.adb_ok, "power": "unknown" if on is None else ("on" if on else "off")}
        if t.kind == "samsung":
            row |= {"art_mode": t.art_mode, "hook": [f"{w} {what}" for w, what in t.hook_log]}
        elif t.kind == "lg":
            row |= {"devmode": t.devmode_status(), "hook": [f"{w} {what}" for w, what in t.hook_log]}
        elif t.kind == "roku":
            row |= {"ecp": t.ecp_status(), "hook": [f"{w} {what}" for w, what in t.hook_log]}
        elif t.kind == "vidaa":
            row |= {"vidaa": t.vidaa_status(), "hook": [f"{w} {what}" for w, what in t.hook_log]}
        elif t.kind == "philips":
            row |= {"philips": t.philips_status(), "hook": [f"{w} {what}" for w, what in t.hook_log]}
        elif t.kind == "vega":
            row |= {"vega": t.vega_status(), "hook": [f"{w} {what}" for w, what in t.hook_log]}
        elif t.kind == "vizio":
            row |= {"vizio": t.vizio_status()}
        elif t.kind == "panasonic":
            row |= {"panasonic": t.panasonic_status(), "hook": [f"{w} {what}" for w, what in t.hook_log]}
        elif t.kind == "tivo":
            row |= {"tivo": t.tivo_status(), "hook": [f"{w} {what}" for w, what in t.hook_log]}
        elif t.kind == "appletv":
            row |= {"appletv": t.status(), "hook": [f"{w} {what}" for w, what in t.hook_log]}
        out.append(row)
    return ok(default=DEFAULT_TV, tvs=out)


# ---------- move what is playing to another TV (#268) ----------
# One action: read what plays and who is watching on TV A, pause A, set the same person on TV B,
# wake B, open the same title there from a fresh start, pass "Who's watching?" as that person and
# play. Apps mostly resume by themselves; only when B is not near A's spot is A's spot used, as a
# backup. Android and Google TV only (docs/MOVE.md lists the limits).
_move_lock = asyncio.Lock()
MOVE_SETTLE_S = 4   # after waking TV B, before a link is opened on it
MOVE_OPENED_S = 3 * 3600   # how long a show the bridge opened itself stands in for a title the app does not give


@contextlib.contextmanager
def on_tv(tv_id):
    """Inside the block, `tv`, `media_now`, `cur_who()` and the rest mean this TV."""
    token = _current.set(tv_id)
    try:
        yield
    finally:
        _current.reset(token)


def move_target(src, wanted=None):
    """The TV to move to: the one asked for, or the only other Android or Google TV."""
    if wanted is not None:
        if not isinstance(wanted, str) or wanted not in TVS:
            said = str(wanted)[:80]
            raise ApiError(400, f"unknown tv: {said} (try {', '.join(TVS)})", key="err_unknown_tv",
                           vars={"tv": said, "choices": ", ".join(TVS)})
        if wanted == src:
            raise ApiError(400, "pick another TV to move to", key="err_move_same_tv")
        return wanted
    others = [i for i, t in TVS.items() if i != src and t.kind == "android" and t.paired]
    if len(others) != 1:
        raise ApiError(400, 'say which TV to move to ("to")', key="err_move_which_tv")
    return others[0]


async def _tv_in_use():
    """Is someone watching this TV: it is on, and the app in front says it is playing (or
    buffering, or winding: a moment of BUFFERING in the same app is still someone watching)."""
    if not (tv.connected and tv.is_on and await tv.adb_ready()):
        return False
    try:
        out = await tv.adb("shell", "dumpsys media_session", timeout=8)
        front = await tv.front_package()
    except Exception:
        return False   # it could not say: treat it as free
    return any(s.get("package") == front and STATES.get(s.get("state")) in ("playing", "buffering")
               for s in _sessions(out))


def move_asked(now, pkg):
    """The title the bridge itself opened in this app, when the app now names another one. None when
    the app gives no title of its own, or the same one, or the bridge opened nothing in this app in
    the last three hours (the rule the move already uses for an app that gives no title).

    Disney+, asked for the show "Bluey", plays the series "Bluey Fancy Restaurant"; asked for the
    film "Moana", it plays "Moana Sing-Along" (seen on a Sony Google TV and a Google TV Streamer).
    The show finder knows neither of those names, so the move could only open the app's search. Call
    this on TV A."""
    item = playing["item"]
    if not (now.get("title") and now.get("title_from") == "app" and item and item.get("title")
            and item.get("package") == pkg and item.get("ts", 0) > time.time() - MOVE_OPENED_S):
        return None
    if finder.same_title(item["title"], now["title"]) or move.same_name(item["title"], now["title"]):
        return None
    return item["title"]


async def move_open(app, now, session, who, again=False, asked=None):
    """On TV B: open what `now` says was playing on TV A, in the same app. Uses `play` (the show
    finder, the app's own link, the profile screen and the Play button) for every app it knows, and
    a video link for YouTube. Returns `play`'s answer; "video" is the YouTube id when one was found.
    `again`: a second go at an app that is already open (YouTube is not started afresh then; the
    others follow their own "cold" rule in apps.py, as any `play` does).
    `asked`: the title the bridge itself opened on TV A when the app then named another one
    (move_asked). It is opened only when the show finder does not know the app's own name."""
    title = now["title"]
    if app["id"] == "youtube":
        video = await move.youtube_video_id(title, (session or {}).get("subtitle"), (session or {}).get("duration"))
        if video:
            link = move.youtube_link(video)   # no time in the link: YouTube resumes from its own history
            pkg = pkg_of(app)
            await tv.start_intent(link, pkg, cold=not again)
            await tv.wait_for_app({pkg}, timeout=10)
            started, _ = await get_it_playing(app, link, who or cur_who())
            return {"method": "deeplink", "started": started, "video": video}
    else:
        # exact: only a show of exactly this name. A near name is another show ("Bluey Fancy
        # Restaurant" is a series of its own, not the "Fancy Restaurant" episode of "Bluey").
        # A name with no Latin letter or digit: finder.same_title reads it as empty and turns it
        # down even when the finder has that very title, so play compares those with the move's
        # own check. The check runs inside play, on the very result it opens: a lookup made here
        # first could differ from the one play makes.
        same = None if finder._norm(title) else move.same_name
        try:
            return await play(title, now.get("season"), now.get("episode"), app["id"], who,
                              resume=not now.get("season"), exact=True, same=same)
        except ApiError as e:
            if e.status != 404:
                raise
        if asked:
            # The finder does not know the name the app gives (Disney+ plays the series "Bluey Fancy
            # Restaurant" when asked for "Bluey", and the finder has no such series). The link the
            # bridge opened on TV A got it there, so the same link is the way to it on TV B. The
            # caller still compares what the two TVs say they play, and pauses TV B if they differ.
            log.info("move: the show finder does not know %s; opening %s, which got it playing on the first TV",
                     title, asked)
            try:
                # the episode TV A is on now (it may have played on past the one the bridge opened)
                return await play(asked, now.get("season"), now.get("episode"), app["id"], who,
                                  resume=not now.get("season"), exact=True,
                                  same=None if finder._norm(asked) else move.same_name) | {"asked": asked}
            except ApiError as e:
                if e.status != 404:
                    raise
    # The show finder (or YouTube's search) does not know this title: open the app on its search.
    method, _ = await search_in_app(apps.BY_ID[app["id"]], now["title"])
    return {"method": method, "started": False}


async def move_sibling_title(app, pkg, title, wrong):
    """TV B came up on another title (`wrong`) than TV A's (`title`). In the apps of
    move.SIBLING_TITLE_APPS the right one may be a tile on that other title's own page: open the
    page, press the one tile that is exactly `title`, then the page's Play button.
    Returns None when Play was not pressed. When it was: (playing, since), whether the app says it
    is playing yet and the moment (time.monotonic) TV B was first read as playing after the press,
    None when it has not been yet. The caller reads what TV B says it plays either way.
    Every step that cannot be sure stops: the show finder does not have exactly this title, the page
    is not the one for `wrong`, no tile or two tiles carry the title, the next page does not name
    `title`, or a button to pay or sign in is on screen. Only labels the screen reader gives are
    pressed, never a blind OK."""
    if app["id"] not in move.SIBLING_TITLE_APPS:
        return None
    pressed, seen = False, {}

    async def screen(named):
        # A title page takes a moment to draw (longer on a slow TV): look again once if the title
        # that should be on it is not there yet.
        items = []
        for wait in (3, 2):
            await asyncio.sleep(wait)
            items = await agentic.ui_items()
            if move.page_names(items, named):
                break
        return items
    try:
        best, _ = await finder.find(title)
        # only the very title, as `play` asked for it: the finder's best guess is another show
        if not best or not (finder.same_title(best["title"], title) or move.same_name(best["title"], title)):
            return None
        page = next((p.get("web") for p in best.get("providers") or [] if p["service"] == app["id"]), None)
        if not move.page_host_ok(app["id"], page):
            return None
        await tv.start_intent(page, pkg, cold=False)
        if not await tv.wait_for_app({pkg}, timeout=8):
            return None
        items = await screen(wrong)
        if not move.page_names(items, wrong):
            log.info("move: the page %s opened in %s is not the one for %s", title, app["name"], wrong)
            return None
        if agentic.stop_labels(items) or move.page_stops(items):
            log.info("move: a button to pay or sign in is on the page of %s in %s: nothing pressed", wrong, app["name"])
            return None
        tile = move.sibling_item(items, title)
        if not tile:
            log.info("move: no one tile for %s on the page of %s in %s", title, wrong, app["name"])
            return None
        # the screen reader reads whatever is in front: press only while that is still this app
        if await tv.front_package() != pkg:
            return None
        await tv.adb("shell", f"input tap {int(tile['x'])} {int(tile['y'])}", timeout=8)
        items = await screen(title)
        button = move.page_play_button(items, agentic._button)
        if (not button or not move.page_names(items, title) or agentic.stop_labels(items)
                or move.page_stops(items) or await tv.front_package() != pkg):
            log.info("move: the tile for %s in %s did not lead to a page that can play it", title, app["name"])
            return None
        pressed = True
        await tv.adb("shell", f"input tap {int(button['x'])} {int(button['y'])}", timeout=8)
        log.info("move: found %s on the page of %s in %s and pressed %s", title, wrong, app["name"], button["label"])
        playing = await wait_until_playing(pkg, timeout=15, seen=seen)
        return playing, seen.get("at")
    except Exception as e:   # the finder, the screen reader or ADB did not answer
        log.info("move: could not look for %s on the page of %s: %s", title, wrong, e)
        return (False, seen.get("at")) if pressed else None


async def _move_state(pkg):
    """The app's playback state on this TV ("PLAYING", "PAUSED", ...), its active session first. None
    when it has no session. "UNKNOWN" when the TV did not answer: that is not a pause, and not a
    screen to press OK on."""
    try:
        out = await tv.adb("shell", "dumpsys media_session", timeout=8)
    except Exception:
        return "UNKNOWN"
    mine = [s for s in _sessions(out) if s.get("package") == pkg and s.get("state")]
    mine.sort(key=lambda s: not s.get("active"))
    return mine[0]["state"] if mine else None


async def move_pause(pkg):
    """Pause the app on this TV and see that it took. True when it no longer says it is playing.
    Seen on a Sony Google TV: Netflix, started a moment before, played on through the pause key,
    twice, while the other TV started. A media key goes to whichever app Android thinks owns the
    media keys, so the key is tried twice (pause is not a toggle, so that is safe) and then the sync
    helper, when this TV has it, is asked to pause this app itself. False means it is still playing:
    the caller says so instead of pretending."""
    for way in ("key", "key", "helper", "key"):
        if way == "key":
            await tv.key("pause")
        elif move.SYNC_HELPER in (await installed_packages(wait=False) or ()):
            try:
                await tv.adb("shell", move.pause_command(pkg), timeout=8)
            except Exception as e:
                log.info("move: pause through the sync helper failed: %s", e)
        else:
            continue
        await asyncio.sleep(1)
        if await _move_state(pkg) not in ("PLAYING", "UNKNOWN"):
            return True
    log.warning("move: %s would not pause on %s", pkg, tv.name)
    return False


async def move_wait_playing(pkg, timeout=8):
    """True once the app says PLAYING on two readings in a row. wait_until_playing wants the reported
    position to move, and YouTube reports it once and leaves it (seen on a Google TV Streamer:
    position=356 for as long as the video played), so a playing YouTube never passed."""
    end = time.monotonic() + timeout
    seen = 0
    while time.monotonic() < end:
        await asyncio.sleep(1.5)
        seen = seen + 1 if await _move_state(pkg) == "PLAYING" else 0
        if seen >= 2:
            return True
    return False


async def move_nudge(app, tries=3):
    """On TV B, when the show is open but not playing and the screen cannot be read. Netflix draws
    its own "Who's watching?" on some TVs (seen on a Google TV Streamer): the screen reader gets
    nothing back, so no profile can be picked by name. Press OK, which takes the profile the app has
    in focus (the one last used on that TV), watch, and press again: a press before the screen is up
    is lost. Never OK while the app says it is playing (OK would pause it); a show a press paused
    gets Play instead. A screen that can be read is left alone: get_it_playing has already decided.
    Only in apps where a blind OK cannot buy anything (move.BLIND_OK_APPS)."""
    pkg = pkg_of(app)
    if app["id"] not in move.BLIND_OK_APPS:
        return False
    try:
        # Prime Video's profile screen comes back as one item with no words on it: not readable either
        if any((i.get("label") or "").strip() for i in await agentic.ui_items()):
            return False
    except Exception:
        pass   # could not read it at all: the same case
    for _ in range(tries):
        # Only ever press into the app that is being moved: if the home screen or another app has
        # come to the front, or the TV does not answer, stop.
        try:
            front = await tv.front_package()
        except Exception:
            front = None
        if front != pkg:
            log.info("move: %s is not in front, no blind OK", app["name"])
            return False
        state = await _move_state(pkg)
        if state == "PAUSED":
            await tv.key("play")
        elif state not in ("PLAYING", "BUFFERING", "UNKNOWN"):
            await tv.key("ok")
            log.info("move: pressed OK on a screen that cannot be read")
        if await move_wait_playing(pkg, timeout=12):
            return True
    return False


async def _who_screen_up():
    """Is a "Who's watching?" screen the bridge can read on this TV now?"""
    try:
        return any(WHO_SCREEN.search(i["label"]) for i in await agentic.ui_items())
    except Exception:
        return False


async def move_seek(pkg, position_ms, video=None):
    """The backup, on TV B: put playback at TV A's spot. YouTube: the same link with a time. Any other
    app: the sync helper (docs/SYNC.md), when it is installed on this TV. Returns "link", "helper" or
    None when there is no way to seek here."""
    if video:
        await tv.start_intent(move.youtube_link(video, position_ms // 1000), pkg, cold=False)
        return "link"
    if move.SYNC_HELPER in (await installed_packages() or ()):
        try:
            if not move.can_seek(await tv.adb("shell", move.can_seek_command(pkg), timeout=8)):
                log.info("move: %s does not take a seek from outside", pkg)
                return None
            out = await tv.adb("shell", move.seek_command(pkg, position_ms), timeout=8)
        except Exception as e:
            log.info("move: seek through the sync helper failed: %s", e)
            return None
        if move.seek_ok(out):
            return "helper"
    return None


async def move_playing(src, dst, power_off=False, force=False, request=None, pin=None):
    """Move what is playing on TV `src` to TV `dst`. `power_off` turns `src` off once `dst` plays
    (off unless asked). `force` goes ahead when `dst` is playing something itself."""
    for i in (src, dst):
        if TVS[i].kind != "android":
            raise ApiError(400, f"moving a show needs an Android or Google TV at both ends ({TVS[i].name} is not)",
                           key="err_move_not_supported", vars={"tv": TVS[i].name})

    # 1. TV A: what is playing, where it is up to, and who is watching
    with on_tv(src):
        tv.require()
        if not await tv.adb_ready():
            raise TVUnavailable("ADB is not on", key="err_adb_not_on")
        pkg = await tv.front_package()
        app = apps.describe_package(pkg)
        session = await media_read(pkg, app) if app and app["id"] not in NOT_VIEWING else None
        now = dict(media_now) if session else {}
        for _ in range(3):
            # YouTube plays for some seconds before it says what the video is (measured on a Sony
            # Google TV: 5 to 6 s after it reports PLAYING). Look again before saying it gives none.
            if not session or now.get("title") or now.get("state") not in ("playing", "buffering"):
                break
            await asyncio.sleep(2)
            session = await media_read(pkg, app)
            now = dict(media_now) if session else {}
        if now.get("title_from") == "bridge":
            # The app gave no title (Netflix on some TVs) and media_read filled one in. Only what the
            # bridge itself opened in this app in the last three hours, with the app in front ever
            # since, is taken to be it. Its other source, the last thing watched in the app in the past
            # six hours, is a guess: a show started with the TV's own remote would be moved as some
            # other show. (Someone who picks another show inside the app with the TV's remote after
            # the bridge opened one still gets the first one moved: the bridge cannot see that.)
            item = playing["item"]
            if not (item and item.get("package") == pkg and item.get("ts", 0) > time.time() - MOVE_OPENED_S):
                now["title"] = None
        asked = move_asked(now, pkg)
        who = cur_who()
        from_name = tv.name
    if app and app["id"] is None:
        # Not in the bridge's app list (apps.py): it has no way to open a title in it on the other TV.
        raise ApiError(409, f"couch-tv does not know the app {app['name']}, so it cannot move it",
                       key="err_move_app_not_known", vars={"app": app["name"]})
    if now.get("state") not in ("playing", "paused", "buffering"):
        raise ApiError(409, f"nothing is playing on {from_name}", key="err_move_nothing_playing",
                       vars={"tv": from_name})
    if not now.get("title"):
        raise ApiError(409, f"{app['name']} does not say what is playing, so it cannot be moved",
                       key="err_move_no_title", vars={"app": app["name"]})
    pkg = check_package(pkg)
    known = apps.BY_ID[app["id"]]   # the app as apps.py knows it: TV B may have another build of it
    title, spot = now["title"], now.get("position_ms")

    # 2. TV B: never take a TV from someone who is watching it, or out of kids mode without the PIN
    with on_tv(dst):
        to_name = tv.name
        if not tv.paired:
            tv.require()
        was = cur_who()
        if who and was != who and kids.is_kid(was):
            check_kids_pin(request, was, pin)
        if not force and await _tv_in_use():
            raise ApiError(409, f"{to_name} is playing something", key="err_move_tv_in_use", vars={"tv": to_name})
        on_b = await installed_packages()
        pkg_b = check_package(pkg_of(known))   # it goes to TV B's shell below
        if on_b is not None and pkg_b not in on_b:
            raise ApiError(409, f"{app['name']} is not installed on {to_name}", key="err_move_not_installed",
                           vars={"app": app["name"], "tv": to_name})

    # 3. pause A
    paused_here = now["state"] != "paused"
    source_paused = True
    if paused_here:
        with on_tv(src):
            source_paused = await move_pause(pkg)

    opened, started, at, seek, wrong_title = {}, False, None, None, None
    who_set = False
    try:
        with on_tv(dst):
            # 4. wake B
            if not (tv.connected and tv.is_on):
                waking["on"] = True
                push_now()
                try:
                    await power_on()
                finally:
                    waking["on"] = False
                    push_now()
                # A TV that has just woken brings its home screen to the front a moment later, on
                # top of a link opened straight away (seen on a Google TV Streamer: the app opened
                # behind the home, and the show never came up). Let the home settle first.
                await asyncio.sleep(MOVE_SETTLE_S)
            if not await tv.adb_ready():
                raise TVUnavailable("ADB is not on", key="err_adb_not_on")
            # 5. the same person on B, before the show is opened: the profile screen is passed as them
            if who and who != was:
                store.save_who(who, dst)
                who_set = True
                push_now()
            _reset_paused_idle()
            # 6. the same title from a fresh start (an app left running may ignore the link, or ask
            # "Who's watching?" and then drop the show), the person's profile, and play
            await tv.adb("shell", "am", "force-stop", pkg_b)
            opened_at = time.monotonic()
            opened = await move_open(known, now, session, who, asked=asked)
            started = bool(opened.get("started"))
            if not started and opened.get("method") == "deeplink":
                # A fresh start is slow (YouTube began a few seconds after `play` stopped waiting, on
                # a real TV): give it a little longer before deciding the screen needs a press.
                started = await move_wait_playing(pkg_b, timeout=8) or await move_nudge(known)
                if not started and await _who_screen_up():
                    # The profile screen came up after `play` had looked and given up (Disney+ from
                    # a fresh start on a Google TV Streamer). Open it once more: the profile is
                    # picked this time, and the link is opened again behind it.
                    opened = await move_open(known, now, session, who, again=True, asked=asked)
                    started = bool(opened.get("started")) or await move_wait_playing(pkg_b, timeout=8)
            if paused_here:
                # Netflix starts playback over about ten seconds after it first plays (measured on a
                # Sony Google TV), so a pause before that comes undone. Look once more now, and again
                # at the end, so the two TVs do not play on side by side.
                with on_tv(src):
                    if await _move_state(pkg) in ("PLAYING", "UNKNOWN"):
                        source_paused = await move_pause(pkg)
                    else:
                        source_paused = True
            # Is it the same title? Only the two TVs' own words count here, not what the bridge
            # asked for: Disney+, asked for the show "Bluey", played the series "Bluey Fancy
            # Restaurant" (seen on a Sony Google TV and a Google TV Streamer). When both apps name
            # what they play and the names differ, stop it there and say so.
            if started:
                await media_read(pkg_b, app)
                there = media_now.get("title") if media_now.get("title_from") == "app" else None
                # A show opened by the name the bridge asked for on TV A (move_asked) is only right
                # if TV B says so itself. An app names its show a few seconds after it starts, so
                # look again before giving up; a TV B that names nothing has not confirmed it.
                unconfirmed = opened.get("asked")
                for _ in range(3 if unconfirmed else 0):
                    if there:
                        break
                    await asyncio.sleep(2)
                    await media_read(pkg_b, app)
                    there = media_now.get("title") if media_now.get("title_from") == "app" else None
                same = finder.same_title(there, title) or move.same_name(there, title)
                if now.get("title_from") == "app" and (there or unconfirmed) and not same:
                    wrong_title = there or unconfirmed
                    started = False
                    await tv.key("pause")
                    log.info("move: %s played %s on %s, not %s: paused it", app["name"], wrong_title, dst, title)
                    # The right title may be a tile on that title's own page (Disney+ and its
                    # Sing-Along titles). Once Play has been pressed there, B's own word decides
                    # again: the right title counts, any other is paused like the first one.
                    pressed = await move_sibling_title(known, pkg_b, title, there) if there else None
                    if pressed is not None:
                        b_plays, since = pressed
                        before, there, same = there, None, False
                        for look in range(4):
                            # The app may say it plays a moment before it names the new title, and
                            # still give the name it was on (or none) till then: that is looked at
                            # again. The right name, or a third one, ends the look.
                            if look:
                                await asyncio.sleep(2)
                            await media_read(pkg_b, app)
                            if since is None and media_now.get("state") == "playing":
                                since = time.monotonic()   # it started after the wait: playing from here
                            there = media_now.get("title") if media_now.get("title_from") == "app" else None
                            same = finder.same_title(there, title) or move.same_name(there, title)
                            if same or (there and not (finder.same_title(there, before)
                                                       or move.same_name(there, before))):
                                break
                        if same:
                            wrong_title = None
                            started = b_plays or media_now.get("state") == "playing"
                            if since is not None:
                                opened_at = since   # B has played this title since it was first read to
                        else:
                            wrong_title = there or wrong_title
                            await tv.key("pause")
            # 7. the backup: only when B is playing and is not near A's spot
            if started:
                at = media_now.get("position_ms")
                if spot is not None and at is not None and not move.near(spot, at):
                    seek = await move_seek(pkg_b, spot, opened.get("video"))
                    for _ in range(4 if seek else 0):
                        # the app takes a moment to report the new spot (seen: 2 s was too soon on Netflix)
                        await asyncio.sleep(1.5)
                        await media_read(pkg_b, app)
                        at = media_now.get("position_ms")
                        if move.near(spot, at):
                            break
                    if seek and media_now.get("state") != "playing":
                        # the seek, or the link opened again, may leave it paused or stopped: only
                        # a TV that plays counts as moved (and lets TV A be turned off)
                        started = await move_wait_playing(pkg, timeout=12)
            # B may be ahead of A's spot by as long as it has had to play since the link was opened
            played_ms = int((time.monotonic() - opened_at) * 1000)
            off_spot = (started and spot is not None and at is not None
                        and not (-move.NEAR_MS <= at - spot <= move.NEAR_MS + played_ms))
            log.info("move %s from %s to %s: %s (spot %s, now at %s, seek %s)", title, src, dst,
                     "playing" if started else "open, not playing", spot, at, seek)
    except Exception:
        # Whatever went wrong (B would not wake, its ADB dropped, the app would not open): unless the
        # show is already open on B, put things back. A plays on, and B keeps the person it had.
        if not opened:
            if who_set:
                store.save_who(was, dst)
            if paused_here:
                try:
                    with on_tv(src):
                        await tv.key("play")
                except Exception as e:
                    log.warning("move: could not start %s playing again: %s", from_name, e)
        raise

    # 8. turn A off, only when asked and only once B is playing
    powered_off = False
    if started:
        with on_tv(src):
            # never leave both TVs playing without saying so; a pause that landed late counts, a TV
            # that does not answer does not
            if await _move_state(pkg) in ("PLAYING", "UNKNOWN"):
                source_paused = await move_pause(pkg)
            else:
                source_paused = True
    if power_off and started:
        with on_tv(src):
            if tv.is_on:
                await tv.key("power")
                power_off_at[src] = time.monotonic()
                powered_off = True

    if wrong_title:
        note = (f"{app['name']} opened {wrong_title} on {to_name}, not {title}. It is paused there: "
                f"find {title} with the TV remote.")
        note_key, note_vars = "note_move_wrong_title", {"app": app["name"], "other": wrong_title, "tv": to_name,
                                                        "title": title}
    elif not started and opened.get("method") != "deeplink":
        note = f"Could not open {title} by itself on {to_name}. {app['name']} is open there: find it with the TV remote."
        note_key, note_vars = "note_move_app_only", {"title": title, "tv": to_name, "app": app["name"]}
    elif not started:
        note = f"Opened {title} on {to_name}, but it has not started playing. Press OK on its remote."
        note_key, note_vars = "note_move_not_playing", {"title": title, "tv": to_name}
    elif off_spot:
        note = f"{title} is playing on {to_name}, at another spot. {from_name} was at {move.clock(spot)}."
        note_key, note_vars = "note_move_other_spot", {"title": title, "tv": to_name, "from": from_name,
                                                       "time": move.clock(spot)}
    else:
        note = f"{title} is playing on {to_name}."
        note_key, note_vars = "note_moved", {"title": title, "tv": to_name}
    source_paused = source_paused or powered_off
    if started and not source_paused:
        note = f"{title} is playing on {to_name}, but {from_name} would not pause. Pause it with its remote."
        note_key, note_vars = "note_move_still_playing", {"title": title, "tv": to_name, "from": from_name}
    return {"title": title, "from": src, "to": dst, "who": who, "app": apps.describe_package(pkg),
            "method": opened.get("method"), "started": started, "wrong_title": wrong_title,
            "source_paused": source_paused, "position_ms": spot,
            "target_position_ms": at, "seek": seek, "powered_off": powered_off,
            "note": note, **messages.note_fields(note_key, note_vars)}


async def h_move(request):
    """POST /api/move: move what is playing on this TV ("tv") to another TV ("to")."""
    data = await body(request)
    src = _current.get()
    dst = move_target(src, data.get("to"))
    if _move_lock.locked():
        raise ApiError(409, "a move is already running, wait for it to finish", key="err_move_busy")
    async with _move_lock:
        result = await move_playing(src, dst, power_off=data.get("power_off") is True,
                                    force=data.get("force") is True, request=request, pin=data.get("pin"))
    record_action(request, "move", {"to": dst}, result["started"])
    return ok(**result)


# ---------- your own extras (optional) ----------
# If bridge/private_routes.py exists, it is loaded here and its register(app, bridge) is called with
# the web app and this module, before the catch-all routes, so it can add its own pages and API
# routes (and middlewares) for things only your home has. It is in .gitignore and never part of
# couch-tv. With no such file nothing changes. If it fails, the bridge still starts without it.
def load_private_routes(app):
    if not os.path.isfile(os.path.join(HERE, "private_routes.py")):
        return
    try:
        import private_routes
        private_routes.register(app, _sys.modules[__name__])
        log.info("loaded bridge/private_routes.py")
    except Exception:
        log.exception("bridge/private_routes.py failed to load; starting without it")


# ---------- app ----------
def make_app():
    app = web.Application(middlewares=[middleware])
    app[CAPTURES_KEY] = captures.Captures(TVS, capture_base)

    async def close_captures(_):
        await app[CAPTURES_KEY].close()

    app.on_shutdown.append(close_captures)
    r = app.router
    r.add_get("/api/health", h_health)
    r.add_post("/api/pair", h_pair)
    r.add_get("/bridge/shim.js", h_bridge_shim)
    r.add_get("/api/tvs", h_tvs)
    r.add_get("/api/now", h_now)
    r.add_get("/api/events", h_events)
    r.add_post("/api/key", h_key)
    r.add_post("/api/pointer", h_pointer)
    r.add_post("/api/text", h_text)
    r.add_get("/api/apps", h_apps)
    r.add_post("/api/launch", h_launch)
    r.add_get("/api/find", h_find)
    r.add_post("/api/play", h_play)
    r.add_post("/api/ask", h_ask)
    r.add_get("/api/say", h_say)
    r.add_post("/api/say/message", h_say_message)
    r.add_post("/api/say/design", h_say_design)
    r.add_post("/api/say/scene", h_say_scene)
    r.add_get("/api/tizen/next", h_tizen_next)
    r.add_post("/api/tizen/answer", h_tizen_answer)
    r.add_post("/api/tizen/left", h_tizen_left)
    r.add_get("/api/tizen/icon", h_tizen_icon)
    r.add_get("/api/webos/apps", h_webos_apps)
    r.add_get("/api/webos/icon/{id}", h_webos_icon)
    r.add_get("/api/roku/apps", h_roku_apps)
    r.add_get("/api/roku/icon/{id}", h_roku_icon)
    r.add_get("/api/vega/keys", h_vega_keys)
    r.add_post("/api/appletv/pair", h_appletv_pair)
    r.add_post("/api/appletv/code", h_appletv_code)
    r.add_post("/api/appletv/claim", h_appletv_claim)
    r.add_get("/api/appletv/hello", h_appletv_hello)
    r.add_get("/api/appletv/apps", h_appletv_apps)
    r.add_post("/api/appletv/open", h_appletv_open)
    r.add_get("/api/appletv/kids", h_appletv_kids)
    r.add_post("/api/appletv/kids/open", h_appletv_kids_open)
    r.add_post("/api/vidaa/pair", h_vidaa_pair)
    r.add_post("/api/vidaa/tile", h_vidaa_tile)
    r.add_post("/api/vidaa/claim", h_vidaa_claim)
    r.add_post("/api/philips/pair", h_philips_pair)
    r.add_get("/api/philips/apps", h_philips_apps)
    r.add_get("/api/philips/sources", h_philips_sources)
    r.add_post("/api/philips/source", h_philips_source)
    r.add_post("/api/vizio/pair", h_vizio_pair)
    r.add_get("/api/vizio/apps", h_vizio_apps)
    r.add_post("/api/panasonic/pair", h_panasonic_pair)
    r.add_get("/api/recs", h_recs)
    r.add_get("/api/history", h_history)
    r.add_get("/api/taste", h_taste)
    r.add_post("/api/import", h_import)
    r.add_get("/api/picture", h_picture_get)
    r.add_post("/api/picture", h_picture_set)
    r.add_get("/api/bluetooth-audio", h_bluetooth_audio_get)
    r.add_post("/api/bluetooth-audio", h_bluetooth_audio_set)
    r.add_get("/api/people", h_people_get)
    r.add_post("/api/people", h_people_set)
    r.add_get("/api/who", h_who_get)
    r.add_get("/api/kids", h_kids_get)
    r.add_post("/api/kids", h_kids_set)
    r.add_post("/api/who", h_who_set)
    r.add_get("/api/weather", h_weather)
    r.add_get("/api/webdata", h_webdata)
    r.add_get("/api/custom-cards", h_custom_cards)
    r.add_get("/api/config", h_config)
    r.add_post("/api/home-apps", h_home_apps)
    r.add_get("/api/app-order", h_app_order_get)
    r.add_post("/api/app-order", h_app_order_set)
    r.add_post("/api/calendar", h_calendar)
    r.add_get("/api/stay-names", h_stay_names)
    r.add_get("/api/guest", h_guest_get)
    r.add_post("/api/guest", h_guest_set)
    r.add_get("/api/ha/info", h_ha_info)
    r.add_post("/api/ha", h_ha)
    r.add_post("/api/ha/check", h_ha_check)
    r.add_post("/api/ha/save", h_ha_save)
    r.add_post("/api/ha/forget", h_ha_forget)
    r.add_post("/api/ha/room", h_ha_room)
    r.add_post("/api/ha/phone", h_ha_phone)
    HA_PHONE.routes(r)
    r.add_post("/api/ha/direct", h_direct)
    r.add_get("/api/matter/devices", h_matter_devices)
    r.add_get("/api/matter/events", h_matter_events)
    r.add_post("/api/matter/commission", h_matter_commission)
    r.add_post("/api/matter/command", h_matter_command)
    r.add_post("/api/matter/remove", h_matter_remove)
    r.add_post("/api/matter/rename", h_matter_rename)
    r.add_get("/api/airplay", h_airplay_get)
    r.add_post("/api/airplay/play", h_airplay_play)
    r.add_post("/api/airplay/stop", h_airplay_stop)
    r.add_post("/api/airplay/volume", h_airplay_volume)
    r.add_post("/api/pool", h_pool)
    r.add_get("/api/settings", h_settings_get)
    r.add_post("/api/settings", h_settings_set)
    # the phone's Home settings page (phonepage.py) and the TV home's side of it
    r.add_post("/api/pair/start", h_pair_start)
    r.add_get("/api/phone-link", h_phone_link)
    r.add_get("/api/athome", h_athome_get)
    r.add_post("/api/athome", h_athome_set)
    r.add_get("/api/phone/inbox", h_phone_inbox)
    r.add_post("/api/phone/view", h_phone_view)
    r.add_post("/api/phone/done", h_phone_done)
    r.add_post("/api/photos", h_photos_add)
    r.add_post("/api/photos/remove", h_photos_remove)
    r.add_get("/api/photo/{name}", h_photo_get)
    r.add_get("/setup", h_setup_page)
    r.add_get("/setup/", h_setup_page)
    r.add_get("/ontv/shim.js", h_setup_shim)
    r.add_get("/api/continue", h_continue)
    r.add_get("/api/music", h_music)
    r.add_get("/api/spotify/login", h_spotify_login)
    r.add_get("/api/spotify/callback", h_spotify_callback)
    r.add_get("/api/spotify/status", h_spotify_status)
    r.add_get("/api/spotify/now_playing", h_spotify_now)
    r.add_post("/api/spotify/control", h_spotify_control)
    r.add_post("/api/continue/open", h_continue_open)
    r.add_post("/api/continue/hide", h_continue_hide)
    r.add_get("/api/plex/art", h_plex_art)
    r.add_get("/api/plex/status", h_plex_status)
    r.add_post("/api/watch-next", h_watch_next)
    r.add_get("/api/watch-next", h_watch_next_get)
    r.add_get("/api/sleep", h_sleep_get)
    r.add_post("/api/sleep", h_sleep_set)
    r.add_post("/api/idle/cancel", h_idle_cancel)
    r.add_get("/api/screens", h_screens)
    r.add_post("/api/screens/open", h_screens_open)
    r.add_post("/api/power", h_power)
    r.add_post("/api/move", h_move)
    r.add_post("/api/volume", h_volume)
    r.add_get("/api/screenshot", h_screenshot)
    r.add_get("/api/captures", h_captures)
    r.add_post("/api/captures", h_captures)
    r.add_get("/api/captures/{capture_id}", h_capture)
    r.add_get("/api/captures/{capture_id}/image", h_capture)
    r.add_post("/api/captures/{capture_id}/finish", h_capture)
    agentic.routes(r)
    load_private_routes(app)
    r.add_route("OPTIONS", "/api/{tail:.*}", h_options)
    r.add_route("*", "/api/{tail:.*}", h_api_missing)
    r.add_get("/vidaa/icon.png", h_vidaa_icon)
    r.add_get("/titan/{path:.*}", static_handler(TITAN_DIR, "Titan OS start page"))
    r.add_get("/tv", h_tv_redirect)
    r.add_get("/capture", h_capture_page)
    r.add_get("/tv/manifest.json", h_tv_manifest)
    r.add_get("/tv/config.js", h_tv_config_js)
    r.add_get("/tv/{path:.*}", static_handler(LAUNCHER_DIR, "TV home screen"))
    r.add_get("/{path:.*}", static_handler(REMOTE_DIR, "Remote"))

    async def on_startup(_):
        # Keep references so the loops are never garbage collected.
        app["loops"] = [asyncio.create_task(claude.background_loop()),
                        asyncio.create_task(history_loop())]
        if plex.enabled():
            app["loops"].append(asyncio.create_task(plex.loop()))
        elif plex.settings():
            log.warning("plex: config.json has a plex section but PLEX_TOKEN is not set in .env; "
                        "Keep watching from Plex is off")
        elif config.PLEX_ERROR:
            log.warning("plex: %s; Keep watching from Plex is off", config.PLEX_ERROR)
        if config.HOME.get("look") == "loop" and not config.HOME["loop"]["variants"]:
            log.warning("the Loop look has no files yet: run scripts/make-loop.sh on this computer (docs/LOOP.md)")
        for tv_id, t in TVS.items():
            t.on_change(lambda tv_id=tv_id: with_tv(tv_id, push_now))
            t.on_change(lambda tv_id=tv_id: with_tv(tv_id, _maybe_refresh_installed))
            t.on_change(lambda tv_id=tv_id: with_tv(tv_id, _close_on_off))
            ends = store.sleep_ends(tv_id)
            if ends and datetime.fromisoformat(ends).timestamp() > time.time():
                with_tv(tv_id, _sleep_set, ends)
            await t.start()
            if t.paired:
                app["loops"] += [for_tv(tv_id, keep_disabled_loop), for_tv(tv_id, media_watch_loop)]
        app["bonjour"] = await advertise_for_appletv()
        await MATTER.start()
        await AIRPLAY.start()

    async def on_cleanup(_):
        await MATTER.stop()
        await AIRPLAY.stop()
        if finder._session and not finder._session.closed:
            await finder._session.close()
        if app.get("bonjour"):
            zc, info = app["bonjour"]
            await zc.async_unregister_service(info)
            await zc.async_close()

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


if __name__ == "__main__":
    bind_host = os.environ.get("BIND_HOST", "0.0.0.0")
    if not config.PAIRING_KEY and bind_host not in ("127.0.0.1", "localhost", "::1"):
        log.warning(
            "binding to %s without bridge.pairing_key set; "
            "any device on the local network can call the bridge API",
            bind_host,
        )
    web.run_app(make_app(), host=bind_host, port=PORT,
                access_log=None, print=lambda *_: log.info("listening on %s", PORT))
