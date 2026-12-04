"""helper.json (the mode and the choices), and the bridge's config.json that Setup writes for it.

helper.json, in Setup's own folder:
    {"v": 1, "mode": "once" | "helper", "autostart": bool, "port": 5400, "pairing_key": "...",
     "allow_sleep": false (keep the computer awake on power for Samsung, LG, Roku), "updates": true,
     "tvs": [{"ip": "192.0.2.20", "kind": "samsung" | "lg" | "roku" | "vidaa" | "panasonic" | "philips" | "vizio" | "tivo", "name": "Living room TV"}]}

"tvs" holds only the TVs that need the helper (Samsung, LG, Roku, VIDAA, Panasonic, Philips, VIZIO, TiVo OS). Android TVs come from known-tvs.json,
which Setup already keeps. The pairing key is made once and kept, so the phone remote stays paired.
"""
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

from .. import paths

_LOCK = threading.RLock()     # the helper's watcher threads and its tick both write the wake list
FILE = "helper.json"
BRIDGE_FILE = "helper-bridge-config.json"
MODES = ("once", "helper")
KINDS = ("samsung", "lg", "roku", "vidaa", "panasonic", "philips", "vizio", "tivo")
DEFAULT_PORT = 5400
# the port a TV of each kind answers on, so the menu can say "ready" without asking the bridge
TV_PORTS = {"android": 5555, "samsung": 8002, "lg": 3001, "roku": 8060, "vidaa": 36669, "panasonic": 55000, "philips": 1926,
            "vizio": 7345, "tivo": 56789}


def _dir(data=None):
    return Path(data) if data else paths.data()


def default():
    return {"v": 1, "mode": "once", "autostart": False, "port": DEFAULT_PORT, "pairing_key": "", "tvs": [],
            "allow_sleep": False, "updates": True, "declined": False, "wake_tvs": [],
            "wake_autostart": False, "wake_unticked": []}


def load(data=None):
    cfg = default()
    try:
        raw = json.loads((_dir(data) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return cfg
    if not isinstance(raw, dict):
        return cfg
    if raw.get("mode") in MODES:
        cfg["mode"] = raw["mode"]
    cfg["autostart"] = raw.get("autostart") is True
    cfg["allow_sleep"] = raw.get("allow_sleep") is True
    cfg["updates"] = raw.get("updates") is not False
    cfg["wake_autostart"] = raw.get("wake_autostart") is True    # the "Keep this computer on" tick made the start up item
    un = raw.get("wake_unticked")
    cfg["wake_unticked"] = [str(k)[:60] for k in un if isinstance(k, str)][-40:] if isinstance(un, list) else []
    cfg["declined"] = raw.get("declined") is True      # the person turned the helper off themselves: Setup never turns it on again by itself
    port = raw.get("port")
    if isinstance(port, int) and not isinstance(port, bool) and 1024 <= port <= 65535:
        cfg["port"] = port
    key = raw.get("pairing_key")
    if isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_-]{12,128}", key):
        cfg["pairing_key"] = key
    cfg["tvs"] = clean_tvs(raw.get("tvs"))
    cfg["wake_tvs"] = clean_wake_tvs(raw.get("wake_tvs"))
    return cfg


def clean_wake_tvs(tvs):
    """Android and Google TVs the helper opens Couch TV on when they wake (wakewatch.py). Each: ip, name, route ("tcp" or "tls"),
    port, watch (set up with the Home button watch), and key, sid, heard (how the TV is found again when its address changes)."""
    out, seen = [], set()
    for t in tvs if isinstance(tvs, list) else []:
        if not isinstance(t, dict):
            continue
        ip = str(t.get("ip") or "")
        if not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip) or ip in seen:
            continue
        seen.add(ip)
        port = t.get("port")
        port = port if isinstance(port, int) and not isinstance(port, bool) and 1 <= port <= 65535 else 5555
        row = {"ip": ip, "route": "tls" if t.get("route") == "tls" else "tcp", "port": port,
               "name": re.sub(r"[\x00-\x1f\x7f<>]", "", str(t.get("name") or ""))[:40] or "TV"}
        if t.get("link") == "rejected":
            row["link"] = "rejected"      # the TV turned the key down: Setup says so (wakewatch.py)
        if t.get("watch") is True:
            row["watch"] = True           # Setup set this TV up with the Home button watch: the helper puts it back if Android drops it
        if t.get("watch_off") is True:
            row["watch_off"] = True       # the TV keeps switching the watch off (wakewatch.py): Setup and the menu say so
        if isinstance(t.get("at"), int) and not isinstance(t.get("at"), bool) and t["at"] > 0:
            row["at"] = t["at"]           # when Setup saved this TV: the helper asks the TV again when it changes
        for k in ("key", "sid", "heard"):
            v = re.sub(r"[\x00-\x1f\x7f<>]", "", str(t.get(k) or ""))[:60]
            if v:
                row[k] = v
        out.append(row)
    return out


def clean_tvs(tvs):
    out, seen = [], set()
    for t in tvs if isinstance(tvs, list) else []:
        if not isinstance(t, dict) or t.get("kind") not in KINDS:
            continue
        ip = str(t.get("ip") or "")
        if not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip) or ip in seen:
            continue
        seen.add(ip)
        name = re.sub(r"[\x00-\x1f\x7f<>]", "", str(t.get("name") or ""))[:40] or t["kind"].capitalize() + " TV"
        out.append({"ip": ip, "kind": t["kind"], "name": name})
    return out


def _write_private(path, text):
    """Created owner only from the start (the pairing key is in these files), not chmod after the write."""
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, 0o600)


def save(cfg, data=None):
    p = _dir(data) / FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:       # the helper's threads and its tick save the same file: one at a time, each with its own temp file
        tmp = p.with_name("%s.%d.%d.tmp" % (p.stem, os.getpid(), threading.get_ident()))
        _write_private(tmp, json.dumps(cfg, indent=2))
        os.replace(tmp, p)
    return p


def turn_on(autostart=False, data=None):
    """Mode "helper", with a pairing key made on the first time and kept after."""
    cfg = load(data)
    cfg["mode"] = "helper"
    cfg["declined"] = False
    cfg["autostart"] = bool(autostart)
    cfg["pairing_key"] = cfg["pairing_key"] or secrets.token_urlsafe(18)
    save(cfg, data)
    return cfg


def turn_off(data=None):
    """Mode "once" and no start with the computer. The TV and its apps are not touched."""
    cfg = load(data)
    cfg["mode"] = "once"
    cfg["autostart"] = False
    cfg["declined"] = True
    save(cfg, data)
    return cfg


def add_tv(ip, kind, name="", data=None):
    cfg = load(data)
    cfg["tvs"] = clean_tvs([t for t in cfg["tvs"] if t["ip"] != ip] + [{"ip": ip, "kind": kind, "name": name}])
    save(cfg, data)
    return cfg


def bridge_tv_id(known, cfg, ip):
    """The id the bridge gives the TV at this address in bridge_tvs (its ?tv= name), or None."""
    for row in bridge_tvs(known, cfg):
        if row.get("ip") == ip:
            return row["id"]
    return None


def bridge_tvs(known, cfg):
    """The bridge's "tvs" list: the Android TVs Setup set up (known-tvs.json) and the helper's own TVs."""
    rows, used = [], set()

    def tv_id(name):
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "tv"
        n, cand = 2, base
        while cand in used:
            cand, n = f"{base}-{n}", n + 1
        used.add(cand)
        return cand

    for ip, k in sorted((known or {}).items()):
        # "?<key>": a TV whose address another TV took, kept until it is found again (no address to use)
        if not isinstance(k, dict) or not (k.get("route") or k.get("kind")) or str(ip).startswith("?"):
            continue
        name = k.get("room") or k.get("name") or "TV"
        row = {"id": tv_id(name), "name": name, "label": name, "ip": ip, "adb_port": 5555,
               "wake_on_lan": True, "paired": False}
        if k.get("kind") == "fire":
            row["adb_only"] = True
        rows.append(row)
    for t in cfg["tvs"]:
        rows.append({"id": tv_id(t["name"]), "name": t["name"], "label": t["name"], "ip": t["ip"], "kind": t["kind"]})
    return rows


def bridge_config(known, cfg):
    """What the bridge reads (COUCH_CONFIG). The pairing key is on, so the phone remote needs the code."""
    tvs = bridge_tvs(known, cfg)
    out = {"bridge": {"port": cfg["port"], "pairing_key": cfg["pairing_key"]},
           "default_tv": tvs[0]["id"] if tvs else "tv", "tvs": tvs or [{"id": "tv", "name": "TV", "label": "TV", "ip": "SET_YOUR_TV_IP"}],
           "home": {"look": "night"}, "phone_remote": True, "ask": {"enabled": False}}
    matter = {}
    node = _own_node()
    if node:
        matter["node"] = node               # N13: the Node.js Setup fetched into this folder, when the computer has no usable one
    svc = _own_service()
    if svc:
        matter["service_dir"] = svc         # N13b: the Matter controller Setup installed into this folder (the app's own is read only)
    if matter:
        out["matter"] = matter
    return out


def _own_service():
    try:
        from .. import mattersrv
        return mattersrv.for_bridge()
    except Exception:
        return None


def _own_node():
    try:
        from .. import nodejs
        return nodejs.for_bridge()
    except Exception:
        return None


def write_bridge_config(known, cfg, data=None):
    p = _dir(data) / BRIDGE_FILE
    _write_private(p, json.dumps(bridge_config(known, cfg), indent=2))
    return p


def add_wake_tv(entry, data=None):
    """An Android or Google TV for the helper to open Couch TV on. A TV already there (same key, or same address) is replaced.
    A save from Setup carries a new "at", so the helper asks the TV again at once (and the "rejected" note is cleared)."""
    with _LOCK:
        cfg = load(data)
        entry = dict(entry)
        if "at" not in entry:
            entry["at"] = int(time.time())
            entry.pop("link", None)
        key = entry.get("key")
        old = [t for t in cfg["wake_tvs"] if t["ip"] == entry.get("ip") or (key and t.get("key") == key)]
        if any(t.get("watch") for t in old):
            entry["watch"] = True         # Setup saved this TV again while the watch was dropped: what was seen is kept
        keep = [t for t in cfg["wake_tvs"] if t["ip"] != entry.get("ip") and not (key and t.get("key") == key)]
        cfg["wake_tvs"] = clean_wake_tvs(keep + [entry])
        cfg["wake_unticked"] = [k for k in cfg["wake_unticked"] if k not in (key, entry.get("ip"))]    # ticked again: asked for by the person
        save(cfg, data)
        return cfg


def move_wake_tv(was_ip, entry, data=None):
    """A TV came back on a new address, in one step so nothing else's save lands in between."""
    with _LOCK:
        cfg = load(data)
        key, new = entry.get("key"), entry.get("ip")
        keep = [t for t in cfg["wake_tvs"] if t["ip"] not in (was_ip, new) and not (key and t.get("key") == key)]
        cfg["wake_tvs"] = clean_wake_tvs(keep + [entry])
        save(cfg, data)
        return cfg


def mark_wake_link(ip, rejected, data=None):
    """Note in the file whether the TV turned the key down, so Setup can say so. Writes only when it changes."""
    with _LOCK:
        cfg = load(data)
        changed = False
        for t in cfg["wake_tvs"]:
            if t["ip"] == ip and (t.get("link") == "rejected") != bool(rejected):
                if rejected:
                    t["link"] = "rejected"
                else:
                    t.pop("link", None)
                changed = True
        if changed:
            save(cfg, data)
        return changed


def mark_wake_seen_watch(ip, data=None):
    """The helper saw Couch TV's watch listed on this TV: kept in the file, so a TV saved by an older Setup is repaired too."""
    with _LOCK:
        cfg = load(data)
        changed = False
        for t in cfg["wake_tvs"]:
            if t["ip"] == ip and not t.get("watch"):
                t["watch"] = True
                changed = True
        if changed:
            save(cfg, data)
        return changed


def remember_untick(key_or_ip, data=None):
    """The person unticked Keep this computer on for this TV: setup does not apply it again by itself until they tick it."""
    with _LOCK:
        cfg = load(data)
        k = str(key_or_ip or "")[:60]
        if k and k not in cfg["wake_unticked"]:
            cfg["wake_unticked"] = (cfg["wake_unticked"] + [k])[-40:]
            save(cfg, data)
        return cfg


def was_unticked(key, ip, data=None):
    cfg = load(data)
    return bool((key and key in cfg["wake_unticked"]) or (ip and ip in cfg["wake_unticked"]))


def bridge_state_path(data=None):
    return _dir(data) / "bridge-state.json"


def read_bridge_state(data=None):
    """What the helper's bridge is doing this run: {"port": n, "external": bool}. Written by the helper at start; Setup reads it."""
    try:
        raw = json.loads(bridge_state_path(data).read_text(encoding="utf-8"))
        port = raw.get("port")
        return {"port": port if isinstance(port, int) and 1024 <= port <= 65535 else None, "external": raw.get("external") is True}
    except (OSError, ValueError, AttributeError):
        return {"port": None, "external": False}


def bridge_target(cfg=None, data=None):
    """(port, external): where the helper's bridge answers this run, and whether that bridge is somebody else's (then nothing is sent to it)."""
    cfg = cfg or load(data)
    st = read_bridge_state(data)
    return st["port"] or cfg["port"], st["external"]


def write_bridge_state(port, external, data=None):
    try:
        bridge_state_path(data).write_text(json.dumps({"port": int(port), "external": bool(external)}), encoding="utf-8")
    except OSError:
        pass


def mark_wake_watch(ip, off, data=None):
    """Note in the file whether the TV keeps switching Couch TV's Home button watch off, so Setup can say so. Writes only when it changes."""
    with _LOCK:
        cfg = load(data)
        changed = False
        for t in cfg["wake_tvs"]:
            if t["ip"] == ip and bool(t.get("watch_off")) != bool(off):
                if off:
                    t["watch_off"] = True
                else:
                    t.pop("watch_off", None)
                changed = True
        if changed:
            save(cfg, data)
        return changed


def remove_wake_tv(ip=None, key=None, data=None):
    with _LOCK:
        cfg = load(data)
        cfg["wake_tvs"] = [t for t in cfg["wake_tvs"] if not ((ip and t["ip"] == ip) or (key and t.get("key") == key))]
        save(cfg, data)
        return cfg


def needs_helper(kind):
    """Samsung, LG, Roku, VIDAA, Panasonic, Philips, VIZIO and TiVo OS TVs only open Couch TV through the helper."""
    return kind in KINDS
