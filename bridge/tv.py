"""The one connection to the living room TV.

Two channels:
- Android TV Remote protocol v2 (androidtvremote2, paired cert in bridge/data/): keys,
  text, power and volume state, the app in front, and https/scheme app links.
- ADB over Wi-Fi (pure Python, adb_shell, with this computer's adb key): open any app by package,
  open a JustWatch intent:// link exactly, screenshots, installed apps. Optional: everything
  still works without it, just less.

A TV with "adb_only": true in config.json (a Fire TV on Fire OS: Amazon ships no Android TV Remote
service, so ports 6466 and 6467 are closed) has only the second channel. Keys, typing, links,
power and what is on screen all go over ADB from this computer instead, and the TV's "Allow USB
debugging?" is the only pairing. Fire OS blocks apps on the TV from using the TV's own ADB, but
not a computer, so this is the way to the full phone remote there.
"""
import asyncio
import logging
import os
import re
import socket
import time

import apps
import config
import messages

log = logging.getLogger("tv")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CERT, KEY = os.path.join(config.DATA, "cert.pem"), os.path.join(config.DATA, "key.pem")
ADB_KEY = os.path.expanduser(os.environ.get("ADB_KEY", "~/.android/adbkey"))

# The Android TV libraries are loaded by TV() (load_android_libraries below), not at the top: every
# bridge imports this module for TVUnavailable and check_package, and androidtvremote2 brings protobuf
# and cryptography and adb_shell brings rsa, none of which a Samsung or an LG uses (couch-tv#336).
AdbDeviceTcpAsync = PythonRSASigner = AndroidTVRemote = None
CannotConnect = ConnectionClosed = InvalidAuth = None
_android_loaded = False


def load_android_libraries():
    """Import adb_shell and androidtvremote2 into this module, once. Only an Android or Google TV
    (a TV here) needs them."""
    global AdbDeviceTcpAsync, PythonRSASigner, AndroidTVRemote, CannotConnect, ConnectionClosed, InvalidAuth
    global _android_loaded
    if _android_loaded:
        return
    from adb_shell.adb_device_async import AdbDeviceTcpAsync
    from adb_shell.auth.sign_pythonrsa import PythonRSASigner
    from androidtvremote2 import AndroidTVRemote, CannotConnect, ConnectionClosed, InvalidAuth
    _android_loaded = True


# Android package names only: letters, digits and underscores, in two or more dot separated parts.
# Anything that reaches `adb shell` as a package goes through this first, because adb_shell joins the
# arguments into one line for the TV's shell (couch-tv#72: "a.b;touch /sdcard/proof" ran on the TV).
PACKAGE_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+")


class UnsafeInput(ValueError):
    """A value that must never reach the TV's shell."""

    def __init__(self, message, key=None, vars=None):
        super().__init__(message)
        self.key = key
        self.vars = vars


def check_package(package):
    if not isinstance(package, str) or len(package) > 200 or not PACKAGE_RE.fullmatch(package):
        raise UnsafeInput(
            f"refused unsafe app name: {str(package)[:80]!r}",
            key="err_unsafe_app_name",
            vars={"package": str(package)[:80]},
        )
    return package


def ensure_adb_key(path=None):
    """Make the ADB key pair the TV will ask you to trust, if there is not one yet.
    Ensures private key has 0600 permissions."""
    path = path or ADB_KEY
    if not os.path.exists(path):
        from adb_shell.auth.keygen import keygen
        os.makedirs(os.path.dirname(path), exist_ok=True)
        keygen(path)
        # Secure the private key (0600) and public key (0644)
        try:
            os.chmod(path, 0o600)
            os.chmod(path + ".pub", 0o644)
        except OSError:
            pass  # Best effort; some filesystems don't support chmod
    else:
        # Ensure existing keys have correct permissions
        try:
            os.chmod(path, 0o600)
            os.chmod(path + ".pub", 0o644)
        except OSError:
            pass
    return path


# Open Couch TV when a Google TV or Android TV is switched on ("open_on_power_on": true). The same safe rule Couch TV Setup's
# Helper uses (setup-app/couchtv_setup/helper/wakewatch.py): Couch TV opens only when the front is positively the TV's own home,
# read the same way twice in a row. An input, live TV, a game console or any app on screen is never covered, and an empty front,
# a logo or the Settings app's FallbackHome (a TV that is still starting) counts as still changing. After a restart the bridge
# waits for the TV to say its boot is complete before it looks at all.
HOME_PKG = "app.couchtv.launcher"
ONTV_PKG = "dev.couchtv.ontv"
HOME_ACT = HOME_PKG + "/.MainActivity"
ONTV_ACT = ONTV_PKG + "/.SetupActivity"
OWN_OPEN_EXTRA = "couchtv_own_open"   # the mark Couch TV reads to tell a start by the bridge or Setup from a hand open
OURS = (HOME_PKG, ONTV_PKG)
STOCK_HOMES = ("com.google.android.apps.tv.launcherx", "com.google.android.tvlauncher", "com.amazon.tv.launcher")
RESOLVE_HOME = "cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME"
_FRONT_RE = re.compile(r"([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)/")
_START_FAILED = re.compile(r"(?m)^\s*(Error|Exception|java\.lang)|does not exist|Permission Denial|SecurityException")


def front_from(out):
    """The package named in a dumpsys line ("" when it names none: a logo, a change of input, a screen that is off)."""
    m = _FRONT_RE.search(out or "")
    return m.group(1) if m else ""


def still_changing(pkg):
    """An empty front, or the Settings app (its FallbackHome shows while a TV starts up): not a screen to decide on."""
    low = (pkg or "").lower()
    return not low or "settings" in low or "fallback" in low or "setupwraith" in low


def not_a_home(pkg):
    """Never a home: anything that looks like Settings, an input or live TV."""
    low = pkg.lower()
    return any(w in low for w in ("settings", "setupwraith", "fallback", "livetv", "tvinput", ".tvx", "hdmi", "inputs"))


CLIENT_NAME = config.CLIENT_NAME
TV_BROADCAST = os.environ.get("TV_BROADCAST", "255.255.255.255")  # Wake-on-LAN; set to your subnet broadcast if it does not wake
# Which TVs exist (host, last IP, MAC for Wake-on-LAN, paired or not): config.json.
# The same cert (data/cert.pem, data/key.pem) is paired with each TV once (pair_tv.py).

KEYS = {
    "up": "DPAD_UP", "down": "DPAD_DOWN", "left": "DPAD_LEFT", "right": "DPAD_RIGHT",
    "ok": "DPAD_CENTER", "select": "DPAD_CENTER", "enter": "DPAD_CENTER",
    "back": "BACK", "home": "HOME",
    "play_pause": "MEDIA_PLAY_PAUSE", "play": "MEDIA_PLAY", "pause": "MEDIA_PAUSE",
    "stop": "MEDIA_STOP", "next": "MEDIA_NEXT", "previous": "MEDIA_PREVIOUS",
    "rewind": "MEDIA_REWIND", "fast_forward": "MEDIA_FAST_FORWARD",
    "volume_up": "VOLUME_UP", "volume_down": "VOLUME_DOWN", "mute": "VOLUME_MUTE",
    "power": "POWER", "settings": "SETTINGS", "menu": "MENU", "info": "INFO", "guide": "GUIDE",
    "input": "TV_INPUT", "search": "SEARCH", "captions": "CAPTIONS",
    "channel_up": "CHANNEL_UP", "channel_down": "CHANNEL_DOWN",
    **{str(n): str(n) for n in range(10)},
}


def resolve_key(name):
    """Friendly key name or raw Android key name -> androidtvremote2 key name. None if unknown."""
    if not isinstance(name, str) or not name:
        return None
    k = name.strip()
    if k.lower() in KEYS:
        return KEYS[k.lower()]
    raw = k.upper()
    if raw.startswith("KEYCODE_"):
        raw = raw[len("KEYCODE_"):]
    return raw if re.fullmatch(r"[A-Z0-9_]+", raw) and raw in set(KEYS.values()) | _RAW_OK else None


# Raw names accepted beyond the friendly set (the common Android TV ones).
_RAW_OK = {"DPAD_UP_LEFT", "DPAD_UP_RIGHT", "DPAD_DOWN_LEFT", "DPAD_DOWN_RIGHT", "ESCAPE",
           "MOVE_HOME", "MOVE_END", "PAGE_UP", "PAGE_DOWN", "DEL", "FORWARD_DEL", "SPACE", "TAB",
           "ENTER", "MEDIA_RECORD", "MEDIA_AUDIO_TRACK", "PROG_RED", "PROG_GREEN", "PROG_YELLOW",
           "PROG_BLUE", "SLEEP", "WAKEUP", "ASSIST", "BUTTON_A", "BUTTON_B", "BUTTON_X", "BUTTON_Y",
           "APP_SWITCH", "ALL_APPS", "BOOKMARK", "TV", "DVR", "LAST_CHANNEL", "MEDIA_SKIP_FORWARD",
           "MEDIA_SKIP_BACKWARD", "MEDIA_STEP_FORWARD", "MEDIA_STEP_BACKWARD"}


def intent_to_link(uri):
    """intent://host/path#Intent;scheme=x;...;end -> x://host/path (what the remote protocol takes)."""
    if not uri or not uri.startswith("intent://"):
        return uri
    body, _, extras = uri[len("intent://"):].partition("#Intent;")
    m = re.search(r"(?:^|;)scheme=([^;]+)", extras)
    return f"{m.group(1) if m else 'https'}://{body}"


def intent_package(uri):
    if not uri:
        return None
    m = re.search(r"(?:;|#Intent;)package=([^;]+)", uri)
    if m:
        return m.group(1)
    m = re.search(r"(?:;|#Intent;)component=([^/;]+)/", uri)
    return m.group(1) if m else None


# What `input text` may carry over adb_shell, which joins the arguments into one shell line for
# the TV (couch-tv#72). Letters, digits and plain punctuation only; a space becomes %s, the form
# `input text` wants; anything else (quotes, $, backticks, |, <, >, \, non-ASCII) is dropped.
_ADB_TEXT_OK = re.compile(r"[A-Za-z0-9 .,!?@#%*_+=:/&()-]")


def adb_text(text):
    """Text as one single-quoted `input text` argument, or "" when nothing safe is left."""
    kept = "".join(ch for ch in str(text or "") if _ADB_TEXT_OK.fullmatch(ch))
    kept = kept.replace(" ", "%s")
    return f"'{kept}'" if kept else ""


def adb_text_whole(text):
    """adb_text() when every character of the text survives it, else "" (issue #409)."""
    text = str(text or "")
    return adb_text(text) if text and all(_ADB_TEXT_OK.fullmatch(ch) for ch in text) else ""


# Sent before `input text` when the caller asks to clear the field: `input text` adds to what is
# there, where the remote protocol's IME edit replaces it. A heuristic (end of the field, then 60
# deletes), so it is only used when asked for.
ADB_CLEAR_FIELD = ["input", "keyevent", "KEYCODE_MOVE_END"] + ["KEYCODE_DEL"] * 60


def adb_typing(safe, enter=False, clear=False):
    """The `adb shell` arguments that type `safe` (from adb_text), with the optional clear and
    Enter, in one shell call. Everything but `safe` is fixed here."""
    args = ["shell"]
    if clear:
        args += ADB_CLEAR_FIELD + [";"]
    args += ["input", "text", safe]
    if enter:
        args += [";", "input", "keyevent", "KEYCODE_ENTER"]
    return args


class TV:
    screenshot_supported = True

    kind = "android"
    can_read_media = True   # what is playing, from the media session (ADB)

    def can_deeplink(self, app):
        return True

    def __init__(self, cfg):
        load_android_libraries()
        self.id = cfg["id"]
        self.log = logging.getLogger(f"tv.{self.id}")
        self.name = cfg["name"]
        # "host" (a name) is tried first, then "ip". An empty "host" counts as none: resolving ""
        # gives this computer's own address, not the TV's.
        self.host = (cfg.get("host") or "").strip() or None
        self.fallback_ip = cfg.get("ip")
        # "mdns_name": the name the TV advertises its remote service under (the TV's own name). A TV can
        # come back with a new IP AND a new .local host name, so neither saved value finds it. That name
        # stays the same, so it is the last way in (_mdns_lookup).
        self.mdns_name = (cfg.get("mdns_name") or "").strip() or None
        self.adb_port = config.adb_port(cfg)
        self.mac = cfg.get("mac")
        self.paired = bool(cfg.get("paired"))
        # "adb_only": true (Fire TV on Fire OS): no Android TV Remote protocol on this TV, so the
        # ADB link is the connection and there is no certificate pairing to do.
        self.adb_only = bool(cfg.get("adb_only"))
        if self.adb_only:
            self.paired = True
        self._adb_on = None     # adb_only: awake or not, read from dumpsys power
        self._adb_front = None  # adb_only: the package on screen, read from dumpsys activity
        self.keep_disabled_file = cfg.get("keep_disabled")
        # Picture mode: which number in `settings get global picture_mode` is which mode, and
        # whether switching has been tested on this TV. Filled in config.json once found.
        self.picture_cfg = config.picture_cfg(cfg.get("picture"))
        # Wake-on-LAN is tried when a mac is set, unless "wake_on_lan": false.
        self.wake_on_lan = cfg.get("wake_on_lan", True) is not False
        self.phone_keyboard = cfg.get("phone_keyboard", True) is not False  # false: TV keeps its own on-screen keyboard
        # "open_on_power_on": true opens Couch TV when the TV is switched on to its own home (off unless set; see the safe rule above).
        self.open_on_power_on = cfg.get("open_on_power_on", False) is True
        self.power_hook_log = []
        self._seen_off = False     # the TV was off, or its link was lost, since Couch TV last opened or the bridge started
        self._was_linked = False
        self._power_task = None
        self.POWER_POLL_S = 2.0    # seconds between looks (tests set 0)
        self.POWER_ADB_POLLS = 20  # how long the ADB link is waited for after a wake (a Google TV closes it after a restart)
        self.POWER_BOOT_POLLS = 40 # how long boot is waited for (sys.boot_completed)
        self.POWER_LOOK_POLLS = 15 # how long the front is watched for a home that has settled
        # After a wake that followed a lost link (standby with Wi-Fi off, or a restart) the TV may be slow: a Toshiba starts its
        # apps about 70 s after boot. Wait up to 4 minutes for boot and look for 2 minutes.
        self.POWER_BOOT_POLLS_LOSS = 120
        self.POWER_LOOK_POLLS_LOSS = 60
        self.POWER_LOSS_MIN_S = 60.0   # a link lost for less than this is a blip, not a wake
        self._lost_at = None
        self._wake_after_loss = False
        self.POWER_CONNECT_DELAY_S = 4.0   # the wait before the one connect try
        self.POWER_AUTH_WAIT_S = 3600.0    # after the TV refused the key, do not ask again for this long
        self._adb_auth_refused_at = None
        self._capture_preview_component = None
        self._capture_preview_checked = None
        self._capture_preview_lock = asyncio.Lock()
        # Per-TV state the server keeps (what is playing, sleep timer, picture mode, ...).
        self.state = {"playing": {"item": None}, "media_now": {}, "seen_playing": {},
                      "sleep": {"ends": None, "handle": None}, "waking": {"on": False},
                      "installed": {"packages": None, "checked": 0.0}, "picture": {}}
        self.remote = None
        self.connected = False
        self.adb_ok = False
        self.ip = None
        self._listeners = set()
        self._lock = asyncio.Lock()
        self._adb_lock = asyncio.Lock()
        self._adb_cmd_lock = asyncio.Lock()
        self._dev = None
        self._signer = None
        self._task = None
        self._adb_lost_at = None   # monotonic time of the last failed adb connect, None after a good one
        self._adb_retry = None     # the one background reconnect started by retry_adb_soon

    # ---------- state ----------
    # How long a failed adb connect counts as "adb is down" (the bridge retries every few seconds
    # while it is down, so a real outage keeps this fresh; an old failure is tried again).
    ADB_LOST_FOR = 60.0

    @property
    def adb_known_down(self):
        """True when the last adb connect failed recently and none has worked since (a Google TV
        closes port 5555 after a restart or deep sleep). Never probes the network. Not for adb_only
        TVs, where adb is the only link and the run loop reconnects."""
        if self.adb_only or self.adb_ok or self._adb_lost_at is None:
            return False
        return (time.monotonic() - self._adb_lost_at) < self.ADB_LOST_FOR

    @property
    def is_on(self):
        if self.adb_only:
            return self._adb_on if self.connected else None
        return self.remote.is_on if (self.remote and self.connected) else None

    @property
    def current_package(self):
        if self.adb_only:
            return self._adb_front if self.connected else None
        return self.remote.current_app if (self.remote and self.connected) else None

    @property
    def volume(self):
        if self.adb_only:  # ADB gives no volume level; the keys still work
            return {"level": None, "max": None, "muted": None, "known": False}
        v = (self.remote.volume_info if (self.remote and self.connected) else None) or {}
        mx = v.get("max") or 0
        return {"level": v.get("level") if mx else None, "max": mx or None,
                "muted": v.get("muted"), "known": bool(mx)}

    def on_change(self, fn):
        self._listeners.add(fn)

    def _changed(self, *_):
        if self.open_on_power_on:
            try:
                self._note_power()
            except Exception:
                self.log.exception("power on check failed")
        for fn in list(self._listeners):
            try:
                fn()
            except Exception:  # a listener must never break the TV connection
                self.log.exception("listener failed")

    # ---------- connecting ----------
    async def _resolve(self):
        loop = asyncio.get_running_loop()
        if not self.host:
            self.ip = (await self._mdns_lookup()) or self.ip or self.fallback_ip
            return self.ip
        try:
            infos = await asyncio.wait_for(
                loop.getaddrinfo(self.host, 6466, family=socket.AF_INET), timeout=5)
            self.ip = infos[0][4][0]
        except Exception:
            self.ip = (await self._mdns_lookup()) or self.ip or self.fallback_ip
        return self.ip

    async def _mdns_lookup(self):
        """Find the TV by its advertised remote service name, which survives a new IP and a new
        .local host name. Uses macOS dns-sd (it asks mDNSResponder). Returns None anywhere else."""
        if not self.mdns_name or not os.path.exists("/usr/bin/dns-sd"):
            return None

        async def run(*args, want):
            p = await asyncio.create_subprocess_exec("/usr/bin/dns-sd", *args, stdout=asyncio.subprocess.PIPE,
                                                     stderr=asyncio.subprocess.DEVNULL)
            try:
                while True:
                    line = (await asyncio.wait_for(p.stdout.readline(), 4)).decode("utf8", "replace")
                    if not line:
                        return None
                    m = re.search(want, line)
                    if m:
                        return m.group(1)
            except asyncio.TimeoutError:
                return None
            finally:
                try:
                    p.kill()
                except ProcessLookupError:
                    pass
        try:
            host = await run("-L", self.mdns_name, "_androidtvremote2._tcp", "local.",
                             want=r"can be reached at (\S+?)\.?:6466")
            if not host:
                return None
            ip = await run("-G", "v4", host, want=r"\s(\d+\.\d+\.\d+\.\d+)\s")
            if ip:
                if host != self.host:
                    self.log.warning("TV found by name %r at %s (%s); saved host was %s", self.mdns_name, ip, host, self.host)
                self.host = host
            return ip
        except Exception:
            self.log.exception("mDNS lookup failed")
            return None

    async def start(self):
        if not self.paired:
            self.log.info("not paired yet, not connecting (run pair_tv.py %s)", self.id)
            return
        if self.adb_only:
            self._task = asyncio.create_task(self._run_adb_only())
            return
        self._task = asyncio.create_task(self._run())
        self._watch = asyncio.create_task(self._watch_ip())

    # ---------- adb_only (Fire TV on Fire OS) ----------
    async def _run_adb_only(self):
        """The ADB link is the connection: reconnect when it drops, and every few seconds read
        what the remote protocol would have pushed (awake or not, the app on screen)."""
        delay = 3
        while True:
            try:
                if not (self.adb_ok and self._dev and self._dev.available):
                    await self._resolve()
                    ok = await self.adb_connect()
                    if ok != self.connected:
                        self.connected = ok
                        self._changed()
                    if not ok:
                        if delay == 3:
                            self.log.warning("TV not reachable over ADB (port %s), watching for it", self.adb_port)
                        await asyncio.sleep(delay)
                        delay = min(delay * 2, 30)
                        continue
                    self.log.info("adb connected to %s:%s (adb_only)", self.ip, self.adb_port)
                    delay = 3
                await self._adb_poll_state()
            except Exception as e:
                self.log.info("adb_only: %s %s", type(e).__name__, e)
                if self.connected and not self.adb_ok:
                    self.connected = False
                    self._changed()
            await asyncio.sleep(4)

    async def _adb_poll_state(self):
        """Awake or asleep (dumpsys power) and the package in front (dumpsys activity)."""
        out = await self.adb("shell", "dumpsys power | grep -m1 -E 'Wakefulness'", timeout=8)
        m = re.search(r"Wakefulness(?:Locked\(\))?=(\w+)", out)
        on = (m.group(1) == "Awake") if m else None
        out = await self.adb("shell", "dumpsys activity activities | grep -m1 -E 'topResumedActivity|mResumedActivity|mFocusedActivity'", timeout=8)
        m = re.search(r"u0 ([A-Za-z0-9_.]+)/", out)
        front = m.group(1) if m else None
        if (on, front) != (self._adb_on, self._adb_front):
            self._adb_on, self._adb_front = on, front
            self._changed()

    async def _adb_only_ready(self):
        if not await self.adb_ready():
            raise TVUnavailable("TV not connected", key="err_tv_not_connected")

    async def _watch_ip(self):
        """While the TV is unreachable: every 3 s, see if its remote port answers and reconnect
        straight away (the library's own retries back off to 30 s, so a TV switched on with its
        own remote would look "off" on the phone for up to half a minute). Every minute, also
        check whether it came back on a new IP (Wi-Fi reconnects can change it)."""
        ticks = 0
        while True:
            await asyncio.sleep(3)
            ticks += 1
            if self.connected or (self._task and not self._task.done()):
                continue
            if await self.port_open(timeout=1.0):
                self.log.info("TV answering again, reconnecting now")
                await self.reconnect_now()
                continue
            if ticks % 20 == 0:
                old = self.ip
                new = await self._resolve()
                if new and new != old and not await self._answers(new):
                    # A stale name record (two addresses swapping) must not pull the bridge off
                    # an address that works. Keep the old one.
                    self.log.info("name lookup gave %s but it does not answer, keeping %s", new, old)
                    self.ip = old
                elif new and new != old:
                    self.log.warning("TV moved from %s to %s, reconnecting", old, new)
                    await self.reconnect_now()

    async def _connect_once(self, ip, timeout=10):
        """One connect attempt to a known address. Raises on failure."""
        remote = AndroidTVRemote(CLIENT_NAME, CERT, KEY, ip, enable_ime=self.phone_keyboard)

        # An old link left running (after an IP change, or a reconnect that failed) kept
        # its own reconnect loop. When it came back it set self.connected = True while self.remote
        # was a different, closed link, so every key failed with "send_key_command after disconnect".
        # Now only the current link may change the state. An old link that comes back is used if the
        # current one is down, and closed otherwise.
        def current(fn):
            return lambda *a: fn(*a) if self.remote is remote else None

        def on_available(available):
            if self.remote is not remote:
                if available and not self.connected:
                    self.log.info("an older link to the TV came back, using it")
                    self.remote = remote
                    self.ip = ip
                    self._on_available(True)
                elif available:
                    remote.disconnect()
                return
            self._on_available(available)

        remote.add_is_on_updated_callback(current(self._changed))
        remote.add_is_on_updated_callback(current(lambda on: self.log.info("TV reports %s", "on" if on else "standby")))
        remote.add_current_app_updated_callback(current(self._changed))
        remote.add_volume_info_updated_callback(current(self._changed))
        remote.add_is_available_updated_callback(on_available)
        try:
            await asyncio.wait_for(remote.async_connect(), timeout)
        except asyncio.TimeoutError:
            remote.disconnect()
            raise CannotConnect(f"timed out connecting to {ip}")
        old = self.remote
        if old is not None and old is not remote:
            try:
                old.disconnect()
            except Exception:
                pass
        self.remote = remote
        self.connected = True
        self.log.info("remote connected to %s", ip)
        remote.keep_reconnecting()
        self._changed()

    async def _run(self):
        delay = 5
        while True:
            try:
                ip = await self._resolve()
                await self._connect_once(ip)
                await self.adb_connect()
                return
            except InvalidAuth:
                self.log.error("TV says the pairing is no longer valid. Re-run pair.py.")
                self.connected = False
                await asyncio.sleep(60)
            except (CannotConnect, ConnectionClosed, OSError) as e:
                if delay == 5:
                    self.log.warning("TV not reachable (%s), watching for it", e)
                self.connected = False
                self._changed()
                # Check the remote port every 3 s so a TV switched on with its own remote is
                # picked up within seconds, but only try a full connect when it answers.
                waited = 0
                while waited < delay and not await self.port_open(timeout=1.0):
                    await asyncio.sleep(3)
                    waited += 4
                delay = min(delay * 2, 60)

    def _on_available(self, available):
        self.connected = bool(available)
        if not available:
            self.adb_ok = False
        self.log.info("remote %s", "back" if available else "lost")
        self._changed()
        if available:
            asyncio.create_task(self.adb_connect())

    def require(self):
        if not self.paired:
            raise TVUnavailable(
                f"the {self.name.lower()} TV is not paired yet",
                key="err_tv_not_paired",
                vars={"tv": self.name.lower()},
            )
        if self.adb_only:
            if not self.adb_ok:
                raise TVUnavailable("TV not connected", key="err_tv_not_connected")
            return
        if not (self.remote and self.connected):
            raise TVUnavailable("TV not connected", key="err_tv_not_connected")

    # ---------- open Couch TV when the TV is switched on (open_on_power_on, Android TV and Google TV) ----------
    def _note_power(self):
        """Called on every state change. A wake is the TV coming on after it was off, or after its link was lost (a restart, or
        standby that switched Wi-Fi off). The bridge starting with the TV already on is not a wake."""
        on = self.is_on
        linked = bool(self.connected)
        now = time.monotonic()
        if on is False:
            self._seen_off = True
        if self._was_linked and not linked:
            self._lost_at = now
        if linked and not self._was_linked and self._lost_at is not None:
            # the link is back: a wake only if it was down for more than a blip (standby that switched Wi-Fi off, or a restart)
            if now - self._lost_at > self.POWER_LOSS_MIN_S:
                self._seen_off = True
                self._wake_after_loss = True
            self._lost_at = None
        self._was_linked = linked
        if on is True and self._seen_off:
            self._seen_off = False
            self._start_power_task()

    def _start_power_task(self):
        if self._power_task is not None and not self._power_task.done():
            return
        try:
            self._power_task = asyncio.get_running_loop().create_task(self._open_on_wake())
        except RuntimeError:
            pass   # no running loop (never in the bridge)

    def _power_note(self, what):
        self.log.info("power on: %s", what)
        self.power_hook_log = (self.power_hook_log + [(time.strftime("%H:%M:%S"), what)])[-8:]

    async def _read_front(self):
        """The package in front from ADB: mCurrentFocus first, then the resumed activity. "" when the TV says nothing."""
        out = await self.adb("shell", "dumpsys window | grep -m1 mCurrentFocus", timeout=8)
        pkg = front_from(out)
        if not pkg:
            out = await self.adb("shell", "dumpsys activity activities | grep -m1 -E 'mResumedActivity|topResumedActivity'", timeout=8)
            pkg = front_from(out)
        return pkg

    async def _home_packages(self):
        """The real launchers: Google's and Amazon's own, and the one the TV resolves as its home. Never Couch TV's own."""
        homes = set(STOCK_HOMES)
        out = await self.adb("shell", RESOLVE_HOME, timeout=8)
        lines = [l.strip() for l in (out or "").splitlines() if l.strip()]
        resolved = lines[-1] if lines else ""
        if "/" in resolved:
            p = resolved.split("/", 1)[0]
            if PACKAGE_RE.fullmatch(p) and p not in OURS and not not_a_home(p):
                homes.add(p)
        return homes

    async def _open_couch_tv(self):
        """Opens the home app (else the phone remote app), marked as ours. True when the TV said it started."""
        pkgs = await self.installed_packages() or set()
        if HOME_PKG in pkgs:
            act = HOME_ACT
        elif ONTV_PKG in pkgs:
            act = ONTV_ACT
        else:
            return False
        out = await self.adb("shell", "am", "start", "-n", act, "--ez", OWN_OPEN_EXTRA, "true", timeout=10) or ""
        return "Starting: Intent" in out and not _START_FAILED.search(out)

    async def _own_switch_off(self):
        """The TV's own switch (Home settings, This TV, "Open Couch TV when the TV comes on") writes couchtv_open_on_switch_on:
        "0" is off. Missing or anything else is on."""
        out = (await self.adb("shell", "settings get global couchtv_open_on_switch_on", timeout=8) or "").strip()
        return out == "0"

    async def _power_link(self):
        """One connect try per wake, a few seconds after it (the port is often shut for a moment right after a wake), then watch
        adb_ok. A link that is known down is not connected to (a Google TV 12 or newer closes the port after a full restart), and
        after a real refusal of the key ("Allow USB debugging?" turned down) nothing asks again for an hour."""
        poll = self.POWER_POLL_S
        if self.adb_ok:
            return True
        await asyncio.sleep(self.POWER_CONNECT_DELAY_S)
        refused = self._adb_auth_refused_at is not None and time.monotonic() - self._adb_auth_refused_at < self.POWER_AUTH_WAIT_S
        if not self.adb_ok and not self.adb_known_down and not refused:
            if await self.adb_connect():
                return True
        for _ in range(self.POWER_ADB_POLLS):
            if self.adb_ok:
                return True
            await asyncio.sleep(poll)
        return False

    async def _open_on_wake(self):
        """The TV came on. Wait for its link, and for boot to finish, then watch the front: open Couch TV only when it settles
        on the TV's own home (the same package twice in a row). Never over an input, live TV or an app. Never raises."""
        poll = self.POWER_POLL_S
        after_loss, self._wake_after_loss = self._wake_after_loss, False
        boot_polls = self.POWER_BOOT_POLLS_LOSS if after_loss else self.POWER_BOOT_POLLS
        look_polls = self.POWER_LOOK_POLLS_LOSS if after_loss else self.POWER_LOOK_POLLS
        try:
            if not await self._power_link():
                self._power_note("TV came on, no ADB link to look with, left alone")
                return
            for _ in range(boot_polls):
                boot = (await self.adb("shell", "getprop sys.boot_completed", timeout=8) or "").strip()
                if boot == "1":
                    break
                await asyncio.sleep(poll)
            else:
                self._power_note("TV came on, still starting, left alone")
                return
            # read after boot: an adb error raises (this wake is skipped); a read that worked with no value means the switch is on
            if await self._own_switch_off():
                self._power_note("TV came on, the TV's own switch is off, left alone")
                return
            homes = await self._home_packages()
            prev, tried = None, 0
            for _ in range(look_polls):
                pkg = await self._read_front()
                if pkg in OURS:
                    self._power_note("TV came on, couch-tv already open")
                    return
                if still_changing(pkg):
                    prev = None            # empty, a logo or FallbackHome: still changing, never opened on
                elif pkg == prev:          # the same thing twice in a row: the screen has settled
                    if pkg not in homes:
                        self._power_note(f"TV came on in {pkg}, left alone")
                        return
                    if tried < 2:
                        tried += 1
                        if await self._read_front() != pkg:
                            prev = None    # the screen moved on while deciding: look again, never open over it
                            await asyncio.sleep(poll)
                            continue
                        if await self._open_couch_tv():
                            await asyncio.sleep(poll)
                            if await self._read_front() in OURS:
                                self._power_note("TV came on, opened couch-tv")
                                return
                    prev = None
                else:
                    prev = pkg
                await asyncio.sleep(poll)
            self._power_note("TV came on, the screen did not settle on its home, left alone")
        except Exception as e:
            self._power_note(f"TV came on, could not open couch-tv: {type(e).__name__}")

    # ---------- remote protocol ----------
    async def key(self, name, hold=False):
        code = resolve_key(name)
        if not code:
            raise messages.with_key(ValueError(f"unknown key: {name}"), "err_unknown_key", key=name)
        if self.adb_only:
            # resolve_key only returns names from the allow list ([A-Z0-9_]+), safe for the shell.
            await self._adb_only_ready()
            args = ["shell", "input", "keyevent"] + (["--longpress"] if hold else []) + [f"KEYCODE_{code}"]
            await self.adb(*args, timeout=8)
            return code
        self.require()
        for attempt in (1, 2):
            try:
                if hold:
                    self.remote.send_key_command(code, "START_LONG")
                    await asyncio.sleep(0.8)
                    self.remote.send_key_command(code, "END_LONG")
                else:
                    self.remote.send_key_command(code)
                return code
            except ConnectionClosed:
                # The link closed under us: connect again once, then press the key again.
                self.log.info("key %s: link was closed, reconnecting", code)
                self.connected = False
                self._changed()
                if attempt == 2 or not await self.reconnect_now():
                    raise TVUnavailable("TV not connected", key="err_tv_not_connected")
        return code

    async def text(self, text, enter=False, clear=False):
        """Type into the focused text box. enter: also press Enter (run the search, send the form).
        clear: empty the field first (ADB typing only; the IME edit already replaces the field)."""
        if self.adb_only:
            await self._adb_only_ready()
            safe = adb_text(text)
            if safe:
                await self.adb(*adb_typing(safe, enter, clear), timeout=10)
            return "adb"
        # ADB key events reach whatever has focus, also while the TV's own keyboard is open, where
        # the IME edit is accepted and changes nothing (issue #409). Only when every character
        # survives adb_text(): anything else goes the old way, so nothing is dropped silently.
        safe = adb_text_whole(text)
        if safe and await self.adb_ready():
            await self.adb(*adb_typing(safe, enter, clear), timeout=10)
            return "adb"
        self.require()
        self.remote.send_text(text)
        if enter:
            self.remote.send_key_command("ENTER")
        return "remote"

    async def open_link(self, link):
        """Open an https or app-scheme link through the remote protocol (adb_only: `am start`)."""
        if self.adb_only:
            await self._adb_only_ready()
            uri = str(link or "").replace("'", "")
            out = await self.adb("shell", "am", "start", "-W", "-a", "android.intent.action.VIEW", "-d", f"'{uri}'", timeout=25)
            if "Error" in out:
                raise RuntimeError(out.strip().splitlines()[-1][:160])
            return
        self.require()
        self.remote.send_launch_app_command(link)

    async def front_package(self):
        """The app really on screen, from ADB (the remote protocol's report lags by seconds)."""
        if await self.adb_ready():
            try:
                out = await self.adb("shell", "dumpsys", "activity", "activities", timeout=8)
                m = re.search(r"topResumedActivity=ActivityRecord\{\S+ u0 ([^/\s]+)/", out)
                if m:
                    return m.group(1)
            except Exception:
                pass
        return self.current_package

    async def wait_for_app(self, packages, timeout=8.0):
        """Wait until one of these packages is in front. Returns the package or None."""
        packages = {p for p in packages if p}
        end = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < end:
            front = await self.front_package()
            if front in packages:
                return front
            await asyncio.sleep(0.5)
        return None

    # ---------- ADB ----------
    async def adb(self, *args, timeout=15, binary=False):
        """Run an adb command on the TV. If the link dropped, reconnect once and retry."""
        try:
            return await self._adb(*args, timeout=timeout, binary=binary)
        except RuntimeError:
            if self.adb_ok or not await self.adb_connect():
                raise
            return await self._adb(*args, timeout=timeout, binary=binary)

    async def _adb(self, *args, timeout=15, binary=False):
        """Mirror of the adb CLI forms we use ("shell ...", "exec-out ...", "get-state"), sent
        over the bridge's own ADB connection."""
        if not self.paired:
            raise TVUnavailable("TV is not paired yet", key="err_not_paired_yet")
        if args and args[0] == "get-state":
            return "device" if (self._dev and self._dev.available) else "offline"
        if not (self._dev and self._dev.available):
            self.adb_ok = False
            raise RuntimeError("adb not connected")
        kind, cmd = args[0], " ".join(args[1:])
        async with self._adb_cmd_lock:
            try:
                if kind == "exec-out":
                    coro = self._dev.exec_out(cmd, decode=not binary)
                else:
                    coro = self._dev.shell(cmd, read_timeout_s=timeout, decode=not binary)
                return await asyncio.wait_for(coro, timeout + 5)
            except Exception as e:
                # Any transport error: drop the connection, the next call reconnects.
                self.adb_ok = False
                await self._adb_close()
                self._changed()
                raise RuntimeError(f"adb: {type(e).__name__} {e}"[:200])

    async def _adb_close(self):
        if self._dev:
            try:
                await self._dev.close()
            except Exception:
                pass
        self._dev = None

    async def adb_connect(self):
        # One connect at a time.
        async with self._adb_lock:
            if self.adb_ok and self._dev and self._dev.available:
                return True
            return await self._adb_connect()

    async def _adb_connect(self):
        """Connect with this computer's adb key (the one the TV said "Always
        allow" to). Pure Python, inside the bridge process: the launchd python has macOS Local
        Network permission, the separate `adb` program does not ("No route to host")."""
        if not self.paired:
            return False
        try:
            if not self.ip:
                await self._resolve()
            if self._signer is None:
                ensure_adb_key()
                with open(ADB_KEY) as f:
                    priv = f.read()
                with open(ADB_KEY + ".pub") as f:
                    pub = f.read()
                self._signer = PythonRSASigner(pub, priv)
            await self._adb_close()
            dev = AdbDeviceTcpAsync(self.ip, self.adb_port, default_transport_timeout_s=9)
            # Held on self._dev from the start, so a failed connect is closed below and its socket
            # does not stay open on the TV (left open, they piled up and kept the TV's "Allow" from going through).
            self._dev = dev
            # 60 s for the person to press Allow on the TV: if the link closes first, the TV drops the
            # answer ("Always allow" is not saved) and asks again on the next try.
            ok = await asyncio.wait_for(dev.connect(rsa_keys=[self._signer], auth_timeout_s=60), 75)
            if not ok:
                await self._adb_close()
            self._dev = dev if ok else None
            self.adb_ok = bool(ok)
            self._adb_lost_at = None if ok else time.monotonic()
            if ok:
                self._adb_auth_refused_at = None
        except Exception as e:
            self.log.info("adb not available: %s %s", type(e).__name__, e)
            if re.search(r"auth|unauthori[sz]ed|denied", f"{type(e).__name__} {e}", re.I):
                self._adb_auth_refused_at = time.monotonic()
            await self._adb_close()
            self.adb_ok = False
            self._adb_lost_at = time.monotonic()
        self._changed()
        return self.adb_ok

    def retry_adb_soon(self):
        """Start one adb reconnect in the background, never waited on (a request that found adb down
        answers at once; after someone switches Network debugging off and on, the next one uses adb
        again). One at a time: while one runs, this does nothing."""
        if self.adb_only or (self._adb_retry and not self._adb_retry.done()):
            return self._adb_retry
        task = asyncio.ensure_future(self.adb_connect())

        def done(t):
            if not t.cancelled() and t.exception():
                self.log.info("adb reconnect: %s %s", type(t.exception()).__name__, t.exception())
        task.add_done_callback(done)
        self._adb_retry = task   # kept, so it is not garbage collected while it runs
        return task

    async def adb_ready(self):
        if self.adb_ok:
            return True
        return await self.adb_connect()

    async def launch_package(self, package):
        """Open an app by package. ADB first (always works), then the remote protocol."""
        check_package(package)
        if await self.adb_ready():
            await self.adb("shell", "monkey", "-p", package, "-c",
                           "android.intent.category.LEANBACK_LAUNCHER", "1")
            return "adb"
        if self.adb_only:
            raise TVUnavailable("TV not connected", key="err_tv_not_connected")
        self.require()
        self.remote.send_launch_app_command(package)  # market://launch?id=... (unreliable on this TV)
        return "remote"

    async def start_intent(self, uri, package=None, cold=False):
        """Open a JustWatch intent:// link exactly (with ADB), else its plain-link form.
        cold=True restarts the app first (some apps ignore links when already open)."""
        if package:
            check_package(package)
        uri = uri.replace("'", "")
        # JustWatch sometimes names an inner screen that newer app versions no longer have
        # (SBS); naming just the app lets Android pick the screen that takes the link.
        uri = re.sub(r"component=([^/;]+)/[^;]+", r"package=\1", uri)
        start = ["shell", "am", "start", "-W"] + (["-S"] if cold else [])
        if uri.startswith("intent:") and await self.adb_ready():
            out = await self.adb(*start, f"'{uri}'", timeout=25)
            if "Error" in out:
                raise RuntimeError(out.strip().splitlines()[-1][:160])
            return "adb"
        if uri.startswith("http") or ("://" in uri and not uri.startswith("intent:")):
            if await self.adb_ready():
                args = start + ["-a", "android.intent.action.VIEW", "-d", f"'{uri}'"]
                if package:
                    args += ["-p", package]
                await self.adb(*args, timeout=25)
                return "adb"
        await self.open_link(intent_to_link(uri))
        return "remote"

    async def _answers(self, ip, timeout=1.5):
        """True when the remote port on this address answers."""
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(ip, 6466), timeout)
            w.close()
            return True
        except Exception:
            return False

    async def port_open(self, port=None, timeout=1.0):
        if not self.paired:
            return False
        if port is None:
            port = self.adb_port if self.adb_only else 6466
        try:
            _, w = await asyncio.wait_for(asyncio.open_connection(self.ip or self.fallback_ip, port), timeout)
            w.close()
            return True
        except Exception:
            return False

    async def reconnect_now(self):
        """Drop the library's own reconnect loop (it backs off to 30 s between tries) and connect
        straight away to the address we already know (no name lookup). Used when we know the TV
        just came back. Returns True when connected."""
        if not self.paired:
            return False
        if self.adb_only:
            ok = await self.adb_connect()
            if ok != self.connected:
                self.connected = ok
                self._changed()
            return ok
        if self._task and not self._task.done():
            self._task.cancel()
        try:
            if self.remote:
                self.remote.disconnect()
        except Exception:
            pass
        self.connected = False
        try:
            await self._connect_once(self.ip or self.fallback_ip, timeout=8)
        except Exception as e:
            self.log.info("reconnect_now failed: %s", e)
            return False
        asyncio.ensure_future(self.adb_connect())
        return True

    async def wake(self):
        """Wake-on-LAN. When the TV is off it leaves the network, so a magic packet is the only
        way to reach it. Works only if the TV keeps its network card awake in standby."""
        if not self.paired or not self.mac or not self.wake_on_lan:
            return
        mac = bytes.fromhex(self.mac.replace(":", ""))
        packet = b"\xff" * 6 + mac * 16
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            for addr in ("255.255.255.255", TV_BROADCAST):
                for port in (9, 7):
                    try:
                        s.sendto(packet, (addr, port))
                    except OSError as e:
                        self.log.warning("wake packet to %s failed: %s", addr, e)
        finally:
            s.close()

    async def screenshot(self):
        if not await self.adb_ready():
            raise TVUnavailable("ADB is not on", key="err_adb_not_on")
        raw = await self.adb("exec-out", "screencap", "-p", binary=True, timeout=20)
        # This TV's screencap prints a debug line ("Init wrapper sys mutex...") before the PNG.
        start = raw.find(b"\x89PNG")
        if start < 0:
            raise TVUnavailable(
                "no screenshot (some apps, like Netflix, block them)",
                key="err_no_screenshot",
            )
        return raw[start:]

    @property
    def capture_preview(self):
        return self.adb_ok and self._capture_preview_component is not None

    async def refresh_capture_preview(self, *, force=False):
        """Resolve the launcher's bridge-backed viewer over the existing connection; no window opens."""
        async with self._capture_preview_lock:
            if not self.adb_ok:
                self._capture_preview_component = None
                self._capture_preview_checked = None
                return False
            checked = self._capture_preview_checked
            if not force and checked is not None and time.monotonic() - checked < 60:
                return self.capture_preview
            self._capture_preview_component = None
            # The on-TV app's viewer uses its own host, not this bridge's image store.
            component = f"{HOME_PKG}/.CaptureActivity"
            try:
                out = await self.adb("shell", "pm", "resolve-activity", "--brief", "-n", component, timeout=5)
            except Exception:
                out = ""
            resolved = {line.strip() for line in (out or "").splitlines()}
            if component in resolved or f"{HOME_PKG}/{HOME_PKG}.CaptureActivity" in resolved:
                self._capture_preview_component = component
            self._capture_preview_checked = time.monotonic()
            return self.capture_preview

    async def open_capture_preview(self, capture_id):
        """Open an existing snapshot, never capture again or fall back to the TV's home."""
        if not isinstance(capture_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{20,80}", capture_id):
            raise UnsafeInput("invalid screenshot id", key="err_capture_missing")
        if not self.adb_ok:
            raise TVUnavailable("The screenshot connection is not ready.", key="err_adb_not_on")
        if not await self.refresh_capture_preview(force=True):
            raise TVUnavailable("No compatible screenshot viewer is installed on the TV.",
                                key="err_capture_preview_unavailable")
        component = self._capture_preview_component
        try:
            out = await self.adb("shell", "am", "start", "-n", component, "--es", "capture_id", capture_id,
                                 timeout=10) or ""
        except Exception:
            out = ""
        if "Starting: Intent" not in out or _START_FAILED.search(out):
            self._capture_preview_component = None
            raise TVUnavailable("The TV could not open preview. The screenshot is still available.",
                                key="err_capture_preview_failed")

    async def installed_packages(self):
        if not await self.adb_ready():
            return None
        out = await self.adb("shell", "pm", "list", "packages")
        return {line.split(":", 1)[1].strip() for line in out.splitlines() if ":" in line}

    async def open_bluetooth_settings(self):
        """Open Android's own Bluetooth settings screen over ADB with a fixed command."""
        if not await self.adb_ready():
            raise TVUnavailable("ADB is not on", key="err_adb_not_on")
        out = await self.adb("shell", "am", "start", "-a", "android.settings.BLUETOOTH_SETTINGS", timeout=5)
        if "Error" in out or "unable to resolve" in out.lower() or "not found" in out.lower():
            # Fallback for Fire OS or devices without standard Bluetooth settings action
            await self.adb("shell", "am", "start", "-n",
                           "com.amazon.tv.settings.v2/.tv.controllers_bluetooth_devices.ControllersAndBluetoothActivity",
                           timeout=5)

    async def open_settings_screen(self, which):
        """Open the TV's Bluetooth or network settings screen."""
        if which == "bluetooth":
            await self.open_bluetooth_settings()
        elif which == "network":
            if not await self.adb_ready():
                raise TVUnavailable("ADB is not on", key="err_adb_not_on")
            await self.adb("shell", "am", "start", "-a", "android.settings.WIFI_SETTINGS", timeout=5)
        else:
            raise messages.with_key(
                ValueError(f"unknown settings screen: {which}"),
                "err_unknown_settings_screen",
                screen=which,
            )


class TVUnavailable(Exception):
    def __init__(self, message, key=None, vars=None):
        super().__init__(message)
        self.key = key
        self.vars = vars
