"""Real capture HTTP handlers and routing, with controlled TVs and no startup/background TV loops."""
import asyncio
import io
import os
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from aiohttp import ClientSession
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bridge"))
import captures
import config
import server
from test_captures import Clock, FakeTV
from tv import TVUnavailable, UnsafeInput

OWNER = "fake-capture-owner-key-for-tests"


class CaptureRoutesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tv, self.other, self.clock = FakeTV(), FakeTV("blue"), Clock()
        for target, name, value in ((server, "TVS", {"one": self.tv, "two": self.other}),
                                    (server, "DEFAULT_TV", "one"),
                                    (config, "PAIRING_KEY", OWNER)):
            p = patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.dict(server._failed_attempts, {}, clear=True)
        p.start()
        self.addCleanup(p.stop)
        app = server.make_app()
        app.on_startup.clear()
        app.on_cleanup.clear()
        self.manager = captures.Captures(server.TVS, lambda: "http://192.168.1.20:5400",
                                        monotonic=lambda: self.clock.now,
                                        wall_time=lambda: self.clock.wall, loop=self.clock)
        app[server.CAPTURES_KEY] = self.manager
        self.client = TestClient(TestServer(app, host="127.0.0.1"))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    @staticmethod
    def owner():
        return {"Authorization": f"Bearer {OWNER}"}

    @staticmethod
    def receiver(picture):
        nonce = parse_qs(urlsplit(picture["share_url"]).fragment)["share"][0]
        return {"Authorization": f"Capture {nonce}"}

    async def take(self, tv="one", replace=None):
        payload = {"action": "capture", "preview_on_tv": False}
        if replace is not None:
            payload["replace"] = replace
        resp = await self.client.post(f"/api/captures?tv={tv}", json=payload, headers=self.owner())
        self.assertEqual(resp.status, 200)
        return (await resp.json())["capture"]

    async def test_real_routes_owner_and_scoped_receiver_fetch_same_png_without_recapture(self):
        picture = await self.take("two")
        for headers in (self.owner(), self.receiver(picture)):
            resp = await self.client.get(f"/api/captures/{picture['id']}/image?tv=two", headers=headers)
            self.assertEqual(resp.status, 200)
            self.assertEqual(await resp.read(), self.other.data)
            self.assertEqual(resp.headers["Content-Type"], "image/png")
            self.assertEqual(resp.headers["Cache-Control"], "no-store")
            self.assertEqual(resp.headers["Referrer-Policy"], "no-referrer")
        resp = await self.client.get(f"/api/captures/{picture['id']}?tv=two", headers=self.receiver(picture))
        meta = (await resp.json())["capture"]
        self.assertNotIn("share_url", meta)
        self.assertNotIn("nonce", meta)
        self.assertEqual((self.tv.calls, self.other.calls), (0, 1))

    async def test_scoped_link_cannot_enumerate_capture_arm_or_control_even_with_owner_key(self):
        picture = await self.take()
        headers = {**self.receiver(picture), "X-API-Key": OWNER}
        for method, path, payload in (
                ("GET", "/api/captures", None),
                ("POST", "/api/captures", {"action": "capture"}),
                ("POST", "/api/captures", {"action": "arm", "countdown": 10}),
                ("POST", "/api/key", {"key": "home"}),
                ("GET", "/api/tvs", None),
                ("GET", "/api/screenshot", None),
                ("GET", "/api/screen-small", None)):
            resp = await self.client.request(method, path, json=payload, headers=headers)
            self.assertEqual(resp.status, 401, path)
        self.assertEqual(self.tv.calls, 1)

    async def test_invalid_capture_never_falls_back_when_bridge_has_no_pairing_key(self):
        picture = await self.take()
        with patch.object(config, "PAIRING_KEY", ""):
            for value in ("Capture wrong", "Capture", "capture wrong"):
                resp = await self.client.get(f"/api/captures/{picture['id']}/image",
                                             headers={"Authorization": value})
                self.assertEqual(resp.status, 401)
            resp = await self.client.get("/api/captures")
            self.assertEqual(resp.status, 200)

    async def test_no_key_null_origin_cannot_capture_arm_or_read_status(self):
        with patch.object(config, "PAIRING_KEY", ""):
            for method, payload in (
                    ("GET", None), ("OPTIONS", None),
                    ("POST", {"action": "capture", "preview_on_tv": False}),
                    ("POST", {"action": "arm", "preview_on_tv": False}),
                    ("POST", {"action": "cancel"})):
                with self.subTest(method=method, payload=payload):
                    resp = await self.client.request(method, "/api/captures", json=payload,
                                                     headers={"Origin": "null"})
                    self.assertEqual(resp.status, 403)
                    self.assertNotIn("Access-Control-Allow-Origin", resp.headers)
            self.assertEqual(self.tv.calls, 0)
            self.assertIsNone(self.manager.status("one")["armed"])

    async def test_no_key_null_origin_cannot_read_or_finish_existing_image(self):
        picture = await self.take()
        headers = {**self.receiver(picture), "Origin": "null"}
        with patch.object(config, "PAIRING_KEY", ""):
            for method, suffix in (("GET", ""), ("GET", "/image"), ("POST", "/finish")):
                with self.subTest(method=method, suffix=suffix):
                    resp = await self.client.request(
                        method, f"/api/captures/{picture['id']}{suffix}",
                        headers=headers, json={} if method == "POST" else None)
                    self.assertEqual(resp.status, 403)
                    self.assertNotIn("Access-Control-Allow-Origin", resp.headers)
            self.assertEqual(self.manager.image("one", picture["id"]), self.tv.data)
            self.assertEqual(self.tv.calls, 1)

    async def test_no_key_null_origin_cannot_use_raw_capture_routes(self):
        with patch.object(config, "PAIRING_KEY", ""):
            for path in ("/api/screenshot", "/api/screen-small"):
                with self.subTest(path=path):
                    resp = await self.client.get(path, headers={"Origin": "null"})
                    self.assertEqual(resp.status, 403)
            self.assertEqual(self.tv.calls, 0)

    async def test_no_key_normal_lan_and_nonbrowser_capture_flows_still_work(self):
        with patch.object(config, "PAIRING_KEY", ""):
            for headers in ({}, {"Origin": str(self.client.make_url("/")).rstrip("/")}):
                with self.subTest(headers=headers):
                    resp = await self.client.post("/api/captures", headers=headers, json={
                        "action": "capture", "preview_on_tv": False})
                    self.assertEqual(resp.status, 200)
                    picture = (await resp.json())["capture"]
                    resp = await self.client.get(f"/api/captures/{picture['id']}/image",
                                                 headers=headers)
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(await resp.read(), self.tv.data)
                    resp = await self.client.post(f"/api/captures/{picture['id']}/finish",
                                                  headers=headers, json={})
                    self.assertEqual(resp.status, 200)
            self.assertEqual(self.tv.calls, 2)

    async def test_configured_key_keeps_null_origin_authenticated_flow(self):
        resp = await self.client.get("/api/captures", headers={"Origin": "null"})
        self.assertEqual(resp.status, 401)
        resp = await self.client.post("/api/captures", headers={**self.owner(), "Origin": "null"},
                                      json={"action": "capture", "preview_on_tv": False})
        self.assertEqual(resp.status, 200)
        picture = (await resp.json())["capture"]
        headers = {**self.receiver(picture), "Origin": "null"}
        resp = await self.client.get(f"/api/captures/{picture['id']}/image", headers=headers)
        self.assertEqual(resp.status, 200)
        self.assertEqual(await resp.read(), self.tv.data)
        resp = await self.client.post(f"/api/captures/{picture['id']}/finish", headers=headers, json={})
        self.assertEqual(resp.status, 200)
        self.assertEqual(self.tv.calls, 1)

    async def test_links_are_scoped_to_exact_id_tv_and_method(self):
        first, other = await self.take(), await self.take("two")
        headers = self.receiver(first)
        for path, want in ((f"/api/captures/{other['id']}/image?tv=two", 401),
                           (f"/api/captures/{first['id']}/image?tv=two", 404)):
            resp = await self.client.get(path, headers=headers)
            self.assertEqual(resp.status, want)
        resp = await self.client.post(f"/api/captures/{first['id']}/image", json={}, headers=headers)
        self.assertEqual(resp.status, 401)
        resp = await self.client.post(f"/api/captures/{first['id']}/finish",
                                      json={}, headers=headers)
        self.assertEqual(resp.status, 200)
        resp = await self.client.get(f"/api/captures/{first['id']}/image", headers=headers)
        self.assertEqual(resp.status, 404)
        self.assertEqual(self.manager.image("two", other["id"]), self.other.data)

    async def test_replacement_and_stale_finish_keep_exact_id_contract(self):
        first = await self.take()
        resp = await self.client.post("/api/captures", json={"action": "capture"}, headers=self.owner())
        self.assertEqual(resp.status, 409)
        self.assertEqual((await resp.json())["error_key"], "err_capture_replace_required")
        second = await self.take(replace=first["id"])
        resp = await self.client.post(f"/api/captures/{first['id']}/finish", json={}, headers=self.owner())
        self.assertEqual(resp.status, 404)
        resp = await self.client.get(f"/api/captures/{second['id']}/image", headers=self.receiver(first))
        self.assertEqual(resp.status, 401)
        self.assertEqual(self.manager.image("one", second["id"]), self.tv.data)

    async def test_owner_auth_body_selection_and_unready_unsupported_transport_errors(self):
        resp = await self.client.get("/api/captures")
        self.assertEqual(resp.status, 401)
        resp = await self.client.post("/api/captures", json={"tv": "two", "action": "capture"},
                                      headers=self.owner())
        self.assertEqual(resp.status, 200)
        self.assertEqual((self.tv.calls, self.other.calls), (0, 1))
        self.tv.screenshot_supported = False
        resp = await self.client.post("/api/captures", json={"action": "capture"}, headers=self.owner())
        self.assertEqual(resp.status, 409)
        self.tv.screenshot_supported, self.tv.adb_ok = True, False
        resp = await self.client.post("/api/captures", json={"action": "capture"}, headers=self.owner())
        self.assertEqual(resp.status, 503)
        self.tv.adb_ok = True
        self.tv.failure = TVUnavailable("connection unavailable", key="err_adb_not_on")
        resp = await self.client.post("/api/captures", json={"action": "capture"}, headers=self.owner())
        self.assertEqual(resp.status, 503)
        self.assertEqual((await resp.json())["error_key"], "err_adb_not_on")

    async def test_arm_cancel_host_timer_and_expiry_do_not_need_a_browser_page(self):
        resp = await self.client.post("/api/captures", headers=self.owner(),
                                      json={"action": "arm", "countdown": 10, "preview_on_tv": False})
        self.assertEqual(resp.status, 200)
        self.assertFalse((await resp.json())["armed"]["preview_on_tv"])
        await self.clock.advance(10)
        slot = self.manager._slots["one"]
        await (slot.background or slot.inflight)
        self.assertEqual(self.tv.calls, 1)
        picture = self.manager.status("one")["capture"]
        await self.clock.advance(900)
        resp = await self.client.get(f"/api/captures/{picture['id']}/image", headers=self.owner())
        self.assertEqual(resp.status, 404)
        await self.client.post("/api/captures", headers=self.owner(),
                               json={"action": "arm", "countdown": 10, "preview_on_tv": False})
        await self.client.post("/api/captures", headers=self.owner(), json={"action": "cancel"})
        await self.clock.advance(10)
        self.assertEqual(self.tv.calls, 1)

    async def test_cancel_between_get_and_capture_post_rejects_arm_without_adapter_calls(self):
        await self.client.post("/api/captures", headers=self.owner(), json={
            "action": "arm", "preview_on_tv": False})
        resp = await self.client.get("/api/captures", headers=self.owner())
        arm_id = (await resp.json())["armed"]["id"]
        await self.client.post("/api/captures", headers=self.owner(), json={"action": "cancel"})
        refreshes = []

        async def refresh(**kw):
            refreshes.append(kw)

        self.tv.refresh_capture_preview = refresh
        resp = await self.client.post("/api/captures", headers=self.owner(), json={
            "action": "capture", "arm_id": arm_id, "preview_on_tv": True})
        self.assertEqual(resp.status, 409)
        self.assertEqual((await resp.json())["error_key"], "err_capture_cancelled")
        self.assertEqual((self.tv.calls, refreshes), (0, []))

    async def test_cancel_rearm_and_immediate_rearm_reject_old_ids_but_manual_flow_still_works(self):
        async def arm():
            response = await self.client.post("/api/captures", headers=self.owner(), json={
                "action": "arm", "preview_on_tv": False})
            self.assertEqual(response.status, 200)
            return (await response.json())["armed"]

        first = await arm()
        await self.client.post("/api/captures", headers=self.owner(), json={"action": "cancel"})
        second = await arm()
        third = await arm()
        self.assertEqual(second["expires_at"], third["expires_at"])
        self.assertEqual(len({first["id"], second["id"], third["id"]}), 3)
        for stale in (first["id"], second["id"]):
            resp = await self.client.post("/api/captures", headers=self.owner(), json={
                "action": "capture", "arm_id": stale})
            self.assertEqual(resp.status, 409)
            self.assertEqual((await resp.json())["error_key"], "err_capture_cancelled")
        self.assertEqual(self.tv.calls, 0)
        resp = await self.client.post("/api/captures", headers=self.owner(), json={
            "action": "capture", "arm_id": third["id"]})
        self.assertEqual(resp.status, 200)
        result = await resp.json()
        self.assertIsNone(result["armed"])
        picture = result["capture"]
        resp = await self.client.post("/api/captures", headers=self.owner(), json={
            "action": "capture", "arm_id": third["id"], "replace": picture["id"]})
        self.assertEqual(resp.status, 409)
        self.assertEqual(self.tv.calls, 1)
        await self.take(replace=picture["id"])
        self.assertEqual(self.tv.calls, 2)

    async def test_arm_id_body_validation_rejects_null_wrong_types_and_unbounded_values(self):
        for invalid in (None, True, 17, [], {}, "", "x" * 129):
            resp = await self.client.post("/api/captures", headers=self.owner(), json={
                "action": "capture", "arm_id": invalid})
            self.assertEqual(resp.status, 400)
            self.assertEqual((await resp.json())["error_key"], "err_capture_cancelled")
        self.assertEqual(self.tv.calls, 0)

    async def test_background_failure_status_stays_usable_with_typed_last_error(self):
        self.tv.failure = TVUnavailable("untrusted diagnostic", key="err_adb_not_on")
        await self.client.post("/api/captures", headers=self.owner(),
                               json={"action": "arm", "countdown": 10, "preview_on_tv": False})
        await self.clock.advance(10)
        slot = self.manager._slots["one"]
        await (slot.background or slot.inflight)
        resp = await self.client.get("/api/captures", headers=self.owner())
        self.assertEqual(resp.status, 200)
        result = await resp.json()
        self.assertTrue(result["ok"])
        self.assertTrue(result["capabilities"]["ready"])
        self.assertIsNone(result["capture"])
        self.assertIsNone(result["armed"])
        self.assertEqual(result["last_error_key"], "err_adb_not_on")
        self.assertIsInstance(result["last_error"], str)
        self.assertNotIn("untrusted", result["last_error"])

    async def test_reopened_owner_status_exposes_retained_image_and_allows_cancel_retry(self):
        picture = await self.take()
        data = self.tv.data
        self.tv.data = b"incomplete png"
        resp = await self.client.post("/api/captures", headers=self.owner(), json={
            "action": "arm", "countdown": 10, "replace": picture["id"], "preview_on_tv": False})
        self.assertEqual(resp.status, 200)
        await self.clock.advance(10)
        slot = self.manager._slots["one"]
        await (slot.background or slot.inflight)

        resp = await self.client.get("/api/captures")
        self.assertEqual(resp.status, 401)
        async with ClientSession() as reopened:
            async with reopened.get(self.client.make_url("/api/captures"), headers=self.owner()) as resp:
                self.assertEqual(resp.status, 200)
                status = await resp.json()
            self.assertTrue(status["ok"])
            self.assertTrue(status["capabilities"]["ready"])
            self.assertIsNone(status["armed"])
            self.assertEqual(status["last_error_key"], "err_capture_invalid_png")
            self.assertIsInstance(status["last_error"], str)
            self.assertEqual(status["capture"]["id"], picture["id"])
            self.assertEqual(status["capture"]["expires_at"], picture["expires_at"])
            self.assertTrue(status["capture"]["share_url"] == picture["share_url"], "The retained link changed")
            async with reopened.get(self.client.make_url(f"/api/captures/{picture['id']}/image"),
                                    headers=self.receiver(picture)) as resp:
                self.assertEqual(resp.status, 200)
                self.assertTrue(await resp.read() == data, "The retained image changed")

            async with reopened.post(self.client.make_url("/api/captures"), headers=self.owner(),
                                     json={"action": "capture"}) as resp:
                self.assertEqual(resp.status, 409)
                self.assertEqual((await resp.json())["error_key"], "err_capture_replace_required")
            async with reopened.post(self.client.make_url("/api/captures"), headers=self.owner(),
                                     json={"action": "cancel"}) as resp:
                self.assertEqual(resp.status, 200)
                cancelled = await resp.json()
            self.assertIsNone(cancelled["last_error"])
            self.assertIsNone(cancelled["last_error_key"])
            self.assertEqual(cancelled["capture"]["id"], picture["id"])
            self.tv.data = data
            async with reopened.post(self.client.make_url("/api/captures"), headers=self.owner(),
                                     json={"action": "capture", "replace": picture["id"]}) as resp:
                self.assertEqual(resp.status, 200)
                recovered = await resp.json()
            self.assertNotEqual(recovered["capture"]["id"], picture["id"])
            self.assertIsNone(recovered["last_error"])
            self.assertIsNone(recovered["last_error_key"])

    async def test_android_native_viewer_discovery_and_countdown_use_real_adapter_hook(self):
        from test_capture_preview import StubTV
        adapter = StubTV()
        server.TVS["one"] = adapter
        resp = await self.client.get("/api/captures", headers=self.owner())
        self.assertTrue((await resp.json())["capabilities"]["preview"])
        self.assertEqual(adapter.starts(), [])
        resp = await self.client.post("/api/captures", headers=self.owner(), json={
            "action": "arm", "countdown": 10, "preview_on_tv": True})
        self.assertEqual(resp.status, 200)
        await self.clock.advance(10)
        slot = self.manager._slots["one"]
        await (slot.background or slot.inflight)
        self.assertEqual(len(adapter.starts()), 1)
        capture_id = adapter.starts()[0][-1]
        self.assertEqual(self.manager.image("one", capture_id), adapter.data)
        adapter.adb_connect.assert_not_called()

    async def test_raw_and_compact_defaults_still_use_selected_adapter(self):
        resp = await self.client.get("/api/screenshot?tv=two", headers=self.owner())
        self.assertEqual(await resp.read(), self.other.data)
        resp = await self.client.get("/api/screen-small?tv=two", headers=self.owner())
        self.assertEqual(resp.status, 200)
        self.assertTrue(resp.headers["Content-Type"].startswith("image/jpeg"))
        with Image.open(io.BytesIO(await resp.read())) as img:
            self.assertEqual(img.size, (12, 8))
        self.assertEqual((self.tv.calls, self.other.calls), (0, 2))
        self.assertIsNone(self.manager.status("two")["capture"])

    async def test_mcp_default_and_shared_workflow_use_real_http_routes_and_typed_failures(self):
        import mcp_server
        from mcp.server.fastmcp import Image as MCPImage
        with patch.object(mcp_server, "BRIDGE", str(self.client.make_url("/")).rstrip("/")), \
                patch.object(mcp_server, "KEY", OWNER), patch.object(mcp_server, "TV_ID", None), \
                patch.object(mcp_server, "ASK_ID", None):
            image = await asyncio.to_thread(mcp_server.screenshot, tv="two")
            self.assertIsInstance(image, MCPImage)
            self.assertEqual(image._format, "jpeg")
            self.assertIsNone(self.manager.status("two")["capture"])
            result = await asyncio.to_thread(mcp_server.screenshot, tv="two", share=True)
            self.assertIsInstance(result[0], MCPImage)
            picture = result[1]["capture"]
            self.assertEqual(result[0].data, self.other.data)
            self.assertTrue(picture["share_url"].startswith("http://192.168.1.20:5400/capture#"))
            conflict = await asyncio.to_thread(mcp_server.screenshot, tv="two", share=True)
            self.assertEqual(conflict["error_key"], "err_capture_replace_required")
            self.assertEqual((self.tv.calls, self.other.calls), (0, 2))
            done = await asyncio.to_thread(mcp_server.finish_screenshot, picture["id"], tv="two")
            self.assertEqual(done, {"ok": True})
            self.other.failure = TVUnavailable("connection unavailable", key="err_adb_not_on")
            error = await asyncio.to_thread(mcp_server.screenshot, tv="two")
            self.assertFalse(error["ok"])
            self.assertEqual(error["error_key"], "err_adb_not_on")

    async def test_capture_page_and_shared_assets_are_real_same_origin_files(self):
        # Parent supplies these shared assets; this tests the real host, not a duplicate page.
        for path, kind in (("/capture", "text/html"), ("/tv/capture.js", "javascript"),
                           ("/tv/capture.css", "text/css"), ("/tv/qr.js", "javascript")):
            resp = await self.client.get(path)
            self.assertEqual(resp.status, 200, path)
            self.assertIn(kind, resp.headers["Content-Type"])
            self.assertTrue(await resp.read())
        self.assertEqual(self.tv.calls, 0)

    async def test_home_apps_and_saved_order_accept_only_capture_tile_without_launching(self):
        files = {}

        def read(path, default=None):
            return files.get(path, default)

        def write(path, data):
            files[path] = data

        with patch.object(server.store, "_read", read), patch.object(server.store, "_write", write):
            resp = await self.client.post("/api/home-apps", headers=self.owner(), json={
                "apps": [{"package": "com.test.app", "name": "App"},
                         {"package": "capture:screenshot", "name": "Screenshot"}], "line": 1})
            self.assertEqual(resp.status, 200)
            resp = await self.client.post("/api/app-order", headers=self.owner(), json={
                "order": ["capture:screenshot", "com.test.app"], "line": 1})
            self.assertEqual(resp.status, 200)
            items = (await resp.json())["apps"]
            self.assertEqual((items[0]["package"], items[0]["kind"]), ("capture:screenshot", "capture"))
            resp = await self.client.post("/api/app-order", headers=self.owner(), json={
                "order": ["capture:unknown"], "line": 1})
            self.assertEqual(resp.status, 400)
        self.assertEqual(self.tv.calls, 0)


class CaptureBaseAndTileTests(unittest.TestCase):
    def test_phone_link_uses_trusted_lan_configuration_not_loopback(self):
        for host in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
            with patch.dict(config.BRIDGE, {"host": host, "fallback_hosts": []}), \
                    patch.object(server, "lan_ipv4", return_value="192.168.1.20"):
                self.assertEqual(server.capture_base(), f"http://192.168.1.20:{server.PORT}")
        with patch.dict(config.BRIDGE, {"host": "0.0.0.0", "fallback_hosts": []}), \
                patch.object(server, "lan_ipv4", return_value="127.0.0.1"):
            self.assertIsNone(server.capture_base())

    def test_capture_tile_is_available_only_for_capable_adapter_and_not_in_default_dock(self):
        known = {"apps": [{"package": "com.test.app", "name": "App"}]}
        for supported in (True, False):
            fake = type("TileTV", (), {"screenshot_supported": supported})()
            with patch.object(server, "TVS", {"tile": fake}), \
                    patch.object(server.store, "_read", side_effect=[known, None]):
                items, line, saved = server.with_tv("tile", server.effective_order)
            self.assertEqual(line, 1)
            self.assertFalse(saved)
            self.assertEqual(any(a["package"] == "capture:screenshot" for a in items), supported)
            if supported:
                self.assertEqual(items[-1]["kind"], "capture")

    def test_capture_pseudo_package_is_never_an_android_app(self):
        with self.assertRaises((ValueError, UnsafeInput)):
            server.check_package("capture:screenshot")
        self.assertEqual(server._clean_apps([{"package": "capture:other"}]), [])


if __name__ == "__main__":
    unittest.main()
