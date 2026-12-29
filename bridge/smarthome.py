"""Smart home for a TV whose home this computer runs (Samsung, LG, Hisense, Philips, TiVo OS, Panasonic).

On a Google TV, Android TV or Fire TV the couch-tv app talks to Home Assistant itself
(tv-home/android/.../HomeAssistant.kt). A web TV has no app of ours, so its page asks this computer
instead (tv-home/web/smarthome.js, useBridge): the same questions, the same allow lists and the same
answers, ported from HomeAssistant.kt and HaReadings.kt so both TVs behave alike.

Where the set up comes from, in order:
  1. bridge/data/home-assistant.json, made on the TV (Home settings, Designs, Smart home):
     the address, the token and the ticks. Kept on this computer only (mode 600), never logged,
     never sent to the page: the page gets names and readings, never the address or the token.
  2. config.json's "home_assistant" section with HOME_ASSISTANT_TOKEN in .env (docs/CONFIG.md).

A set up made from a phone (bridge/haphone.py, the QR code on the TV) keeps a refresh token and the
client id it was made for instead of a long-lived token; the 30 minute access token made from it is
held in memory only.

Only what is ticked may be read or changed. Nothing that opens the house: locks and alarms are never
allowed, a cover, switch, scene or script whose id says garage, gate, door, lock or alarm is never kept,
a blind whose device class says garage, gate or door is read "blocked" (never shown on the TV) and
never switched, and a scene that sets any of them never runs. Every call goes to the set up address only, never follows a redirect, and gives up
after a few seconds.

    /api/ha/info    GET  { info, status }: names only (what HomeAssistant.kt info() and status() say)
    /api/ha         POST { action, entity, value } -> { result }: one allowed ask
    /api/ha/check   POST { url, token } -> { result: { ok, entities } }: checks, lists what can show
    /api/ha/save    POST { picks } -> { result }: keeps the ticks with the address and token checked
    /api/ha/forget  POST -> { result }: smart home off
"""
import base64
import datetime as dt
import json
import os
import re
import time
import urllib.parse

import netread

CLIMATE = re.compile(r"climate\.[a-z0-9_]{1,64}")
SCENE = re.compile(r"(scene|script)\.[a-z0-9_]{1,64}")
BELL = re.compile(r"(binary_sensor|input_boolean|event)\.[a-z0-9_]{1,64}")
CAMERA = re.compile(r"camera\.[a-z0-9_]{1,64}")
CONTROL = re.compile(r"(light|switch|fan|cover)\.[a-z0-9_]{1,64}")
SENSOR = re.compile(r"sensor\.[a-z0-9_]{1,64}")
SPEAKER = re.compile(r"media_player\.[a-z0-9_]{1,64}")
TOKEN = re.compile(r"[A-Za-z0-9._-]{20,1024}")
PICKABLE = re.compile(r"(climate|scene|script|light|switch|fan|cover|camera|sensor|media_player|event|binary_sensor|input_boolean)\.[a-z0-9_]{1,64}")
# every entity a home has, so a search finds all of them (400 cut a big home off part way through its sensors and
# left out every switch, 12 Dec 2026; the same in HomeAssistant.kt and setup-app smarthome.py)
MOST_LISTED = 5000
# nothing that opens the house: a cover, switch, script or scene named for a garage, gate, door, lock or
# alarm (or disarm) is never listed, kept, switched or run. Joined words count (frontgate, backdoor,
# garagedoor, doorlock, smartlock, unlock, garage2), harmless ones do not: outdoor, indoor, gateway,
# doorbell, clock, block. The same test in HaReadings.kt, home-config.py and smarthome.js/widgets.js
# (tests/fixtures/opens_house_ids.json holds the ids every copy is tested with).
OPENS_HOUSE = re.compile(r"(cover|switch|script|scene)\.[a-z0-9_]*(garage|gate(?!way)|(?<![._]in)(?<![._]out)door(?!bell)|(?<![._]c)(?<![._]b)lock|alarm|disarm)[a-z0-9_]*")
HOUSE_OPENERS = {"garage", "gate", "door"}
REFUSED_WAIT = 60   # seconds a refused refresh token waits before it is tried again
# a door, gate, garage door or lock as a reading: never listed (a doorbell is not one of these)
OPENING_SENSORS = {"door", "garage_door", "lock", "opening", "window"}


def slug(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")


def opens_house(entity, attrs=None):
    """By its id, or by the name Home Assistant gives it (a switch called "Garage Door"): the same test
    on domain + "." + the name in lower case with _ between words, and (G11, 28 Nov 2026) the name in any
    language the home speaks (name_opens_house)."""
    entity = str(entity or "")
    if OPENS_HOUSE.fullmatch(entity):
        return True
    raw = (attrs or {}).get("friendly_name") if isinstance(attrs, dict) else ""
    n = slug(raw)
    if n and OPENS_HOUSE.fullmatch(entity.split(".")[0] + "." + n):
        return True
    return entity.split(".")[0] in NAMED_DOMAINS and name_opens_house(raw)


# G11 (lane B, 28 Nov 2026): a cover, switch, script or scene NAMED for a garage, gate, door, lock or alarm in any language
# the home speaks ("Garagentor", "Puerta del garaje", "Alarme maison") never shows, whatever its id. The words are Matter's
# (bridge/matter.py OPENS_HOUSE_WORDS, 13 languages) plus alarm words. tests/fixtures/opens_house_names.json is every copy's test.
NAMED_DOMAINS = ("cover", "switch", "script", "scene")
ALARM_WORDS = [r"alarm\w*", r"allarm[ei]", r"disarm\w*", r"[הבלמו]?אזעק\w*", r"(?:ال)?إنذار\w*"]


def _name_words():
    try:
        from matter import OPENS_HOUSE_WORDS
    except Exception:   # matter.py could not load: its words, kept in step by the fixture test
        OPENS_HOUSE_WORDS = [r"garages?", r"gates?", r"doors?", r"locks?"]
    return re.compile(r"(?<!\w)(?:" + "|".join(OPENS_HOUSE_WORDS + ALARM_WORDS) + r")(?!\w)", re.I)


NAME_OPENS_HOUSE = _name_words()


def name_opens_house(name):
    if not name:
        return False
    s = re.sub(r"(?<=[a-zà-ÿ])(?=[A-ZÀ-Þ])", " ", str(name))
    s = re.sub(r"[\d_]+", " ", s)
    return bool(NAME_OPENS_HOUSE.search(s))
MODES = ["off", "heat", "cool", "heat_cool", "auto", "dry", "fan_only"]
FAN = re.compile(r"[A-Za-z0-9 _-]{1,24}")
UNIT = re.compile(r"[^\x00-\x1f<>]{1,12}")
HOUR = 3600 * 1000
FILE = "home-assistant.json"


def pretty(entity):
    s = entity.split(".", 1)[-1].replace("_", " ").strip()
    return s[:1].upper() + s[1:]


def clean_base(u):
    """http(s)://host[:port][/path] and nothing else, or None."""
    try:
        p = urllib.parse.urlsplit(str(u or "").strip())
    except ValueError:
        return None
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or p.query or p.fragment:
        return None
    try:
        port = p.port
    except ValueError:
        return None
    host = p.hostname if ":" not in p.hostname else "[%s]" % p.hostname
    return "%s://%s%s%s" % (p.scheme, host, ":%d" % port if port else "", p.path.rstrip("/"))


def parse(o):
    """A section (config.json's, or one made on the TV), checked as HomeAssistant.kt parse() checks it."""
    if not isinstance(o, dict):
        return None
    base = clean_base(o.get("url"))
    token = str(o.get("token") or "").strip()
    refresh, client = None, None
    if not TOKEN.fullmatch(token):
        # signed in from a phone: a refresh token and the client id it was made for
        token = ""
        refresh = str(o.get("refresh_token") or "").strip()
        client = str(o.get("client_id") or "").strip()
        if not TOKEN.fullmatch(refresh) or not clean_base(client):
            return None
    if not base:
        return None

    def lst(key, ok, most):
        out = []
        for x in o.get(key) or []:
            if len(out) >= most:
                break
            if not isinstance(x, dict):
                continue
            ent = str(x.get("entity") or "").strip()
            if not ok.fullmatch(ent) or opens_house(ent, {"friendly_name": x.get("name")}) or any(n["entity"] == ent for n in out):
                continue
            out.append({"entity": ent, "name": str(x.get("name") or "").strip()[:40]})
        return out

    bell = None
    b = o.get("doorbell")
    if isinstance(b, dict):
        ent, cam = str(b.get("entity") or "").strip(), str(b.get("camera") or "").strip() or None
        if BELL.fullmatch(ent) and (cam is None or CAMERA.fullmatch(cam)):
            bell = {"entity": ent, "camera": cam, "name": str(b.get("name") or "").strip()[:40]}
    energy = None
    e = o.get("energy")
    if isinstance(e, dict):
        ent, bat = str(e.get("entity") or "").strip(), str(e.get("battery") or "").strip() or None
        if SENSOR.fullmatch(ent) and (bat is None or SENSOR.fullmatch(bat)):
            energy = {"entity": ent, "name": str(e.get("name") or "").strip()[:40], "battery": bat}
    return {"base": base, "token": token, "refresh": refresh, "client": client, "climate": lst("climate", CLIMATE, 8), "scenes": [c for c in lst("scenes", SCENE, 10) if not OPENS_HOUSE.fullmatch(c["entity"])], "doorbell": bell,
            "controls": [c for c in lst("controls", CONTROL, 16) if not OPENS_HOUSE.fullmatch(c["entity"])],
            "cameras": lst("cameras", CAMERA, 4), "sensors": lst("sensors", SENSOR, 8), "energy": energy, "speakers": lst("speakers", SPEAKER, 6)}


# ---------------------------------------------------------------- readings (HaReadings.kt)

def _down(state):
    return state is None or state in ("unavailable", "unknown")


def _base(n, st):
    friendly = str(((st or {}).get("attributes") or {}).get("friendly_name") or "").strip()
    return {"entity": n["entity"], "name": (n["name"] or friendly or pretty(n["entity"]))[:40]}


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def control(n, st):
    o = _base(n, st)
    domain = n["entity"].split(".")[0]
    o["kind"] = domain
    a = (st or {}).get("attributes") if isinstance((st or {}).get("attributes"), dict) else {}
    if (domain == "cover" and a.get("device_class") in HOUSE_OPENERS) or (domain in ("cover", "switch") and opens_house(n["entity"], a)):
        o["blocked"] = True   # a garage door, gate or door: never shown on the TV, never switched
    state = (st or {}).get("state")
    if st is None or _down(state):
        o["ok"] = False
        return o
    o.update(ok=True, state=state)
    if domain == "cover":
        o["on"] = state in ("open", "opening")
        if _num(a.get("current_position")) is not None:
            o["level"] = max(0, min(100, int(a["current_position"])))
    elif domain == "light":
        o["on"] = state == "on"
        if state == "on" and _num(a.get("brightness")) is not None:
            o["level"] = max(1, min(100, round(float(a["brightness"]) / 255.0 * 100)))
    elif domain == "fan":
        o["on"] = state == "on"
        if state == "on" and _num(a.get("percentage")) is not None:
            o["level"] = max(0, min(100, int(a["percentage"])))
    else:
        o["on"] = state == "on"
    return o


def service_for(entity, value, blocked):
    if blocked:
        return None
    domain = entity.split(".")[0]
    if domain == "cover":
        return {"open": ("cover", "open_cover"), "close": ("cover", "close_cover")}.get(value)
    if domain in ("light", "switch", "fan"):
        return {"on": (domain, "turn_on"), "off": (domain, "turn_off")}.get(value)
    return None


def sensor(n, st):
    o = _base(n, st)
    state = (st or {}).get("state")
    if st is None or _down(state):
        o["ok"] = False
        return o
    a = st.get("attributes") or {}
    o.update(ok=True, value=str(state)[:24])
    if _num(state) is not None:
        o["num"] = _num(state)
    u = a.get("unit_of_measurement")
    if isinstance(u, str) and UNIT.fullmatch(u):
        o["unit"] = u
    c = a.get("device_class")
    if isinstance(c, str) and re.fullmatch(r"[a-z_]{1,32}", c):
        o["cls"] = c
    return o


def speaker(n, st):
    o = _base(n, st)
    state = (st or {}).get("state")
    if st is None or _down(state):
        o["ok"] = False
        return o
    a = st.get("attributes") or {}
    f = int(a.get("supported_features") or 0)
    o.update(ok=True, state=state, can_volume=bool(f & 4), can_pause=bool(f & (1 | 16384)))
    if _num(a.get("volume_level")) is not None:
        o["volume"] = max(0, min(100, round(float(a["volume_level"]) * 100)))
    if a.get("is_volume_muted") is True:
        o["muted"] = True
    if str(a.get("media_title") or "").strip():
        o["title"] = str(a["media_title"]).strip()[:80]
    artist = str(a.get("media_artist") or a.get("media_album_artist") or "").strip()
    if artist:
        o["artist"] = artist[:80]
    return o


def scene_members(attrs):
    """What a scene sets (Home Assistant lists it in its "entity_id" attribute): the blinds and switches
    among them are read too, to know what each one is."""
    ids = attrs.get("entity_id") if isinstance(attrs, dict) else None
    return [str(e) for e in ids] if isinstance(ids, list) else []


def scene_opens_house(attrs, member):
    """A scene that sets a lock, an alarm, a group (it may hold locks), or a garage door, gate or door (by
    its id, its name, or a blind whose device class says so): never listed and never run from a TV.
    member(entity) gives a blind's or switch's attributes, or None when they could not be read, and then
    the scene counts as opening the house (HaReadings.sceneOpensHouse, the same)."""
    for e in scene_members(attrs):
        if e.startswith(("lock.", "alarm_control_panel.", "group.")) or OPENS_HOUSE.fullmatch(e):
            return True
        if e.startswith(("cover.", "switch.")):
            a = member(e)
            if a is None or opens_house(e, a) or (e.startswith("cover.") and a.get("device_class") in HOUSE_OPENERS):
                return True
    return False


def ha_unit(cfg):
    """Home Assistant's own temperature unit from /api/config ("°C" or "°F"), or None if it does not say."""
    u = ((cfg or {}).get("unit_system") or {}).get("temperature") if isinstance(cfg, dict) else None
    return u if u in ("°C", "°F") else None


def room(n, st, limits, unit=None):
    o = {"entity": n["entity"], "name": n["name"] or pretty(n["entity"])}
    if unit:
        # every climate temperature Home Assistant sends is in its own unit system (the widget converts)
        o["unit"] = unit
    state = (st or {}).get("state")
    if st is None or _down(state):
        o["ok"] = False
        return o
    a = st.get("attributes") or {}
    mx = _num(a.get("max_temp"))
    mx = 35.0 if mx is None else mx
    step = _num(a.get("target_temp_step")) or (1.0 if mx > 50 else 0.5)
    mn = _num(a.get("min_temp"))
    mn = 7.0 if mn is None else mn
    modes = [m for m in (a.get("hvac_modes") or []) if m in MODES]
    fans = [f for f in (a.get("fan_modes") or [])[:8] if isinstance(f, str) and FAN.fullmatch(f)]
    limits[n["entity"]] = {"min": mn, "max": mx, "step": step, "modes": modes, "fans": fans}
    if fans:
        o["fan_modes"] = fans
    if a.get("fan_mode") in fans:
        o["fan"] = a["fan_mode"]
    o.update(ok=True, state=state, min=mn, max=mx, step=step, modes=modes, action=str(a.get("hvac_action") or ""))
    for k, key in (("current", "current_temperature"), ("target", "temperature"), ("low", "target_temp_low"), ("high", "target_temp_high")):
        if _num(a.get(key)) is not None:
            o[k] = _num(a.get(key))
    if not n["name"] and a.get("friendly_name"):
        o["name"] = str(a["friendly_name"])[:40]
    return o


def parse_time(s):
    """Home Assistant's ISO 8601 time as epoch ms, or None."""
    if not isinstance(s, str) or not s.strip():
        return None
    try:
        d = dt.datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return int(d.timestamp() * 1000)


def iso_utc(ms):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ms / 1000))


def midnight(now_ms):
    d = dt.datetime.fromtimestamp(now_ms / 1000).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(d.timestamp() * 1000)


def points(history):
    lst = history[0] if isinstance(history, list) and history and isinstance(history[0], list) else []
    out = []
    for x in lst:
        if isinstance(x, dict):
            t = parse_time(x.get("last_changed") or x.get("last_updated"))
            if t is not None:
                out.append((t, str(x.get("state"))))
    out.sort(key=lambda p: p[0])
    return out


def _numbers(p):
    return [(t, _num(s)) for t, s in p if _num(s) is not None]


def hourly_means(p, start, hours):
    n, out, held, k = _numbers(p), [None] * hours, None, 0
    for h in range(hours):
        frm, to = start + h * HOUR, start + (h + 1) * HOUR
        while k < len(n) and n[k][0] < frm:
            held = n[k][1]
            k += 1
        s = c = 0
        while k < len(n) and n[k][0] < to:
            s += n[k][1]
            c += 1
            held = n[k][1]
            k += 1
        out[h] = s / c if c else held
    return out


def energy_hours(p, start, now, unit):
    n = _numbers(p)
    last = max(0, min(23, (now - start) // HOUR))
    hours = [0.0 if h <= last else None for h in range(24)]
    e = {"Wh": 0.001, "kWh": 1.0, "MWh": 1000.0}.get(unit.strip())
    w = {"W": 0.001, "kW": 1.0, "MW": 1000.0}.get(unit.strip())
    if e is None and w is None:
        return None

    def add(at, kwh):
        h = (at - start) // HOUR
        if 0 <= h <= last and kwh > 0:
            hours[h] = (hours[h] or 0.0) + kwh
    if e is not None:
        prev = None
        for t, v in n:
            before, prev = prev, v
            if before is None or t < start:
                continue
            add(t, (v - before if v >= before else v) * e)
    else:
        for i, (t, v) in enumerate(n):
            frm, to = max(t, start), min(n[i + 1][0] if i + 1 < len(n) else now, now)
            while frm < to:
                edge = min(to, start + ((frm - start) // HOUR + 1) * HOUR)
                add(frm, v * w * (edge - frm) / HOUR)
                frm = edge
    return hours


def last_on(p):
    at, was = None, "off"
    for t, s in p:
        if s == "on" and was != "on":
            at = t
        was = s
    return at


def series(a):
    return [None if v is None else round(v * 100) / 100.0 for v in a]


def pickable(states):
    out = []
    attrs = {str(st.get("entity_id")): (st.get("attributes") if isinstance(st.get("attributes"), dict) else {})
             for st in (states if isinstance(states, list) else []) if isinstance(st, dict)}
    for st in states if isinstance(states, list) else []:
        if not isinstance(st, dict):
            continue
        ent = str(st.get("entity_id") or "")
        a = st.get("attributes") if isinstance(st.get("attributes"), dict) else {}
        if not PICKABLE.fullmatch(ent) or opens_house(ent, a):
            continue
        if ent.startswith("cover.") and a.get("device_class") in HOUSE_OPENERS:
            continue
        if ent.startswith("scene.") and scene_opens_house(a, lambda e: attrs.get(e)):
            continue
        # a door, gate or lock as a reading; a sensor with no unit named for one ("Front door lock")
        if ent.startswith("binary_sensor.") and a.get("device_class") in OPENING_SENSORS:
            continue
        if ent.startswith("binary_sensor.") and not a.get("device_class") and opens_house("switch." + ent.split(".", 1)[1], a):
            continue   # no class, but named for a door, gate or lock (a doorbell is not)
        if ent.startswith("sensor.") and not a.get("unit_of_measurement") and opens_house("switch." + ent.split(".", 1)[1], a):
            continue
        o = {"entity": ent, "name": (str(a.get("friendly_name") or "").strip()[:40] or pretty(ent))}
        u = a.get("unit_of_measurement")
        if isinstance(u, str) and 1 <= len(u) <= 12 and "<" not in u:
            o["unit"] = u
        c = a.get("device_class")
        if isinstance(c, str) and re.fullmatch(r"[a-z_]{1,32}", c):
            o["cls"] = c
        out.append(o)
    out.sort(key=lambda o: (o["entity"].split(".")[0], o["name"].lower()))
    return out[:MOST_LISTED]


# ---------------------------------------------------------------- talking to Home Assistant

class Home:
    """One house's Home Assistant, as this computer sees it. `call` can be replaced in tests."""

    def __init__(self, data_dir, config_section=None, env_token=None):
        self.data_dir = data_dir
        self.config_section = config_section
        self.env_token = env_token
        self.limits, self.read_controls, self.read_speakers = {}, {}, {}
        self.refused_scenes = set()   # scenes and scripts a run found open the house: no longer drawn
        self.unit = None   # Home Assistant's temperature unit, read once from /api/config
        self.pending = None
        self.call = self._call
        self.form = self._form   # a form POST to Home Assistant's /auth (signing in, refreshing): tests replace it
        self.access = {}         # refresh token -> (access token, when it runs out), in memory only
        self.refused = {}        # refresh token Home Assistant refused -> when: not tried again for a minute
        self.listed = None       # what Home Assistant listed last (list_for): entity -> name; a save keeps only these
        self.clock = time.time
        self.direct = None   # Philips Hue and AirTouch 5 with no Home Assistant (bridge/direct.py)

    def _direct_on(self):
        return bool(self.direct and self.direct.on())

    # where the set up lives
    def _path(self):
        return os.path.join(self.data_dir, FILE)

    def _kept(self):
        try:
            with open(self._path(), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def settings(self):
        k = self._kept()
        if k:
            s = parse(k)
            if s:
                return s
        c = self.config_section
        if isinstance(c, dict) and c.get("enabled", True) is not False:
            o = dict(c)
            o.setdefault("token", self.env_token or "")
            return parse(o)
        return None

    def made_on_tv(self):
        return bool(self._kept())

    def _write(self, o):
        os.makedirs(self.data_dir, exist_ok=True)
        tmp = self._path() + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(o, f)
        os.replace(tmp, self._path())

    async def _call(self, base, token, method, path, body=None, limit=512 * 1024):
        import aiohttp
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8, connect=3), cookie_jar=aiohttp.DummyCookieJar()) as s:
                async with s.request(method, base + path, json=body, allow_redirects=False,
                                     headers={"Authorization": "Bearer " + token}) as r:
                    if r.status < 200 or r.status >= 300:
                        return r.status, None
                    data = await netread.up_to(r.content, limit + 1)
                    return (-1, None) if len(data) > limit else (r.status, data)
        except Exception:
            return -1, None

    async def _form(self, url, form):
        """A form POST with no token (Home Assistant's /auth/token and /auth/revoke): (status, json or None)."""
        import aiohttp
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8, connect=3), cookie_jar=aiohttp.DummyCookieJar()) as c:
                async with c.post(url, data=form, allow_redirects=False) as r:
                    data = await netread.up_to(r.content, 256 * 1024)
                    try:
                        return r.status, json.loads(data.decode("utf-8", "replace"))
                    except ValueError:
                        return r.status, None
        except Exception:
            return -1, None

    def remember(self, refresh, tokens):
        self.access[refresh] = (tokens["access_token"], self.clock() + int(tokens.get("expires_in") or 1800))

    async def bearer(self, s, fresh=False):
        """The token for the Authorization header: the long-lived one, or an access token made from the
        refresh token a minute before it runs out. (status, token): 401 means sign in again."""
        r = s.get("refresh")
        if not r:
            return 200, s["token"]
        a = self.access.get(r)
        if a and not fresh and a[1] > self.clock() + 60:
            return 200, a[0]
        if r in self.refused and self.clock() - self.refused[r] < REFUSED_WAIT:
            return 401, None
        code, t = await self.form(s["base"] + "/auth/token", {"grant_type": "refresh_token", "refresh_token": r, "client_id": s["client"]})
        if code != 200 or not isinstance(t, dict) or not TOKEN.fullmatch(str(t.get("access_token") or "")):
            if code in (400, 401, 403):
                self.access.pop(r, None)
                self.refused[r] = self.clock()
                return 401, None
            return -1, None
        self.refused.pop(r, None)
        self.remember(r, t)
        return 200, t["access_token"]

    async def authed(self, s, method, path, body=None, limit=512 * 1024):
        """One call with the kept key; an access token Home Assistant no longer takes is refreshed once."""
        for fresh in (False, True):
            code, tok = await self.bearer(s, fresh)
            if tok is None:
                return code, None
            code, data = await self.call(s["base"], tok, method, path, body, limit)
            if code != 401 or not s.get("refresh"):
                return code, data
        return code, data

    async def _json(self, s, path, limit=256 * 1024):
        code, data = await self.authed(s, "GET", path, None, limit)
        if code != 200 or data is None:
            return None
        try:
            return json.loads(data.decode("utf-8", "replace"))
        except ValueError:
            return None

    async def state(self, s, entity):
        return await self._json(s, "/api/states/" + entity)

    async def service(self, s, domain, svc, data):
        code, _ = await self.authed(s, "POST", "/api/services/%s/%s" % (domain, svc), data, 512 * 1024)
        return 200 <= code < 300

    async def history(self, s, entity, frm, to, limit=6 * 1024 * 1024):
        path = "/api/history/period/%s?filter_entity_id=%s&end_time=%s&minimal_response&no_attributes" % (iso_utc(frm), entity, iso_utc(to))
        h = await self._json(s, path, limit)
        return None if h is None else points(h)

    # ---------------- what the page may ask
    def info(self):
        s = self.settings()
        if not s and not self._direct_on():
            return {}

        def names(lst):
            return [{"entity": n["entity"], "name": n["name"] or pretty(n["entity"])} for n in lst]
        if s:
            o = {"climate": names(s["climate"]), "scenes": names([n for n in s["scenes"] if n["entity"] not in self.refused_scenes]), "doorbell": s["doorbell"] is not None,
                 "controls": names([n for n in s["controls"] if not self.read_controls.get(n["entity"])]), "cameras": names(s["cameras"]), "sensors": names(s["sensors"]),
                 "speakers": names(s["speakers"]), "energy": s["energy"] is not None,
                 "doorbell_camera": bool(s["doorbell"] and s["doorbell"]["camera"])}
        else:
            o = {"climate": [], "scenes": [], "doorbell": False, "controls": [], "cameras": [], "sensors": [], "speakers": [],
                 "energy": False, "doorbell_camera": False}
        if self._direct_on():
            o["climate"] = o["climate"] + self.direct.airtouch_names()
            h = self.direct.hue()
            if h:
                o["controls"] = o["controls"] + [{"entity": "light.hue_" + i, "name": self.direct.names["hue"].get(i) or "Light " + i} for i in h["lights"]]
        return o

    def status(self):
        s = self.settings()
        d = self.direct.status() if self.direct else {}
        if not s:
            return {"set": False, "direct": d} if self.direct else {"set": False}
        ids = lambda lst: [n["entity"] for n in lst]  # noqa: E731
        count = sum(len(s[k]) for k in ("climate", "scenes", "controls", "cameras", "sensors", "speakers")) + (1 if s["doorbell"] else 0) + (1 if s["energy"] else 0)
        return {"set": True, "direct": d, "host": urllib.parse.urlsplit(s["base"]).hostname or "", "made_on_tv": self.made_on_tv(),
                "signed_in": bool(s.get("refresh")), "count": count, "signin_again": bool(s.get("refresh")) and s["refresh"] in self.refused,
                "climate": ids(s["climate"]), "scenes": ids(s["scenes"]), "controls": ids(s["controls"]), "cameras": ids(s["cameras"]),
                "sensors": ids(s["sensors"]), "speakers": ids(s["speakers"]), "energy": (s["energy"] or {}).get("entity", ""), "battery": (s["energy"] or {}).get("battery") or "",
                "doorbell": (s["doorbell"] or {}).get("entity", ""), "doorbell_camera": (s["doorbell"] or {}).get("camera") or ""}

    async def answer(self, action, entity="", value="", now_ms=None):
        r = await self._direct_answer(action, str(entity or ""), str(value if value is not None else ""))
        if r is not None:
            return r
        return await self._ha_answer(action, entity, value, now_ms)

    async def _direct_answer(self, action, entity, value):
        """Hue lights and AirTouch zones, by their own names; None means it is Home Assistant's to answer."""
        if not self._direct_on():
            return None
        d = self.direct
        if action in ("temp", "on", "off", "mode", "fan") and entity.startswith("climate.airtouch_"):
            return await d.airtouch_ask(action, entity, value)
        if action == "set" and entity.startswith("light.hue_"):
            return await d.hue_set(entity, value)
        if action == "climate":
            rooms = (await self._ha_answer("climate", "", "")).get("rooms", []) if self.settings() else []
            return {"ok": True, "rooms": rooms + await d.airtouch_rooms()}
        if action == "controls":
            ctl = (await self._ha_answer("controls", "", "")).get("controls", []) if self.settings() else []
            return {"ok": True, "controls": ctl + await d.hue_lights()}
        if not self.settings():
            return {"ok": True, "sensors": []} if action == "sensors" else {"ok": True, "speakers": []} if action == "speakers" else {"ok": False, "error": "refused"}
        return None

    async def _ha_answer(self, action, entity="", value="", now_ms=None):
        s = self.settings()
        if not s:
            return {"ok": False, "error": "off"}
        refused, failed = {"ok": False, "error": "refused"}, {"ok": False, "error": "failed"}
        entity, value = str(entity or ""), str(value if value is not None else "")
        done = lambda ok: {"ok": True} if ok else failed  # noqa: E731
        idd = {"entity_id": entity}
        now = now_ms or int(time.time() * 1000)
        climate = any(c["entity"] == entity for c in s["climate"])
        if action == "climate":
            if self.unit is None and s["climate"]:
                cfg = await self._json(s, "/api/config", 64 * 1024)
                # kept only when Home Assistant answered: a failed read is asked again next time
                if cfg is not None:
                    self.unit = ha_unit(cfg) or ""
            return {"ok": True, "rooms": [room(n, await self.state(s, n["entity"]), self.limits, self.unit or "") for n in s["climate"]]}
        if action == "temp":
            lim, want = self.limits.get(entity), _num(value)
            if not climate or not lim or want is None:
                return refused
            t = round(max(lim["min"], min(lim["max"], want)) / lim["step"]) * lim["step"]
            return done(await self.service(s, "climate", "set_temperature", dict(idd, temperature=t)))
        if action == "mode":
            lim = self.limits.get(entity)
            if not climate or not lim or value not in MODES or value not in lim["modes"]:
                return refused
            return done(await self.service(s, "climate", "set_hvac_mode", dict(idd, hvac_mode=value)))
        if action == "fan":
            lim = self.limits.get(entity)
            if not climate or not lim or value not in lim["fans"]:
                return refused
            return done(await self.service(s, "climate", "set_fan_mode", dict(idd, fan_mode=value)))
        if action in ("on", "off"):
            if not climate:
                return refused
            return done(await self.service(s, "climate", "turn_on" if action == "on" else "turn_off", idd))
        if action == "scene":
            sc = next((x for x in s["scenes"] if x["entity"] == entity), None)
            if not sc or OPENS_HOUSE.fullmatch(entity):
                return refused
            # read first: a script or scene Home Assistant names for a garage, gate, door, lock or alarm,
            # or a scene that sets one, never runs from a TV (a failed read runs nothing)
            st = await self.state(s, entity)
            if not st:
                return failed
            a = st.get("attributes") if isinstance(st.get("attributes"), dict) else {}
            if opens_house(entity, a):
                self.refused_scenes.add(entity)
                return refused
            if entity.startswith("scene."):
                members = {}
                for e in scene_members(a):
                    if e.startswith(("cover.", "switch.")) and e not in members:
                        m = await self.state(s, e)
                        if m is None:
                            return failed
                        members[e] = m.get("attributes") if isinstance(m.get("attributes"), dict) else {}
                if scene_opens_house(a, lambda e: members.get(e)):
                    self.refused_scenes.add(entity)
                    return refused
            return done(await self.service(s, sc["entity"].split(".")[0], "turn_on", idd))
        if action == "controls":
            out = []
            for n in s["controls"]:
                r = control(n, await self.state(s, n["entity"]))
                if r.get("ok") or r.get("blocked"):
                    self.read_controls[n["entity"]] = bool(r.get("blocked"))
                out.append(r)
            return {"ok": True, "controls": out}
        if action == "set":
            if not any(c["entity"] == entity for c in s["controls"]) or entity not in self.read_controls:
                return refused
            svc = service_for(entity, value, self.read_controls[entity])
            return done(await self.service(s, svc[0], svc[1], idd)) if svc else refused
        if action == "sensors":
            return {"ok": True, "sensors": [sensor(n, await self.state(s, n["entity"])) for n in s["sensors"]]}
        if action == "history":
            if not any(x["entity"] == entity for x in s["sensors"]):
                return refused
            start = now // HOUR * HOUR - 23 * HOUR
            p = await self.history(s, entity, start, now)
            return failed if p is None else {"ok": True, "start": start, "points": series(hourly_means(p, start, 24))}
        if action == "energy":
            e = s["energy"]
            if not e:
                return refused
            st = await self.state(s, e["entity"])
            if not st:
                return failed
            a = st.get("attributes") or {}
            unit = str(a.get("unit_of_measurement") or "")
            start = midnight(now)
            p = await self.history(s, e["entity"], start, now)
            if p is None:
                return failed
            hours = energy_hours(p, start, now, unit)
            if hours is None:
                return {"ok": False, "error": "unit"}
            o = {"ok": True, "name": e["name"] or str(a.get("friendly_name") or "")[:40], "start": start, "hours": series(hours),
                 "total": round(sum(h or 0 for h in hours) * 100) / 100.0}
            if unit.strip() in ("W", "kW", "MW") and _num(st.get("state")) is not None:
                o.update(power=_num(st.get("state")), power_unit=unit.strip())
            if e["battery"]:
                b = await self.state(s, e["battery"])
                if b and _num(b.get("state")) is not None:
                    o["battery"] = max(0, min(100, round(_num(b.get("state")))))
            return o
        if action == "speakers":
            out = []
            for n in s["speakers"]:
                r = speaker(n, await self.state(s, n["entity"]))
                if r.get("ok"):
                    self.read_speakers[n["entity"]] = r
                out.append(r)
            return {"ok": True, "speakers": out}
        if action == "volume":
            r = self.read_speakers.get(entity)
            v = _num(value)
            if not any(x["entity"] == entity for x in s["speakers"]) or not r or not r.get("can_volume") or v is None:
                return refused
            return done(await self.service(s, "media_player", "volume_set", dict(idd, volume_level=max(0, min(100, int(v))) / 100.0)))
        if action == "playpause":
            r = self.read_speakers.get(entity)
            if not any(x["entity"] == entity for x in s["speakers"]) or not r or not r.get("can_pause"):
                return refused
            return done(await self.service(s, "media_player", "media_play_pause", idd))
        if action == "bell":
            b = s["doorbell"]
            if not b:
                return refused
            st = await self.state(s, b["entity"])
            if not st:
                return failed
            state, ringing = st.get("state"), False
            if b["entity"].startswith("event."):
                at = parse_time(state)
            elif state == "on":
                ringing, at = True, parse_time(st.get("last_changed"))
            else:
                p = await self.history(s, b["entity"], now - 7 * 24 * HOUR, now, 512 * 1024)
                at = last_on(p) if p else None
            o = {"ok": True, "name": b["name"] or str((st.get("attributes") or {}).get("friendly_name") or "")[:40], "ringing": ringing,
                 "camera": b["camera"] is not None, "kept": False}
            if at is not None:
                o["at"] = at
            return o
        if action == "still":
            cam = (s["doorbell"] or {}).get("camera") if entity == "doorbell" else entity
            if not cam or (not any(c["entity"] == cam for c in s["cameras"]) and (s["doorbell"] or {}).get("camera") != cam):
                return refused
            code, data = await self.authed(s, "GET", "/api/camera_proxy/" + cam, None, 3 * 1024 * 1024)
            if code != 200 or not data:
                return failed
            kind = "png" if data[:4] == b"\x89PNG" else "jpeg" if data[:2] == b"\xff\xd8" else None
            if not kind:
                return failed
            return {"ok": True, "src": "data:image/%s;base64,%s" % (kind, base64.b64encode(data).decode())}
        if action == "ringstill":
            return {"ok": False, "error": "none"} if s["doorbell"] else refused
        return refused

    # ---------------- set up from the TV
    async def check(self, url, token):
        tok = str(token or "").strip()
        if not tok:
            # change the ticks later: the token kept on this computer, and only ever with the address
            # kept with it. A blank token with any other address is refused, so the kept token can never
            # be sent to a new host.
            s = self.settings()
            if not s:
                return {"ok": False, "error": "token"}
            asked = clean_base(url) if str(url or "").strip() else s["base"]
            if asked != s["base"]:
                return {"ok": False, "error": "token"}
            base, tok = s["base"], s["token"]
        else:
            base = clean_base(url)
            if not base:
                return {"ok": False, "error": "address"}
        if not TOKEN.fullmatch(tok):
            return {"ok": False, "error": "token"}
        r = await self.list_for({"base": base, "token": tok})
        if r.get("ok"):
            self.pending = (base, tok)
        return r

    async def list_for(self, s):
        """What Home Assistant has that couch-tv can show, read with the given key: { ok, entities } or { ok: False, error }."""
        code, data = await self.authed(s, "GET", "/api/", None, 64 * 1024)
        if code in (401, 403):
            return {"ok": False, "error": "token"}
        if code == -1:
            return {"ok": False, "error": "unreachable"}
        if code != 200 or not data or b"API running" not in data:
            return {"ok": False, "error": "not_ha"}
        code, data = await self.authed(s, "GET", "/api/states", None, 12 * 1024 * 1024)
        if code != 200 or not data:
            return {"ok": False, "error": "unreachable"}
        try:
            lst = pickable(json.loads(data.decode("utf-8", "replace")))
        except ValueError:
            return {"ok": False, "error": "not_ha"}
        self.listed = {e["entity"]: e.get("name") or "" for e in lst}
        return {"ok": True, "entities": lst}

    def rebuilt(self, o):
        """The section to keep, made from what parsed (never the raw JSON from a page): only ids Home
        Assistant listed last, each with the name kept before, else Home Assistant's own name. None when
        nothing was listed yet or it does not check out."""
        ok, s = self.listed, parse(o)
        if ok is None or not s:
            return None
        old = self.settings() or {}
        names = {n["entity"]: n["name"] for k in ("climate", "scenes", "controls", "cameras", "sensors", "speakers") for n in old.get(k) or []}
        name = lambda e, given: (given or names.get(e) or ok.get(e) or "")[:40]  # noqa: E731
        out = {"url": s["base"]}
        if s.get("refresh"):
            out.update(refresh_token=s["refresh"], client_id=s["client"])
        else:
            out["token"] = s["token"]
        for k in ("climate", "scenes", "controls", "cameras", "sensors", "speakers"):
            out[k] = [{"entity": n["entity"], "name": name(n["entity"], n["name"])} for n in s[k] if n["entity"] in ok]
        b = s["doorbell"]
        if b and b["entity"] in ok and (not b["camera"] or b["camera"] in ok):
            out["doorbell"] = dict({"entity": b["entity"], "name": name(b["entity"], b["name"])}, **({"camera": b["camera"]} if b["camera"] else {}))
        e = s["energy"]
        if e and e["entity"] in ok and (not e["battery"] or e["battery"] in ok):
            out["energy"] = dict({"entity": e["entity"], "name": name(e["entity"], e["name"])}, **({"battery": e["battery"]} if e["battery"] else {}))
        return out if parse(out) else None

    def save(self, picks):
        p = self.pending
        if not p:
            s = self.settings()
            if s and s.get("refresh"):
                # signed in from a phone: the same keys stay (never a token from the page)
                return {"ok": True} if self.keep_picks(picks) else {"ok": False, "error": "picks"}
            p = (s["base"], s["token"]) if s else None
        if not p:
            return {"ok": False, "error": "check"}
        o = self.rebuilt(dict(self._picks_of(picks if isinstance(picks, dict) else {}), url=p[0], token=p[1]))
        if not o:
            return {"ok": False, "error": "picks"}
        self._write(o)
        self.limits.clear(); self.read_controls.clear(); self.read_speakers.clear(); self.unit = None; self.refused_scenes.clear()
        return {"ok": True}

    # ---------------- signed in from a phone (bridge/haphone.py)
    @staticmethod
    def _picks_of(o):
        return {k: v for k, v in (o or {}).items() if k not in ("url", "token", "refresh_token", "client_id")}

    def keep_sign_in(self, base, tokens, client):
        """Keeps a sign in made on a phone. The ticks stay when it is the same Home Assistant."""
        r = str(tokens.get("refresh_token") or "")
        if not TOKEN.fullmatch(r):
            return False
        old = self._kept() or {}
        o = dict(self._picks_of(old) if clean_base(old.get("url")) == base else {}, url=base, refresh_token=r, client_id=client)
        if not parse(o):
            return False
        self.remember(r, tokens)
        self._write(o)
        self.pending = None
        self.limits.clear(); self.read_controls.clear(); self.read_speakers.clear(); self.unit = None
        return True

    def keep_picks(self, picks):
        """New ticks from the phone, with the address and key already in use (made on the TV, or config.json's)."""
        s = self.settings()
        if not s or not isinstance(picks, dict):
            return False
        keys = {"url": s["base"]}
        if s.get("refresh"):
            keys.update(refresh_token=s["refresh"], client_id=s["client"])
        else:
            keys["token"] = s["token"]
        o = self.rebuilt(dict(self._picks_of(picks), **keys))
        if not o:
            return False
        self._write(o)
        self.limits.clear(); self.read_controls.clear(); self.read_speakers.clear(); self.unit = None
        return True

    async def disconnect(self):
        """Home Assistant forgets this refresh token (when it is one), then this computer forgets the set up."""
        s = self.settings()
        if s and s.get("refresh"):
            await self.form(s["base"] + "/auth/revoke", {"token": s["refresh"]})
            self.access.pop(s["refresh"], None)
        return self.forget()

    def forget(self):
        self.pending = None
        self.listed = None
        self.refused.clear()
        try:
            os.remove(self._path())
        except OSError:
            pass
        self.limits.clear(); self.read_controls.clear(); self.read_speakers.clear(); self.unit = None; self.refused_scenes.clear()
        return {"ok": True}


ACTIONS = {"climate", "temp", "mode", "fan", "on", "off", "scene", "controls", "set", "sensors", "history", "energy",
           "speakers", "volume", "playpause", "bell", "still", "ringstill"}
