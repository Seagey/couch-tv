"""Find what is on the home Wi-Fi for the "Connect everything" step.

Read-only: it only listens and asks mDNS questions (the same mdns.browse Setup already uses), plus the
AirTouch broadcast and Home Assistant name guess Setup already does. Nothing is paired, signed in to or sent.

scan() returns a list of things, one per kind:
  {kind, name, count, devices, address, local, state, step}
`address` and `local` stay on this computer. Use public() before anything leaves it.
"""
import re
import threading
import time

from .. import mdns

LOCAL = ".local."
SERVICES = {
    "_home-assistant._tcp": "home_assistant",
    "_hue._tcp": "hue",
    "_sonos._tcp": "sonos",
    "_googlecast._tcp": "chromecast",
    "_airplay._tcp": "airplay",
    "_raop._tcp": "airplay",
    "_matter._tcp": "matter",
    "_matterc._udp": "matter",
}
ORDER = ["home_assistant", "hue", "sonos", "chromecast", "airplay", "matter"]
LABEL = {
    "home_assistant": "Home Assistant",
    "hue": "Philips Hue",
    "sonos": "Sonos speakers",
    "chromecast": "Chromecast",
    "airplay": "AirPlay speakers",
    "matter": "Matter devices",
}
STEPS = {
    "home_assistant": {"label": "Sign in once", "action": "ha_sign_in"},
    "hue": {"label": "Press the button on the Hue bridge", "action": "hue_press_button"},
    "matter": {"label": "Enter the pairing code", "action": "matter_code"},
}
NOT_SPEAKER = re.compile(r"\b(apple tv|macbook|i?mac|mac (mini|studio|pro)|iphone|ipad)\b", re.I)
SAFE_NAME = re.compile(r"^[A-Za-z0-9 ._'()&-]{1,40}$")
PRIVATE_BITS = re.compile(r"(\d{1,3}\.){3}\d{1,3}|https?://|[0-9a-f]{2}(:[0-9a-f]{2}){5}", re.I)


def _kind_of(service):
    s = str(service or "").lower().rstrip(".")
    if s.endswith(".local"):
        s = s[:-6]
    return SERVICES.get(s)


def _clean_name(raw):
    name = " ".join(str(raw or "").split("@", 1)[-1].replace("\\032", " ").split())[:40]
    if not name or not SAFE_NAME.match(name) or PRIVATE_BITS.search(name):
        return ""
    return name


def _ha_base(h):
    from .. import smarthome
    t = h.get("txt") or {}
    base = smarthome.clean_base(t.get("internal_url") or t.get("base_url") or "")
    if not base and h.get("ip"):
        base = smarthome.clean_base("http://%s:%s" % (h["ip"], h.get("port") or 8123))
    return base


def _from_heard(heard, ha_base=_ha_base):
    """Fold mDNS answers into one entry per device, merging repeats (several network cards,
    AirPlay and RAOP for the same speaker, the same cast device answering twice)."""
    kinds = {}
    for h in heard or []:
        if not isinstance(h, dict):
            continue
        kind = _kind_of(h.get("service"))
        if not kind:
            continue
        txt = h.get("txt") or {}
        ip = h.get("ip") or None
        raw = h.get("name") or h.get("instance") or ""
        if kind == "chromecast":
            name = _clean_name(txt.get("fn") or "")
            key = (txt.get("id") or name or str(raw)).lower()
        elif kind in ("airplay", "sonos"):
            name = _clean_name(raw) if kind == "airplay" else ""
            if kind == "airplay" and (not name or NOT_SPEAKER.search(name)):
                continue
            key = (name or str(raw)).lower() if kind == "airplay" else (str(raw) or ip or "").lower()
        elif kind == "home_assistant":
            name = _clean_name(txt.get("location_name") or "") or LABEL[kind]
            key = (ha_base(h) or ip or name).lower()
        elif kind == "matter":
            name = ""
            key = (str(raw) or ip or "").lower() + ("|c" if str(h.get("service", "")).startswith("_matterc") else "")
        else:
            name = ""
            key = (ip or str(raw)).lower()
        dev = kinds.setdefault(kind, {})
        if key in dev:
            continue
        local = {"ip": ip, "port": h.get("port")}
        if kind == "home_assistant":
            local["base"] = ha_base(h)
        if kind == "matter":
            local["waiting"] = str(h.get("service", "")).startswith("_matterc")
        dev[key] = {"name": name, "local": local}
    return kinds


def _thing(kind, devs, is_connected):
    items = list(devs.values())
    first = items[0]["local"] if items else {}
    names = [i["name"] for i in items if i["name"]]
    if kind == "home_assistant":
        address = first.get("base") or first.get("ip")
    else:
        address = first.get("ip")
    state, step = "ready", None
    if is_connected:
        state = "connected"
    elif kind in STEPS:
        if kind != "matter" or any(i["local"].get("waiting") for i in items):
            state, step = "needs_step", dict(STEPS[kind])
    count = len(items)
    if kind == "matter":
        count = len({k for k in devs})
    return {
        "kind": kind,
        "name": LABEL[kind],
        "count": count,
        "devices": names[:24],
        "address": address,
        "local": {"addresses": [i["local"].get("ip") for i in items if i["local"].get("ip")][:24],
                  "ports": [i["local"].get("port") for i in items][:24],
                  "base": first.get("base")},
        "state": state,
        "step": step,
    }


def setup_connected():
    """What Setup already has connected, read from memory only (no network): {kind: bool}."""
    try:
        from .. import smarthome
        v = smarthome.view()
        return {"home_assistant": bool(v.get("ha")), "hue": bool(v.get("hue"))}
    except Exception:
        return {}


def _default_airtouch():
    from .. import smarthome
    return smarthome._airtouch_udp(2.0)


def _default_ha_guess():
    from .. import smarthome
    for guess in ("http://homeassistant.local:8123", "http://homeassistant:8123"):
        try:
            if smarthome._probe_ha(guess):
                return guess
        except Exception:
            pass
    return None


def scan(timeout_s=6, browse=None, airtouch=None, ha_guess=None, connected=None):
    """Everything findable on the Wi-Fi, in one total timeout. Looks run in parallel; one that is
    still going when time is up is left out, and the rest are returned. Never raises."""
    browse = browse or mdns.browse
    airtouch = airtouch or _default_airtouch
    ha_guess = ha_guess or _default_ha_guess
    connected = connected or setup_connected
    out = {}
    wait = max(0.5, float(timeout_s) - 0.7)
    services = [s + LOCAL for s in SERVICES]

    def run(name, fn):
        try:
            out[name] = fn()
        except Exception:
            pass

    jobs = {
        "mdns": lambda: browse(services, wait),
        "airtouch": lambda: airtouch(),
        "ha": lambda: ha_guess(),
    }
    threads = [threading.Thread(target=run, args=(n, f), daemon=True, name="connectall-" + n) for n, f in jobs.items()]
    end = time.monotonic() + float(timeout_s)
    for t in threads:
        t.start()
    for t in threads:
        t.join(max(0.0, end - time.monotonic()))
    kinds = _from_heard(list(out.get("mdns") or []))
    guess = out.get("ha")
    if guess and "home_assistant" not in kinds:
        kinds["home_assistant"] = {guess: {"name": LABEL["home_assistant"], "local": {"ip": None, "port": None, "base": guess}}}
    try:
        have = dict(connected() or {})
    except Exception:
        have = {}
    things = [_thing(k, kinds[k], bool(have.get(k))) for k in ORDER if kinds.get(k)]
    # AirTouch air con: Setup finds it already, so list it too (address kept local)
    ats = [a for a in (out.get("airtouch") or []) if a]
    if ats:
        things.append({"kind": "airtouch", "name": "AirTouch air con", "count": len(ats), "devices": [],
                       "address": ats[0], "local": {"addresses": ats[:4], "ports": [], "base": None},
                       "state": "connected" if have.get("airtouch") else "ready", "step": None})
    return things


def public(things):
    """The copy that may leave this computer: no address, no ports, no local details, nothing that
    looks like an address in a name."""
    keep = ("kind", "name", "count", "devices", "state", "step", "detail")
    out = []
    for t in things or []:
        c = {k: t[k] for k in keep if k in t}
        if "devices" in c:
            c["devices"] = [d for d in c["devices"] if not PRIVATE_BITS.search(str(d))]
        if c.get("step"):
            c["step"] = {"label": c["step"].get("label"), "action": c["step"].get("action")}
        out.append(c)
    return out
