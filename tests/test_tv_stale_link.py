"""Pretend TV (bridge/tv.py): an old remote link that comes back cannot break keys, and a link closed under a key
reconnects and presses it again. No TV, no network. Run: python3 tests/test_tv_stale_link.py"""
import asyncio, logging, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bridge"))
import tv as T
from androidtvremote2 import ConnectionClosed

made = []

class Fake:
    def __init__(self, *a, **kw):
        self.ip = a[-1]; self.cb = {"avail": [], "on": []}; self.closed = False; self.sent = []
        self.is_on = True; made.append(self)
    def add_is_on_updated_callback(self, f): self.cb["on"].append(f)
    def add_current_app_updated_callback(self, f): pass
    def add_volume_info_updated_callback(self, f): pass
    def add_is_available_updated_callback(self, f): self.cb["avail"].append(f)
    async def async_connect(self): self.closed = False
    def keep_reconnecting(self, *a): pass
    def disconnect(self): self.closed = True
    def send_key_command(self, code, d="SHORT"):
        if self.closed: raise ConnectionClosed("Called send_key_command after disconnect")
        self.sent.append(code)
    def come_back(self):
        self.closed = False
        for f in self.cb["avail"]: f(True)
    def lose(self):
        self.closed = True
        for f in self.cb["avail"]: f(False)

T.AndroidTVRemote = Fake; T.ConnectionClosed = ConnectionClosed

async def main():
    t = T.TV.__new__(T.TV)
    t.log = logging.getLogger("t"); t.paired = True; t.adb_only = False; t.remote = None; t.connected = False
    t.ip = "a"; t.fallback_ip = "a"; t._task = None; t.adb_ok = False; t.name = "Lounge"
    t.keyboard = {}; t.phone_keyboard = True; t._changed = lambda *a: None
    async def noadb(): return False
    t.adb_connect = noadb
    t._ime = None
    ok = 0
    # 1. connect A, then B replaces it. A comes back later: it must not break keys on B.
    await t._connect_once("a"); a = t.remote
    await t._connect_once("b"); b = t.remote
    assert a.closed, "old link closed on replace"
    a.come_back()
    assert t.remote is b and a.closed, "old link that came back is closed while the current one works"
    await t.key("HOME"); assert b.sent == ["HOME"]; ok += 1
    # 2. current link drops, a reconnect fails, the old link comes back: it is used.
    b.lose(); assert not t.connected
    a.come_back(); assert t.remote is a and t.connected
    await t.key("BACK"); assert a.sent == ["BACK"]; ok += 1
    # 3. link closed under us while state still says connected: key reconnects and works.
    t.remote.closed = True; t.connected = True
    await t.key("DPAD_UP"); assert t.remote.sent[-1] == "DPAD_UP" and t.connected; ok += 1
    print("ok", ok, "of 3")

asyncio.run(main())
