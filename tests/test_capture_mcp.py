"""MCP screenshot normalization and real stdio/HTTP integration with an isolated fake-TV host."""
import asyncio
import base64
import io
import json
import os
import sys
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest.mock import patch

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "bridge"))
import mcp_server
from test_captures import png


class CaptureMCPTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_mcp_registration_returns_image_and_share_metadata(self):
        data = png("blue")
        picture = {"id": "test-capture-id-with-enough-length", "mime": "image/png",
                   "expires_at": 1700000900000, "share_url": "http://192.168.1.20:5400/capture#fake"}
        seen = []

        def fake_call(method, path, payload=None, **kw):
            seen.append((method, path, payload, kw.get("tv")))
            return data if kw.get("raw") else {"ok": True, "capture": picture}

        with patch.object(mcp_server, "call", fake_call):
            content = await mcp_server.mcp.call_tool("screenshot", {"tv": "two", "share": True})
        self.assertEqual(content[0].mimeType, "image/png")
        self.assertEqual(base64.b64decode(content[0].data), data)
        self.assertEqual(json.loads(content[1].text)["capture"], picture)
        self.assertEqual(seen, [
            ("POST", "/api/captures", {"action": "capture", "preview_on_tv": False}, "two"),
            ("GET", f"/api/captures/{picture['id']}/image", None, "two")])

    async def test_transport_error_is_not_an_image_and_finish_is_exact_id(self):
        error = {"ok": False, "error": "connection unavailable", "error_key": "err_adb_not_on"}
        with patch.object(mcp_server, "call", return_value=error):
            for arguments in ({}, {"share": True}):
                content = await mcp_server.mcp.call_tool("screenshot", arguments)
                self.assertEqual(json.loads(content[0].text), error)
                self.assertFalse(any(c.type == "image" for c in content))
        with patch.object(mcp_server, "call", return_value={"ok": True}) as call:
            result = mcp_server.finish_screenshot("test-capture-id-with-enough-length", tv="two")
        self.assertEqual(result, {"ok": True})
        call.assert_called_once_with("POST", "/api/captures/test-capture-id-with-enough-length/finish", {}, tv="two")
        with patch.object(mcp_server, "call") as call:
            self.assertFalse(mcp_server.finish_screenshot("../captures")["ok"])
            call.assert_not_called()

    async def test_bridge_connection_error_cannot_be_wrapped_as_image(self):
        with patch.object(mcp_server.urllib.request, "urlopen", side_effect=urllib.error.URLError("offline")):
            self.assertFalse(mcp_server.screenshot()["ok"])

    async def test_real_stdio_agent_captures_selected_tv_retrieves_scoped_image_and_finishes(self):
        fixture = await asyncio.create_subprocess_exec(
            sys.executable, os.path.join(ROOT, "tests", "capture_standin.py"), cwd=ROOT,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            line = await asyncio.wait_for(fixture.stdout.readline(), 30)
            self.assertTrue(line.startswith(b"PORT "), "controlled capture host did not start")
            base = f"http://127.0.0.1:{int(line.split()[1])}"

            def fetch(path, headers=None):
                req = urllib.request.Request(base + path, headers=headers or {})
                with urllib.request.urlopen(req, timeout=10) as response:
                    return response.read()

            await asyncio.to_thread(fetch, "/__capture_test/state")
            env = dict(os.environ, BRIDGE_URL=base, BRIDGE_KEY="capture-test-owner-key",
                       COUCH_CONFIG=os.path.join(ROOT, ".local", "no-capture-stdio-config.json"))
            for name in ("ASK_ID", "TV_ID", "COUCH_MCP_HTTP"):
                env.pop(name, None)
            params = StdioServerParameters(command=sys.executable,
                                           args=[os.path.join(ROOT, "bridge", "mcp_server.py")],
                                           cwd=ROOT, env=env)
            async with asyncio.timeout(60), stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool("screenshot", {"tv": "bedroom", "share": True})
                    self.assertFalse(result.isError)
                    images = [item for item in result.content if item.type == "image"]
                    self.assertEqual(len(images), 1)
                    self.assertEqual(images[0].mimeType, "image/png")
                    data = base64.b64decode(images[0].data)
                    with Image.open(io.BytesIO(data)) as image:
                        self.assertEqual(image.size, (960, 540))
                        self.assertEqual(image.getpixel((0, 0)), (48, 80, 144))
                    metadata = json.loads(next(item.text for item in result.content if item.type == "text"))
                    self.assertTrue(metadata["ok"])
                    picture = metadata["capture"]
                    fragment = urllib.parse.parse_qs(urllib.parse.urlsplit(picture["share_url"]).fragment)
                    self.assertEqual(fragment["capture"], [picture["id"]])
                    self.assertEqual(fragment["tv"], ["bedroom"])
                    path = f"/api/captures/{picture['id']}/image?tv=bedroom"
                    headers = {"Authorization": f"Capture {fragment['share'][0]}"}
                    received = await asyncio.to_thread(fetch, path, headers)
                    self.assertTrue(received == data, "MCP image differs from scoped retrieval")
                    state = json.loads(await asyncio.to_thread(fetch, "/__capture_test/state"))
                    self.assertEqual(state["calls"], {"lounge": 0, "bedroom": 1})
                    done = await session.call_tool("finish_screenshot", {"tv": "bedroom", "id": picture["id"]})
                    self.assertFalse(done.isError)
                    self.assertEqual(json.loads(done.content[0].text), {"ok": True})
                    with self.assertRaises(urllib.error.HTTPError) as err:
                        await asyncio.to_thread(fetch, path, headers)
                    self.assertEqual(err.exception.code, 404)
                    err.exception.close()
        finally:
            if fixture.returncode is None:
                fixture.terminate()
                await asyncio.wait_for(fixture.wait(), 10)


if __name__ == "__main__":
    unittest.main()
