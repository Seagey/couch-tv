"""`couch-tv Setup --helper`: runs the bridge, the tray (or the browser page) and nothing else."""
import json
import os
import sys
import time
import webbrowser

from .. import paths
from . import bridge_proc, control, deeplink, fallback, single, tray, urlforward
from . import config as hconfig


def run(data=None, no_tray=False):
    # the build's smoke test (tests/smoke_helper.py) has no desktop to show a tray on: it asks for the page only
    no_tray = no_tray or os.environ.get("COUCHTV_HELPER_NO_TRAY") == "1"
    cfg = hconfig.load(data)
    # one helper at a time: a second copy (the login item, the page's Turn on) quits quietly
    lock = single.acquire(data)
    if lock is None:
        time.sleep(1)   # the helper that held it may be quitting (a restart, an update): look once more before giving up
        lock = single.acquire(data)
    if lock is None:
        print("Couch TV Helper is already running.")
        return 0
    try:
        return _run(cfg, data, no_tray)
    finally:
        lock.release()


def _start_direct():
    """The website's Send, Update and open-a-step calls (direct.py): the helper is always on, so it hosts them and owns the ports.
    A link it is asked to open goes to a new main window (urlforward)."""
    from .. import direct, __version__
    links = {"find": "couchtv://find", "watch": "couchtv://watch", "helper": "couchtv://helper/on"}

    def open_step(step, kind=""):
        url = ("couchtv://smart" + ("?kind=" + kind if kind in deeplink.SMART_KINDS else "")) if step == "smart" else links.get(step)
        return bool(url) and urlforward.forward(url)
    try:
        return direct.start(direct.file_ctx(open_step), __version__)[0]
    except Exception:
        return None


def _run(cfg, data, no_tray):
    if cfg["mode"] != "helper":
        print("Extra features are off. Open Couch TV Setup and choose Add extra features.")
        return 1
    try:
        known = json.loads((paths.data() / "known-tvs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    # An update that renamed the program leaves the start with the computer entry and (on Windows) the couchtv://
    # link pointing at the old name: point them at this program. Never stops the helper.
    try:
        from . import autostart
        from .. import linkin
        autostart.refresh()
        linkin.register_windows()
    except Exception:
        pass
    srv = _start_direct()
    # Two bridges never share a port: one the person already runs (option B) is used, and a port something else holds is skipped
    (paths.data() / "helper-data").mkdir(parents=True, exist_ok=True)
    port, how, words = bridge_proc.choose_port(cfg["port"])
    if how == "bridge" and bridge_proc.kill_own_orphan(paths.data() / "helper-data"):
        port, how, words = bridge_proc.choose_port(cfg["port"])      # that was the helper's own leftover bridge: replaced, not adopted
    run_cfg = dict(cfg, port=port)       # a moved port is for this run only: 5400 is tried again at the next start
    cfg_path = hconfig.write_bridge_config(known, run_cfg, data)
    hconfig.write_bridge_state(port, how == "bridge", data)
    if how == "bridge":
        sup = bridge_proc.ExternalBridge()
    else:
        sup = bridge_proc.Supervisor(bridge_proc.child_command(), bridge_proc.child_env(cfg_path, paths.data() / "helper-data", port))
        sup.start()
    ctl = control.Controller(data, sup, known)
    ctl.bridge_port, ctl.bridge_external = port, how == "bridge"
    ctl.bridge_note = words
    ctl.start_background()
    url = fallback.serve(ctl)
    print("Couch TV Helper is running. Menu page: " + url)
    if os.environ.get("COUCHTV_HELPER_NO_TRAY") == "1":   # the built program has no console on Windows: say it in a file
        (paths.data() / "helper-menu-url.txt").write_text(url, encoding="utf-8")
    # a couchtv:// link macOS hands to this background copy opens the main window instead of failing with -600
    if not no_tray:
        urlforward.install_mac_handler(urlforward.forward)
    if not no_tray and tray.run(ctl, url):
        sup.stop()
        return 0
    if not no_tray and not os.environ.get("COUCHTV_SETUP_NO_BROWSER"):
        webbrowser.open(url)
    try:
        ctl.quit_event.wait()
    except KeyboardInterrupt:
        pass
    sup.stop()
    return 0
