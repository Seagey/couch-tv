"""Loopback-only real bridge capture host for browser acceptance; never connects to a TV.

Run from the repo: .venv\\Scripts\\python.exe tests\\capture_standin.py
Owner key: capture-test-owner-key. TVs: lounge, bedroom. Prints PORT N when ready.
Fixture-only controls: GET /__capture_test/state; POST /__capture_test/advance {"seconds": 900};
POST /__capture_test/failure {"tv": "bedroom", "enabled": true}.
Image links deliberately point to this isolated loopback fixture, not a real phone/TV address.
"""
import asyncio
import io
import os
import sys
import time

from aiohttp import web
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bridge"))
import captures
import config
import server
from test_captures import Clock

KEY = "capture-test-owner-key"


class FixtureTV:
    screenshot_supported = True
    adb_ok = True
    capture_preview = True

    def __init__(self, name, color):
        self.name, self.color, self.calls = name, color, 0
        self.failure = False

    async def screenshot(self):
        self.calls += 1
        if self.failure:
            raise RuntimeError("controlled screenshot transport failure")
        image = Image.new("RGB", (960, 540), self.color)
        draw = ImageDraw.Draw(image)
        draw.rectangle((30, 30, 930, 130), fill="white")
        draw.text((50, 50), f"{self.name.upper()} CAPTURE {self.calls}", fill="black", font_size=40)
        draw.rectangle((50, 180, 400, 490), fill="yellow")
        draw.ellipse((520, 200, 860, 480), fill="cyan")
        out = io.BytesIO()
        image.save(out, "PNG")
        return out.getvalue()


async def main():
    clock = Clock()
    clock.wall = time.time()
    if os.environ.get("COUCHTV_CAPTURE_WEB"):
        server.LAUNCHER_DIR = os.environ["COUCHTV_CAPTURE_WEB"]
    server.TVS = {"lounge": FixtureTV("Lounge", "#903030"), "bedroom": FixtureTV("Bedroom", "#305090")}
    server.DEFAULT_TV = "lounge"
    config.PAIRING_KEY = KEY
    app = web.Application(middlewares=[server.middleware])
    base = [None]
    manager = captures.Captures(server.TVS, lambda: base[0], monotonic=lambda: clock.now,
                                wall_time=lambda: clock.wall, loop=clock)
    app[server.CAPTURES_KEY] = manager
    app.router.add_get("/api/captures", server.h_captures)
    app.router.add_post("/api/captures", server.h_captures)
    app.router.add_get("/api/captures/{capture_id}", server.h_capture)
    app.router.add_get("/api/captures/{capture_id}/image", server.h_capture)
    app.router.add_post("/api/captures/{capture_id}/finish", server.h_capture)
    app.router.add_get("/api/screenshot", server.h_screenshot)
    app.router.add_get("/api/screen-small", server.agentic.h_screen_small)
    app.router.add_get("/capture", server.h_capture_page)
    app.router.add_get("/tv/{path:.*}", server.static_handler(server.LAUNCHER_DIR, "TV home screen"))

    async def close(_):
        await manager.close()

    app.on_shutdown.append(close)

    async def state(_):
        return web.json_response({"ok": True, "calls": {k: t.calls for k, t in server.TVS.items()},
                                  "now": int(clock.wall * 1000)})

    async def advance(request):
        data = await request.json()
        seconds = data.get("seconds", 0)
        if not isinstance(seconds, (int, float)) or not 0 <= seconds <= 3600:
            raise web.HTTPBadRequest()
        await clock.advance(seconds)
        for slot in manager._slots.values():
            task = slot.background or slot.inflight
            if task:
                await task
        return await state(request)

    async def failure(request):
        data = await request.json()
        tv_id, enabled = data.get("tv"), data.get("enabled")
        if tv_id not in server.TVS or type(enabled) is not bool:
            raise web.HTTPBadRequest()
        server.TVS[tv_id].failure = enabled
        return await state(request)

    app.router.add_get("/__capture_test/state", state)
    app.router.add_post("/__capture_test/advance", advance)
    app.router.add_post("/__capture_test/failure", failure)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    base[0] = f"http://127.0.0.1:{port}"
    print(f"PORT {port}", flush=True)
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
