"""The TV's MCP server in HTTP mode (COUCH_MCP_HTTP=1, for Home Assistant's MCP client), against a fake
bridge: the tool set (tv_ names, no screenshot, no uninstall), the pairing key reaching the bridge,
power off refused unless allowed, a slow tool answering "pending", and a foreign Host header refused.
Stdio mode keeps its own tool names.

  .venv/bin/python -m unittest tests/test_mcp_http.py
"""
import asyncio
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "bridge"))

from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import streamablehttp_client  # noqa: E402

KEY = "test-key-mcp-http-0001"
SEEN = []


class FakeBridge(http.server.BaseHTTPRequestHandler):
    delay = 0
    done = []   # paths the fake has answered in full

    def log_message(self, *a):
        pass

    def reply(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n)) if n else None
        SEEN.append((self.command, self.path, body, self.headers.get("Authorization")))
        time.sleep(self.delay)
        FakeBridge.done.append(self.path)
        out = json.dumps({"ok": True}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = reply


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class HttpMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bridge = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeBridge)
        threading.Thread(target=cls.bridge.serve_forever, daemon=True).start()
        cls.log = tempfile.TemporaryFile()
        cls.proc, cls.port = cls.start("1.5", cls.log)
        cls.proc2, cls.port2 = cls.start("12", subprocess.DEVNULL)
        cls.proc3, cls.port3 = cls.start("12", subprocess.DEVNULL, COUCH_MCP_ALLOW_POWER_OFF="1", COUCH_MCP_ALLOW_SETTINGS="1")

    @classmethod
    def start(cls, wait, log, **extra):
        port = free_port()
        env = dict(os.environ, COUCH_MCP_HTTP="1", COUCH_MCP_PORT=str(port), COUCH_MCP_WAIT=wait,
                   BRIDGE_URL="http://127.0.0.1:%d" % cls.bridge.server_address[1], BRIDGE_KEY=KEY,
                   COUCH_CONFIG=os.path.join(HERE, "no-such-config.json"))
        env.pop("COUCH_MCP_ALLOW_POWER_OFF", None)
        env.pop("COUCH_MCP_ALLOW_SETTINGS", None)
        env.update(extra)
        proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "bridge", "mcp_server.py")], env=env,
                                stdout=subprocess.DEVNULL, stderr=log)
        for _ in range(100):
            with socket.socket() as c:
                if c.connect_ex(("127.0.0.1", port)) == 0:
                    return proc, port
            time.sleep(0.1)
        raise RuntimeError("the MCP server did not start")

    @classmethod
    def tearDownClass(cls):
        for p in (cls.proc, cls.proc2, cls.proc3):
            p.terminate()
            p.wait(timeout=10)
        cls.bridge.shutdown()

    def setUp(self):
        SEEN.clear()
        FakeBridge.done.clear()

    def run_tools(self, work, port=None, **client):
        async def go():
            async with streamablehttp_client("http://127.0.0.1:%d/mcp" % (port or self.port), **client) as (r, w, _):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    return await work(s)
        return asyncio.run(asyncio.wait_for(go(), 40))   # a silent stream must fail the test, not hang it

    def test_tool_set(self):
        names = {t.name for t in self.run_tools(lambda s: s.list_tools()).tools}
        self.assertTrue({"tv_play", "tv_list", "tv_key", "tv_now", "tv_ui", "tv_says"} <= names, names)
        self.assertFalse({"tv_uninstall_app", "tv_screenshot", "uninstall_app", "screenshot",
                          "tv_finish_screenshot", "finish_screenshot"} & names)
        self.assertTrue(all(n.startswith("tv_") for n in names), names)

    def test_key_reaches_the_bridge_with_the_key(self):
        r = self.run_tools(lambda s: s.call_tool("tv_key", {"key": "home"}))
        self.assertFalse(r.isError)
        self.assertEqual([x for x in SEEN if x[1] == "/api/key"], [("POST", "/api/key", {"key": "home", "hold": False}, "Bearer " + KEY)])

    def test_power_off_is_refused(self):
        r = self.run_tools(lambda s: s.call_tool("tv_power", {"state": "off"}))
        self.assertIn("switched off", r.content[0].text)
        r = self.run_tools(lambda s: s.call_tool("tv_off_after_episode", {}))
        self.assertIn("switched off", r.content[0].text)
        for k in ("power", "sleep", "POWER", " SLEEP "):
            r = self.run_tools(lambda s: s.call_tool("tv_key", {"key": k}))
            self.assertIn("switched off", r.content[0].text)
        # each TV maker's raw name for off (Android, Samsung, Roku, VIZIO, TiVo): no raw names at all
        for k in ("KEYCODE_POWER", "keycode_sleep", "KEY_POWER", "PowerOff", "power_toggle", "1012"):
            r = self.run_tools(lambda s: s.call_tool("tv_key", {"key": k}))
            self.assertIn("Only the keys named", r.content[0].text)
        r = self.run_tools(lambda s: s.call_tool("tv_power", {"state": "toggle"}))
        self.assertIn("switched off", r.content[0].text)
        self.assertEqual(SEEN, [])

    def test_launch_refuses_links(self):
        for link in ("intent://#Intent;action=android.settings.SETTINGS;end", "https://example.com"):
            r = self.run_tools(lambda s: s.call_tool("tv_launch", {"app": link}))
            self.assertIn("Links can't be opened", r.content[0].text)
        tools = {t.name: t for t in self.run_tools(lambda s: s.list_tools()).tools}
        self.assertNotIn("by link", tools["tv_launch"].description)
        self.assertEqual(SEEN, [])
        for app in ("netflix", "com.netflix.ninja"):
            self.run_tools(lambda s: s.call_tool("tv_launch", {"app": app}))
        self.assertEqual([x[2] for x in SEEN], [{"app": "netflix"}, {"app": "com.netflix.ninja"}])

    def test_allowing_power_off_allows_only_power_off(self):
        for k in ("power", "sleep"):
            self.run_tools(lambda s: s.call_tool("tv_key", {"key": k}), self.port3)
        self.assertEqual([x[2]["key"] for x in SEEN], ["power", "sleep"])
        r = self.run_tools(lambda s: s.call_tool("tv_key", {"key": "KEY_POWER"}), self.port3)
        self.assertIn("Only the keys named", r.content[0].text)
        self.assertEqual(len(SEEN), 2)

    def test_settings_are_refused_unless_allowed(self):
        for app in ("settings", "bluetooth", "network", "com.android.settings", "com.google.android.tvsettings", "com.android.tv.settings", "com.amazon.tv.settings.v2",
                    "com.palm.app.settings", " settings "):
            r = self.run_tools(lambda s: s.call_tool("tv_launch", {"app": app}))
            self.assertIn("settings from here is switched off", r.content[0].text)
        r = self.run_tools(lambda s: s.call_tool("tv_key", {"key": "Settings"}))
        self.assertIn("settings from here is switched off", r.content[0].text)
        self.assertEqual(SEEN, [])
        self.run_tools(lambda s: s.call_tool("tv_launch", {"app": "settings"}), self.port3)
        self.run_tools(lambda s: s.call_tool("tv_key", {"key": "settings"}), self.port3)
        self.assertEqual([x[1] for x in SEEN], ["/api/launch", "/api/key"])

    def test_power_on_works(self):
        self.run_tools(lambda s: s.call_tool("tv_power", {"state": "on"}))
        self.assertEqual(SEEN[0][:3], ("POST", "/api/power", {"state": "on"}))

    def test_slow_tool_answers_pending(self):
        FakeBridge.delay = 4   # the server waits COUCH_MCP_WAIT=1.5 s, then answers pending
        try:
            t0 = time.time()
            r = self.run_tools(lambda s: s.call_tool("tv_now", {}))
            took = time.time() - t0
        finally:
            FakeBridge.delay = 0
        self.assertLess(took, 3.5)
        self.assertTrue(json.loads(r.content[0].text)["pending"])
        time.sleep(3)   # the request carries on in the background and the bridge finishes it
        self.assertIn(("GET", "/api/now"), [x[:2] for x in SEEN])
        self.assertIn("/api/now", FakeBridge.done)

    def test_a_slow_answer_keeps_the_stream_alive(self):
        # Home Assistant's client drops a response stream that is silent for 5 s
        FakeBridge.delay = 8
        try:
            r = self.run_tools(lambda s: s.call_tool("tv_now", {}), self.port2, timeout=5, sse_read_timeout=5)
        finally:
            FakeBridge.delay = 0
        self.assertFalse(r.isError)
        self.assertEqual(json.loads(r.content[0].text), {"ok": True})

    def test_server_name_and_quiet_log(self):
        async def work(s):
            return (await s.initialize()).serverInfo.name
        self.assertEqual(self.run_tools(work), "Couch TV")
        self.run_tools(lambda s: s.list_tools())
        time.sleep(0.5)
        self.log.seek(0)
        self.assertNotIn(b"ClosedResourceError", self.log.read())

    def test_a_client_that_asks_for_the_standalone_stream_is_handled(self):
        req = urllib.request.Request("http://127.0.0.1:%d/mcp" % self.port, headers={"Accept": "text/event-stream"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                self.assertEqual(r.status, 200)   # an idle stream, closed when the client leaves
        except urllib.error.HTTPError as e:
            e.close()
            self.assertEqual(e.code, 405)
        self.assertEqual(len(self.run_tools(lambda s: s.list_tools()).tools) > 5, True)   # and the server still answers

    def test_foreign_host_is_refused(self):
        req = urllib.request.Request("http://127.0.0.1:%d/mcp" % self.port, method="POST", data=b"{}",
                                     headers={"Host": "evil.example", "Content-Type": "application/json",
                                              "Accept": "application/json, text/event-stream"})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        e.exception.close()
        self.assertEqual(e.exception.code, 421)


class StdioMode(unittest.TestCase):
    def test_names_are_unchanged(self):
        import mcp_server
        self.assertFalse(mcp_server.HTTP)
        names = {t.name for t in mcp_server.mcp._tool_manager.list_tools()}
        for n in ("play", "find", "key", "now", "tvs", "screenshot", "uninstall_app", "power", "ui", "list_widgets", "tv_says"):
            self.assertIn(n, names)
        self.assertFalse([n for n in names if n.startswith("tv_") and n != "tv_says"])

    def test_power_off_still_reaches_the_bridge(self):
        import mcp_server
        seen = []
        with patch.object(mcp_server, "call", lambda *a, **k: seen.append(a) or {"ok": True}):
            mcp_server.power("off")
            mcp_server.key("power")
            mcp_server.launch("intent://x#Intent;end")
        self.assertEqual([a[1] for a in seen], ["/api/power", "/api/key", "/api/launch"])


if __name__ == "__main__":
    unittest.main()
