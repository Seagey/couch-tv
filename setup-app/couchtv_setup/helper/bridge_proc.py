"""Runs the bridge (bridge/server.py) as a child process and brings it back if it stops, with a wait
that grows (2 s, 4 s, ... up to a minute) so a bridge that cannot start does not spin.

From the built app the child is the same program started with --bridge, which runs bridge/server.py
inside the app's own Python. From source it is `python -m couchtv_setup --bridge`.
"""
import os
import runpy
import subprocess
import sys
import threading
import time
from pathlib import Path


def bridge_dir():
    """bridge/ next to the app: bundled into the build, or the repo's own folder from source."""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "bridge"
    return Path(__file__).resolve().parents[3] / "bridge"


def child_command(frozen=None, exe=None):
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    exe = exe or sys.executable
    return [exe, "--bridge"] if frozen else [exe, "-m", "couchtv_setup", "--bridge"]


def child_env(config_path, data_dir, port, base=None):
    env = dict(base if base is not None else os.environ)
    env.update({"COUCH_CONFIG": str(config_path), "COUCH_DATA": str(data_dir), "PORT": str(port),
                "COUCHTV_NO_BONJOUR": env.get("COUCHTV_NO_BONJOUR", "1"),
                # N13b: where the bridge leaves a Matter code for the Helper when Matter is not installed yet (mattersrv.request_path)
                "COUCH_MATTER_REQUEST": str(Path(data_dir) / "matter-install-request.json")})
    return env


def run_bridge():
    """The child's own entry: runs bridge/server.py as __main__ (it imports its sibling modules)."""
    d = str(bridge_dir())
    sys.path.insert(0, d)
    runpy.run_path(os.path.join(d, "server.py"), run_name="__main__")


def run_mcp():
    """--mcp: the TV's MCP server (bridge/mcp_server.py) for the person's own AI app, on stdio. BRIDGE_URL and BRIDGE_KEY come
    from the AI app's settings (the lines Setup prints, live.py agent_lines). Never the bridge's own config: it only calls the API."""
    d = str(bridge_dir())
    if not os.path.isfile(os.path.join(d, "mcp_server.py")):
        sys.stderr.write("This Couch TV Setup was built without the TV's AI tools. Get the newest one from the website.\n")
        return 2
    os.environ.pop("COUCH_CONFIG", None)
    sys.path.insert(0, d)
    runpy.run_path(os.path.join(d, "mcp_server.py"), run_name="__main__")
    return 0


def port_state(port, timeout=1.0):
    """What holds this port on this computer: "free" (nothing listens), "bridge" (a Couch TV bridge answers /api/health) or "other"."""
    import json
    import socket
    import urllib.request
    try:
        socket.create_connection(("127.0.0.1", port), timeout).close()
    except OSError:
        return "free"
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=timeout) as r:
            data = json.loads(r.read(4000).decode("utf-8", "replace"))
        if isinstance(data, dict) and "tv_connected" in data:
            return "bridge"
    except Exception:
        pass
    return "other"


BRIDGE_ALREADY = ("A Couch TV bridge that is not the helper's already runs on this computer. The helper's own TVs are not served by it. "
                  "Stop it to use the helper's TVs.")


PID_FILE = "bridge.pid"


def _alive_bridge_of_ours(pid):
    """True when this pid is still a process of this program started with --bridge (POSIX; elsewhere never claimed)."""
    if not isinstance(pid, int) or pid <= 1:
        return False
    if os.name == "nt":
        # Windows has no ps: tasklist names the image of that pid, which must be this same program (the built app runs the bridge as itself)
        try:
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=10).stdout
        except Exception:
            return False
        mine = os.path.basename(sys.executable).lower()
        return bool(mine) and f'"{pid}"' in out and mine in out.lower()
    if os.name != "posix":
        return False
    try:
        out = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return False
    return "--bridge" in out and ("couchtv_setup" in out or "couch-tv" in out.lower() or "couch" in out.lower())


def kill_own_orphan(data_dir, kill=os.kill, alive=_alive_bridge_of_ours):
    """The Helper that started last run may have left its own bridge child running (its pid is in bridge.pid). That one is ours: stop it
    so a fresh one takes the port. True when one was stopped. A bridge that is not ours is never touched."""
    try:
        pid = int((Path(data_dir) / PID_FILE).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    if not alive(pid):
        return False
    try:
        kill(pid, 15)
        time.sleep(1.5)
        return True
    except OSError:
        return False


def choose_port(port, state=port_state, tries=20):
    """Before the helper starts its own bridge: (port, how, words). "free": start it there. "bridge": a bridge (option B) already answers
    there, so a second one is not started (words says so). "moved": something else held the port, so the next free one is used (words says
    which). "busy": nothing free was found, the first port is kept and the supervisor retries."""
    st = state(port)
    if st == "free":
        return port, "free", ""
    if st == "bridge":
        return port, "bridge", BRIDGE_ALREADY
    for p in range(port + 1, min(65535, port + 1 + tries)):
        if state(p) == "free":
            return p, "moved", f"Port {port} is in use by another program, so the helper's bridge uses {p} this time."
    return port, "busy", f"Port {port} is in use by another program."


class ExternalBridge:
    """Stands in for the Supervisor when a bridge the person already runs answers on the port: nothing is started or stopped."""
    paused = False

    def alive(self):
        return True

    def start(self):
        pass

    def pause(self):
        pass

    def resume(self):
        pass

    def stop(self):
        pass


def backoff(failures):
    return min(60, 2 ** max(1, failures))


class Supervisor:
    def __init__(self, command, env, popen=subprocess.Popen, sleep=time.sleep, clock=time.time):
        self.command, self.env = command, env
        self.popen, self.sleep, self.clock = popen, sleep, clock
        self.proc = None
        self.failures = 0
        self.started = None
        self.paused = False
        self._stop = threading.Event()
        self._thread = None

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def start_once(self):
        """Starts the child now. A child that ran a minute counts as a good start (failures reset)."""
        if self.alive():
            return
        if self.started is not None and self.clock() - self.started > 60:
            self.failures = 0
        else:
            self.failures += 1 if self.started is not None else 0
        self.proc = self.popen(self.command, env=self.env, stdin=subprocess.DEVNULL)
        self.started = self.clock()
        try:                                  # the child's pid: a Helper that dies leaves it, and the next start stops it (kill_own_orphan)
            if self.env.get("COUCH_DATA"):
                Path(self.env["COUCH_DATA"]).joinpath(PID_FILE).write_text(str(getattr(self.proc, "pid", "")), encoding="utf-8")
        except Exception:
            pass

    def _loop(self):
        while not self._stop.is_set():
            if not self.paused and not self.alive():
                self.start_once()
                wait = backoff(self.failures)
            else:
                wait = 2
            self._stop.wait(wait)

    def start(self):
        self.paused = False
        self._stop.clear()
        if not self._thread or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()

    def pause(self):
        self.paused = True
        self._kill()

    def resume(self):
        self.paused = False
        self.failures = 0

    def _kill(self):
        if self.alive():
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except Exception:
                self.proc.kill()

    def stop(self):
        self._stop.set()
        self._kill()
