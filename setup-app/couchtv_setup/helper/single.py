"""One helper at a time (3 Dec 2026, owner test: three `--helper` copies were running at once).

The helper takes a lock on a file in Setup's own folder. A second helper (the login item and the page's "Turn on" both
start one) finds the lock held and quits quietly. The lock belongs to the process, so a helper that dies, or a computer
that restarts, never leaves a stale lock behind.

`data` is only for the tests: they point it at a temp folder.
"""
import os
import sys
from pathlib import Path

from .. import paths

NAME = "helper.lock"


class Held:
    """The lock while it is ours. Keep a reference to it for as long as the helper runs."""

    def __init__(self, fh, path):
        self.fh, self.path = fh, path

    def release(self):
        fh, self.fh = self.fh, None
        if fh is None:
            return
        try:
            fh.seek(0)
            fh.truncate()      # the pid goes with the helper: a reused pid must never look like a helper
            fh.flush()
        except OSError:
            pass
        try:
            _unlock(fh)
        except OSError:
            pass
        try:
            fh.close()
        except OSError:
            pass


def _lock(fh):
    if sys.platform == "win32":
        import msvcrt   # noqa: only on Windows
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(fh):
    if sys.platform == "win32":
        import msvcrt   # noqa: only on Windows
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def acquire(data=None, name=NAME):
    """The lock, or None when another helper holds it."""
    folder = Path(data) if data else paths.data()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    fh = open(path, "a+")
    try:
        _lock(fh)
    except OSError:
        fh.close()
        return None
    try:
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()))
        fh.flush()
    except OSError:
        pass
    return Held(fh, path)


def _alive(pid):
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
            if h:
                ctypes.windll.kernel32.CloseHandle(h)
                return True
            return False
        except Exception:
            return True
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def _cmdline(pid):
    """The command line of a process, or None when it cannot be read."""
    import subprocess
    try:
        if sys.platform == "win32":
            out = subprocess.run(["wmic", "process", "where", "processid=%d" % pid, "get", "commandline"], capture_output=True, text=True, timeout=5)
        else:
            out = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=5)
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def is_helper_process(pid, cmdline=_cmdline):
    """True when this pid is a Couch TV helper (its command line has --helper and couch). An unreadable command line is trusted
    only as far as the process being alive."""
    line = cmdline(pid)
    if line is None:
        return True
    low = line.lower()
    return "--helper" in low and "couch" in low


def running(data=None, name=NAME, cmdline=_cmdline):
    """True when a helper is running now. Reads the pid the running helper wrote and asks whether that process is alive: it never
    takes the lock itself, so asking can never make a starting helper think another one is running."""
    folder = Path(data) if data else paths.data()
    try:
        pid = int((folder / name).read_text().strip() or 0)
    except (OSError, ValueError):
        return False
    return pid != os.getpid() and _alive(pid) and is_helper_process(pid, cmdline)
