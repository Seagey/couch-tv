"""The "computer left on" opener for Android TV and Google TV.

The helper keeps an ADB link to each Android or Google TV that was set up from this computer, watches for the TV waking
(`dumpsys power` says Awake again, or the TV's link comes back after standby switched its Wi-Fi off), and a few seconds
later opens Couch TV with `am start`.

The safe rule, always: Couch TV only opens when the front is positively the TV's own launcher (its home), read the same way
twice in a row. An empty or unknown front (a logo, a switch of input, a screen that says nothing) never opens it. An HDMI input,
live TV, a game console or any app that is on screen is never covered, and nothing is opened when Couch TV is already in front.

Cheap by design: every 5 seconds one shell call asks `dumpsys power` (a few bytes). While the TV is asleep that is all; while it is awake
the same call also reads the card's Fix it for me request and, every 30 s, writes the heartbeat. The
window is read only after a wake. A TV that turns the key down is asked once a day at most (never a prompt on the TV every
half minute), and the network is searched for a moved TV once an hour at most, and only after the link has been down a while.

The link is found again by name when the TV changes address (finder.known_for: serial hash, then the name the TV announces).
Nothing here puts text from the TV into a command. Never raises out of step().
"""
import re
import threading
import time

from .. import autostart, steps
from ..tv import TvError

HOME_PKG, ONTV_PKG = steps.HOME_PKG, steps.ONTV_PKG
OURS = (HOME_PKG, ONTV_PKG)
POLL_S = 5
LOOK_S = 20             # how long after a wake the home is looked for (some TVs show a logo first)
RETRY_BASE, RETRY_MAX = 5, 60
REJECTED_WAIT = 24 * 3600     # the TV turned the key down: ask again once a day at most (or when the person presses Connect)
RELOCATE_FIRST_S = 600        # the link has been down this long before the TV is looked for at another address
RELOCATE_EVERY_S = 3600       # and then at most once an hour
REJECTED_CODES = ("not_allowed", "not_paired")
PKG_RE = steps.PKG_RE
REJECTED_WORDS = "Open Couch TV Setup and press Connect to link this TV again."
# The card on the TV (FixItActivity, "Fix it for me") talks to this watcher through three fixed global settings, no network
# listener, nothing from the TV put in a command except a number checked against a pattern:
#   HEARTBEAT_KEY  written by this watcher, the TV's own clock in seconds, about every 30 s while the TV is awake: "a computer is here".
#   REQUEST_KEY    written by the card when the person presses Fix it for me: its time in milliseconds. Read on every awake poll.
#   RESULT_KEY     written here when the fix is done: "<request>:working" when claimed, then "<request>:<ok|power|check|failed>". The card shows plain words for it.
HEARTBEAT_KEY, REQUEST_KEY, RESULT_KEY = autostart.HEARTBEAT_KEY, autostart.REQUEST_KEY, autostart.RESULT_KEY
HEARTBEAT_EVERY = 30      # seconds between heartbeats (the card counts one under two minutes old as fresh)
REQUEST_MAX_AGE = 180     # a request older than this (the card was closed long ago) is cleared and not acted on
REQUEST_RE = re.compile(r"[0-9]{10,16}")      # ASCII digits only (used with fullmatch)
NOW_RE = re.compile(r"[0-9]{1,12}")
M_REQ, M_NOW = "@@REQ", "@@NOW"              # marker lines between the two answers
STATES = ("watching", "asleep", "looking", "opened", "left", "reconnecting", "rejected")


def wakefulness(tv):
    """"awake", "asleep" (asleep or dozing), "dream" (the screen saver: neither a sleep nor a wake) or None when the TV does not say."""
    out = tv.shell("dumpsys power | grep -m1 mWakefulness=") or ""
    m = re.search(r"mWakefulness=(\w+)", out)
    if not m:
        return None
    w = m.group(1).lower()
    return "awake" if w == "awake" else "dream" if w == "dreaming" else "asleep"


def front_pkg(tv):
    """The package of the window in front, "" when the TV does not say (a logo, a switch of input, a screen off)."""
    out = steps.front(tv)
    m = re.search(r"([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)/", out)
    return m.group(1) if m else ""


def home_packages(tv):
    """The real launchers: Google's and Amazon's own, and the one the TV resolves as its home. Never Couch TV's own, never Settings
    (its FallbackHome also answers to the home category), never anything that looks like an input or live TV."""
    pk = set(steps.STOCK_HOMES)
    resolved = (steps._lines(tv.shell(steps.RESOLVE)) or [""])[-1]
    if "/" in resolved:
        p = resolved.split("/", 1)[0]
        if PKG_RE.match(p) and p not in OURS and not _not_a_home(p):
            pk.add(p)
    return pk


def _not_a_home(pkg):
    low = pkg.lower()
    return any(w in low for w in ("settings", "setupwraith", "fallback", "livetv", "tvinput", ".tvx", "hdmi", "inputs"))


def open_couch_tv(tv):
    """Opens Couch TV: the home app when it is installed, else the phone remote app. Answers True when the TV said it started."""
    pkgs = steps._packages(tv)
    if HOME_PKG in pkgs:
        out = tv.shell(f"am start -n {steps.HOME_ACT} --ez {steps.OWN_OPEN_EXTRA} true") or ""
        return "Starting: Intent" in out and not re.search(r"(?m)^\s*(Error|Exception|java\.lang)|does not exist|Permission Denial", out)
    if ONTV_PKG in pkgs:
        out = tv.shell(f"am start -n {ONTV_PKG}/.HomeActivity --ez {steps.OWN_OPEN_EXTRA} true") or ""    # marked as ours, like the home app's
        if "Starting: Intent" in out and not re.search(r"(?m)^\s*(Error|Exception|java\.lang)|does not exist|Permission Denial", out):
            return True
        out = tv.shell(f"monkey -p {ONTV_PKG} -c android.intent.category.LEANBACK_LAUNCHER 1") or ""
        return "Events injected: 1" in out
    return False


class WakeWatcher:
    """One TV. step() is one look; loop() calls it every few seconds. Everything the outside world is (the ADB link, the clock,
    the search for a moved TV) is given in, so tests run it with a pretend TV and no waiting."""

    def __init__(self, entry, connect, locate=None, sleep=time.sleep, clock=time.monotonic, on_move=None, look_s=LOOK_S):
        self.entry = dict(entry)
        self.connect, self.locate, self.on_move = connect, locate, on_move
        self.sleep, self.clock = sleep, clock
        self.look_s = look_s
        self.tv = None
        self.homes = set()
        self.last = None             # the last wakefulness read: "awake", "asleep"
        self.was_couch = False       # Couch TV was in front when the last wake was looked at
        self.down_since = None       # the link was lost and not yet back: standby that switched Wi-Fi off, or a restart
        self.fails = 0
        self.next_try = 0
        self.next_relocate = None
        self.state = "reconnecting"
        self.opened = 0              # how many times Couch TV was opened by this watcher
        self.last_words = ""
        self.next_beat = 0
        self._claimed = None         # the request this watcher wrote "working" for: its own claim is retried after a lost link
        self.fixed = 0               # how many Fix it for me requests this watcher answered
        self._stop = threading.Event()

    # ---- the link ----

    def _drop(self):
        if self.tv is not None:
            try:
                self.tv.close()
            except Exception:
                pass
        self.tv = None
        if self.down_since is None:
            self.down_since = self.clock()
        self.state = "asleep"

    def retry(self):
        """The person pressed Connect in Setup (the TV allowed this computer again): ask the TV now."""
        self.fails = 0
        self.next_try = 0
        self.next_relocate = None
        if self.state == "rejected":
            self.state = "reconnecting"

    def _reconnect(self):
        if self.clock() < self.next_try:
            return False
        rejected = False
        try:
            self.tv = self.connect(self.entry)
        except Exception as e:
            self.tv = None
            # only a real refusal of the key; a TV that is off, asleep or restarting is not one
            rejected = getattr(e, "code", None) in REJECTED_CODES and getattr(e, "extra", {}).get("refused") is True
        if self.tv is None:
            self.fails += 1
            if rejected:
                # The TV answered and turned this computer's key down. Asking again would put "Allow USB debugging?" on the screen
                # each time, so wait a day, and say what the person can do.
                self.state = "rejected"
                self.next_try = self.clock() + REJECTED_WAIT
                self.last_words = REJECTED_WORDS
                return False
            self.next_try = self.clock() + min(RETRY_MAX, RETRY_BASE * self.fails)
            if self.down_since is None:
                self.down_since = self.clock()
            self._maybe_relocate()
            self.state = "reconnecting" if self.fails > 1 else "asleep"
            return False
        self.fails = 0
        self.next_try = 0
        self.next_relocate = None
        if self.last_words == REJECTED_WORDS:
            self.last_words = ""
        return True

    def _maybe_relocate(self):
        """Searching the network costs a lot of knocks: only after the link has been down a while, then once an hour."""
        if not self.locate or self.down_since is None:
            return
        now = self.clock()
        if self.next_relocate is None:
            self.next_relocate = self.down_since + RELOCATE_FIRST_S
        if now >= self.next_relocate:
            self.next_relocate = now + RELOCATE_EVERY_S
            self._relocate()

    def _relocate(self):
        """The TV may have a new address: look for it by serial, then by name."""
        try:
            ip = self.locate(self.entry)
        except Exception:
            ip = None
        if ip and ip != self.entry["ip"]:
            was = self.entry["ip"]
            self.entry["ip"] = ip
            self.next_try = 0
            if self.on_move:
                try:
                    self.on_move(was, dict(self.entry))
                except Exception:
                    pass

    # ---- a look ----

    def step(self):
        """One look. Returns the event: "woke", "opened", "left", "idle", "down"."""
        try:
            return self._step()
        except Exception:
            self._drop()
            return "down"

    def _step(self):
        if self.tv is None:
            if not self._reconnect():
                return "down"
            # The link is back after being lost: the TV was in standby (Wi-Fi off) or restarted. That is a wake.
            was_down = self.down_since is not None
            self.down_since = None
            self.homes = home_packages(self.tv)
            self._beat()                 # "a computer is here" first, so a card that opens right after standby sees it
            self.last = "awake"
            if was_down:
                return self._woke()
        try:
            wake, req = self._look()
        except Exception:
            self._drop()
            return "down"
        if req and wake != "asleep":
            self._fix(req)
        if wake == "dream":
            return "idle"              # the screen saver: leaving it is not a wake
        if wake is None:
            wake = "awake"             # a TV that does not say: nothing is opened without a front that is its home
        if wake == "awake":
            if self.last == "asleep":
                self.last = "awake"
                return self._woke()
            self.last = "awake"
            self.state = "watching"
            return "idle"
        # asleep or dozing
        self.last = "asleep"
        self.state = "asleep"
        return "idle"

    # ---- the card on the TV: heartbeat, and Fix it for me ----

    def _beat(self):
        """The heartbeat now (the TV's own clock): a link that comes back after standby says "a computer is here" before anything else."""
        self.tv.shell(f"settings put global {HEARTBEAT_KEY} $(date +%s)")
        self.next_beat = self.clock() + HEARTBEAT_EVERY

    def _look(self):
        """One short ask. Asleep, only the power state comes back. Awake (or dreaming) the same call also reads a Fix it for me request
        and the TV's clock (to judge its age by) and, about every HEARTBEAT_EVERY seconds, writes the heartbeat. The two answers sit
        between marker lines, so nothing is read by guessing. Answers (wakefulness, request id or None)."""
        beat = ""
        due = self.clock() >= self.next_beat
        if due:
            beat = f" settings put global {HEARTBEAT_KEY} $(date +%s);"
            self.next_beat = self.clock() + HEARTBEAT_EVERY
        cmd = ("dumpsys power | grep -m1 mWakefulness= | { read l; echo \"$l\"; case \"$l\" in \"\"|*Awake*|*Dreaming*)" + beat +
               f" echo {M_REQ}; settings get global {REQUEST_KEY}; echo {M_NOW}; date +%s;; esac; }}")
        out = self.tv.shell(cmd) or ""
        m = re.search(r"mWakefulness=(\w+)", out)
        wake = None
        if m:
            w = m.group(1).lower()
            wake = "awake" if w == "awake" else "dream" if w == "dreaming" else "asleep"
        if due and wake not in ("awake", "dream", None):
            self.next_beat = 0                      # it was not written (asleep): write it at the first awake look
        lines = [l.rstrip("\r") for l in out.split("\n") if "Broken pipe" not in l and "Failed to write" not in l]
        if M_REQ not in lines or M_NOW not in lines or lines.index(M_REQ) > lines.index(M_NOW):
            return wake, None
        a, b = lines.index(M_REQ), lines.index(M_NOW)
        asked = lines[a + 1:b]
        tail = [l for l in lines[b + 1:] if l.strip()]
        if len(asked) != 1 or not tail or not NOW_RE.fullmatch(tail[0].strip()):
            return wake, None                       # "null" (nothing asked), or a value that is not one plain number: never acted on
        value = asked[0].strip()
        if not REQUEST_RE.fullmatch(value):
            return wake, None
        age = int(tail[0].strip()) - int(value) // 1000
        if -60 <= age <= REQUEST_MAX_AGE:
            return wake, value
        self._clear(value)                          # stale: the card was closed long ago
        return wake, None

    def _clear(self, req):
        """Takes the request back, but only if it is still this one (the card may have asked again). req is ASCII digits, checked."""
        self.tv.shell(f'[ "$(settings get global {REQUEST_KEY})" = "{req}" ] && settings delete global {REQUEST_KEY}')

    def _fix(self, req):
        """The same repair Setup runs (the permissions, the Home button watch, the home choice) and the Power on step, then the answer.
        The request is claimed first ("<request>:working" in the result), so it runs once. It runs only while one of the Couch TV
        apps is in front (the card is): never over an HDMI input, live TV or an app, which answers failed.
        ok: done. power: done, and the one thing left is the TV's own Power on menu (a brand known to have one). check: done, and the
        Power on setting could not be read, so the person is asked to look. failed: it did not hold. Never opens a screen."""
        have = (self.tv.shell(f"settings get global {RESULT_KEY}") or "").strip()
        if have.startswith(req + ":") and not (have == f"{req}:working" and self._claimed == req):
            return                                   # already claimed (by another) or answered; our own "working" is retried after a lost link
        self._claimed = req
        self.tv.shell(f"settings put global {RESULT_KEY} {req}:working")
        code = "failed"
        try:
            if front_pkg(self.tv) in OURS:
                autostart.repair(self.tv)
                have = steps._packages(self.tv)
                held = all(autostart._op_is(self.tv, HOME_PKG, op) for op in ("SYSTEM_ALERT_WINDOW", "GET_USAGE_STATS")) if HOME_PKG in have else True
                if held:
                    p = autostart.power_on(self.tv)["status"]
                    code = "ok" if p != "manual" else "power" if autostart.has_power_menu(self.tv) else "check"
        except TvError:
            raise
        except Exception:
            code = "failed"
        self._clear(req)
        self.tv.shell(f"settings put global {RESULT_KEY} {req}:{code}")
        self._claimed = None
        self.fixed += 1
        self.last_words = "Fixed Couch TV opening at power on, as the TV asked." if code != "failed" else "Could not finish the fix the TV asked for."

    def _woke(self):
        """The TV woke: watch the front for a few seconds, and open Couch TV only when it settles on the TV's own home."""
        self.state = "looking"
        deadline = self.clock() + self.look_s
        tried = 0
        prev = None
        while True:
            try:
                pkg = front_pkg(self.tv)
            except Exception:
                self._drop()
                return "down"
            if pkg in OURS:
                self.state = "watching"
                self.was_couch = True
                return "woke"            # Couch TV is already in front: nothing to do
            if pkg and pkg == prev:      # the same thing twice in a row: the screen has settled
                if pkg in self.homes:
                    ok = tried < 2 and open_couch_tv(self.tv)
                    tried += 1
                    if ok:
                        self.opened += 1
                        self.state = "opened"
                        self.last_words = "Opened Couch TV when the TV switched on."
                        self.sleep(2)    # then the loop looks again: the home may flash back once
                        if front_pkg(self.tv) in OURS:
                            self.was_couch = True
                            return "opened"
                    prev = None
                else:
                    self.state = "left"  # an input, live TV or an app is on screen: never covered
                    self.last_words = "The TV switched on to something else, so Couch TV was left alone."
                    return "left"
            else:
                prev = pkg or None       # empty or still changing: never opened on that
            if self.clock() >= deadline:
                self.state = "watching"
                return "woke"
            self.sleep(2)

    # ---- the thread ----

    def loop(self):
        while not self._stop.is_set():
            self.step()
            self._stop.wait(POLL_S)

    def start(self):
        self._thread = threading.Thread(target=self.loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self.tv is not None:
            try:
                self.tv.close()
            except Exception:
                pass
            self.tv = None

    def snapshot(self):
        return {"name": self.entry.get("name") or "TV", "ip": self.entry["ip"], "state": self.state, "opened": self.opened,
                "words": self.last_words, "link": self.state, "route": self.entry.get("route")}


def default_connect(entry):
    """A link to the TV the way Setup made it (the key the TV allowed, or Wireless debugging)."""
    from .. import finder, identity
    from ..tv import Tv
    ident = identity.Identity()
    if entry.get("route") == "tls":
        port = finder.connect_port(entry["ip"], 2.0) or entry.get("port")
        return Tv(entry["ip"], ident, route="tls", port=port, allow_wait_s=10)
    return Tv(entry["ip"], ident, route="tcp", port=int(entry.get("port") or 5555), allow_wait_s=10)


def default_locate(entry):
    """A scan, then the TV known by serial or name; its new address, or None."""
    from .. import finder, paths
    import json
    try:
        known = json.loads((paths.data() / "known-tvs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    rows = finder.scan(known=known, confirm=False)
    for t in rows or []:
        k = t.get("known") or {}
        if (entry.get("key") and k.get("key") == entry["key"]) or (entry.get("sid") and k.get("sid") == entry["sid"]):
            return t.get("ip")
    return None


class WakeSet:
    """The watchers for helper.json's wake_tvs: one each, added and dropped as the list changes."""

    def __init__(self, connect=default_connect, locate=default_locate, factory=WakeWatcher, on_move=None):
        self.connect, self.locate, self.factory, self.on_move = connect, locate, factory, on_move
        self.watchers = {}
        self.lock = threading.RLock()

    @staticmethod
    def _id(entry):
        return entry.get("key") or entry["ip"]

    def sync(self, wake_tvs, start=True):
        with self.lock:
            want = {self._id(e): e for e in wake_tvs or []}
            for k in [k for k in self.watchers if k not in want]:
                self.watchers.pop(k).stop()
            for k, e in want.items():
                if k not in self.watchers:
                    w = self.factory(e, self.connect, self.locate, on_move=self.on_move)
                    self.watchers[k] = w
                    if start:
                        w.start()
                else:
                    w = self.watchers[k]
                    entry = getattr(w, "entry", None)
                    # Setup saved this TV again (the person pressed Connect): ask the TV again now
                    if isinstance(entry, dict) and e.get("at") and e.get("at") != entry.get("at"):
                        entry["at"] = e["at"]
                        w.retry()
            return list(self.watchers)

    def stop(self):
        with self.lock:
            for w in self.watchers.values():
                w.stop()
            self.watchers = {}

    def snapshot(self):
        return [w.snapshot() for w in self.watchers.values()]
