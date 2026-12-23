"""The bridge reads the whole answer (bridge/netread.py), also when it comes in more than one piece, as a
real calendar, news feed, Home Assistant or Hue bridge sends it: a small server here on this computer
sends the first part, waits a moment, then sends the rest."""
import asyncio
import json
import os
import socket
import sys
import tempfile
import unittest

from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bridge"))
import agenda  # noqa: E402
import custom_cards  # noqa: E402
import direct  # noqa: E402
import netread  # noqa: E402
import smarthome  # noqa: E402
import webdata  # noqa: E402

EVENT = "BEGIN:VEVENT\r\nSUMMARY:%s\r\nDTSTART:20261118T053000Z\r\nEND:VEVENT\r\n"
ICS = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + EVENT % "Swim" + EVENT % "Dentist" + "END:VCALENDAR\r\n"
RSS = "<rss><channel><item><title>One</title></item><item><title>Two</title></item></channel></rss>"
STATES = [{"entity_id": "light.lamp_%d" % i, "state": "on", "attributes": {"friendly_name": "Lamp %d" % i}} for i in range(40)]
LIGHTS = {str(i): {"name": "Lamp %d" % i, "state": {"on": True, "reachable": True}} for i in range(1, 21)}
TOKENS = {"access_token": "a" * 40, "expires_in": 1800, "token_type": "Bearer"}
ANSWERS = {"/cal.ics": ICS, "/news.xml": RSS, "/cards.json": json.dumps({"cards": [{"title": "Bins"}, {"title": "Solar"}]}),
           "/api/": json.dumps({"message": "API running."}), "/api/states": json.dumps(STATES),
           "/lights": json.dumps(LIGHTS), "/auth/token": json.dumps(TOKENS)}


async def in_two_pieces(request):
    body = ANSWERS[request.path].encode()
    r = web.StreamResponse()
    r.content_length = len(body)
    await r.prepare(request)
    await r.write(body[:len(body) // 2])
    await asyncio.sleep(0.1)
    await r.write(body[len(body) // 2:])
    return r


class WholeAnswerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", in_two_pieces)
        self.server = TestServer(app)
        await self.server.start_server()
        self.base = str(self.server.make_url("/")).rstrip("/")
        self.dir = tempfile.TemporaryDirectory()

    async def asyncTearDown(self):
        await self.server.close()
        self.dir.cleanup()

    async def test_calendar(self):
        import aiohttp
        base = self.base

        async with aiohttp.ClientSession() as real:
            class Here:   # the calendar's https address, answered by the server on this computer
                def get(self, url, **kw):
                    return real.get(base + "/cal.ics", **kw)

            def public(host, port, proto=0):
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
            self.assertEqual(await agenda.fetch("https://cal.example.com/x.ics", Here(), public), ICS)

    async def test_news_feed(self):
        self.assertEqual(await webdata._fetch(self.base + "/news.xml"), RSS)

    async def test_custom_cards_link(self):
        got = await custom_cards._read(("url", self.base + "/cards.json"))
        self.assertEqual([c["title"] for c in got["cards"]], ["Bins", "Solar"])

    async def test_home_assistant_list(self):
        got = await smarthome.Home(self.dir.name).list_for({"base": self.base, "token": "t" * 40})
        self.assertEqual((got["ok"], len(got.get("entities") or [])), (True, len(STATES)))

    async def test_home_assistant_sign_in(self):
        got = await smarthome.Home(self.dir.name)._form(self.base + "/auth/token", {"grant_type": "refresh_token"})
        self.assertEqual(got, (200, TOKENS))

    async def test_hue_lights(self):
        self.assertEqual(await direct.Direct(self.dir.name)._http("GET", self.base + "/lights"), LIGHTS)

    async def test_the_limit_still_holds(self):
        import aiohttp
        async with aiohttp.ClientSession() as s:
            async with s.get(self.base + "/news.xml") as r:
                self.assertEqual(await netread.up_to(r.content, 60), RSS.encode()[:60])


if __name__ == "__main__":
    unittest.main()
