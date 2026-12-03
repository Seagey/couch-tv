"""The "computer left on" opener for Android TV and Google TV.

The helper keeps an ADB link to each Android or Google TV that was set up from this computer, watches for the TV waking
(`dumpsys power` says Awake again, or the TV's link comes back after standby switched its Wi-Fi off), and a few seconds
later opens Couch TV with `am start`.

The safe rule, always: Couch TV only opens when the TV's own home is in front, or when nothing can be read and Couch TV
was in front when the TV went to sleep. An HDMI input, live TV, a game console or any app that is on screen is never
covered, and nothing is opened when Couch TV is already in front.

The link is found again by name when the TV changes address (finder.known_for: serial hash, then the name the TV announces).
Nothing here puts text from the TV into a command. Never raises out of step().
"""
import re
import threading
import time

from .. import steps

HOME_PKG, ONTV_PKG = steps.HOME_PKG, steps.ONTV_PKG
OURS = (HOME_PKG, ONTV_PKG)
POLL_S = 3
LOOK_S = 20             # how long after a wake the home is looked for (some TVs show a logo first)
RETRY_BASE, RETRY_MAX = 5, 30
RELOCATE_AFTER = 3      # failed reconnects before the TV is looked for at another address
PKG_RE = steps.PKG_RE
STATES = ("watching", "asleep", "looking", "opened", "left", "reconnecting")


def wakefulness(tv):
    """"awake", "asleep" (asleep or dozing) or None when the TV does not say."""
    out = tv.shell("dumpsys power | grep -m1 mWakefulness=") or ""
    m = re.search(r"mWakefulness=(\w+)", out)
    if not m:
        return None
    return "awake" if m.group(1).lower() == "awake" else "asleep"


def front_pkg(tv):
    """The package of the window in front, "" when the TV does not say (a logo, a switch of input, a screen off)."""
    out = steps.front(tv)
    m = re.search(r"([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)/", out)
    return m.group(1) if m else ""


def home_packages(tv):
    """The packages of every home screen on the TV (Google's, the maker's), without Couch TV's own."""
    pk = set()
    for l in steps._lines(tv.shell(steps.QUERY_HOMES)):
        if "/" in l:
            p = l.split("/", 1)[0]
            if PKG_RE.match(p) and p not in OURS:
                pk.add(p)
    return pk | {p for p in steps.STOCK_HOMES}


def open_couch_tv(tv):
    """Opens Couch TV: the home app when it is installed, else the phone remote app. Answers True when the TV said it started."""
    pkgs = steps._packages(tv)
    if HOME_PKG in pkgs:
        out = tv.shell(f"am start -n {steps.HOME_ACT}") or ""
        return "Starting: Intent" in out and not re.search(r"(?m)^\s*(Error|Exception|java\.lang)|does not exist|Permission Denial", out)
    if ONTV_PKG in pkgs:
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
        self.was_couch = False       # Couch TV was in front at the last look while the TV was awake
        self.down_since = None       # the link was lost and not yet back: standby that switched Wi-Fi off, or a restart
        self.fails = 0
        self.next_try = 0
        self.state = "reconnecting"
        self.opened = 0              # how many times Couch TV was opened by this watcher
        self.last_words = ""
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

    def _reconnect(self):
        if self.clock() < self.next_try:
            return False
        try:
            self.tv = self.connect(self.entry)
        except Exception:
            self.tv = None
        if self.tv is None:
            self.fails += 1
            self.next_try = self.clock() + min(RETRY_MAX, RETRY_BASE * self.fails)
            if self.fails % RELOCATE_AFTER == 0 and self.locate:
                self._relocate()
            self.state = "reconnecting" if self.fails > 1 else "asleep"
            return False
        self.fails = 0
        self.next_try = 0
        return True

    def _relocate(self):
        """The TV may have a new address: look for it by serial, then by name."""
        try:
            ip = self.locate(self.entry)
        except Exception:
            ip = None
        if ip and ip != self.entry["ip"]:
            was = self.entry["ip"]
            self.entry["ip"] = ip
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
            self.last = "awake"
            if was_down:
                return self._woke()
        try:
            wake = wakefulness(self.tv)
        except Exception:
            self._drop()
            return "down"
        if wake is None:
            wake = "awake"             # a TV that does not say: the front window decides below
        if wake == "awake":
            if self.last == "asleep":
                self.last = "awake"
                return self._woke()
            self.last = "awake"
            self.state = "watching"
            try:
                self.was_couch = front_pkg(self.tv) in OURS
            except Exception:
                self._drop()
                return "down"
            return "idle"
        # asleep or dozing: keep what was in front when it went to sleep
        self.last = "asleep"
        self.state = "asleep"
        return "idle"

    def _woke(self):
        """The TV woke: look for the home for a few seconds, and open Couch TV only when the safe rule allows."""
        self.state = "looking"
        deadline = self.clock() + self.look_s
        was_couch = self.was_couch
        tried = 0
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
            if pkg and pkg in self.homes:
                ok = tried < 2 and open_couch_tv(self.tv)
                tried += 1
                if ok:
                    self.opened += 1
                    self.state = "opened"
                    self.last_words = "Opened Couch TV when the TV switched on."
                    self.sleep(2)        # then the loop looks again: the home may flash back once
                    if front_pkg(self.tv) in OURS:
                        self.was_couch = True
                        return "opened"
            elif pkg:
                self.state = "left"      # an input, live TV or an app is on screen: never covered
                self.last_words = "The TV switched on to something else, so Couch TV was left alone."
                return "left"
            elif was_couch and tried < 2 and open_couch_tv(self.tv):
                tried += 1               # nothing readable, and Couch TV was where it went to sleep
                self.opened += 1
                self.state = "opened"
                self.last_words = "Opened Couch TV when the TV switched on."
                self.sleep(2)
                if front_pkg(self.tv) in OURS:
                    self.was_couch = True
                    return "opened"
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
                "words": self.last_words}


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

    @staticmethod
    def _id(entry):
        return entry.get("key") or entry["ip"]

    def sync(self, wake_tvs, start=True):
        want = {self._id(e): e for e in wake_tvs or []}
        for k in [k for k in self.watchers if k not in want]:
            self.watchers.pop(k).stop()
        for k, e in want.items():
            if k not in self.watchers:
                w = self.factory(e, self.connect, self.locate, on_move=self.on_move)
                self.watchers[k] = w
                if start:
                    w.start()
        return list(self.watchers)

    def stop(self):
        for w in self.watchers.values():
            w.stop()
        self.watchers = {}

    def snapshot(self):
        return [w.snapshot() for w in self.watchers.values()]
