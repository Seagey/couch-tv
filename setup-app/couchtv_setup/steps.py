"""The setup steps, on a connected TV. Each one looks first and only changes what is not already
done, so running it again is safe.

make_home() is couch-tv's tv-home/tools/apply.sh for option A (no bridge), step for step: install,
make couch-tv the chosen home, switch ambient mode off (only if the person agreed), keep the TV's
own home and setup app ON (and switch them back on if an older couch-tv switched them off), hand
the home its settings, and switch on the Home button watch. undo() is tv-home/tools/undo.sh plus
remove-all.sh. If apply.sh changes, change these to match: tests/test_steps.py checks the commands.

What this setup changed is written down twice, so Undo works from any computer:
on the TV in /data/local/tmp/couchtv-setup/ (survives restarts, belongs to ADB's shell user), and
on this computer in the setup's own folder.
"""
import base64
import hashlib
import json
import re
import time
import urllib.request

from . import paths
from .tv import TvError

HOME_PKG = "app.couchtv.launcher"
HOME_ACT = f"{HOME_PKG}/.MainActivity"
OWN_OPEN_EXTRA = "couchtv_own_open"      # the extra Couch TV reads to tell its own, the Helper's and Setup's starts from a hand open (WakeRules.EXTRA_OWN_OPEN)
# Only a computer over ADB can open these two (android.permission.DUMP, which the shell holds and TV apps do not):
FROM_COMPUTER = f"{HOME_PKG}/.FromComputer"   # the same settings as MainActivity used to take from anyone (0.13.15)
SETUP_LINK = f"{HOME_PKG}/.SetupLink"         # the account link, and it answers that it has it (0.13.15)
LINK_SINCE = (0, 13, 13)                      # the first Couch TV that keeps an account link
WATCH = f"{HOME_PKG}/.FireWatch"
ONTV_PKG = "dev.couchtv.ontv"
ONTV_ALIAS = f"{ONTV_PKG}/{ONTV_PKG}.HomeAlias"
ONTV_WATCH = f"{ONTV_PKG}/{ONTV_PKG}.WatchService"
WIZARD = "com.google.android.tungsten.setupwraith"
NEVER_OFF = ["com.google.android.apps.tv.launcherx", "com.google.android.tvlauncher", WIZARD]
AMBIENT = "com.google.android.apps.tv.dreamx"          # Google TV's ambient mode
BACKDROP = "com.google.android.backdrop"                 # Android TV's idle screen (a TCL on Android 11 shows it; there is no dreamx there)
AMBIENT_PKGS = (AMBIENT, BACKDROP)
STOCK_HOMES = ["com.google.android.apps.tv.launcherx", "com.google.android.tvlauncher", "com.amazon.tv.launcher"]
RESOLVE = "cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME"
QUERY_HOMES = "pm query-activities --brief -a android.intent.action.MAIN -c android.intent.category.HOME"
RECORD_DIR = "/data/local/tmp/couchtv-setup"
PKG_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
ACT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.]*/[A-Za-z0-9_.$]+$")

HOMES = {
    "com.google.android.apps.tv.launcherx": "Google TV home",
    "com.google.android.tvlauncher": "Android TV home",
    "com.amazon.tv.launcher": "Fire TV home",
    "com.amazon.firehomestarter": "Fire TV home",
}

FRIENDLY_HOMES = {
    "com.amazon.tv.launcher": "Amazon's home",
    "com.amazon.firehomestarter": "Amazon's home",
    "com.google.android.apps.tv.launcherx": "Google TV's home",
    "com.google.android.tvlauncher": "Android TV's home",
    ONTV_PKG: "Couch TV's other app (the on-TV app)",
    HOME_PKG: "Couch TV's home app",
}


def friendly_home(component):
    """A home screen component in words a person knows. The raw name goes in a details line only."""
    pkg = (component or "").split("/", 1)[0]
    return FRIENDLY_HOMES.get(pkg, "the TV's own home")


# Fire TV model names, from couch-tv-setup by killy10o10 (MIT, Copyright (c) 2026 killy10o10).
FIRE_MODELS = {
    "AFTKM": "Fire TV Stick 4K (2nd gen)",
    "AFTKA": "Fire TV Stick 4K Max",
    "AFTKRT": "Fire TV Stick 4K Max (2nd gen)",
    "AFTMM": "Fire TV Stick 4K",
    "AFTSSS": "Fire TV Stick (3rd gen)",
    "AFTSS": "Fire TV Stick Lite",
    "AFTT": "Fire TV Stick (2nd gen)",
    "AFTR": "Fire TV Cube (2nd gen)",
    "AFTGAZL": "Fire TV Cube (3rd gen)",
}


def _lines(out):
    return [l.strip() for l in out.replace("\r", "").splitlines() if l.strip()]


def _packages(tv, flag=""):
    return {l.replace("package:", "", 1) for l in _lines(tv.shell(f"pm list packages {flag}".strip()))}


# ---- 1. what is this TV ----

def facts(tv):
    model = tv.prop("ro.product.model")
    maker = tv.prop("ro.product.manufacturer")
    brand = tv.prop("ro.product.brand")
    fire_os = fire_os_version(tv)
    sdk = int(tv.prop("ro.build.version.sdk") or 0)
    release = tv.prop("ro.build.version.release")
    present = _packages(tv)
    fire = maker.lower() == "amazon" or bool(fire_os)
    home_now = (_lines(tv.shell(RESOLVE)) or [""])[-1]
    google_tv = "com.google.android.apps.tv.launcherx" in present
    name = FIRE_MODELS.get(model) if fire else None
    label = brand or maker
    name = name or (f"Fire TV ({model})" if fire else (model if label.lower() in model.lower() else f"{label} {model}".strip()))
    return {
        "model": model, "maker": maker, "brand": brand, "name": name,
        "android": release, "sdk": sdk, "fire": fire, "fire_os": fire_os,
        "google_tv": google_tv,
        "kind": "fire" if fire else ("google" if google_tv else "android"),
        "tv": "android.software.leanback" in tv.shell("pm list features"),
        "home_now": home_now,
        "homes": [HOMES[p] for p in HOMES if p in present],
        "tcl": "tcl" in (maker + " " + brand).lower(),
        "installed": {"home": app_version(tv, HOME_PKG), "ontv": app_version(tv, ONTV_PKG)},
        "ontv_home": ontv_home(tv, present),
        "home_name": friendly_home(home_now),
        "supported": sdk >= 25,
    }


# When the TV never shows "Allow USB debugging?": the real fixes, in order, each its own screen on the
# page with a Try again. Then the phone route, so it never ends in a dead end. Seen on a Toshiba
# (Hisense made) Google TV on Android 11, 19 November 2026: no prompt for a new computer over Wi-Fi.
FIX_HOME, FIX_TOGGLE, FIX_REVOKE, FIX_RESTART, PHONE_ROUTE = "fix-home", "fix-toggle", "fix-revoke", "fix-restart", "phone-route"


def no_allow_fixes(kind, allowed_before, closed=False):
    """The screens to walk through when the TV did not ask, in order, ending with the phone route.
    Revoking the TV's list of allowed computers only helps when this computer was never allowed (if it
    was, the TV knows it already), and it makes every other computer ask again, so it is offered only
    then. Fire TV has no such item. `closed`: the TV is not even taking connections on its network
    debugging port, so only switching debugging off and on and a restart can help."""
    if closed:
        return [FIX_TOGGLE, FIX_RESTART, PHONE_ROUTE]
    fixes = [FIX_HOME, FIX_TOGGLE]
    if kind != "fire" and not allowed_before:
        fixes.append(FIX_REVOKE)
    fixes.append(FIX_RESTART)
    return fixes + [PHONE_ROUTE]


def next_fix(kind, allowed_before, tried, closed=False):
    """The screen after `tried` failed attempts with the fixes (0: the first attempt failed)."""
    fixes = no_allow_fixes(kind, allowed_before, closed)
    return fixes[min(max(int(tried), 0), len(fixes) - 1)]


def ontv_home(tv, present=None):
    """Is the on-TV app (dev.couchtv.ontv) already this TV's home? Its HomeAlias is switched on (it shows
    in the list of HOME screens) or its WatchService is in the enabled accessibility services. Two
    couch-tv homes fight, and the one that was there first wins (reported by killy10o10)."""
    present = _packages(tv) if present is None else present
    if ONTV_PKG not in present:
        return {"installed": False, "alias": False, "watch": False, "takes_home": False}
    alias = any(l.startswith(ONTV_PKG + "/") for l in _lines(tv.shell(QUERY_HOMES)))
    cur = tv.shell("settings get secure enabled_accessibility_services").strip()
    watch = any(s.startswith(ONTV_PKG + "/") for s in cur.split(":"))
    return {"installed": True, "alias": alias, "watch": watch, "takes_home": alias or watch}


def ontv_api_home_off(ip, token):
    """Asks the on-TV app itself to stop being the home (POST /api/home {"on": false} on port 5400).
    Needs a phone token: without one the app answers 401, so this only tries when it has one."""
    if not token or not ip:
        return False
    req = urllib.request.Request(f"http://{ip}:5400/api/home", data=b'{"on": false}', method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def ontv_home_off(tv):
    """Takes the on-TV app's Home and Home button watch out. It stays installed. Its grant to change
    secure settings is taken back too, so it cannot put its own watch on again by itself.
    Fire OS will not let a computer switch a component off ("Shell cannot change component state", seen
    by killy10o10 on Fire OS 8.1.8.5): that refusal is not a failure. The on-TV app is asked to switch its
    own home off when we hold a token for it, and otherwise it is left, harmless without its watch."""
    out = tv.shell(f"pm disable {ONTV_ALIAS}") or ""
    refused = bool(re.search(r"Shell cannot change component state|SecurityException", out))
    via_api = ontv_api_home_off(getattr(tv, "ip", None), getattr(tv, "ontv_token", None)) if refused else False
    cur = tv.shell("settings get secure enabled_accessibility_services").strip()
    parts = [s for s in cur.split(":") if s and s != "null"]
    keep = [s for s in parts if not s.startswith(ONTV_PKG + "/")]
    if keep != parts:
        if keep:
            tv.shell(f"settings put secure enabled_accessibility_services {':'.join(keep)}")
        else:
            tv.shell("settings delete secure enabled_accessibility_services")
    tv.shell(f"pm revoke {ONTV_PKG} android.permission.WRITE_SECURE_SETTINGS")
    return {"alias_refused": refused, "alias_off_via_api": via_api, "alias_left": refused and not via_api}


def fire_os_version(tv):
    """The Fire OS version as the TV shows it. ro.build.version.name has the full one ("Fire OS 8.1.8.5
    (RS8185/3898)"); ro.build.version.fireos only says "8.0" on that same stick (reported by killy10o10)."""
    m = re.search(r"Fire OS\s+([0-9][0-9.]*)", tv.prop("ro.build.version.name"))
    return m.group(1) if m else tv.prop("ro.build.version.fireos")


def is_fire(tv):
    return tv.prop("ro.product.manufacturer").lower() == "amazon" or bool(fire_os_version(tv))


def app_version(tv, pkg):
    out = tv.shell(f"dumpsys package {pkg} | grep -m1 versionName")
    m = re.search(r"versionName=(\S+)", out)
    return m.group(1) if m else None


def plan(tv, f, ambient_off=True, ontv_home_off=True):
    """What make_home would change, in plain words, for the read back before the yes."""
    present = _packages(tv)
    disabled = _packages(tv, "-d")
    items = []
    ontv = f.get("ontv_home") or {}
    if ontv.get("takes_home"):
        if ontv_home_off and f.get("fire"):
            items.append("Couch TV's other app (the on-TV app) is already this TV's home screen, with its own Home button "
                         "watch. This switches the on-TV app's Home button watch off and takes back its permission, then makes "
                         "Couch TV's home app the home. Fire OS keeps its home entry on, which is fine "
                         "because without its watch it stays in the background. The on-TV app stays installed.")
        elif ontv_home_off:
            items.append("Couch TV's other app (the on-TV app) is already this TV's home screen, with its own Home button "
                         "watch. Two Couch TV homes would fight and the on-TV app would keep winning. This switches its "
                         "home and watch off first (the on-TV app stays installed), then makes Couch TV's home app the home.")
        else:
            items.append("Couch TV's other app (the on-TV app) is already this TV's home screen, and you are keeping it "
                         "that way. Nothing will be installed, because a second home would fight it.")
    if f["installed"]["home"]:
        items.append(f"Couch TV {f['installed']['home']} is already on this TV. If a computer at home runs it for you (the "
                     "bridge, option B), stop here: this app sets Couch TV up to run on the TV by itself, and the computer's "
                     "phone remote and settings would no longer reach it. Otherwise this updates it.")
    items.append(f"Put the Couch TV home on the TV ({'update it' if f['installed']['home'] else 'install it'}) and make it the home screen.")
    back_on = [p for p in NEVER_OFF if p in disabled]
    if back_on:
        items.append("Switch the TV's own home and setup app back on (an older Couch TV switched them off; that is the fix "
                     "for TVs that loop after a restart).")
    if ambient_off and any(p in present and p not in disabled for p in AMBIENT_PKGS):
        items.append("Switch off ambient mode (the adverts and photos the TV shows when idle). It is switched off, not deleted.")
    items.append("Switch on Couch TV's Home button watch. It only notices when the TV's own home comes forward and puts "
                 "Couch TV back on top, so the TV's own home may flash up for a moment. It never reads the screen.")
    items.append("Let Couch TV open itself when the TV comes on: switch on Display over other apps and Usage access for it, "
                 "and on Android 13 and newer allow its restricted settings. Undo puts each back.")
    items.append("Check the TV's Power on setting. Where Setup can read it, it is set to Home screen. Where it does not, you get one "
                 "step to do on the TV, with the menu for your brand.")
    items.append("Test a sleep and wake, if you leave that ticked below: the TV turns off and on for a moment (a connected "
                 "soundbar may too), and Setup checks Couch TV is in front when it wakes.")
    items.append("Keep this computer on so Couch TV opens when the TV turns on to its home. It is ticked for you when the tests say "
                 "it is needed: Setup adds this TV to the helper and a start up item to this computer when setup ends, and shows the tick "
                 "on the screens after it, and keeps this computer awake while it is plugged in. Unticking it, Undo and Remove all take it away. If you turned the helper off before, it starts unticked.")
    items.append("Leave the TV's own home screen and setup app switched on, so the TV always has them when it starts. "
                 "Nothing is deleted.")
    if f.get("tcl"):
        items.append("TCL only: let Couch TV start by itself after a restart (a TCL setting).")
    warn = watch_warning(other_watches(tv))
    if warn:
        items.append(warn)
    if ontv.get("takes_home") and not ontv_home_off:
        return items[:1] + ([warn] if warn else [])
    return items


KNOWN_WATCHES = {"com.spocky.projengmenu": "Projectivy Launcher", "com.wolf.firelauncher": "Wolf Launcher"}


def other_watches(tv):
    """Other launchers with their own accessibility service switched on. Their Home override would fight
    couch-tv's Home button watch. A launcher is anything with a HOME screen; plus a few known by name."""
    cur = tv.shell("settings get secure enabled_accessibility_services").strip()
    pkgs = {s.split("/", 1)[0] for s in cur.split(":") if "/" in s}
    homes = {l.split("/", 1)[0] for l in _lines(tv.shell(QUERY_HOMES)) if "/" in l}
    ours = {HOME_PKG, ONTV_PKG} | set(STOCK_HOMES) | set(NEVER_OFF)
    found = sorted(p for p in pkgs if p not in ours and (p in KNOWN_WATCHES or p in homes))
    return [KNOWN_WATCHES.get(p, p) for p in found]


def watch_warning(names):
    if not names:
        return None
    return (f"{' and '.join(names)} also takes over the Home button on this TV. The two will fight: switch its Home "
            "override off in its own settings (it can stay installed).")


# ---- records, on the TV and here ----

def tv_key(tv):
    """Which TV this is, wherever its address moves to: a hash, kept on this computer only and never sent. None when
    the TV has nothing to tell it apart by."""
    ids = [tv.prop("ro.serialno"), tv.shell("settings get secure android_id").strip()]
    ids = [i for i in ids if i and i.lower() not in ("null", "unknown", "0")]
    return hashlib.sha256("|".join(["couchtv-setup", *ids]).encode()).hexdigest()[:32] if ids else None



def serial(tv):
    s = tv.prop("ro.serialno") or tv.ip
    return re.sub(r"[^A-Za-z0-9_.-]", "_", s)


def _local():
    p = paths.data() / "changed.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_local(key, rec):
    all_ = _local()
    if rec:
        all_[key] = rec
    else:
        all_.pop(key, None)
    (paths.data() / "changed.json").write_text(json.dumps(all_, indent=1), encoding="utf-8")


def _read_tv_record(tv):
    home = (_lines(tv.shell(f"cat {RECORD_DIR}/home 2>/dev/null")) or [""])[0]
    disabled = _lines(tv.shell(f"cat {RECORD_DIR}/disabled 2>/dev/null"))
    return {"home": home if ACT_RE.match(home) else "", "disabled": [p for p in disabled if PKG_RE.match(p)]}


def record(tv):
    """What this setup (or an earlier run on any computer) changed on this TV."""
    on_tv = _read_tv_record(tv)
    here = _local().get(serial(tv), {})
    return {
        "home": on_tv["home"] or here.get("home", ""),
        "disabled": sorted(set(on_tv["disabled"]) | {p for p in here.get("disabled", []) if PKG_RE.match(p)}),
    }


def _write_record(tv, rec):
    home = rec.get("home", "")
    disabled = [p for p in rec.get("disabled", []) if PKG_RE.match(p)]
    cmds = [f"mkdir -p {RECORD_DIR}"]
    cmds.append(f"echo '{home}' > {RECORD_DIR}/home" if ACT_RE.match(home or "") else f"rm -f {RECORD_DIR}/home")
    cmds.append(f"printf '%s\\n' {' '.join(disabled)} > {RECORD_DIR}/disabled" if disabled else f"rm -f {RECORD_DIR}/disabled")
    tv.shell("; ".join(cmds))
    _save_local(serial(tv), {"home": home, "disabled": disabled})


# ---- 2. the home (apply.sh, option A) ----

def needed(tv, pkg, homes):
    """apply.sh's needed(): never switched off, whatever anyone asks."""
    if pkg in NEVER_OFF:
        return True
    if re.match(r"^(android|app\.couchtv\..*|com\.android\..*|com\.google\.android\.gms|com\.google\.android\.gsf|.*webview.*|"
                r"com\.google\.android\.trichromelibrary|com\.google\.android\.tv\.remote\.service|com\.google\.android\.katniss|"
                r"com\.google\.android\.permissioncontroller|com\.google\.android\.packageinstaller|com\.google\.android\.networkstack.*|"
                r"com\.google\.android\.ext\..*|com\.google\.android\.providers\..*|com\.sony\.dtv\.sonysystemservice|com\.sony\.dtv\.tvx|"
                r".*setupwizard.*|.*\.setup|.*provision.*)$", pkg):
        return True
    if pkg in homes:
        return True
    return bool(re.search(r"(pkgFlags|flags)=\[.*PERSISTENT", tv.shell(f"dumpsys package {pkg}")))


def home_config(people=None, weather=None):
    """The home's settings for its built-in copy, the shape tv-home/tools/home-config.py makes. Only
    what the person gave: names and a weather place. Settings changed later on the TV itself
    (Home settings) are kept by the TV and win over these."""
    # a name typed on the page, or a person from the Couch TV account ({"id": "p_...", "name"}), whose id
    # is kept so the app's own home pack later updates the same person instead of adding a second one
    plist = []
    for n in people or []:
        pid = n.get("id") if isinstance(n, dict) and re.match(r"^p_[a-z0-9]{6,12}$", str(n.get("id") or "")) else None
        name = (n.get("name") if isinstance(n, dict) else n) or ""
        if isinstance(name, str) and name.strip():
            plist.append((pid, name.strip()[:30]))
    plist = plist[:8]
    cfg = {
        "people": [{"id": pid or f"person{i + 1}", "name": n} for i, (pid, n) in enumerate(plist)] or [{"id": "person1", "name": "Me"}],
        "home": {"hide_packages": [], "look": "night", "scenes": ["night", "golden", "water", "fog", "dawn"],
                 "scene_seconds": 20, "dock_size": 10, "my_scenes": [], "sun_sync": False, "skip_watch_next": [],
                 "bedtime_dim": False, "watch_next_per_app": 5},
        "tvs": [{"id": "living-room", "name": "TV", "quick": ["look"], "picture_modes": []}],
        "default_tv": "living-room",
        "ask": {"enabled": False},
        "phone_remote": False,
    }
    if weather and all(k in weather for k in ("lat", "lon", "place", "timezone")):
        cfg["weather"] = {"lat": float(weather["lat"]), "lon": float(weather["lon"]),
                          "place": str(weather["place"])[:60], "timezone": str(weather["timezone"])[:60]}
    return base64.b64encode(json.dumps(cfg, separators=(",", ":")).encode()).decode()


LINK_RE = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
CODE_RE = re.compile(r"^CTV1-[A-Za-z0-9_-]{43}$")


def account_extras(account):
    """The Couch TV account link, written straight into the app over ADB with the settings, so nobody
    types a code at the TV (FIND-TV-ON-WIFI.md, step 4):
    - account_link: this TV's own link token from Couch TV Studio (studio.register_tv);
    - design_code: the account's send code for this TV; the app fetches it like a typed code and gets
      the design and the Your home pack (HOME-DETAILS-PAYLOAD.md).
    Only values of the exact shapes go into the shell line; anything else is left out. A Couch TV app
    that does not know these extras ignores them (DREAM-SETUP-BUILD.md, TV side)."""
    account = account or {}
    out = ""
    if isinstance(account.get("link"), str) and LINK_RE.match(account["link"]):
        out += f" --es account_link {account['link']}"
    if isinstance(account.get("code"), str) and CODE_RE.match(account["code"]):
        out += f" --es design_code {account['code']}"
    return out


def link_account(tv, account):
    """Writes the account link (and the design code) into Couch TV that is already on the TV, with no
    reinstall and no change to its settings: the app keeps them and fetches the design at once.
    True: the TV answered that it holds this link (Couch TV 0.13.15 and newer, SetupLink.kt). "sent": an older Couch
    TV took the start, which says nothing about the link. Anything else is raised.
    account["said"] is what the account is to be told, raised or not: "sent" as soon as the TV may have it (an answer
    that got lost is not a No: the TV let go of its old link when it took this one), False once the TV said no."""
    extras = account_extras(account)
    if "account_link" not in extras:
        raise TvError("Your Couch TV account did not give this TV a link. Try again.", "studio_bad")
    need_link_version(tv)
    want = hashlib.sha256(account["link"].encode()).hexdigest()[:16]
    account["said"] = "sent"
    for attempt in range(2):
        out = tv.shell(f"am broadcast --include-stopped-packages -n {SETUP_LINK}{extras}")
        said = re.search(r'data="(couchtv-link [^"]*)"', out)
        if said and said.group(1) == "couchtv-link ok " + want:
            account["said"] = True
            return True
        if said:
            account["said"] = False
            raise TvError("The TV did not keep the link. Try again.", "link_failed", said.group(1))
        if attempt == 0:
            if not version_at_least(app_version(tv, HOME_PKG), (0, 13, 15)):
                break                        # 0.13.13 and 0.13.14 have nothing to answer with
            start_activity(tv, HOME_ACT)     # some TVs hold a message for an app that is not running: open it, ask again
            time.sleep(3)
    try:
        start_activity(tv, HOME_ACT, extras)
    except TvError as e:
        if e.code == "not_started" and not version_at_least(app_version(tv, HOME_PKG), (0, 13, 15)):
            account["said"] = False              # the only way in, and Android said it did not happen
        raise
    return "sent"


def version_at_least(have, want):
    m = re.match(r"^v?(\d+)\.(\d+)(?:\.(\d+))?", str(have or ""))
    return bool(m) and tuple(int(x or 0) for x in m.groups()) >= want


def need_link_version(tv):
    ver = app_version(tv, HOME_PKG)
    if not ver:
        raise TvError("Couch TV is not on this TV. Run the setup first.", "not_installed")
    if not version_at_least(ver, LINK_SINCE):
        raise TvError("Couch TV on this TV is too old to link. Update it first.", "old_app",
                      f"Couch TV {ver} on the TV")
    return ver


def start_activity(tv, act, extras="", before=""):
    """am start, and what it says is read: Android answers a start that did not happen with words, not a failure."""
    if act == HOME_ACT:
        extras += f" --ez {OWN_OPEN_EXTRA} true"        # Setup opening Couch TV is not the person opening it (the self check tells them apart)
    out = tv.shell(f"{before}am start -n {act}{extras}") or ""
    if "Starting: Intent" not in out or re.search(r"(?m)^\s*(Error|Exception|java\.lang|Security exception)|does not exist|"
                                                  r"Permission Denial|SecurityException", out):
        raise TvError("The TV did not open Couch TV. Try again.", "not_started", out.strip()[-300:])
    return out


def _scrubbed(e, secret):
    """The same TvError with its technical details dropped (a piece of the command could be in them), and its words too if any part of
    the secret is in them."""
    words = str(e)
    if any(secret[i:i + 16] in words for i in range(0, max(1, len(secret) - 15), 8)):
        words = "The TV did not take the smart home settings. Try again."
    return TvError(words, e.code)


def had_couch_app(tv):
    """True when one of our apps is already on the TV (a set up again). Its Home Assistant, if it has one, is in the app's private store."""
    return bool(_packages(tv) & {HOME_PKG, ONTV_PKG})


# How long a TV that stopped answering is given to come back before the step says it lost the TV (wall clock, checked around every call),
# and how long a TV that did restart is given to be ready. Tests set them short.
RESTART_PROBE_S = 60
RESTART_READY_S = 120


def _left(deadline, most):
    """Seconds one call may take: `most`, or what is left before `deadline` (never less than 1)."""
    return max(1.0, min(most, deadline - time.time()))


def _ask(tv, cmd, timeout_s=8):
    """One quick try, no reconnect and no retry (Tv.shell retries for about 30 s per call, which a restart check must not do)."""
    return (tv.ask(cmd, timeout_s=timeout_s) if hasattr(tv, "ask") else tv.shell(cmd)) or ""


def _lost(detail=None):
    from . import errors
    return TvError(errors.ASLEEP, "lost", detail)


REFUSED_CODES = ("not_allowed", "not_paired")


def _reopen(tv, deadline):
    """Reopens the connection (a restart drops it; the Wireless debugging route reconnects with its own certificate). True when
    it is open again, False when the port is gone (tried again until the deadline). A TV that turns this computer down
    (the "Press Allow" or "pair again" words) is raised at once, as it is: that is an answer, not a lost TV."""
    if time.time() >= deadline:
        return False
    try:
        if hasattr(tv, "reopen"):
            tv.reopen(_left(deadline, 10))
        return True
    except TvError as e:
        if e.code in REFUSED_CODES or e.extra.get("refused") is True:
            raise
        time.sleep(min(3, max(0, deadline - time.time())))
        return False
    except Exception:
        time.sleep(min(3, max(0, deadline - time.time())))
        return False


def _read_marker(tv, deadline=None):
    """The marker as the TV gives it: the pid of system_server and, where Android 11 and newer keep it,
    sys.system_server.start_count. "" when the TV answers with neither. Raises when the TV does not answer."""
    t = 8 if deadline is None else _left(deadline, 8)
    pid = _ask(tv, "pidof system_server", t).strip().split()
    count = _ask(tv, "getprop sys.system_server.start_count", t).strip()
    pid = pid[0] if pid and pid[0].isdigit() else ""
    count = count if count.isdigit() else ""
    return f"{pid}/{count}" if (pid or count) else ""


def system_marker(tv):
    """What tells one run of the TV's Android system from the next (the kernel's uptime does not change when only the system
    restarts, seen on a Toshiba Google TV). "" when the TV gives nothing or does not answer. Never raises."""
    try:
        return _read_marker(tv)
    except Exception:
        return ""


def system_restarted(tv, before, limit=None):
    """True when the TV answers and its Android system restarted since `before` (system_marker): the marker changed, or
    sys.boot_completed is not 1. False when it answers and nothing changed (the failure is told as it is).
    A TV that does not answer (asleep, Wi-Fi dropped), at the boot check or at the marker read, is not a restart: the connection is
    reopened and asked again until `limit` seconds in all (wall clock) have passed, then TvError "lost" is raised with its own
    words. A refusal (Press Allow) is raised as it is."""
    deadline = time.time() + (RESTART_PROBE_S if limit is None else limit)
    while True:
        try:
            boot = _ask(tv, "getprop sys.boot_completed", _left(deadline, 8)).strip()
            after = _read_marker(tv, deadline)
            if boot != "1":
                return True
            return bool(before and after != before)        # it answered: a marker that went empty after a non-empty one is a restart
        except TvError as e:
            if e.code in REFUSED_CODES or e.extra.get("refused") is True:
                raise
            err = e
        except Exception as e:
            err = e
        if not _reopen(tv, deadline) and time.time() >= deadline:
            raise _lost(str(err)[:200]) from None


_ROLE_BAD = re.compile(r"unknown command|can't find service|cannot find service|not found|exception|error|no such", re.I)


def _role_ready(tv, deadline):
    """After a restart of the Android system, boot_completed stays 1 and the package manager answers before the role service does.
    True when the Home role answers sensibly: `cmd role get-role-holders android.app.role.HOME` names a holder, else (Android 11 may
    say "Unknown command") `cmd shortcut get-default-launcher` names the launcher, else `service check role` finds the service."""
    out = _ask(tv, "cmd role get-role-holders android.app.role.HOME", _left(deadline, 8)).strip()
    if out and not _ROLE_BAD.search(out):
        return True
    out = _ask(tv, "cmd shortcut get-default-launcher", _left(deadline, 8))
    if re.search(r"ComponentInfo\{[^}]+/[^}]+\}|Launcher:\s*\S", out) and not _ROLE_BAD.search(out):
        return True
    chk = _ask(tv, "service check role", _left(deadline, 8))
    return bool(re.search(r"(?i)service role: found", chk))


def wait_system_ready(tv, limit=None):
    """Waits until the TV's system is back: sys.boot_completed is 1, the package manager answers (a line starting package:/), and the
    Home role answers. Every call is one quick try, a dropped connection is reopened, and the whole wait stops at `limit` seconds (wall
    clock): then TvError "lost"."""
    deadline = time.time() + (RESTART_READY_S if limit is None else limit)
    while True:
        try:
            if (_ask(tv, "getprop sys.boot_completed", _left(deadline, 8)).strip() == "1"
                    and re.search(r"(?m)^package:/", _ask(tv, "pm path android", _left(deadline, 8)))
                    and _role_ready(tv, deadline)):
                time.sleep(3)                 # services settle a moment after the package manager answers
                return True
        except TvError as e:
            if e.code in REFUSED_CODES or e.extra.get("refused") is True:
                raise
            _reopen(tv, deadline)
        except Exception:
            _reopen(tv, deadline)
        if time.time() >= deadline:
            raise _lost("the TV was not ready again in time")
        time.sleep(2)


def make_home(tv, apk_path, ambient_off=True, people=None, weather=None, progress=lambda f, msg=None: None,
              ontv_home_switch_off=True, account=None, smart=None, replace_ha=False):
    """smart (N12): the Home Assistant section for this TV's room (smarthome.tv_section), sent as ha_b64 with the other settings. None: "none".
    S7: a TV that already had a Couch TV app on it may hold a Home Assistant set up made on the TV itself (it is in the app's private store, which
    Setup cannot read), so the section is only sent to a TV with none of our apps on it, or when the person chose to replace it (replace_ha).
    Otherwise "none" is sent, which leaves a set up made on the TV as it is, and the answer says so (smart_kept)."""
    done = []
    ontv = ontv_home(tv)
    alias_left = False
    if ontv["takes_home"]:
        if not ontv_home_switch_off:
            # The person keeps the on-TV app as the home: a second home would only fight it.
            return {"changed": [], "front": False, "kept_ontv": True, "home_key_opens": "Couch TV's other app (the on-TV app)",
                    "watch": False, "watch_bound": None, "fire": is_fire(tv), "disabled": record(tv)["disabled"],
                    "warning": watch_warning(other_watches(tv))}
        progress(0.01, "Switching off the on-TV app's home and Home button watch")
        off = ontv_home_off(tv)
        alias_left = off["alias_left"]
        done.append("on-TV app's watch off" if off["alias_left"] else "on-TV app's home and watch off")
    rec = record(tv)
    progress(0.02, "Noting the TV's own home, for Undo")
    if not rec["home"]:
        prev = (_lines(tv.shell(RESOLVE)) or [""])[-1]
        if ACT_RE.match(prev) and not prev.startswith((HOME_PKG + "/", ONTV_PKG + "/", WIZARD + "/")):
            rec["home"] = prev
    _write_record(tv, rec)

    had_app = had_couch_app(tv)   # S7: an app of ours was here before this install
    marker = system_marker(tv)
    attempt = 0
    while True:
        # A real Toshiba Google TV (Android 11) restarted its own Android system during this install (the role service crashed
        # in system_server), so the home was not taken. Nobody should see that: if the system restarted during the step, wait
        # for the TV to be ready again and run the step once more by itself.
        err = None
        try:
            progress(0.05, "Copying Couch TV to the TV")
            tv.install(apk_path, lambda f: progress(0.05 + 0.6 * f, "Copying Couch TV to the TV" if f < 1 else "Installing it"))
            tv.shell(f"cmd package set-home-activity {HOME_ACT}")
            now = tv.shell("cmd shortcut get-default-launcher")
            fire = is_fire(tv)
            # Fire OS keeps Amazon's home as the chosen one whatever is set (priority 950, seen by killy10o10 on a
            # Fire TV Stick 4K 2nd gen): there the Home button watch is what brings couch-tv back, so carry on.
            if f"{HOME_PKG}/" in now or fire:
                break
            err = TvError("The TV did not take Couch TV as its home screen, so nothing was switched off. "
                          "Undo takes the app off again.", "home_refused")
        except TvError as e:
            err = e
        if attempt == 0 and system_restarted(tv, marker):
            attempt = 1
            progress(0.05, "The TV restarted itself. Trying again.")
            wait_system_ready(tv)
            marker = system_marker(tv)
            continue
        raise err
    done.append("installed")
    tv.shell(f"pm grant {HOME_PKG} android.permission.READ_TV_LISTINGS")
    tv.shell(f"appops set {HOME_PKG} WRITE_SETTINGS allow")

    progress(0.7, "Keeping the TV's own home and setup on")
    present = _packages(tv)
    disabled = _packages(tv, "-d")
    for p in NEVER_OFF:
        if p in disabled:
            tv.shell(f"pm enable {p}")
            done.append("switched back on: " + p)
    homes = {l.split("/", 1)[0] for l in _lines(tv.shell(QUERY_HOMES)) if "/" in l}
    want = list(AMBIENT_PKGS) if ambient_off else []
    for p in want:
        if p not in present:
            continue
        if needed(tv, p, homes):
            if p in disabled and p not in rec["disabled"]:
                rec["disabled"].append(p)
            continue
        if p not in disabled:
            tv.shell(f"pm disable-user --user 0 {p}")
            done.append("switched off: " + p)
        if p not in rec["disabled"]:
            rec["disabled"].append(p)
    _write_record(tv, rec)

    progress(0.8, "Making Couch TV the home and sending your settings")
    tv.shell(f"cmd package set-home-activity {HOME_ACT}")
    resolved = (_lines(tv.shell(RESOLVE)) or [""])[-1]
    # "Display over other apps" is kept (autostart.grant switches it on below): it is what lets Couch TV open itself from the
    # background when the TV wakes. Undo puts it back to Android's default.
    from . import widgetperms        # the doorbell card the person turned on in Widget permissions stays on
    if widgetperms.keep_after_install(tv):
        done.append("widget permissions kept")
    smart_kept = bool(smart) and had_app and not replace_ha
    if smart_kept:
        smart = None
    cfg = home_config(people, weather)
    ha = base64.b64encode(json.dumps(smart, separators=(",", ":")).encode()).decode() if smart else "none"
    sets = f' --es bridge none --es config_b64 {cfg} --es ha_b64 {ha} --es key ""'
    stop = f"am force-stop {HOME_PKG}; "
    try:
        try:
            start_activity(tv, FROM_COMPUTER, sets, stop)
        except TvError as e:
            if e.code != "not_started":
                raise
            start_activity(tv, HOME_ACT, sets, stop)      # Couch TV 0.13.14 and older
    except TvError as e:
        if smart:
            raise _scrubbed(e, ha) from None              # a key never goes into an error or a log
        raise
    if smart:
        done.append("smart home sent")
    elif smart_kept:
        done.append("smart home left as it is on the TV")
    link, link_error = None, None
    if account and account.get("link"):
        time.sleep(3)                                 # the home is up, so its answer comes from the running app
        try:
            link = link_account(tv, account)
        except TvError as e:
            link, link_error = False, e.payload()
    if facts_tcl(tv):
        tv.shell(f"appops set {HOME_PKG} AUTO_START allow")
        tv.shell(f"appops set {HOME_PKG} APP_AUTO_START allow")
        done.append("TCL: AUTO_START allowed")

    progress(0.86, "Letting Couch TV open itself when the TV switches on")
    from . import autostart
    grants = autostart.grant(tv, present | {HOME_PKG})
    for line in grants["lines"]:
        done.append(line)

    progress(0.88, "Switching on the Home button watch")
    watch = True      # every Android TV and Google TV: the watch is part of setup, not only on TVs with Google's home
    if watch:
        tv.shell(f"pm grant {HOME_PKG} android.permission.WRITE_SECURE_SETTINGS")
        # First ask the app to put its own watch back (it knows what is the person's own off). Only an app that gives no answer, or says
        # off, gets the older way, after telling it the change is ours.
        said = watch_back(tv)
        if said == "declined":
            watch = False
            done.append("Home button watch left off (you switched it off)")
        else:
            time.sleep(3)
            listed = bool(re.search(re.escape(HOME_PKG) + r"/[A-Za-z0-9_.]*FireWatch",
                                    tv.shell("settings get secure enabled_accessibility_services") or ""))
            if said != "on" or not listed:
                watch_own_change(tv)
                cur = tv.shell("settings get secure enabled_accessibility_services").strip()
                parts = [s for s in cur.split(":") if s and s != "null"]
                ours = [s for s in parts if "FireWatch" in s and s.startswith(HOME_PKG + "/")]
                rest = [s for s in parts if s not in ours]
                if ours:
                    # Listed already, but after the force-stop Android shows it as crashed and never binds it
                    # again (couch-tv issue #37): take it out and put it back.
                    if rest:
                        tv.shell(f"settings put secure enabled_accessibility_services {':'.join(rest)}")
                    else:
                        tv.shell("settings delete secure enabled_accessibility_services")
                    time.sleep(2)
                tv.shell(f"settings put secure enabled_accessibility_services {':'.join(rest + [WATCH])}")
                tv.shell("settings put secure accessibility_enabled 1")
            done.append("Home button watch on")

    bound = None
    if watch:
        progress(0.92, "Checking the Home button watch is running")
        bound = wait_watch_bound(tv)
    progress(0.93, "Checking the TV's Power on setting")
    power = autostart.power_on(tv, fire)
    if power["status"] == "set":
        done.append(power["words"])
    progress(0.95, "Pressing Home")
    autostart.wake_if_asleep(tv)     # a TV in standby that still answers ADB is woken first, so Home has a screen to open on
    result = check_home(tv)
    progress(1.0, "Done")
    return {"autostart": {"grants": grants["results"], "power_on": power}, "changed": done, "front": result["ok"], "home_key_opens": "Couch TV" if resolved.startswith(HOME_PKG + "/") else resolved,
            "watch": watch, "watch_bound": bound, "fire": fire, "disabled": rec["disabled"],
            "warning": watch_warning(other_watches(tv)), "other_front": result.get("other_front"),
            "ontv_alias_left": alias_left, "link": link, "link_error": link_error, "smart_kept": smart_kept}


WATCH_BACK = f"am broadcast -n {HOME_PKG}/.SetupLink --ez watch_back true --include-stopped-packages"
WATCH_OWN_CHANGE = f"am broadcast -n {HOME_PKG}/.SetupLink --ez watch_own_change true --include-stopped-packages"


def watch_back(tv):
    """Asks Couch TV's home app to put its Home button watch back (it starts with no screen, even when it was force stopped). The app
    says "couchtv-watch on", "couchtv-watch off" or "couchtv-watch declined" (the person switched it off themselves) in the broadcast's
    result. Answers "on", "off", "declined", or None when the app gives no answer (an older app, or not installed)."""
    m = re.search(r"couchtv-watch (on|off|declined)", tv.shell(WATCH_BACK) or "")
    return m.group(1) if m else None


def watch_own_change(tv):
    """Tells the app the next change to the accessibility list is Setup's own, not the person switching the watch off."""
    tv.shell(WATCH_OWN_CHANGE)


WATCH_LABEL = "Home button watch"   # FireWatch's android:label in tv-home's AndroidManifest.xml


def bound_services(tv):
    """The "Bound services" part of dumpsys accessibility, all of it: with more than one service bound
    (Projectivy's, say) it runs over several lines (reported by killy10o10)."""
    out = tv.shell("dumpsys accessibility")
    if "Bound services:" not in out:
        return ""
    part = out.split("Bound services:", 1)[1]
    for end in ("Enabled services:", "Binding services:", "Crashed services:"):
        part = part.split(end, 1)[0]
    return part


def watch_bound(tv):
    part = bound_services(tv)
    return WATCH_LABEL in part or f"{HOME_PKG}/" in part


def wait_watch_bound(tv, seconds=10):
    for _ in range(seconds):
        if watch_bound(tv):
            return True
        time.sleep(1)
    return False


def facts_tcl(tv):
    return "tcl" in (tv.prop("ro.product.manufacturer") + " " + tv.prop("ro.product.brand")).lower()


_FRONT_PKG = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+/")


def front(tv):
    """What is in front. mCurrentFocus first; when that says nothing (empty, or "mCurrentFocus=null" while the TV changes input or
    shows its logo) the resumed activity answers (mResumedActivity, or topResumedActivity on newer Android)."""
    out = tv.shell("dumpsys window | grep -m1 mCurrentFocus").strip()
    if not _FRONT_PKG.search(out):
        alt = tv.shell("dumpsys activity activities | grep -m1 -E 'mResumedActivity|topResumedActivity'").strip()
        if _FRONT_PKG.search(alt):
            return alt
    return out


def check_home(tv, pkg=HOME_PKG):
    """Presses Home and looks at what came forward. Waits a moment first, so the screen from before
    the press is not counted."""
    tv.key("HOME")
    time.sleep(2)
    seen = ""
    ok = False
    for _ in range(6):
        seen = front(tv)
        if pkg in seen:
            ok = True
            break
        time.sleep(1)
    listed = WATCH in tv.shell("settings get secure enabled_accessibility_services")
    # In front but not couch-tv's home: say which, so the page does not blame "the TV's own home" for
    # couch-tv's other app (the on-TV app) holding the Home button.
    other = "ontv" if (not ok and ONTV_PKG in seen) else None
    return {"ok": ok, "front": seen, "watch_bound": watch_bound(tv) if listed else None,
            "warning": watch_warning(other_watches(tv)), "other_front": other}


# ---- 3. the phone remote (the on-TV app, optional) ----

def phone_remote(tv, apk_path, f, progress=lambda fr, msg=None: None):
    """Installs the "lives on the TV" app next to the home, for the phone remote. It does not take
    the Home button (the home above does). Its grants are the ones on-tv/README.md lists."""
    tv.install(apk_path, lambda fr: progress(0.8 * fr, "Copying the phone remote app" if fr < 1 else "Installing it"))
    progress(0.85, "Giving it its permissions")
    tv.shell(f"pm grant {ONTV_PKG} android.permission.WRITE_SECURE_SETTINGS")
    tv.shell(f"appops set {ONTV_PKG} SYSTEM_ALERT_WINDOW allow")
    from . import autostart       # usage access on every Android TV (it was Fire TV only), and restricted settings on Android 13 and newer
    autostart.grant(tv, _packages(tv) | {ONTV_PKG})
    tv.shell(f"am start -n {ONTV_PKG}/.SetupActivity --ez {OWN_OPEN_EXTRA} true")
    time.sleep(3)
    # Installing an app can make Android drop couch-tv as the chosen home (seen on a TCL): say it again.
    tv.shell(f"cmd package set-home-activity {HOME_ACT}")
    progress(1.0, "Done")
    return {"address": f"http://{tv.ip}:5400", "setup": f"http://{tv.ip}:5400/setup"}


# ---- 4. debugging off again (optional, at the end) ----

def debugging_off(tv, route):
    """Wireless debugging off (route tls), or every kind of debugging off (route tcp, as remove-all.sh
    DEV_OFF=1). The connection drops straight after, which is expected."""
    cmd = "settings put global adb_wifi_enabled 0" if route == "tls" else \
        "settings put global adb_wifi_enabled 0; settings put global adb_enabled 0"
    try:
        tv.dev.shell(cmd, timeout_s=10, read_timeout_s=10)
    except Exception:
        pass
    tv.close()


# ---- 5. undo (undo.sh, then remove-all.sh) ----

def tidy_has_record(tv):
    from . import tidy
    return tidy.has_record(tv)


def undo_plan(tv):
    rec = record(tv)
    present = _packages(tv)
    disabled = _packages(tv, "-d")
    back = [p for p in NEVER_OFF + (rec["disabled"] or [AMBIENT]) if p in present and p in disabled]
    return {
        "home_installed": HOME_PKG in present, "ontv_installed": ONTV_PKG in present,
        "switch_back_on": sorted(set(back)), "home": rec["home"] or "the TV's own home",
        "home_name": friendly_home(rec["home"]) if rec["home"] else "the TV's own home",
        "tidy_changes": tidy_has_record(tv),
    }


def undo(tv, progress=lambda f, msg=None: None):
    done = []
    from . import tidy      # the Tidy up step's own record: put back first, exactly as it was
    progress(0.05, "Putting back the tidy up changes")
    tidied = tidy.restore_all(tv)
    if any(r["status"] in ("off", "left") for r in tidied["results"].values()):
        done.append("tidy up changes put back")
    rec = record(tv)
    present = _packages(tv)
    pkgs = list(NEVER_OFF) + (rec["disabled"] or [AMBIENT])
    progress(0.1, "Switching back on what Couch TV switched off")
    for p in dict.fromkeys(pkgs):
        if p in present:
            tv.shell(f"pm enable {p}")
    done.append("switched back on")
    from . import widgetperms        # Widget permissions: back to Android's defaults
    widgetperms.all_off(tv)
    from . import autostart        # the sleep and wake setup: usage access, restricted settings, Power on behaviour back as it was
    back = autostart.undo(tv)
    done.extend(back)
    tv.shell(f"appops set {HOME_PKG} SYSTEM_ALERT_WINDOW default; appops set {HOME_PKG} WRITE_SETTINGS default; "
             f"pm revoke {HOME_PKG} android.permission.WRITE_SECURE_SETTINGS; "
             f"cmd notification disallow_listener {HOME_PKG}/{HOME_PKG}.SpotifySessionAccess")
    progress(0.3, "Switching off the Home button watch")
    cur = tv.shell("settings get secure enabled_accessibility_services").strip()
    parts = [s for s in cur.split(":") if s and s != "null"]
    keep = [s for s in parts if not s.startswith(HOME_PKG + "/") and not s.startswith(ONTV_PKG + "/")]
    if keep != parts:
        if keep:
            tv.shell(f"settings put secure enabled_accessibility_services {':'.join(keep)}")
        else:
            tv.shell("settings delete secure enabled_accessibility_services")
        done.append("Home button watch off")
    home = rec["home"]
    if not home:
        homes = _lines(tv.shell(QUERY_HOMES))
        for pkg in ("com.google.android.apps.tv.launcherx", "com.google.android.tvlauncher", "com.amazon.tv.launcher"):
            if pkg in present:
                home = next((h for h in homes if h.startswith(pkg + "/")), "")
                if home:
                    break
    if home and ACT_RE.match(home):
        tv.shell(f"cmd package set-home-activity {home}")
        done.append("home back to " + home)
    progress(0.5, "Removing the Couch TV apps")
    for p in (HOME_PKG, ONTV_PKG):
        if p in present:
            out = tv.shell(f"pm uninstall {p}", 120)
            if "Success" not in out:
                raise TvError("The TV would not remove a Couch TV app. Restart the TV, then try again.", "uninstall_failed", f"{p}: " + out.strip()[-160:])
            done.append("removed " + p)
    tv.shell(f"rm -rf {RECORD_DIR} {RECORD_DIR}.apk {RECORD_DIR}.parts {RECORD_DIR}.b64")
    _save_local(serial(tv), None)
    progress(0.85, "Pressing Home")
    tv.key("HOME")
    time.sleep(2)
    now = (_lines(tv.shell(RESOLVE)) or [""])[-1]
    progress(1.0, "Done")
    return {"changed": done, "home_now": now, "tidy": tidied["results"]}
