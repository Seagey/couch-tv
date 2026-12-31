"""Coming on by itself when the TV is switched on (4 Dec 2026, lane "fix 2" of coord/AUTOSTART-1204.md).

What Setup does here, all of it safe and undoable, over the ADB link it already has:

  1. Couch TV's home keeps "Display over other apps" (app op SYSTEM_ALERT_WINDOW), so Android lets it open itself
     from the background after the TV wakes.
  2. "Usage access" (GET_USAGE_STATS) for both Couch TV apps, on every Android TV (it used to be Fire TV only), so the
     app can see what was in front when the TV came back.
  3. Android 13 and newer: "restricted settings" allowed (ACCESS_RESTRICTED_SETTINGS), so the Home button watch is not
     switched off again by Android (couch-tv issue 368).
  4. The TV's "Power on behaviour" (Home screen or Last input): read and set to Home screen where ADB can, and where
     it cannot, open the closest settings screen on the TV (open_power_screen) and say one short line, with the exact
     menu for the brand kept as words for when no screen can be opened.
  5. A real test: sleep, wake, look at what is in front. If Couch TV is not, run the repair and say so. An optional
     full restart test only when the person agreed.
  6. Undo reverses every one of these (undo()).

Never done here: switching off Google's own home (that made a Sony restart in a loop), and nothing is tested or
changed unless Couch TV was in front first, so an HDMI input or live TV is never covered.
Every command is fixed text in this file. Nothing from the page or the TV is put into a shell command, except a
setting's own old value, which is checked against a short pattern first.
"""
import re
import time

from . import steps
from .tv import TvError

HOME = steps.HOME_PKG
ONTV = steps.ONTV_PKG
RECORD_FILE = steps.RECORD_DIR + "/autostart"
# The card on the TV (Fix it for me) talks to the Helper through these three global settings (helper/wakewatch.py). Undo removes them.
HEARTBEAT_KEY, REQUEST_KEY, RESULT_KEY = "couchtv_helper_seen", "couchtv_fix_request", "couchtv_fix_result"
ANDROID_13 = 33                                   # "restricted settings" came with Android 13 (API 33)
VALUE_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,40}$")
# What was changed, noted on the TV so Undo can reverse exactly that.
OVERLAY, USAGE, RESTRICTED, POWER_ON = "overlay", "usage", "restricted", "poweron"

# Power on behaviour as a plain setting. No TV is known to keep it in a setting ADB can see (Sony and TCL keep it in
# their own menus), so these are probes: read only until a key exists AND holds one of exactly these two words, then
# it is written with the other word, and the old value is noted for Undo. Anything else is left alone.
POWER_KEYS = (
    ("global", "power_on_behavior", "home", "last_input"),
    ("secure", "power_on_behavior", "home", "last_input"),
    ("global", "tv_power_on_behavior", "home", "last_input"),
)

MENU = "Settings, System, Power and energy, Power on behaviour, then choose Home screen."
BRAND_STEP = {
    "sony": "On the TV: " + MENU,
    "tcl": "On the TV: " + MENU,
}
GENERIC_STEP = ("On the TV: open Settings, System, Power and energy, and look for Power on behaviour (some brands call it "
                "Power on source or Start up). Choose Home screen, not Last input. If your TV has no such item, leave it.")


def _ints(text):
    try:
        return int((text or "").strip() or 0)
    except ValueError:
        return 0


def _op_is(tv, pkg, op, want="allow"):
    out = tv.shell(f"appops get {pkg} {op}") or ""
    return bool(re.search(r"\b" + op + r"\b[^\n]*:\s*" + want + r"\b", out))


def _installed(tv):
    return steps._packages(tv)


def _record(tv):
    out = tv.shell(f"cat {RECORD_FILE} 2>/dev/null") or ""
    return [w for w in out.split() if w]


def _write_record(tv, words):
    if words:
        tv.shell(f"mkdir -p {steps.RECORD_DIR}; printf '%s\\n' {' '.join(words)} > {RECORD_FILE}")
    else:
        tv.shell(f"rm -f {RECORD_FILE}")


def _note(words, token):
    if token not in words:
        words.append(token)


# ---- 1 to 3: what lets Couch TV open itself ----

def grant(tv, present=None):
    """Overlay and usage access for the home app, usage access for the phone remote app, and (Android 13 and newer)
    restricted settings for both. Each is read back. Answers {"results": [{id, label, status, words}], "lines": [words]}."""
    present = steps._packages(tv) if present is None else present
    sdk = _ints(tv.prop("ro.build.version.sdk"))
    noted = _record(tv)
    plan = []
    if HOME in present:
        plan += [(OVERLAY, HOME, "SYSTEM_ALERT_WINDOW", "Display over other apps"),
                 (USAGE, HOME, "GET_USAGE_STATS", "Usage access")]
    if ONTV in present:
        plan.append((USAGE, ONTV, "GET_USAGE_STATS", "Usage access (phone remote app)"))
    if sdk >= ANDROID_13:
        for pkg in (HOME, ONTV):
            if pkg in present:
                plan.append((RESTRICTED, pkg, "ACCESS_RESTRICTED_SETTINGS", "Allow restricted settings"))
    results = []
    for kind, pkg, op, label in plan:
        token = f"{kind}:{pkg}"
        if _op_is(tv, pkg, op):
            results.append({"id": token, "label": label, "status": "already", "words": label + " was already on."})
            continue
        tv.shell(f"appops set {pkg} {op} allow")
        if _op_is(tv, pkg, op):
            _note(noted, token)
            results.append({"id": token, "label": label, "status": "done", "words": label + " is on."})
        else:
            results.append({"id": token, "label": label, "status": "refused",
                            "words": label + " did not switch on this time and nothing changed. Setup tries again each time it runs."})
    if sdk and sdk < ANDROID_13:
        results.append({"id": RESTRICTED, "label": "Allow restricted settings", "status": "not_needed",
                        "words": "This TV is older than Android 13, so restricted settings do not apply."})
    _write_record(tv, noted)
    return {"results": results, "lines": [r["words"] for r in results if r["status"] in ("done", "refused")]}


# ---- 4: the TV's own Power on behaviour ----

GTV_MENU = "Settings, System, Power and energy, Power-on behaviour, then choose Google TV home screen."
GTV_STEP = "On the TV: " + GTV_MENU


def is_google_tv(tv):
    """True when Google's own TV home (the Google TV home screen) is on this TV. False when the TV does not say."""
    try:
        return steps.STOCK_HOMES[0] in steps._packages(tv)
    except TvError:
        return False


def power_steps(facts_or_tv):
    """The one plain step for this TV's brand. A Google TV (facts "google_tv") reads its own words: Google TV home screen."""
    if facts_or_tv.get("google_tv"):
        return GTV_STEP
    text = " ".join(str(facts_or_tv.get(k, "")) for k in ("maker", "brand")).lower()
    for brand, words in BRAND_STEP.items():
        if brand in text:
            return words
    return GENERIC_STEP


# The screens that hold Power on behaviour, nearest first, each a fixed intent action (never anything the TV or the page says), started only
# when `cmd package resolve-activity` finds it. None is listed yet: Google TV's "Energy modes" screen (action
# com.google.android.tv.settings.energymodes, EnergyModesActivity) was tried on the Google TV Android 14 emulator and did not open a
# screen of its own, and nothing confirms it holds Power on behaviour, so it is not used. Sony, TCL and Hisense have no screen of their
# own in any dump or document here. Everything opens the generic Settings screen, with the generic words. A screen is added to this
# tuple only once it is confirmed on a TV or an image.
POWER_SCREENS = ()
SETTINGS_SCREEN = ("settings", "android.settings.SETTINGS")
SHORT_POWER = "On the TV, pick Power on behaviour, then Home screen, then press Back."
SHORT_SETTINGS = "On the TV, pick System, Power and energy, Power on behaviour, then Home screen, then press Back."
# Google TV's own words (real Toshiba Google TV, 4 Dec 2026): the item is "Power-on behaviour", the two choices "Google TV home screen"
# and "Last used input".
SHORT_POWER_GTV = "On the TV, pick Power-on behaviour, then Google TV home screen, then press Back."
SHORT_SETTINGS_GTV = "On the TV, pick System, Power and energy, Power-on behaviour, then Google TV home screen, then press Back."
OPEN_AGAIN = "Open it on the TV again"
ACTION_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.]{2,80}$")


def _resolve(tv, action):
    """The component this action opens on the TV, or None. The action is fixed text from this file."""
    if not ACTION_RE.match(action):
        return None
    out = tv.shell(f"cmd package resolve-activity --brief -a {action}") or ""
    last = ([l.strip() for l in out.splitlines() if "/" in l] or [""])[-1]
    return last if steps.ACT_RE.match(last) else None


_FRONT_RE = re.compile(r"([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)/")


def _front_pkg(tv):
    """The exact package of the window in front, "" when the TV does not say."""
    m = _FRONT_RE.search(steps.front(tv))
    return m.group(1) if m else ""


def open_power_screen(tv):
    """Open the closest settings screen for Power on behaviour on the TV. Only when Couch TV is in front first (an HDMI input,
    live TV or an app is never covered). Nothing is changed on the TV, so Undo has nothing to put back.
    {"opened": bool, "screen": "power" | "settings" | None, "words": ..., "again": button words}."""
    maker, brand = tv.prop("ro.product.manufacturer"), tv.prop("ro.product.brand")
    gtv = is_google_tv(tv)
    menu = power_steps({"maker": maker, "brand": brand, "google_tv": gtv})
    short_power, short_settings = (SHORT_POWER_GTV, SHORT_SETTINGS_GTV) if gtv else (SHORT_POWER, SHORT_SETTINGS)
    try:
        wake_if_asleep(tv)           # a TV in standby (still answering ADB) is woken first, so Couch TV is in front to test against
        if not (_front_has(tv, HOME) or _front_has(tv, ONTV)):
            return {"opened": False, "screen": None, "words": menu, "again": OPEN_AGAIN,
                    "why": "Couch TV was not on screen, so the TV's settings were not opened."}
        for kind, action in tuple(POWER_SCREENS) + (SETTINGS_SCREEN,):
            comp = _resolve(tv, action)
            if not comp:
                continue
            out = tv.shell(f"am start -a {action}") or ""
            if "Starting: Intent" not in out or re.search(r"(?m)^\s*(Error|Exception|java\.lang)|does not exist|Permission Denial", out):
                continue
            time.sleep(1.5)
            if _front_pkg(tv) == comp.split("/", 1)[0]:
                return {"opened": True, "screen": kind, "words": short_power if kind == "power" else short_settings, "again": OPEN_AGAIN}
    except TvError:
        pass
    return {"opened": False, "screen": None, "words": menu, "again": OPEN_AGAIN,
            "why": "Setup could not open the TV's settings."}


def has_power_menu(tv):
    """True when this TV's brand is one known to have a Power on behaviour menu (BRAND_STEP). Others may, but this does not guess."""
    text = " ".join((tv.prop("ro.product.manufacturer") or "", tv.prop("ro.product.brand") or "")).lower()
    return any(b in text for b in BRAND_STEP)


def power_on(tv, fire=None):
    """Read the setting where ADB can see it. {"status": "not_needed" | "already" | "set" | "manual", "words": ...}.
    manual: ADB cannot read or set it on this TV; words is the menu path, one step. The settings screen is opened by
    open_power_screen, later, once the sleep and wake test is done (it needs Couch TV in front, and this must not cover it)."""
    maker = tv.prop("ro.product.manufacturer")
    brand = tv.prop("ro.product.brand")
    if fire is None:
        fire = maker.lower() == "amazon"
    if fire:
        return {"status": "not_needed", "words": "Fire TV always switches on to its own home, so there is no Power on setting to change."}
    noted = _record(tv)
    for ns, key, home, last in POWER_KEYS:
        have = (tv.shell(f"settings get {ns} {key}") or "").strip()
        if have == home:
            return {"status": "already", "words": "The TV's Power on behaviour is already Home screen."}
        if have == last:
            tv.shell(f"settings put {ns} {key} {home}")
            if (tv.shell(f"settings get {ns} {key}") or "").strip() == home:
                _note(noted, f"{POWER_ON}:{ns}:{key}:{last}")
                _write_record(tv, noted)
                return {"status": "set", "words": "Set the TV's Power on behaviour to Home screen (it was Last input). Undo puts it back."}
            tv.shell(f"settings put {ns} {key} {last}")        # a half change is put back
            break
    return {"status": "manual", "words": power_steps({"maker": maker, "brand": brand, "google_tv": is_google_tv(tv)})}


# ---- 5: the real test ----

def _front_has(tv, pkg):
    return pkg in steps.front(tv)


def _wait_front(tv, pkg, seconds):
    for _ in range(seconds):
        if _front_has(tv, pkg):
            return True
        time.sleep(1)
    return _front_has(tv, pkg)


def _asleep(tv):
    """True when the TV says it is asleep (or dozing), False when it says awake, None when it does not say."""
    out = tv.shell("dumpsys power | grep -m1 mWakefulness=") or ""
    m = re.search(r"mWakefulness=(\w+)", out)
    if not m:
        return None
    return m.group(1).lower() in ("asleep", "dozing")


def wake_if_asleep(tv, wait=15, to_home=True):
    """A TV in standby still answers ADB (real Toshiba Google TV, 4 Dec 2026), and then Couch TV is not on screen, so the sleep and wake
    test and the settings screen were skipped. When the TV says it is asleep or dozing: send KEYCODE_WAKEUP, wait until it is awake, and
    when the TV's own home came up (the Home button watch replaces it) press Home once so Couch TV is in front.
    An awake TV is never touched, so an HDMI input or an app the person had on screen is never covered, and a TV that wakes onto
    something else is left on it. Never raises. {"woke": bool, "awake": bool | None, "front": ...}."""
    try:
        state = _asleep(tv)
        if state is not True:
            return {"woke": False, "awake": None if state is None else True, "front": ""}
        tv.key("WAKEUP")
        awake = False
        for _ in range(max(1, int(wait))):
            time.sleep(1)
            if _asleep(tv) is False:
                awake = True
                break
        if not awake:
            return {"woke": True, "awake": False, "front": steps.front(tv)}
        time.sleep(2)
        seen = steps.front(tv)
        # The TV's own home must be in front twice, a few seconds apart: a TV set to Last used input shows its home for a moment, then switches
        # to the HDMI input, and that input is never covered.
        if to_home and not (HOME in seen or ONTV in seen) and any(h in seen for h in steps.STOCK_HOMES):
            time.sleep(4)
            again = steps.front(tv)
            if not any(h in again for h in steps.STOCK_HOMES):
                return {"woke": True, "awake": True, "front": again}
            tv.key("HOME")
            _wait_front(tv, HOME, 6)
            seen = steps.front(tv)
        return {"woke": True, "awake": True, "front": seen}
    except TvError:
        return {"woke": False, "awake": None, "front": ""}


LOST_WORDS = ("Setup lost the TV while it slept and it did not come back over Wi-Fi. Turn it on with the TV remote, press Home, "
              "and carry on.")


def sleep_wake(tv, pkg=HOME, settle=6, wait=15, agree=True):
    """Sleep, check the TV really slept, wake, look. Only when the person agreed, and only when Couch TV is in front first
    (nothing else on the screen is ever covered or put to sleep by surprise).
    {"status": "ok" | "failed" | "skipped" | "unchecked", "front": ..., "words": ...}. "remote": True when the TV needs its remote."""
    if agree is not True:
        return {"status": "skipped", "front": "", "words": "The sleep and wake test was not run."}
    try:
        wake_if_asleep(tv)           # standby with ADB still answering: wake it first, or Couch TV is never on screen to test
        if not _front_has(tv, pkg):
            return {"status": "skipped", "front": steps.front(tv),
                    "words": "Couch TV was not on screen, so the sleep and wake test did not run. Press Home and run it again."}
        tv.key("SLEEP")
        time.sleep(settle)
        try:
            slept = _asleep(tv)
        except TvError:
            return {"status": "unchecked", "front": "", "remote": True, "words": LOST_WORDS}   # asleep with the Wi-Fi off
        if slept is None:
            # `dumpsys power` said nothing about wakefulness: no pass can be counted. Wake it again and keep the computer tick on.
            try:
                tv.key("WAKEUP")
            except TvError:
                return {"status": "unchecked", "front": "", "remote": True, "words": LOST_WORDS}
            return {"status": "unchecked", "front": steps.front(tv),
                    "words": "The sleep and wake test could not be checked: this TV does not say whether it is asleep. "
                             "Keeping this computer on is switched on for you."}
        if slept is False:
            return {"status": "unchecked", "front": steps.front(tv),
                    "words": "The TV did not go to sleep when asked, so the sleep and wake test checked nothing."}
        try:
            tv.key("WAKEUP")
        except TvError:
            return {"status": "unchecked", "front": "", "remote": True, "words": LOST_WORDS}
        time.sleep(2)
        ok = _wait_front(tv, pkg, wait)
        return {"status": "ok" if ok else "failed", "front": steps.front(tv),
                "words": ("Tested a sleep and wake: Couch TV was in front when the TV woke up." if ok else
                          "Tested a sleep and wake: the TV woke up on its own home, not Couch TV.")}
    except TvError:
        return {"status": "unchecked", "front": "", "remote": True, "words": LOST_WORDS}


LAST_WATCH_SAY = None      # the app's last answer to watch_back (on, off, declined), read by the Helper after a Fix it for me
WATCH_DECLINED_WORDS = "The watch was switched off in the TV's Accessibility settings. Press Turn on the watch now on the TV."
WATCH_RE = re.compile(re.escape(HOME) + r"/[A-Za-z0-9_.]*FireWatch")


def watch_listed(tv):
    """True when Couch TV's Home button watch is in the TV's accessibility list (read now)."""
    return bool(WATCH_RE.search(tv.shell("settings get secure enabled_accessibility_services") or ""))


def watch_held(tv, wait=6):
    """The watch is listed and, where the TV says what is bound (dumpsys accessibility), bound too. Fire OS lists it and binds it only
    after a restart, so there listed is all that can be read. Waits up to `wait` seconds for the bind."""
    if not watch_listed(tv):
        return False
    if "Bound services:" not in (tv.shell("dumpsys accessibility") or "") or (tv.prop("ro.product.manufacturer") or "").lower() == "amazon":
        return True
    return steps.wait_watch_bound(tv, wait)


def rebind_watch(tv, present=None, ask=True):
    """Couch TV's Home button watch put back. First the app is asked (the watch_back broadcast): it knows the difference between Android
    dropping the watch and the person switching it off. Only an app that gives no answer (an older one), or says off, gets the older way,
    the watch taken out of the accessibility list and put back, and only after telling it that change is ours. Read back after at least
    3 seconds: True only when the list names the watch afterwards (False when the home app is not on the TV, or the person switched it off)."""
    present = steps._packages(tv) if present is None else present
    if HOME not in present:
        return False
    global LAST_WATCH_SAY
    said = steps.watch_back(tv) if ask else None
    LAST_WATCH_SAY = said       # ask=False: the caller already asked the app and got no good answer
    if said == "declined":
        return False                 # the person's own off: not undone
    if ask:
        time.sleep(3)
    if said == "on" and watch_listed(tv):
        return True
    steps.watch_own_change(tv)
    cur = tv.shell("settings get secure enabled_accessibility_services").strip()
    parts = [s for s in cur.split(":") if s and s != "null"]
    rest = [s for s in parts if not (s.startswith(HOME + "/") and "FireWatch" in s)]
    if len(rest) != len(parts):
        if rest:
            tv.shell(f"settings put secure enabled_accessibility_services {':'.join(rest)}")
        else:
            tv.shell("settings delete secure enabled_accessibility_services")
        time.sleep(2)
    tv.shell(f"settings put secure enabled_accessibility_services {':'.join(rest + [steps.WATCH])}")
    tv.shell("settings put secure accessibility_enabled 1")
    time.sleep(3)
    return watch_listed(tv)


def repair(tv):
    """What fixes a TV that woke on its own home: the home choice, the permissions, the watch. Answers True only when the watch is listed
    (and bound, where the TV says) afterwards: the repair is not held when Android keeps it off."""
    present = steps._packages(tv)
    tv.shell(f"cmd package set-home-activity {steps.HOME_ACT}")
    if steps.facts_tcl(tv):
        tv.shell(f"appops set {HOME} AUTO_START allow")
        tv.shell(f"appops set {HOME} APP_AUTO_START allow")
    grant(tv, present)
    if HOME not in present:
        return True                    # no home app of ours here: no watch to hold
    rebind_watch(tv, present)
    return watch_held(tv)


def test_and_repair(tv, agree=True):
    """The sleep and wake test (only when the person agreed), and if Couch TV did not come back, the repair and one more test.
    status: ok | repaired | failed | skipped | unchecked."""
    first = sleep_wake(tv, agree=agree)
    if first["status"] != "failed":
        return first
    try:
        repair(tv)
        tv.key("HOME")
        time.sleep(2)
    except TvError:
        return dict(first, status="unchecked", remote=True,
                    words="Couch TV did not come back after the sleep and wake, and Setup lost the TV during the repair. "
                          "Switch the TV on, press Home, and run the test again.")
    again = sleep_wake(tv)
    if again["status"] == "ok":
        return dict(again, status="repaired",
                    words="Couch TV did not come back the first time the TV woke, so Setup repaired it (the home choice and the "
                          "Home button watch) and tested again. It comes back now.")
    if again["status"] == "failed":
        return dict(again, status="failed",
                    words="Couch TV did not come back after the TV woke, even after a repair. Keep this computer on and Couch TV "
                          "opens when the TV turns on to its home (the tick on the last screen is switched on for you).")
    return again


def restart_test(tv, agree, wait_back=None, back_s=240, front_s=120):
    """Only when the person said yes. Restarts the TV, waits for it, and looks at what is in front. Never raises.
    status: ok | failed | skipped | unchecked."""
    if agree is not True:
        return {"status": "skipped", "words": "The restart test was not run."}
    try:
        if not _front_has(tv, HOME):
            return {"status": "skipped", "words": "Couch TV was not on screen, so the restart test did not run. Press Home and run it again."}
        try:
            tv.shell("reboot", 10)
        except TvError:
            pass                                  # the link drops as the TV goes down: expected
        wait_back = wait_back or getattr(tv, "reconnect", lambda: None)
        up = False
        waited = 0
        while waited < back_s:
            time.sleep(5)
            waited += 5
            try:
                wait_back()
                if (tv.shell("getprop sys.boot_completed") or "").strip() == "1":
                    up = True
                    break
            except Exception:
                continue
        if not up:
            return {"status": "unchecked", "words": "The TV did not come back to Setup within four minutes, so the restart test did "
                                                    "not finish. Switch the TV on and check what it shows."}
        ok = _wait_front(tv, HOME, front_s)
        return {"status": "ok" if ok else "failed",
                "words": ("Tested a full restart: Couch TV was in front when the TV came back." if ok else
                          "Tested a full restart: the TV came back on its own home, not Couch TV. Keep this computer on and Couch TV "
                          "opens when the TV turns on to its home, even after a restart.")}
    except TvError:
        return {"status": "unchecked", "words": "Setup lost the TV during the restart test. Switch it on and check what it shows."}


# ---- 6: undo ----

def undo(tv):
    """Every change above back to what it was. Safe when nothing was done."""
    noted = _record(tv)
    for pkg in (HOME, ONTV):
        for op in ("SYSTEM_ALERT_WINDOW", "GET_USAGE_STATS", "ACCESS_RESTRICTED_SETTINGS"):
            tv.shell(f"appops set {pkg} {op} default")
    back = []
    for w in noted:
        parts = w.split(":")
        if parts[0] == POWER_ON and len(parts) == 4 and parts[1] in ("global", "secure", "system") and all(VALUE_RE.match(p) for p in parts[2:]):
            tv.shell(f"settings put {parts[1]} {parts[2]} {parts[3]}")
            back.append("Power on behaviour put back")
    tv.shell(f"rm -f {RECORD_FILE}")
    for key in (HEARTBEAT_KEY, REQUEST_KEY, RESULT_KEY):
        tv.shell(f"settings delete global {key}")
    return back


# ---- 7: the computer choice, ticked for you ----

NO_RESTART_NEED = ("tcl", "amazon")     # these two come back on their own home (the boot jump), so a restart is not what fails


def wake_default(tv, test, restart):
    """Should "Keep this computer on" be ticked for the person? Yes when any test failed or could not finish, and on every
    brand where a restart is known to fail (all except TCL and Fire TV) unless the restart test ran and passed."""
    status = (test or {}).get("status")
    rstatus = (restart or {}).get("status")
    if status in ("failed", "unchecked") or rstatus in ("failed", "unchecked"):
        return True
    if rstatus == "ok":
        return False
    text = " ".join((tv.prop("ro.product.manufacturer") or "", tv.prop("ro.product.brand") or "")).lower()
    return not any(b in text for b in NO_RESTART_NEED)
