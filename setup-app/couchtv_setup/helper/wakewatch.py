"""The "computer left on" opener for Android TV and Google TV.

The helper keeps an ADB link to each Android or Google TV that was set up from this computer, watches for the TV waking
(`dumpsys power` says Awake again, or the TV's link comes back after standby switched its Wi-Fi off), and a few seconds
later opens Couch TV with `am start`.

The safe rule, always: Couch TV only opens when the front is positively the TV's own launcher (its home), read the same way
twice in a row. An empty or unknown front (a logo, a switch of input, a screen that says nothing) never opens it. An HDMI input,
live TV, a game console or any app that is on screen is never covered, and nothing is opened when Couch TV is already in front.

Cheap by design: every 5 seconds one shell call asks `dumpsys power` (a few bytes). While the TV is asleep that is all; while it is awake
the same call also reads the card's Fix it for me request and, every 90 s, writes the heartbeat. The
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
BOOT_LOOK_S = 120       # after a full restart the TV's own home can take this long to come up (a Toshiba starts apps about 70 s after boot)
BOOT_WAIT_S = 240       # a link back after down time waits at most this long for sys.boot_completed = 1
LINK_WAKE_S = 60        # a link that was down less than this, with the TV last seen awake, is a blip and not a wake
WATCH_EVERY_S = 900     # while the TV is awake the Home button watch is looked at this often
WATCH_PER_HOUR, WATCH_PER_DAY = 3, 10      # the most repairs of the watch in an hour and in a day
WATCH_WORDS = "The TV keeps switching Couch TV's Home button watch off."
WATCH_BROADCAST = f"am broadcast -n {HOME_PKG}/.SetupLink --ez watch_back true --include-stopped-packages"
LOG_MAX = 200_000
RETRY_BASE, RETRY_MAX = 5, 60
REJECTED_WAIT = 24 * 3600     # the TV turned the key down: ask again once a day at most (or when the person presses Connect)
RELOCATE_FIRST_S = 600        # the link has been down this long before the TV is looked for at another address
RELOCATE_EVERY_S = 3600       # and then at most once an hour
REJECTED_CODES = ("not_allowed", "not_paired")
PKG_RE = steps.PKG_RE
REJECTED_WORDS = "Open Couch TV Setup and press Find the TV to link this TV again."
# The card on the TV (FixItActivity, "Fix it for me") talks to this watcher through three fixed global settings, no network
# listener, nothing from the TV put in a command except a number checked against a pattern:
#   HEARTBEAT_KEY  written by this watcher, the TV's own clock in seconds, about every 90 s while the TV is awake: "a computer is here".
#   REQUEST_KEY    written by the card when the person presses Fix it for me: its time in milliseconds. Read on every awake poll.
#   RESULT_KEY     written here when the fix is done: "<request>:working" when claimed, then "<request>:<ok|power|check|failed>". The card shows plain words for it.
HEARTBEAT_KEY, REQUEST_KEY, RESULT_KEY = autostart.HEARTBEAT_KEY, autostart.REQUEST_KEY, autostart.RESULT_KEY
OPEN_KEY = "couchtv_open_on_switch_on"    # the TV's own switch for opening Couch TV at switch on (0 Off, 1 On; the home app writes it)
HEARTBEAT_EVERY = 90      # seconds between heartbeats (the card counts one under two minutes old as fresh): about 960 rewrites a day, not 2,900
REQUEST_MAX_AGE = 180     # a request older than this (the card was closed long ago) is cleared and not acted on
REQUEST_RE = re.compile(r"[0-9]{10,16}")      # ASCII digits only (used with fullmatch)
NOW_RE = re.compile(r"[0-9]{1,12}")
M_REQ, M_NOW, M_BID = "@@REQ", "@@NOW", "@@BID"   # marker lines between the answers
BID_RE = re.compile(r"[0-9a-fA-F-]{16,40}")        # the kernel's boot id: it changes with every restart of the TV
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


def front_read(tv):
    """(package, still_changing). A front that is empty, Settings or Settings' FallbackHome (the screen a TV shows while it boots) is
    still changing: never a place the person went, so never a reason to leave Couch TV alone."""
    out = steps.front(tv)
    m = re.search(r"([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)/", out)
    pkg = m.group(1) if m else ""
    return pkg, (not pkg or pkg == "com.android.settings" or "FallbackHome" in out)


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


def open_couch_tv(tv, pkgs=None):
    """Opens Couch TV: the home app when it is installed, else the phone remote app. Answers True when the TV said it started.
    pkgs: the package list read when the link came back (one `pm list packages` less in the second before `am start`)."""
    pkgs = steps._packages(tv) if not pkgs else pkgs
    if HOME_PKG in pkgs:
        out = tv.shell(f"am start -n {steps.HOME_ACT} --ez {steps.OWN_OPEN_EXTRA} true") or ""
        return "Starting: Intent" in out and not re.search(r"(?m)^\s*(Error|Exception|java\.lang)|does not exist|Permission Denial", out)
    if ONTV_PKG in pkgs:
        # the exported launcher activity, marked as ours so a Helper start never counts as a hand open (no monkey: its start would carry no mark)
        out = tv.shell(f"am start -n {ONTV_PKG}/.SetupActivity --ez {steps.OWN_OPEN_EXTRA} true") or ""
        return "Starting: Intent" in out and not re.search(r"(?m)^\s*(Error|Exception|java\.lang)|does not exist|Permission Denial", out)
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
        self.pending_restart = False # a restart was seen at the link back but the wake has not started: a retried wake keeps the long look
        self.fails = 0
        self.next_try = 0
        self.next_relocate = None
        self.state = "reconnecting"
        self.opened = 0              # how many times Couch TV was opened by this watcher
        self.last_words = ""
        self.next_beat = 0
        self.pkgs = set()            # the packages on the TV, read when the link came back (not again in the second before am start)
        self.boot = False            # the link came back during a restart: the TV's home is looked for longer
        self.watch_seen = bool(self.entry.get("watch"))   # Setup set this TV up with the Home button watch (or it was seen listed)
        self.watch_tries = []        # when the watch was last put back (clock seconds): at most 3 an hour and 10 a day
        self.boot_id = None          # the TV's boot id at the last awake look
        self.restarted = False       # it changed: the TV restarted under a link that never showed as down
        self._exit_saved = False
        self.watch_declined = False  # the app said the person switched the watch off themselves
        self.watch_quiet = False     # the app gives no answer and Setup never recorded the watch: no tries
        self.exit_info = ""
        self.watch_off = False       # the TV keeps switching the watch off: one plain line, no more tries until the bounds clear
        self.next_watch = 0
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
            if self.state == "looking":
                self.last = "asleep"      # lost in the middle of a wake: the next link back is still a wake
            self._drop()
            return "down"

    def _step(self):
        if self.tv is None:
            if not self._reconnect():
                return "down"
            # The link is back after being lost. That is a wake only when the TV was last seen asleep or the link was down over a
            # minute (a Wi-Fi blip or the computer waking is not): a blip must never put Couch TV over a TV the person is using.
            was_down = self.down_since is not None
            down_for = self.clock() - self.down_since if was_down else 0
            # The TV's boot id tells a restart (a long look) from a standby or an outage.
            before_bid, bid = self.boot_id, self._boot_id_now()
            restart = bool(before_bid and bid and bid != before_bid) or self.pending_restart
            if bid:
                self.boot_id = bid
            self.restarted = False
            # A TV that drops its Wi-Fi within seconds of standby is never read as asleep, so a loss over a minute counts too (the home-only
            # rule still keeps Couch TV off an input or an app)
            woke = was_down and (self.last == "asleep" or restart or down_for > LINK_WAKE_S)
            # A wake that is decided but not yet started (the link is lost again before _woke runs) must still be a wake at the next link back:
            # so down_since stays and the TV counts as asleep until _woke has started.
            if not woke:
                self.down_since = None
                self.pending_restart = False
            else:
                self.pending_restart = restart     # kept next to down_since until _woke starts, so a retried wake is still a restart
            self.last = "asleep" if woke else "awake"
            try:
                self._beat()             # "a computer is here" first, so a card that opens right after standby sees it
            except TvError:
                raise
            except Exception:
                self.next_beat = 0       # the TV's settings are not up yet (a restart): written at the first awake look
            if woke:
                self.state = "looking"
                self.boot = restart or down_for > LINK_WAKE_S      # maybe a restart: the TV's home gets the long look
                if not self._wait_boot():
                    return "down"
            self.homes = home_packages(self.tv)
            self.pkgs = steps._packages(self.tv)
            if woke:
                self.last = "awake"
                return self._woke()
        try:
            wake, req = self._look()
        except Exception:
            self._drop()
            return "down"
        if self.restarted:
            self.restarted = False
            self.last = "awake"
            self.state = "looking"
            self.boot = True
            if not self._wait_boot():
                return "down"
            self.homes = home_packages(self.tv)
            self.pkgs = steps._packages(self.tv)
            return self._woke()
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
            self._check_watch()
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
               f" echo {M_REQ}; settings get global {REQUEST_KEY}; echo {M_NOW}; date +%s; echo {M_BID}; cat /proc/sys/kernel/random/boot_id;; esac; }}")
        out = self.tv.shell(cmd) or ""
        m = re.search(r"mWakefulness=(\w+)", out)
        wake = None
        if m:
            w = m.group(1).lower()
            wake = "awake" if w == "awake" else "dream" if w == "dreaming" else "asleep"
        if due and wake not in ("awake", "dream", None):
            self.next_beat = 0                      # it was not written (asleep): write it at the first awake look
        lines = [l.rstrip("\r") for l in out.split("\n") if "Broken pipe" not in l and "Failed to write" not in l]
        self._read_boot_id(lines)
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

    def _boot_id_now(self):
        try:
            v = (self.tv.shell("cat /proc/sys/kernel/random/boot_id") or "").strip().splitlines()
            return v[-1].strip() if v and BID_RE.fullmatch(v[-1].strip()) else None
        except TvError:
            raise
        except Exception:
            return None

    def _read_boot_id(self, lines):
        """The TV's boot id (one more line in the same ask). A different one than before means the TV restarted while the link was
        being kept up by Tv.shell's own retries (a quick restart), which is a wake like any other."""
        if M_BID not in lines:
            return
        rest = [l.strip() for l in lines[lines.index(M_BID) + 1:] if l.strip()]
        if not rest or not BID_RE.fullmatch(rest[0]):
            return
        if self.boot_id and rest[0] != self.boot_id:
            self.restarted = True
        self.boot_id = rest[0]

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
        declined_words = ""
        try:
            if front_pkg(self.tv) in OURS:
                autostart.LAST_WATCH_SAY = None
                watch_ok = autostart.repair(self.tv)
                if autostart.LAST_WATCH_SAY == "declined":
                    declined_words = autostart.WATCH_DECLINED_WORDS     # the person's own off: a failed fix with its own words
                have = steps._packages(self.tv)
                held = watch_ok and all(autostart._op_is(self.tv, HOME_PKG, op) for op in ("SYSTEM_ALERT_WINDOW", "GET_USAGE_STATS")) if HOME_PKG in have else True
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
        self.last_words = "Fixed Couch TV opening at power on, as the TV asked." if code != "failed" else (declined_words or "Could not finish the fix the TV asked for.")

    def _wait_boot(self):
        """After down time the link comes back when adbd starts, well before the TV has finished booting. Wait (at most BOOT_WAIT_S)
        for sys.boot_completed = 1 before looking at anything. A TV that was only asleep says 1 at once. Answers False when the link
        dropped again (the next link back still counts as a wake)."""
        t0 = self.clock()
        while True:
            try:
                done = (self.tv.shell("getprop sys.boot_completed") or "").strip() == "1"
            except Exception:
                self.last = "asleep"             # the link went again in the middle of a boot: the next link back is still a wake
                self._drop()
                return False
            if done:
                return True
            self.boot = True
            if self.clock() - t0 >= BOOT_WAIT_S:
                return True                      # looks anyway: nothing is opened unless the TV's own home settles
            self.sleep(3)

    def _front(self):
        return front_read(self.tv)

    def _woke(self):
        """The TV woke: watch the front for a few seconds (after a restart, up to two minutes), and open Couch TV only when it settles
        on the TV's own home. An empty front, Settings and its FallbackHome are the TV still changing, never "something else"."""
        self.state = "looking"
        self.down_since = None       # the wake has started: the down time is spent
        self.pending_restart = False
        boot, self.boot = self.boot, False
        # The TV's own switch (Home settings, This TV, "Open Couch TV when the TV comes on") writes this setting: 0 is Off, and then nothing
        # at all happens at a wake. Missing, or anything else, is On.
        if (self.tv.shell(f"settings get global {OPEN_KEY}") or "").strip() == "0":
            self.state = "watching"
            self.last_words = "The TV's own switch for opening Couch TV at switch on is Off, so nothing was done."
            return "woke"
        try:
            self._check_watch(force=True)
        except TvError:
            raise
        except Exception:
            pass
        deadline = self.clock() + (BOOT_LOOK_S if boot else self.look_s)
        tried = 0
        prev = None
        while True:
            try:
                pkg, changing = self._front()
            except Exception:
                self.last = "asleep"      # lost in the middle of a wake: the next link back is still a wake
                self._drop()
                return "down"
            if pkg in OURS:
                self.state = "watching"
                self.was_couch = True
                return "woke"            # Couch TV is already in front: nothing to do
            if changing:
                prev = None              # empty or still changing (a boot shows Settings' FallbackHome): never opened on, never "left"
            elif pkg == prev:            # the same thing twice in a row: the screen has settled
                if pkg in self.homes:
                    ok = False
                    if wakefulness(self.tv) == "asleep":
                        self.last = "asleep"          # a TV that restarted at 3 am and is still asleep: nothing is opened, the real wake will
                        self.state = "watching"
                        return "woke"
                    if tried < 2:
                        # the front once more right before the start: a TV that switched to an input over CEC in the meantime is never covered
                        again = self._front()
                        if again[0] == pkg and not again[1]:
                            ok = open_couch_tv(self.tv, self.pkgs)
                    tried += 1
                    if ok:
                        self.opened += 1
                        self.state = "opened"
                        self.last_words = "Opened Couch TV when the TV switched on."
                        self.sleep(2)    # then the loop looks again: the home may flash back once
                        if self._front()[0] in OURS:
                            self.was_couch = True
                            return "opened"
                    prev = None
                else:
                    self.state = "left"  # an input, live TV or an app is on screen: never covered
                    self.last_words = "The TV switched on to something else, so Couch TV was left alone."
                    return "left"
            else:
                prev = pkg
            if self.clock() >= deadline:
                self.state = "watching"
                return "woke"
            self.sleep(2)

    # ---- the Home button watch (row 3) ----

    def _watch_listed(self):
        out = self.tv.shell("settings get secure enabled_accessibility_services") or ""
        return bool(re.search(re.escape(HOME_PKG) + r"/[A-Za-z0-9_.]*FireWatch", out))

    def _save_log(self, title, text):
        """The Helper's log (helper-watch.log in Setup's data folder), kept small."""
        try:
            from .. import paths
            f = paths.data() / "helper-watch.log"
            old = f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            new = (old + f"\n== {stamp} {self.entry.get('name') or 'TV'}: {title}\n{text}\n")[-LOG_MAX:]
            f.write_text(new, encoding="utf-8")
        except Exception:
            pass

    def _within_bounds(self, now):
        self.watch_tries = [t for t in self.watch_tries if now - t < 86400]
        hour = [t for t in self.watch_tries if now - t < 3600]
        return len(hour) < WATCH_PER_HOUR and len(self.watch_tries) < WATCH_PER_DAY

    def _give_up_line(self):
        self.watch_off = True
        self.last_words = WATCH_WORDS

    def _check_watch(self, force=False):
        """At each wake and every 15 minutes while the TV is awake: if Couch TV's Home button watch is missing from the TV's accessibility
        list (or listed but not bound, checked at each wake), ask the app to put it back (a broadcast that starts a stopped app with no
        screen) and read back. An app that answers the broadcast is asked even on a TV Setup did not record the watch for: the app's own
        "declined" protects the person's off. An older app gets Setup's own way after telling it the change is ours. At most 3 tries an
        hour and 10 a day, then one plain line says so. Held is counted only when the app said on (and the list shows it), or, for an
        older app, the watch is listed and bound."""
        now = self.clock()
        if not force and now < self.next_watch:
            return
        self.next_watch = now + WATCH_EVERY_S
        if HOME_PKG not in (self.pkgs or ()):
            return
        listed = self._watch_listed()
        if listed:
            self.watch_seen = True
            self.watch_declined = False  # the person switched it back on themselves (or it never was off)
            # at each wake the bind is checked too: listed and never bound is as good as missing (Android shows it as crashed)
            if not (force and not autostart.watch_held(self.tv, 2)):
                self.watch_off = False
                self._exit_saved = False
                return
        if self.watch_declined or self.watch_quiet:
            return                       # the person switched it off themselves, or the app is too old to ask and Setup never set the watch up
        if not self._exit_saved:
            self._exit_saved = True      # what stopped the app, saved once per time it goes missing
            info = (self.tv.shell(f"dumpsys activity exit-info {HOME_PKG}") or "").strip().splitlines()[-40:]
            self.exit_info = "\n".join(info)
            self._save_log("the Home button watch was missing; exit-info for " + HOME_PKG, self.exit_info or "(nothing)")
        if not self._within_bounds(now):
            self._give_up_line()
            return
        self.watch_tries.append(now)
        said = re.search(r"couchtv-watch (on|off|declined)", self.tv.shell(WATCH_BROADCAST) or "")
        answer = said.group(1) if said else None
        if answer == "declined":
            # The person switched the watch off themselves: no more tries for this TV, no warning line, and not counted against the bounds
            self.watch_tries.pop()
            self.watch_declined = True
            self.watch_off = False
            self._save_log("the person switched the watch off themselves", "declined")
            return
        if answer is None and not self.watch_seen:
            # An app that does not answer and a TV Setup never recorded the watch on: nothing to repair, nothing to say
            self.watch_tries.pop()
            self.watch_quiet = True
            return
        self.sleep(4)
        held = answer == "on" and self._watch_listed()
        if not held:
            # no answer (an older app) or "off": Setup's own way, after telling the app the change is ours (inside the same try)
            try:
                steps.watch_own_change(self.tv)
                held = autostart.rebind_watch(self.tv, self.pkgs, ask=False) and autostart.watch_held(self.tv, 4)
            except TvError:
                raise
            except Exception:
                held = False
        if held:
            self.watch_seen = True
            self.watch_off = False
            self._exit_saved = False
            self.last_words = "Put Couch TV's Home button watch back."
            self._save_log("watch put back", "ok")
            return
        if not self._within_bounds(now):
            self._give_up_line()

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
                "words": self.last_words, "link": self.state, "route": self.entry.get("route"), "watch_off": self.watch_off, "watch_seen": self.watch_seen}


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
