"""The bridge's people list (POST /api/people) keeps what only this computer knows about each person: their id
(watch history and "who is watching" are kept under it), kid and guest marks and app_profiles. A TV that took its
account's people sends them with the account's ids, so a person is matched by id, else by name. No TV, no network."""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase, unittest_run_loop

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "bridge"))
import config  # noqa: E402
import server  # noqa: E402
import store  # noqa: E402

OLD = [
    {"id": "sam", "name": "Sam", "app_profiles": ["Sam", "Sammy"]},
    {"id": "lee", "name": "Lee", "app_profiles": ["Lee"], "guest": True},
    {"id": "kit", "name": "Kit", "kid": True},
]


class KeepMarksTests(unittest.TestCase):
    def test_account_people_keep_the_ids_and_profiles_here(self):
        new = [{"id": "a1b2c3", "name": "sam", "colour": "#ff0000"}, {"id": "d4e5f6", "name": " LEE "}]
        out = server.keep_people_marks(new, OLD)
        self.assertEqual(out[0], {"id": "sam", "name": "sam", "colour": "#ff0000", "app_profiles": ["Sam", "Sammy"]})
        self.assertEqual(out[1]["id"], "lee")
        self.assertEqual(out[1]["app_profiles"], ["Lee"])
        self.assertTrue(out[1]["guest"])

    def test_by_id_keeps_profiles_too(self):
        out = server.keep_people_marks([{"id": "kit", "name": "Kit B"}, {"id": "sam", "name": "Samuel"}], OLD)
        self.assertEqual(out[0], {"id": "kit", "name": "Kit B", "kid": True})
        self.assertEqual(out[1]["app_profiles"], ["Sam", "Sammy"])

    def test_a_key_the_list_carries_wins(self):
        out = server.keep_people_marks([{"id": "sam", "name": "Sam", "app_profiles": []}], OLD)
        self.assertEqual(out[0]["app_profiles"], [])
        self.assertNotIn("app_profiles", config.clean_people(out)[0])

    def test_name_never_takes_a_person_named_by_id(self):
        # sam is sent by id, and someone else also called Sam: the second stays its own person
        out = server.keep_people_marks([{"id": "sam", "name": "Sam"}, {"id": "zz", "name": "Sam"}], OLD)
        self.assertEqual([p["id"] for p in out], ["sam", "zz"])
        self.assertNotIn("app_profiles", out[1])

    def test_one_old_person_is_matched_once(self):
        out = server.keep_people_marks([{"id": "x1", "name": "Sam"}, {"id": "x2", "name": "sam"}], OLD)
        self.assertEqual([p["id"] for p in out], ["sam", "x2"])

    def test_new_people_and_odd_items_pass_through(self):
        out = server.keep_people_marks([{"id": "max", "name": "Max"}, "Pat"], OLD)
        self.assertEqual(out, [{"id": "max", "name": "Max"}, "Pat"])


class PeopleRouteTests(AioHTTPTestCase):
    async def get_application(self):
        app = web.Application(middlewares=[server.middleware])
        app.router.add_route("POST", "/api/people", server.h_people_set)
        return app

    async def asyncSetUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old_people, self.old_ids = list(config.PEOPLE), list(config.PEOPLE_IDS)
        config.PEOPLE[:] = config.clean_people(OLD)
        config.PEOPLE_IDS[:] = [p["id"] for p in config.PEOPLE]
        self.who = {}
        self.more = [
            patch.object(config, "DATA", self.tmp),
            patch.object(config, "PEOPLE_FILE", os.path.join(self.tmp, "people.json")),
            patch.object(config, "PAIRING_KEY", ""),
            patch.object(config, "APP_PROFILE_FALLBACK", ["Lee", "Grant"]),
            patch.object(store, "current_who", lambda tv_id=None: self.who.get(tv_id)),
            patch.object(store, "save_who", lambda w, tv_id=None: self.who.__setitem__(tv_id, w)),
            patch.object(server, "push_now", lambda: None),
        ]
        for p in self.more:
            p.start()
        await super().asyncSetUp()

    async def asyncTearDown(self):
        await super().asyncTearDown()
        for p in self.more:
            p.stop()
        config.PEOPLE[:] = self.old_people
        config.PEOPLE_IDS[:] = self.old_ids

    @unittest_run_loop
    async def test_account_pack_keeps_profiles_history_ids_and_fallback(self):
        self.who[None] = "sam"
        body = {"people": [{"id": "0b6f-acct-1", "name": "Sam"}, {"id": "0b6f-acct-2", "name": "Lee"}, {"id": "0b6f-acct-3", "name": "Grace"}]}
        r = await self.client.post("/api/people", data=json.dumps(body), headers={"Content-Type": "application/json"})
        self.assertEqual(r.status, 200)
        got = (await r.json())["people"]
        self.assertEqual([p["id"] for p in got], ["sam", "lee", "0b6f-acct-3"])
        self.assertEqual(got[0]["app_profiles"], ["Sam", "Sammy"])
        self.assertEqual(got[1]["app_profiles"], ["Lee"])
        self.assertTrue(got[1]["guest"])
        self.assertEqual(self.who[None], "sam")   # the person on the couch is still there
        self.assertEqual(config.APP_PROFILE_FALLBACK, ["Lee", "Grant"])
        with open(os.path.join(self.tmp, "people.json")) as f:
            self.assertEqual(json.load(f)["people"][0]["app_profiles"], ["Sam", "Sammy"])
        self.assertEqual(server.profile_order("sam", own_only=True), ["Sam", "Sammy", "Lee", "Grant"])


if __name__ == "__main__":
    unittest.main()
