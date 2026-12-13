"""Talking to the TV over ADB, in pure Python (adb-shell), so no Google adb is needed.

Two ways in:
- "tcp": port 5555 (Network debugging, ADB debugging on Fire TV, or USB debugging on TVs that open
  it by themselves). The first time the TV asks "Allow USB debugging?": this waits for the press.
- "tls": the Wireless debugging port, after pairing with the code (pairing.py, adbtls.py). No prompt.

The reconnect, retry and copy code is couch-tv's own tv-home/tools/tvadb.py, kept the same so the
setup app installs exactly the way apply.sh does (push in 64 KB parts, md5 check, base64 through
the shell if the TV stalls on push).
"""
import base64
import errno
import hashlib
import io
import socket
import time

from adb_shell.adb_device import AdbDevice, AdbDeviceTcp

from . import errors
from .adbtls import TlsTransport

TMP = "/data/local/tmp/couchtv-setup"
PART = 64 * 1024
B64_STEP = 32 * 1024
B64_UNPACK = 64
TRIES = 3
REOPEN_PART_S = 4          # the least each part of a quick reopen may take


# What a TV that is off, asleep or restarting gives back, as opposed to a TV that answered and turned the key down.
_UNREACHABLE_ERRNOS = {errno.ECONNREFUSED, errno.EHOSTDOWN, errno.EHOSTUNREACH, errno.ENETUNREACH, errno.ENETDOWN,
                       errno.ETIMEDOUT, errno.ECONNRESET, errno.EPIPE, errno.ECONNABORTED}
_UNREACHABLE_WORDS = ("timed out", "timeout", "connection refused", "host is down", "no route to host",
                      "network is unreachable", "connection reset", "broken pipe", "name or service not known")
_REFUSED_WORDS = ("unauthorized", "not authorized", "auth rejected", "authentication failed", "certificate unknown",
                  "unknown ca", "bad certificate", "certificate required", "handshake failure", "alert",
                  "never got one of the expected responses")   # adb-shell: the link opened, the "Allow?" step never came


def key_refused(exc, reached=None):
    """True only when the TV answered and turned this computer's key down (ADB "unauthorized", a refused
    pairing). A timeout, a refused socket, "host is down" or no route is a TV that is off or asleep: False.
    `reached` says the TCP link opened first (True), did not (False) or was not checked (None)."""
    text = errors.detail(exc).lower()
    if any(w in text for w in _REFUSED_WORDS):
        return True
    if reached is False:
        return False
    root = errors.root(exc)
    if isinstance(root, OSError) and (getattr(root, "errno", None) in _UNREACHABLE_ERRNOS
                                      or isinstance(root, (TimeoutError, socket.timeout))):
        return reached is True and isinstance(root, (TimeoutError, socket.timeout))
    if any(w in text for w in _UNREACHABLE_WORDS):
        return reached is True and ("timed out" in text or "timeout" in text) and "reset" not in text
    return reached is True


def _is_timeout(exc):
    """The attempt ran out of time (a socket timeout, adb-shell's own timeout, or its "never got one of the expected responses")."""
    root = errors.root(exc)
    if isinstance(root, (TimeoutError, socket.timeout)) or type(exc).__name__ == "AdbTimeoutError" or type(root).__name__ == "AdbTimeoutError":
        return True
    text = errors.detail(exc).lower()
    return "timed out" in text or "timeout" in text or "never got one of the expected responses" in text


def tls_reset(exc):
    """The link was reset or aborted (ConnectionResetError, ConnectionAbortedError, or their words)."""
    root = errors.root(exc)
    if isinstance(root, (ConnectionResetError, ConnectionAbortedError)):
        return True
    text = errors.detail(exc).lower()
    return "connection reset" in text or "connection aborted" in text or "forcibly closed" in text


class TvError(Exception):
    """A problem to show the person as it is: plain words, no traceback. `detail` is the technical
    part, shown only behind the page's Details disclosure; `extra` goes to the page as it is."""

    def __init__(self, message, code=None, detail=None, **extra):
        super().__init__(message)
        self.code = code
        self.detail = detail
        self.extra = extra

    def payload(self):
        out = {"error": str(self), "code": self.code}
        if self.detail:
            out["detail"] = str(self.detail)[:400]
        out.update(self.extra)
        return out


class Tv:
    """An ADB connection that reconnects and tries again when the TV stops answering."""

    def __init__(self, ip, identity, route="tcp", port=5555, allow_wait_s=90, opener=None):
        self.ip, self.port, self.route = ip, int(port), route
        self.identity = identity
        self.dev = None
        self._opener = opener
        self._open(allow_wait_s)

    def _knock(self, timeout_s=5):
        """After a failed connect: does the TV's port answer at all? (a TV that is off or asleep does not)"""
        if self._opener:
            return None
        try:
            socket.create_connection((self.ip, self.port), timeout=timeout_s).close()
            return True
        except OSError:
            return False

    def _open(self, wait_s=15, short=False):
        """short: a quick reopen. wait_s is then the most each part may take (the connect, the Allow wait, the port knock), where
        otherwise the connect waits 30 s. The connection's own default timeouts (used by an install later) stay as they are."""
        try:
            if self._opener:
                self.dev = self._opener()
                return
            if self.route == "tls":
                dev = AdbDevice(TlsTransport(self.ip, self.port, self.identity.cert_path, self.identity.key_path),
                                default_transport_timeout_s=30)
                dev.connect(transport_timeout_s=wait_s if short else 30, auth_timeout_s=min(10, wait_s) if short else 10)
            else:
                dev = AdbDeviceTcp(self.ip, self.port, default_transport_timeout_s=max(30, wait_s))
                if short:
                    dev.connect(rsa_keys=[self.identity.signer()], transport_timeout_s=wait_s, auth_timeout_s=wait_s)
                else:
                    dev.connect(rsa_keys=[self.identity.signer()], auth_timeout_s=wait_s)
        except TvError:
            raise
        except Exception as e:
            if errors.is_local_network_block(e, dest=self.ip):
                raise TvError(errors.blocked_message(), errors.LOCAL_NETWORK_CODE, errors.detail(e)) from e
            reached = self._knock(min(5, wait_s)) if short else self._knock()
            if short and _is_timeout(e):
                # A quick reopen that ran out of time on a port that answers is a slow TV, not a "no": never "Press Allow" or "Pair again"
                raise TvError(errors.ASLEEP, "lost", errors.detail(e), refused=False) from e
            refused = key_refused(e, reached)
            if not refused and self.route == "tls" and reached is True and tls_reset(e):
                # Windows: a TV that turns the client certificate down resets the link before Python reads
                # the TLS alert, so the refusal shows only as a reset on a port that still answers.
                refused = True
            if not refused:
                # off at the wall, asleep, restarting, Wireless debugging off after a restart: not a "no"
                raise TvError(errors.ASLEEP, "lost", errors.detail(e), refused=False) from e
            if self.route == "tls":
                raise TvError("The TV did not let this computer in over Wireless debugging. Pair again with a "
                              "new code from the TV.", "not_paired", errors.detail(e), refused=True) from e
            raise TvError("The TV did not let this computer in. Press Allow on the TV when it asks (tick Always "
                          "allow), then try again.", "not_allowed", errors.detail(e), refused=True) from e
        self.dev = dev

    def close(self):
        try:
            if self.dev:
                self.dev.close()
        except Exception:
            pass

    def reconnect(self):
        self.close()
        time.sleep(2)
        self._open()

    def ask(self, cmd, timeout_s=8):
        """One shell try: no reconnect, no retry. Raises what the connection raises. For checks that must not wait (is the TV back?)."""
        if self.dev is None:
            raise OSError("not connected")
        return self.dev.shell(cmd, timeout_s=timeout_s, read_timeout_s=timeout_s) or ""

    def reopen(self, timeout_s=10):
        """Closes and opens the connection again in one short try of about `timeout_s` seconds in all (a TV that restarted drops
        it). Raises TvError "lost" when the port is gone (on the Wireless debugging route too: its certificate is read again,
        nothing is paired again), and the "Press Allow" or "pair again" error when the TV turns this computer down."""
        self.close()
        self.dev = None
        # the connect and the Allow wait each take about half, but never less than 4 s: a slow TV (just booted) needs that to answer
        self._open(max(REOPEN_PART_S, timeout_s / 2), short=True)

    def _retry(self, fn):
        last = None
        for attempt in range(TRIES):
            try:
                return fn()
            except TvError:
                raise
            except Exception as e:
                last = e
                if attempt + 1 < TRIES:
                    try:
                        self.reconnect()
                    except Exception as e2:
                        last = e2
        if errors.is_local_network_block(last, dest=self.ip):
            raise TvError(errors.blocked_message(), errors.LOCAL_NETWORK_CODE, errors.detail(last))
        raise TvError(errors.ASLEEP, "lost",
                      errors.detail(last))

    def shell(self, cmd, timeout_s=60):
        return self._retry(lambda: self.dev.shell(cmd, timeout_s=timeout_s, read_timeout_s=timeout_s)) or ""

    def prop(self, name):
        return self.shell(f"getprop {name}").strip()

    def key(self, name):
        self.shell(f"input keyevent KEYCODE_{name}")

    # ---- copying and installing an app (tvadb.py's install) ----

    def _md5(self, path):
        return (self.shell(f"md5sum {path} 2>/dev/null || toybox md5sum {path}").split() or [""])[0]

    def _push(self, data, dest, progress):
        self.shell(f"rm -rf {TMP}.parts {dest}; mkdir -p {TMP}.parts")
        for i in range(0, len(data), PART):
            self.dev.push(io.BytesIO(data[i:i + PART]), f"{TMP}.parts/{i // PART:05d}",
                          transport_timeout_s=20, read_timeout_s=20)
            progress(min(1.0, (i + PART) / len(data)))
        self.shell(f"cat {TMP}.parts/* > {dest}; rm -rf {TMP}.parts", 120)

    def _push_b64(self, data, dest, progress):
        b64 = base64.b64encode(data).decode()
        self.shell(f"rm -rf {TMP}.b64 {dest}; mkdir -p {TMP}.b64; : > {dest}")
        total = (len(b64) + B64_STEP - 1) // B64_STEP
        for n, i in enumerate(range(0, len(b64), B64_STEP), 1):
            self.shell(f"echo -n '{b64[i:i + B64_STEP]}' > {TMP}.b64/{n:05d}")
            progress(n / total)
        raw_piece = B64_UNPACK * B64_STEP // 4 * 3
        for p in range(0, total, B64_UNPACK):
            files = " ".join(f"{TMP}.b64/{n:05d}" for n in range(p + 1, min(p + B64_UNPACK, total) + 1))
            self.shell(f'[ "$(wc -c < {dest})" = {p // B64_UNPACK * raw_piece} ] && cat {files} | base64 -d >> {dest}', 120)
        self.shell(f"rm -rf {TMP}.b64")

    def install(self, apk_path, progress=lambda f: None):
        with open(apk_path, "rb") as f:
            data = f.read()
        want = hashlib.md5(data).hexdigest()
        dest = TMP + ".apk"
        ok = False
        try:
            self._push(data, dest, progress)
            ok = self._md5(dest) == want
        except TvError:
            raise
        except Exception:
            self.reconnect()
        if not ok:
            self._push_b64(data, dest, progress)
            if self._md5(dest) != want:
                self.shell(f"rm -f {dest}")
                raise TvError("The app reached the TV damaged. Try again.", "damaged")
        out = self.shell(f"pm install -r {dest}; rm -f {dest}", 180)
        if "Success" in out:
            return out
        if "UPDATE_INCOMPATIBLE" in out or "SIGNATURES" in out:
            raise TvError("This TV already has a Couch TV app signed with a different key (a test build, or "
                          "someone else's build). Use Undo first, then set up again.",
                          "different_key")
        if "INSUFFICIENT_STORAGE" in out:
            raise TvError("The TV is out of space. Remove an app you do not use and try again.", "no_space")
        raise TvError("The TV would not install the app. Restart the TV, then try again.", "install_failed",
                      out.strip()[-200:])
