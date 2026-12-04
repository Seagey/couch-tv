# home_networks(), answers() and the /24 scan are adapted from couch-tv-setup by killy10o10
# (couchtv_setup/finder.py). MIT License, Copyright (c) 2026 killy10o10. See setup-app/THIRD-PARTY.md.
# The mDNS names, the Wireless debugging ports and look() (scripts/check-tv.py's knock) are couch-tv's.
"""Finds TVs on this Wi-Fi and says what each one is. It only asks and listens: it opens and closes
a connection to a few ports and hears what TVs announce, so nothing shows on any TV and nothing
changes.
"""
import hashlib
import ipaddress
import json
import re
import socket
import struct
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from . import errors, mdns, netinfo
from .tv import TvError

ANDROID_REMOTE = "_androidtvremote2._tcp.local."
ADB_CONNECT = "_adb-tls-connect._tcp.local."
ADB_PAIRING = "_adb-tls-pairing._tcp.local."
ADB_PLAIN = "_adb._tcp.local."
GOOGLECAST = "_googlecast._tcp.local."
SCAN_PORTS = (5555, 6466)

PORTS = {
    5555: "adb", 6466: "android_remote", 6467: "android_remote",
    8001: "samsung", 8002: "samsung", 3000: "lg", 3001: "lg", 8060: "roku", 8009: "cast",
}


# The other TV systems a computer at home can open Couch TV on (the ports scripts/check-tv.py knocks on). They are knocked only on the
# addresses that already said something (a DIAL answer, an announcement, a TV seen before), never across the whole network.
OTHER_PORTS = {36669: "vidaa", 36668: "vidaa", 1925: "philips", 1926: "philips", 7345: "vizio", 9000: "vizio",
               55000: "panasonic", 56789: "tivo"}
HELPER_PLATFORM = {"samsung": "Tizen", "lg": "webOS", "roku": "Roku OS", "vidaa": "VIDAA", "panasonic": "Panasonic", "philips": "Philips",
                   "vizio": "VIZIO", "tivo": "TiVo OS"}
PLATFORM_HELPER = {v: k for k, v in HELPER_PLATFORM.items()}
CLASSIFY_ORDER = ("vidaa", "philips", "vizio", "panasonic", "tivo")      # scripts/check-tv.py's order


def classify_other(open_ports, vizio_ok=None):
    """The kind of TV a computer at home can open Couch TV on, from the ports one address answers on, in check-tv.py's order:
    "vidaa", "philips", "vizio", "panasonic", "tivo" or None. Port 9000 and 7345 count only when `vizio_ok` (the answer looked like a VIZIO's
    SmartCast). Not for a TV that also answers like Android, Samsung, LG or Roku (the caller leaves those out)."""
    ports = set(open_ports or ())
    for kind in CLASSIFY_ORDER:
        mine = {p for p, k in OTHER_PORTS.items() if k == kind}
        if not ports & mine:
            continue
        if kind == "vizio" and not vizio_ok:
            continue
        return kind
    return None


_primary_ip = netinfo.primary_ip
MAX_HOME_NETWORKS = 4
SMALLEST_PREFIX = 22   # the biggest network scanned is a /22 (1022 addresses)


def network_for(ip, prefix):
    """The network to scan for one address of this computer: its own netmask (a /24 when the system did
    not say), never bigger than a /22, nothing for a single-address or point-to-point link, and nothing
    when the "address" is the network or broadcast address itself."""
    try:
        addr = ipaddress.ip_address(ip)
    except (TypeError, ValueError):
        return None
    if addr.version != 4 or not addr.is_private or addr.is_loopback or addr.is_link_local:
        return None
    prefix = 24 if prefix is None else max(int(prefix), SMALLEST_PREFIX)
    if prefix > 30:
        return None
    net = ipaddress.ip_network(f"{addr}/{prefix}", strict=False)
    if addr in (net.network_address, net.broadcast_address):
        return None
    return net


def home_networks():
    """The home networks this computer is on, the one it uses first: each with its own netmask, capped
    at a /22, private ranges only. (The broadcast address in the interface listing is never read as an
    address of this computer, so a /22 is scanned whole and not as 4.x and 7.x.)"""
    nets = []
    for ip, prefix in netinfo.interfaces():
        net = network_for(ip, prefix)
        if net is None or any(net.subnet_of(n) for n in nets):
            continue
        nets = [n for n in nets if not n.subnet_of(net)] + [net]
    return nets[:MAX_HOME_NETWORKS]


def knock(ip, port, timeout=0.5):
    """0 when the address answers on that port, otherwise the error (an OSError with `dest` set)."""
    try:
        with socket.create_connection((str(ip), port), timeout=timeout):
            return 0
    except OSError as e:
        e.dest = str(ip)
        return e


def answers(ip, port, timeout=0.5):
    return knock(ip, port, timeout) == 0


def blocked(exc):
    """The page's plain words for this computer blocking the app from the home network."""
    return TvError(errors.blocked_message(), errors.LOCAL_NETWORK_CODE, errors.detail(exc))


def _browse(services, wait):
    """mdns.browse, but a Local Network block becomes the plain message; any other send failure just
    means nothing was heard."""
    try:
        return mdns.browse(services, wait)
    except OSError as e:
        if errors.is_local_network_block(e):
            raise blocked(e) from e
        return []


def is_home_address(ip):
    """Only private home addresses are ever knocked on or connected to."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.version == 4 and a.is_private and not a.is_loopback and not a.is_link_local and not a.is_multicast


def knocks_blocked(results, share=0.9):
    """True when nearly every knock on the home network failed at once with "No route to host" or
    "Operation not permitted" while the internet route is there: what a Mac does with Local Network
    switched off. A TV that is off times out instead, and a computer that is on but closed refuses."""
    fails = [r for r in results if r]
    if len(fails) < 4:
        return False
    hits = [r for r in fails if getattr(r, "errno", None) in errors.BLOCK_ERRNOS]
    return len(hits) >= share * len(fails) and errors.has_default_route()


SERVICES = [ANDROID_REMOTE, GOOGLECAST, ADB_CONNECT, ADB_PAIRING, ADB_PLAIN]
_SVC = {s: s.rstrip(".").lower() for s in SERVICES}

# ---- is it really ADB on 5555? (only reads the TV's first answer; nothing shows on the TV) ----

A_CNXN, A_AUTH, A_STLS = 0x4E584E43, 0x48545541, 0x534C5453


def cnxn_packet():
    """The first message any ADB client sends: CONNECT, version 0x01000001, 256 KB, "host::". It holds
    no key, so the TV never asks "Allow USB debugging?" because of it."""
    import struct
    payload = b"host::\x00"
    return struct.pack("<6I", A_CNXN, 0x01000001, 256 * 1024, len(payload), sum(payload) & 0xFFFFFFFF,
                       A_CNXN ^ 0xFFFFFFFF) + payload


def is_adb_answer(header):
    """True when the first 24 bytes back are an ADB message: AUTH (it wants a key), CNXN (it let us in,
    an emulator or a TV that remembers nothing) or STLS (it wants TLS). The magic must match."""
    import struct
    if len(header) < 24:
        return False
    cmd, _, _, length, _, magic = struct.unpack("<6I", header[:24])
    return cmd in (A_CNXN, A_AUTH, A_STLS) and magic == cmd ^ 0xFFFFFFFF and length <= 1 << 20


def _handshake_once(ip, port, timeout):
    """One try: "adb" (a real ADB answer), "other" (some other service answered), "eof" (it closed on us
    without a word) or "silent" (no answer in time, or the connection broke)."""
    try:
        with socket.create_connection((str(ip), port), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall(cnxn_packet())
            got = b""
            while len(got) < 24:
                part = s.recv(24 - len(got))
                if not part:
                    break
                got += part
            if not got:
                return "eof"
            if not is_adb_answer(got):
                return "other"
            _read_banner(s, ip, got)
            return "adb"
    except OSError:
        return "silent"


BANNERS = {}   # {ip: "Brand Model"} from a TV that let us in at once (CNXN): its own getprop words


def banner_name(payload):
    """The TV's brand and model from an ADB CONNECT banner ("device::ro.product.name=...;ro.product.model=...;"),
    or None. Only what the TV says about itself; nothing is asked."""
    text = payload.decode("utf-8", "replace") if isinstance(payload, bytes) else str(payload or "")
    props = dict(kv.split("=", 1) for kv in text.split("::", 1)[-1].split(";") if "=" in kv)
    model, brand = _clean(props.get("ro.product.model")), _clean(props.get("ro.product.brand") or props.get("ro.product.manufacturer"))
    if not model:
        return None
    return model if not brand or brand.lower() in model.lower() else _clean(brand.capitalize() + " " + model)


def _read_banner(sock, ip, header):
    import struct as _s
    try:
        cmd, _, _, length, _, _ = _s.unpack("<6I", header[:24])
        if cmd != A_CNXN or not 0 < length <= 4096:
            return
        data = b""
        while len(data) < length:
            part = sock.recv(length - len(data))
            if not part:
                break
            data += part
        name = banner_name(data)
        if name:
            BANNERS[str(ip)] = name
    except Exception:
        pass


HANDSHAKE_TRIES = ((1.5, 0.0), (3.0, 0.4))   # (timeout, pause before it): a TV that was slow gets a second go


def adb_handshake(ip, port=5555, timeout=1.5, tries=None):
    """Says CONNECT and reads the reply header, then hangs up. It never sends a key or a command, so
    nothing happens on the TV. Used only to tell a real ADB port from anything else on 5555.
    True: it is ADB. False: something else answered (or it closed twice without a word). None: no
    answer either time, so nobody can say. A slow answer gets one more try."""
    seen = []
    for t, pause in (tries or ((timeout, 0.0),) + HANDSHAKE_TRIES[1:]):
        if pause:
            time.sleep(pause)
        r = _handshake_once(ip, port, t)
        seen.append(r)
        if r in ("adb", "other"):
            break
    if "adb" in seen:
        return True
    if "other" in seen or seen.count("eof") == len(seen):
        return False
    return None


def adb_serial(instance_label):
    """The serial in a Wireless debugging announcement ("adb-<serial>-<random>"), or None."""
    m = re.match(r"^adb-([A-Za-z0-9._:-]+?)-[A-Za-z0-9]{6}$", instance_label or "")
    return m.group(1) if m else None


def _clean(s, n=40):
    s = re.sub(r"[\x00-\x1f\x7f<>]", "", str(s or "")).strip()
    return s[:n] or None


def merge(heard, knocks, dial=None, known=None, confirmed=None, others=None):
    """One row per TV from everything heard, by address. Pure, so it is tested without a network.
    heard: mdns.browse records; knocks: [(ip, port)] that answered; dial: {ip: name};
    known: {ip: {"name", "kind", "route", "room"}} from earlier runs; confirmed: {ip: True/False} from
    adb_handshake. Each row says how far the TV is from ready:
    - "ready": ADB answers (5555 confirmed by adb_handshake, or Wireless debugging on a TV this computer paired before);
    - "code": the TV shows "Pair device with pairing code" right now (type the 6 numbers);
    - "pair": Wireless debugging is on, not paired with this computer yet;
    - "switch": the TV is there but debugging is off (1 step on the TV)."""
    dial, known, confirmed, others = dial or {}, known or {}, confirmed or {}, others or {}
    rows = {}

    def row(ip):
        return rows.setdefault(ip, {"ip": ip, "name": None, "model": None, "ports": [], "wireless_debugging": None,
                                    "pairing_port": None, "serial": None, "remote": False, "cast": False})
    for r in heard:
        ip = r.get("ip")
        if not ip or not is_home_address(ip):
            continue
        t = row(ip)
        svc, txt = r.get("service"), r.get("txt") or {}
        if svc == _SVC[ANDROID_REMOTE]:
            t["remote"] = True
            t["name"] = t["name"] or _clean(r.get("name"))
        elif svc == _SVC[GOOGLECAST]:
            t["cast"] = True
            t["name"] = t["name"] or _clean(txt.get("fn"))
            t["model"] = t["model"] or _clean(txt.get("md"))
        elif svc == _SVC[ADB_CONNECT]:
            t["wireless_debugging"] = r.get("port")
            t["serial"] = t["serial"] or adb_serial(r.get("name"))
        elif svc == _SVC[ADB_PAIRING]:
            t["pairing_port"] = r.get("port")
        elif svc == _SVC[ADB_PLAIN]:
            if r.get("port") and r["port"] not in t["ports"]:
                t["ports"].append(r["port"])
    for h, p in knocks:
        t = row(str(h))
        if p not in t["ports"]:
            t["ports"].append(p)
    for ip in others:
        if is_home_address(ip):
            row(ip)
    # a TV that only answered DIAL: listed when its maker says it is a TV system this app knows
    for ip, d in dial.items():
        if ip not in rows and is_home_address(ip) and other_platform(d):
            row(ip)
    out = []
    for ip, t in rows.items():
        d = dial.get(ip)
        d = d if isinstance(d, dict) else ({"name": d} if d else {})
        t["announced"] = None if t["name"] else _clean(d.get("name"))
        # the TV is found by its name (or its serial), not by the address it had last time
        k, was = known_for(t, known)
        k = k or {}
        t["moved_from"] = was if was and was != ip else None
        t["model"] = t["model"] or d.get("model")
        t["maker"] = d.get("maker")
        t["other"] = None if (t["remote"] or t["wireless_debugging"] or t["pairing_port"]) else other_platform(d)
        state = confirmed.get(ip, True)   # True: ADB. False: something else. None: nobody could say
        t["adb_5555"] = 5555 in t["ports"] and state is True
        # port 5555 open but the check got no answer: kept in the list, never Ready
        t["adb_unconfirmed"] = 5555 in t["ports"] and state is None
        t["android"] = bool(t["remote"] or 6466 in t["ports"] or t["adb_5555"] or t["adb_unconfirmed"]
                            or t["wireless_debugging"] or t["pairing_port"])
        if t["cast"] and not (t["remote"] or t["adb_5555"] or t["adb_unconfirmed"] or t["wireless_debugging"] or t["pairing_port"]):
            t["android"] = False   # a speaker or a plain Chromecast says Cast too; only a TV says more
        kind = others.get(ip)
        if kind and not t["other"] and not t["android"] and not (set(t["ports"]) & {8001, 8002, 3000, 3001, 8060}):
            t["other"] = HELPER_PLATFORM.get(kind)
        if t["other"]:
            t["android"] = False
        t["helper_kind"] = PLATFORM_HELPER.get(t["other"]) if t["other"] else None   # the kind the Couch TV Helper knows this TV as
        t["known"] = k or None
        t["label"] = friendly_name(t, k)
        if t["other"]:
            t["status"] = "other"   # found: it takes Couch TV through the Couch TV Helper (helper_kind)
        elif t["adb_5555"] or (t["wireless_debugging"] and k.get("route") == "tls"):
            t["status"] = "ready"
        elif t["pairing_port"]:
            t["status"] = "code"
        elif t["wireless_debugging"]:
            t["status"] = "pair"
        else:
            t["status"] = "switch"
        out.append(t)
    order = {"ready": 0, "code": 1, "pair": 2, "switch": 3, "other": 4}
    out = [t for t in out if t["android"] or t["other"]]
    return sorted(out, key=lambda t: (order[t["status"]], socket.inet_aton(t["ip"])))


def serial_id(serial):
    """A short hash of a TV's serial: enough to know the TV again on this computer, never the serial itself."""
    serial = str(serial or "").strip()
    return hashlib.sha256(f"couchtv-serial|{serial}".encode()).hexdigest()[:16] if serial else None


def _same_name(a, b):
    a, b = _clean(a), _clean(b)
    return bool(a and b and a.casefold() == b.casefold())


def known_for(t, known):
    """(record, the address it was saved under) for a TV found now, or (None, None). Addresses change (a TV that
    slept in standby can come back on a new one), so a TV is known again by its serial, then by the name it
    announces on the Wi-Fi ("Spare bedroom TV"), and only then by its address. A record at this address that
    says it is another TV is not used."""
    known = known or {}
    sid = serial_id(t.get("serial"))
    names = [n for n in (t.get("name"), t.get("announced")) if n]

    def agrees(k):
        if sid and k.get("sid"):
            return k["sid"] == sid
        if names and k.get("heard"):
            return any(_same_name(k["heard"], n) for n in names)
        return True
    here = known.get(t["ip"])
    if here and agrees(here) and (here.get("sid") or here.get("heard") or not (sid or names)):
        return here, t["ip"]
    if sid:
        m = [(ip, k) for ip, k in known.items() if k.get("sid") == sid]
        if len(m) == 1:
            return m[0][1], m[0][0]
    for n in names:
        m = [(ip, k) for ip, k in known.items() if _same_name(k.get("heard"), n)]
        if len(m) == 1:
            return m[0][1], m[0][0]
    if here and agrees(here):
        return here, t["ip"]
    return None, None


ASLEEP_DAYS = 30        # a TV set up from this computer in the last month is looked for by name
ASLEEP_MAX = 3


def asleep(rows, known, now=None):
    """The TVs this computer set up before that no scan can see now: most often a TV asleep in standby
    (many switch their Wi-Fi off then), so the page can say "Turn it on with the remote" by its own name.
    Newest first, at most ASLEEP_MAX. A TV found at a new address is not asleep."""
    now = time.time() if now is None else now
    found = {t["ip"] for t in rows} | {t.get("moved_from") for t in rows if t.get("moved_from")}
    out = []
    for ip, k in (known or {}).items():
        if ip in found or not isinstance(k, dict) or k.get("kind") in HELPER_PLATFORM:
            continue
        at = k.get("at")
        if not (at and now - float(at) <= ASLEEP_DAYS * 86400):
            continue
        label = _clean(k.get("room") or k.get("heard") or k.get("name"))
        if label:
            out.append({"label": label, "ip": ip, "at": at})
    out.sort(key=lambda r: -float(r["at"]))
    return [{"label": r["label"], "ip": r["ip"]} for r in out[:ASLEEP_MAX]]


def friendly_name(t, known=None):
    """What the list calls a TV: the room the person gave it before ("Living room TV"), the name the
    TV gives itself, its model, then plain words. Never its address alone."""
    k = known or {}
    for v in (k.get("room"), t.get("name"), t.get("announced"), k.get("name"), t.get("model")):
        if v:
            return _clean(v)
    # never "TV with debugging on" (28 Nov 2026): the TV's own brand and model when it said them, else plain words
    return _clean(BANNERS.get(t.get("ip"))) or "Your TV"


KNOCK_WORKERS = 128     # sockets open at once while knocking; far under macOS's default of 256 open files
RETRY_TIMEOUT = 1.0     # the second knock waits twice as long as the first (0.5 s)
RETRY_MAX = 1024        # at most this many second knocks per scan (a /24 and a half)
SEEN_TTL = 30.0         # a TV that was found stays in the list this long after a scan misses it


def raise_fd_limit(want=1024):
    """Lets this program have up to `want` files open (a Mac starts at 256). Best effort; never fails."""
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        if soft < want:
            resource.setrlimit(resource.RLIMIT_NOFILE, (want if hard == resource.RLIM_INFINITY else min(want, hard), hard))
    except Exception:
        pass


def is_timeout(result):
    """True for a knock that got no answer in time (not for "refused" or "no route": those are answers)."""
    return isinstance(result, (socket.timeout, TimeoutError))


def went_quiet(result):
    """True for a knock nobody answered (timed out, or the address is not on the network now): what a TV asleep in
    standby does. "Refused" is an answer: the TV is there with its switch off."""
    import errno as _errno
    return is_timeout(result) or getattr(result, "errno", None) in (_errno.EHOSTDOWN, _errno.EHOSTUNREACH, _errno.ETIMEDOUT)


def retry_order(timed_out, hinted, own_ips=()):
    """The knocks to try again, the likeliest first: addresses something already pointed at (an earlier
    TV, an announcement), then this computer's own neighbourhood (same first three numbers), then the
    rest, never more than RETRY_MAX."""
    hinted = set(hinted)
    near = {ip.rsplit(".", 1)[0] for ip in own_ips if ip}

    def rank(hp):
        ip = str(hp[0])
        return 0 if ip in hinted else 1 if ip.rsplit(".", 1)[0] in near else 2
    return sorted(timed_out, key=rank)[:RETRY_MAX]


def smartcast_answers(ip, port, timeout=2.0):
    """True when the port answers like a VIZIO's SmartCast API: JSON with a STATUS block over HTTPS (the TV's own self signed
    certificate is accepted for this one read). One read, nothing on the TV's screen, no key sent (scripts/check-tv.py)."""
    import ssl
    import urllib.error
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        with urllib.request.urlopen(f"https://{ip}:{port}/state/device/power_mode", context=ctx, timeout=timeout) as r:
            text = r.read(4096)
    except urllib.error.HTTPError as e:
        text = e.read(4096)
    except Exception:
        return False
    try:
        return isinstance(json.loads(text).get("STATUS"), dict)
    except (ValueError, AttributeError):
        return False


def find_others(ips, knock_fn=None, smartcast_fn=None, timeout=0.8):
    """{ip: kind} for the addresses that answer like a VIDAA, Panasonic, Philips, VIZIO or TiVo OS TV (classify_other). Only the addresses it
    is given are knocked on (never the whole network); each is a few knocks and, for a VIZIO, one read."""
    knock_fn = knock_fn or (lambda ip, port: answers(ip, port, timeout))
    smartcast_fn = smartcast_fn or smartcast_answers
    ips = [i for i in sorted(set(ips)) if is_home_address(i)]
    pairs = [(i, p) for i in ips for p in OTHER_PORTS]
    out = {}
    if not pairs:
        return out
    with ThreadPoolExecutor(max_workers=min(32, len(pairs))) as pool:
        hits = list(pool.map(lambda ip_p: knock_fn(*ip_p), pairs))
    open_by = {}
    for (ip, port), hit in zip(pairs, hits):
        if hit:
            open_by.setdefault(ip, set()).add(port)
    for ip, ports in open_by.items():
        vizio_ok = any(smartcast_fn(ip, p) for p in sorted(ports & {7345, 9000}))
        kind = classify_other(ports, vizio_ok)
        if kind:
            out[ip] = kind
    return out


def scan_networks(nets):
    """The networks a scan may knock on: private, /22 or smaller. Anything else is left out."""
    out = []
    for n in nets:
        if n.version == 4 and n.is_private and n.prefixlen >= SMALLEST_PREFIX and n not in out:
            out.append(n)
    return out


def scan(nets=None, wait=3.0, confirm=True, known=None, on_partial=None, diag=None, hints=(), own_ips=None, find_other=True):
    """Every likely TV, by every way at once, merged by address (merge() says how): the TVs' own
    announcements (Android TV Remote, Cast, Wireless debugging, the pairing screen, plain ADB), a
    knock on 5555 and 6466 across this computer's networks, and DIAL names. A knock that times out is
    tried once more, slower. An open 5555 is checked with adb_handshake() (which tries twice) when
    confirm is on, so a printer on 5555 is not called a TV, and a TV that did not answer the check is
    listed but never Ready.
    on_partial(rows) is called as soon as the announcements are in (about `wait` seconds), before the
    knocking is finished. diag, a dict, is filled with what happened (the scan log is made from it).
    hints: addresses worth a second knock first (TVs seen before)."""
    d = diag if diag is not None else {}
    t0 = time.monotonic()
    raise_fd_limit()
    nets = scan_networks(nets if nets is not None else home_networks())
    known = known or {}
    d.update({"networks": [str(n) for n in nets], "mdns": {}, "knock": {}, "handshake": {}, "dial": 0})

    def heard_done(fut):
        if on_partial is None or fut.exception() is not None:
            return
        try:
            on_partial(merge(fut.result(), [], {}, known, {}))
        except Exception:
            pass

    def timed_browse():
        mdns.last_info.clear()
        try:
            return _browse(SERVICES, wait)
        finally:
            d["mdns"] = dict(mdns.last_info, seconds=round(time.monotonic() - t0, 2))

    with ThreadPoolExecutor(max_workers=3) as two:
        heard = two.submit(timed_browse)
        heard.add_done_callback(heard_done)
        dial = two.submit(dial_names, 2.0)
        wanted_hints = set(known) | set(hints)
        hosts = [(h, p) for n in nets for h in n.hosts() if is_home_address(str(h)) for p in SCAN_PORTS]
        hosts.sort(key=lambda hp: str(hp[0]) not in wanted_hints)   # stable: the likely ones answer first
        with ThreadPoolExecutor(max_workers=KNOCK_WORKERS) as pool:
            results = list(pool.map(lambda hp: knock(*hp), hosts))
            timed_out = [hp for hp, r in zip(hosts, results) if is_timeout(r)]
            heard_so_far = []
            if heard.done() and heard.exception() is None:
                heard_so_far = [r.get("ip") for r in heard.result()]
            own = (own_ips if own_ips is not None else [ip for ip, _ in netinfo.interfaces()]) if timed_out else []
            again = retry_order(timed_out, wanted_hints | set(heard_so_far), own)
            retry_results = list(pool.map(lambda hp: knock(hp[0], hp[1], RETRY_TIMEOUT), again))
        index = {hp: i for i, hp in enumerate(hosts)}
        recovered = []
        for hp, r in zip(again, retry_results):
            results[index[hp]] = r
            if r == 0:
                recovered.append(f"{hp[0]}:{hp[1]}")
        knocks = [hp for hp, r in zip(hosts, results) if r == 0]
        d["knock"] = {"hosts": len(hosts) // len(SCAN_PORTS), "first_timeouts": len(timed_out), "retried": len(again),
                      "found_on_retry": recovered, "hits": [f"{h}:{p}" for h, p in knocks]}
        heard_list = heard.result()   # raises the plain Local Network message when the Mac blocked it
        if not knocks and not heard_list and knocks_blocked(results):
            d["error"] = "local_network_blocked"
            raise blocked(next(r for r in results if r))
    try:
        dial_found = dial.result()
    except Exception:
        dial_found = {}
    d["dial"] = len(dial_found)
    confirmed = {}
    if confirm:
        open_5555 = [str(h) for h, p in knocks if p == 5555]
        if open_5555:
            with ThreadPoolExecutor(max_workers=16) as pool:
                confirmed = dict(zip(open_5555, pool.map(adb_handshake, open_5555)))
        d["handshake"] = {"tried": len(open_5555), "adb": [i for i, v in confirmed.items() if v is True],
                          "other": [i for i, v in confirmed.items() if v is False],
                          "no_answer": [i for i, v in confirmed.items() if v is None]}
    others = {}
    if find_other:
        # VIDAA, Panasonic, Philips, VIZIO and TiVo OS: only on the addresses that already said something (an announcement, a DIAL answer,
        # a TV seen before), and never on a TV that answers like Android
        android_ips = {str(h) for h, p in knocks if p in SCAN_PORTS}
        asked = ({r.get("ip") for r in heard_list} | set(dial_found) | set(wanted_hints) | {str(h) for h, _ in knocks}) - android_ips
        try:
            others = find_others([i for i in asked if i])
        except Exception:
            others = {}
        d["others"] = dict(others)
    rows = merge(heard_list, knocks, dial_found, known, confirmed, others)
    d["tvs"] = [{"ip": t["ip"], "status": t["status"]} for t in rows]
    d["seconds"] = round(time.monotonic() - t0, 2)
    return rows


def stale_copy(row):
    """A TV from an earlier scan, shown again because a scan missed it: never Ready, never "type the
    code", only "look for it again". Everything that would start a setup is switched off."""
    t = dict(row)
    if t.get("status") != "other":
        t["status"] = "switch"
    t["adb_5555"] = False
    t["adb_unconfirmed"] = False
    t["pairing_port"] = None
    t["stale"] = True
    return t


STATUS_ORDER = {"ready": 0, "code": 1, "pair": 2, "switch": 3, "other": 4}


SEEN_GRACE = 25.0       # a TV a scan missed keeps its last state this long (about two looks) before "Looking again"


class Seen:
    """TVs recent scans found, so the list stays still while a beginner reads it (the emulator test of 28 Nov
    2026 saw a TV flick between Ready and Looking again and swap places with a real TV, which makes it easy to
    set up the wrong one):
    - a TV keeps the place it first had: new TVs join at the end, nothing reorders;
    - a TV one scan missed keeps its last state for SEEN_GRACE seconds; after that it is shown as stale (never
      Ready, "Looking for it again") until SEEN_TTL, then it goes;
    - the early part of a scan (the announcements alone) never makes a TV look worse than the last full scan."""

    def __init__(self, ttl=SEEN_TTL * 2, clock=time.monotonic, grace=SEEN_GRACE):
        self.ttl, self.clock, self.grace, self.rows = ttl, clock, grace, {}
        self.place = {}

    def ips(self):
        now = self.clock()
        return [ip for ip, (at, _) in self.rows.items() if now - at <= self.ttl]

    def _order(self, rows):
        for t in rows:
            self.place.setdefault(t["ip"], len(self.place))
        return sorted(rows, key=lambda t: self.place[t["ip"]])

    def apply(self, tvs, partial=False):
        """Notes the TVs found now and returns them plus the ones seen within the last ttl seconds."""
        now = self.clock()
        fresh = {}
        for t in tvs:
            old = self.rows.get(t["ip"])
            if partial and old and STATUS_ORDER.get(old[1]["status"], 3) < STATUS_ORDER.get(t["status"], 3):
                fresh[t["ip"]] = old[1]   # the announcements alone know less than the last full look
                continue
            fresh[t["ip"]] = t
            if not partial or not old:
                self.rows[t["ip"]] = (now, t)
        for ip in [ip for ip, (at, _) in self.rows.items() if now - at > self.ttl]:
            del self.rows[ip]
        out = list(fresh.values())
        for ip, (at, r) in self.rows.items():
            if ip in fresh:
                continue
            out.append(dict(r, held=True) if partial or now - at <= self.grace else stale_copy(r))
        return self._order(out)


DIAL_ST = "urn:dial-multiscreen-org:service:dial:1"


def dial_names(wait=2.0):
    """The friendly names TVs give themselves over DIAL (the cast-to-TV discovery a Fire TV answers, for
    one): {ip: name}. It asks once over SSDP and reads each answer's device description. Only asks."""
    msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 1\r\n"
           f"ST: {DIAL_ST}\r\n\r\n").encode()
    locations = {}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.3)
            sock.sendto(msg, ("239.255.255.250", 1900))
            end = time.time() + wait
            while time.time() < end:
                try:
                    data, src = sock.recvfrom(4096)
                except socket.timeout:
                    continue
                m = re.search(rb"(?im)^location:\s*(http://[^\r\n]+)", data)
                if m and is_home_address(src[0]):
                    locations[src[0]] = m.group(1).decode(errors="replace").strip()
    except OSError:
        return {}
    names = {}
    for ip, url in locations.items():
        try:
            if (re.match(r"http://([0-9.]+)[:/]", url) or [None, None])[1] != ip:
                continue   # the description must come from the address that answered
            with urllib.request.urlopen(url, timeout=2) as r:
                body = r.read(20000).decode(errors="replace")
        except Exception:
            continue
        d = dial_description(body)
        if d:
            names[ip] = d
    return names


def dial_description(body):
    """{"name", "maker", "model"} from a UPnP device description, or None without a friendly name."""
    def tag(t):
        m = re.search(rf"<{t}>([^<]{{1,80}})</{t}>", body or "")
        return _clean(m.group(1), 60) if m else None
    name = tag("friendlyName")
    if not name:
        return None
    return {"name": name, "maker": tag("manufacturer"), "model": tag("modelName")}


# TVs this app finds but cannot put Couch TV on: (word in the DIAL maker, platform key Studio uses).
OTHER_PLATFORMS = [("samsung", "Tizen"), ("lg electronics", "webOS"), ("roku", "Roku OS"), ("vidaa", "VIDAA")]


def other_platform(dial_entry):
    maker = ((dial_entry or {}).get("maker") or "").lower() if isinstance(dial_entry, dict) else ""
    for word, platform in OTHER_PLATFORMS:
        if word in maker:
            return platform
    return None


def look(ip):
    """What one address is, from the ports it answers on (scripts/check-tv.py's quick look)."""
    with ThreadPoolExecutor(max_workers=len(PORTS)) as pool:
        knocked = dict(zip(PORTS, pool.map(lambda p: knock(ip, p, 1.0), PORTS)))
    open_ = {p: r == 0 for p, r in knocked.items()}
    kinds = {PORTS[p] for p, ok in open_.items() if ok}
    android = "adb" in kinds or "android_remote" in kinds
    wireless = False
    if not android:
        heard = [r for r in _browse([ADB_CONNECT], 2.5) if r.get("ip") == ip]
        android = wireless = bool(heard)
        if not kinds and not heard and knocks_blocked(list(knocked.values()), share=1.0):
            raise blocked(next(iter(knocked.values())))
    if android:
        kind = "android"
    elif "samsung" in kinds:
        kind = "samsung"
    elif "lg" in kinds:
        kind = "lg"
    elif "roku" in kinds:
        kind = "roku"
    elif not kinds:
        kind = "silent"
    else:
        kind = "unknown"
    out = {"ip": ip, "kind": kind, "adb_5555": open_.get(5555, False),
           "android_remote": open_.get(6466, False) or open_.get(6467, False), "wireless_debugging": wireless}
    out["android_version"] = cast_android_version(ip) if open_.get(8009) or open_.get(8008) else None
    out["route"] = route_hint(out)
    return out


# ---- which way in this TV needs, before anything is switched on ----

SDK_TO_ANDROID = {28: "9", 29: "10", 30: "11", 31: "12", 32: "12", 33: "13", 34: "14", 35: "15", 36: "16"}
_VERSION_KEYS = ("android_version", "os_version", "platform_version", "build_version_release")
_SDK_KEYS = ("sdk_version", "sdk_int", "android_sdk", "api_level")


def android_from_cast_info(info):
    """The Android version from the TV's Cast info (port 8008, /setup/eureka_info), only when a field
    says it outright: a key named for the Android or OS version, or the SDK level. Cast's own build
    numbers (cast_build_revision, system_build_number) are not Android versions and are ignored.
    None when nothing says it, which is the usual answer: then the page shows both ways."""
    if not isinstance(info, dict):
        return None
    found = []

    def walk(d, depth=0):
        if depth > 3 or not isinstance(d, dict):
            return
        for k, v in d.items():
            key = str(k).lower()
            if key in _VERSION_KEYS and isinstance(v, (str, int)) and re.fullmatch(r"\d{1,2}(\.\d{1,2}){0,2}", str(v).strip()):
                found.append(str(v).strip().split(".")[0])
            elif key in _SDK_KEYS and str(v).strip().isdigit() and int(str(v).strip()) in SDK_TO_ANDROID:
                found.append(SDK_TO_ANDROID[int(str(v).strip())])
            elif isinstance(v, dict):
                walk(v, depth + 1)
    walk(info)
    versions = {v for v in found if 5 <= int(v) <= 20}
    return versions.pop() if len(versions) == 1 else None


def cast_android_version(ip, timeout=1.5):
    """Reads the TV's own Cast info (only asks, nothing shows on the TV). See android_from_cast_info."""
    if not is_home_address(ip):
        return None
    try:
        url = f"http://{ip}:8008/setup/eureka_info?params=build_info,device_info,name"
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return android_from_cast_info(json.loads(r.read(65536).decode("utf-8", "replace")))
    except Exception:
        return None


def route_hint(r):
    """How a Google TV or Android TV will let this computer in, from what it already shows before any
    pairing:
    - "allow": it already answers on port 5555, so it can ask "Allow USB debugging?" straight away;
    - "pair": it announces Wireless debugging, or says it runs Android 12 or newer (a 6 number code);
    - "usb": it says Android 11 or older (USB debugging, then the Allow question over Wi-Fi);
    - "unknown": the page shows both ways and the person picks from what Developer options shows."""
    if r.get("adb_5555"):
        return "allow"
    if r.get("wireless_debugging"):
        return "pair"
    v = r.get("android_version")
    if v and str(v).isdigit():
        return "pair" if int(v) >= 12 else "usb"
    return "unknown"


def pairing_port(ip, wait=3.0):
    """The port of "Pair device with pairing code" while that screen is open on the TV, or None."""
    for r in _browse([ADB_PAIRING], wait):
        if r.get("ip") == ip:
            return r["port"]
    return None


def connect_port(ip, wait=3.0):
    """The Wireless debugging port the TV announces, or None."""
    for r in _browse([ADB_CONNECT], wait):
        if r.get("ip") == ip:
            return r["port"]
    return None
