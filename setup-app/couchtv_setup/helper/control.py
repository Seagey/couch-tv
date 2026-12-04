"""What the menu's items do. One place, so the tray on each system and the browser page act the same."""
import subprocess
import sys
import threading
import webbrowser

from .. import __version__, linkin, paths
from . import autostart, bridge_proc, keepawake, menu, remove, status, update, wakewatch
from . import config as hconfig


def setup_command(frozen=None, exe=None):
    """Opens Couch TV Setup (its page): the same program without flags."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    exe = exe or sys.executable
    return [exe] if frozen else [exe, "-m", "couchtv_setup"]


class Controller:
    def __init__(self, data=None, sup=None, known=None, autostart_mod=autostart, opener=webbrowser.open,
                 spawn=subprocess.Popen, knock=status.knock, awake=None, updater=update, wakes=None):
        self.data = data
        self.cfg = hconfig.load(data)
        self.known = known if known is not None else self._known()
        self.sup = sup
        self.autostart = autostart_mod
        self.opener, self.spawn, self.knock = opener, spawn, knock
        self.awake = awake or keepawake.KeepAwake()
        self.wakes = wakes if wakes is not None else wakewatch.WakeSet(on_move=self._wake_moved)
        self.updater = updater
        self.update_state = {"state": "up_to_date", "version": __version__}
        self.quit_event = threading.Event()
        self.on_quit = None
        try:
            from .. import nodejs, mattersrv
            self._node = (str(nodejs.helper_node() or ""), mattersrv.for_bridge() or "")   # what was there when the bridge was started
        except Exception:
            self._node = ("", "")

    bridge_port = None      # the port the bridge uses this run (5400 unless something else held it)
    bridge_external = False
    bridge_note = ""        # one plain line when the bridge on this port was already running, or its port was moved (bridge_proc.choose_port)
    _matter_busy = False
    matter_words = ""

    def _known(self):
        import json
        try:
            return json.loads((paths.data() / "known-tvs.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def state(self):
        st = status.snapshot(dict(self.cfg, port=self.bridge_port or self.cfg["port"]), self.known, self.sup, self.autostart.is_enabled(), self.knock)
        st["update"] = dict(self.update_state)
        st["awake"] = {"needed": any(t["kind"] in hconfig.KINDS for t in self.cfg["tvs"]) or bool(self.cfg.get("wake_tvs")),
                       "allow_sleep": self.cfg["allow_sleep"]}
        st["wake"] = self.wakes.snapshot()
        if self.bridge_note:
            st["bridge_note"] = self.bridge_note
        if self.matter_words:
            st["matter"] = self.matter_words        # N13b: what Matter's first set up is doing, or why it did not work
        return st

    def items(self):
        return menu.build(self.state())

    def act(self, item_id):
        """Runs one menu item. "off" is the confirmed turn off: the caller asks first."""
        fn = {"studio": self.open_studio, "setup": self.open_setup, "autostart": self.toggle_autostart,
              "pause": self.toggle_pause, "off": self.turn_off, "quit": self.quit,
              "sleep": self.toggle_sleep, "update": self.apply_update, "remove": self.remove_everything}.get(item_id)
        if fn:
            fn()
        return fn is not None

    def open_studio(self):
        self.opener(menu.STUDIO_URL)

    def open_setup(self):
        self.spawn(setup_command())

    def refresh_wake(self):
        """Setup (another program) adds and removes the TVs the helper opens Couch TV on: take the list from the file, so a save
        here never puts an old list back, and start or stop the watchers to match."""
        disk = hconfig.load(self.data)
        self.cfg["wake_tvs"] = disk["wake_tvs"]
        if disk["tvs"] != self.cfg["tvs"]:
            # a TV that needs the helper (Samsung, LG, Roku, VIDAA, Panasonic, Philips, VIZIO, TiVo) was added or removed while the helper
            # runs: the bridge reads its TVs only at start, so its config is written again and the child restarted (as follow_node does)
            self.cfg["tvs"] = disk["tvs"]
            self._rewrite_bridge()
        self.wakes.sync(self.cfg["wake_tvs"] if self.cfg["mode"] == "helper" else [])

    def _rewrite_bridge(self):
        try:
            hconfig.write_bridge_config(self.known, dict(self.cfg, port=self.bridge_port or self.cfg["port"]), self.data)
            if self.sup is not None and not self.bridge_external:
                self.sup._kill()           # its loop starts it again with the new config within seconds
        except Exception:
            pass

    def _mark_links(self):
        """Tell Setup (through the file) which TVs turned this computer's key down, and clear it when they let it in again."""
        try:
            for row in self.wakes.snapshot():
                if row.get("ip"):
                    if row.get("watch_seen"):
                        hconfig.mark_wake_seen_watch(row["ip"], self.data)
                    hconfig.mark_wake_link(row["ip"], row.get("state") == "rejected", self.data)
                    hconfig.mark_wake_watch(row["ip"], bool(row.get("watch_off")), self.data)
        except Exception:
            pass

    def _wake_moved(self, was, entry):
        """A TV came back on a new address: the file follows it."""
        hconfig.move_wake_tv(was, entry, self.data)

    def toggle_autostart(self):
        self.refresh_wake()
        on = not self.autostart.is_enabled()
        if on:
            self.autostart.enable()
        else:
            self.autostart.disable()
        self.cfg["autostart"] = on
        self.cfg["wake_autostart"] = False      # the person's own choice now: Setup's untick and Undo must leave the item alone
        hconfig.save(self.cfg, self.data)

    def toggle_pause(self):
        if self.sup.paused:
            self.sup.resume()
        else:
            self.sup.pause()

    def toggle_sleep(self):
        self.refresh_wake()
        self.cfg["allow_sleep"] = not self.cfg["allow_sleep"]
        hconfig.save(self.cfg, self.data)
        self.awake.update(self.cfg)

    def tick(self):
        """Every half minute: hold or release the keep awake assertion (on power, with a Samsung, LG or Roku TV)."""
        self.refresh_wake()
        if self._nothing_needs_me():
            self.quit()
            return
        self._mark_links()
        self.awake.update(self.cfg)
        self.follow_node()
        self.follow_matter_request()

    def watch_file(self, poll_s=1.0):
        """Setup's Undo or untick rewrites helper.json: look at once when that file changes (a stat a second, nothing read
        otherwise), so the helper quits within about a second instead of at the next half minute."""
        def stamp():
            try:
                st = (hconfig._dir(self.data) / hconfig.FILE).stat()
                return (st.st_mtime_ns, st.st_size)
            except OSError:
                return None
        seen = stamp()
        while not self.quit_event.wait(poll_s):
            now = stamp()
            if now == seen:
                continue
            seen = now
            try:
                self.refresh_wake()
                if self._nothing_needs_me():
                    self.quit()
            except Exception:
                pass

    def _nothing_needs_me(self):
        """Setup took the last reason away (the computer tick was unticked, or Undo): the file says mode "once" and no TV is left for
        the helper. Then the helper and its bridge child stop, so no tray icon is left. Only once it has been seen on."""
        try:
            disk = hconfig.load(self.data)
        except Exception:
            return False
        if disk["mode"] == "helper":
            self._was_helper = True
            return False
        return bool(getattr(self, "_was_helper", False) or self.cfg.get("mode") == "helper") and \
            not disk["wake_tvs"] and not disk["tvs"]

    def follow_node(self):
        """N13 and N13b: when Setup has fetched Node.js, or installed the Matter controller, into this folder, the bridge is told where they
        are (its config) and restarted once. A cheap look each time (are the files there); never raises."""
        try:
            from .. import nodejs, mattersrv
            here = nodejs.helper_node()
            here = (str(here) if here else "", mattersrv.for_bridge() or "")
            if here == self._node or self.sup is None:
                return
            self._node = here
            if (here[0] and nodejs.for_bridge()) or here[1]:
                hconfig.write_bridge_config(self.known, dict(self.cfg, port=self.bridge_port or self.cfg["port"]), self.data)
                self.sup._kill()           # its loop starts it again with the new config within seconds
        except Exception:
            pass

    def follow_matter_request(self):
        """N13b: a Matter code was typed on the TV's phone page before Matter was installed: the bridge left it in a file. Install the
        Matter controller now (the same code and words as Setup's Matter step), restart the bridge with it, then add the device with the
        code. One at a time, in the background; never raises."""
        try:
            from .. import mattersrv
            if self._matter_busy or not mattersrv.request_path().exists():
                return
            self._matter_busy = True
            threading.Thread(target=self._matter_job, daemon=True).start()
        except Exception:
            self._matter_busy = False

    def _matter_job(self):
        from .. import mattersrv, nodejs, smarthome
        from ..tv import TvError
        try:
            req = mattersrv.take_request()
            if not req:
                return
            say = lambda f, m=None: setattr(self, "matter_words", m or self.matter_words)
            self.matter_words = mattersrv.WORDS
            if not nodejs.usable():
                nodejs.ensure(say)
            mattersrv.ensure(say)
            self.matter_words = "Starting Matter on this computer"
            self.follow_node()
            base = "http://127.0.0.1:%d" % (self.bridge_port or self.cfg["port"])
            key = self.cfg.get("pairing_key")
            hdr = {"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {})}
            smarthome._wait_matter_ready(base, hdr)
            smarthome.commission_post(base, hdr, req["code"], req["address"])
            self.matter_words = ""
        except TvError as e:
            self.matter_words = str(e)          # plain words, never the code
        except Exception:
            self.matter_words = "Getting Matter ready did not work. Type the code again in a minute."
        finally:
            self._matter_busy = False

    def check_updates(self):
        """Looks for a newer release, downloads and checks it (signature, then checksum). Never raises."""
        if not self.cfg.get("updates", True):
            return
        r = self.updater.check()
        if r["state"] == "error":
            self.update_state = {"state": "error", "version": __version__}
        elif r["state"] == "up_to_date":
            self.update_state = {"state": "up_to_date", "version": __version__}
        else:
            tag = r["tag"].lstrip("v")
            self.update_state = {"state": "downloading", "version": tag}
            try:
                self.updater.stage(r["release"])
                self.update_state = {"state": "ready", "version": tag}
            except Exception:
                self.update_state = {"state": "error", "version": __version__}

    def start_background(self, every_s=86400, tick_s=30):
        def loop(fn, wait):
            while not self.quit_event.is_set():
                try:
                    fn()
                except Exception:
                    pass
                self.quit_event.wait(wait)
        threading.Thread(target=loop, args=(self.check_updates, every_s), daemon=True).start()
        threading.Thread(target=loop, args=(self.tick, tick_s), daemon=True).start()
        threading.Thread(target=self.watch_file, daemon=True).start()

    def apply_update(self):
        if self.update_state.get("state") == "ready" and self.updater.apply():
            self.quit()

    def remove_everything(self):
        """Stops the helper, then deletes what Setup keeps on this computer. The TV is not touched."""
        self.wakes.stop()
        self.awake.release()
        remove.everything(stop=(self.sup.stop if self.sup else None))
        self.cfg = hconfig.default()
        self.quit()

    def turn_off(self):
        """Stops the bridge, removes the login item, sets the mode back to "once". The TV is not touched."""
        if self.sup:
            self.sup.stop()
        self.wakes.stop()
        self.awake.release()
        self.autostart.disable()
        self.cfg = hconfig.turn_off(self.data)
        self.quit()

    def quit(self):
        self.wakes.stop()
        self.awake.release()
        if self.sup:
            self.sup.stop()
        self.quit_event.set()
        if self.on_quit:
            self.on_quit()
        linkin.clear_running()
