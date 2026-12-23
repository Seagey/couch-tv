"""Keep watching shows, opens and records the episode the app says it is up to.

The case reported on 12 Nov 2026: couch-tv's history had Ozark at season 1 episode 10 (a Keep
watching card had opened that episode, and so recorded it, on 10 and 11 Nov), while Netflix's own
Watch Next row, engaged later that evening, said season 2 episode 3. Keep watching kept showing, and
opening, season 1 episode 10."""
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

os.environ["COUCH_DATA"] = tempfile.mkdtemp(prefix="couchtv-kw-episode-")
sys.path.insert(0, str(Path(__file__).parents[1] / "bridge"))
import store  # noqa: E402
import server  # noqa: E402

NETFLIX = {"id": "netflix", "name": "Netflix", "package": "com.netflix.ninja"}
NOW = datetime.now(timezone.utc)
PLAYED = NOW - timedelta(hours=21)        # "11 Nov 18:19": the stale line couch-tv wrote
ENGAGED = PLAYED + timedelta(hours=1)     # "11 Nov 19:21": Netflix's row, later


def ms(dt):
    return int(dt.timestamp() * 1000)


def request(data):
    req = MagicMock()
    req.headers = {}
    return req, patch.object(server, "body", new=AsyncMock(return_value=data))


class KeepWatchingEpisode(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        import config
        self._people = (config.PEOPLE, config.PEOPLE_IDS)
        config.PEOPLE = [{"id": "person1", "name": "Person 1"}, {"id": "person2", "name": "Person 2"}]
        config.PEOPLE_IDS = ["person1", "person2"]
        for f in os.listdir(store.DATA):
            if f.endswith(".jsonl") or f.startswith(("watch-next", "who")):
                os.remove(os.path.join(store.DATA, f))
        store._cache.clear()
        self.tv = next(iter(server.TVS))
        server._current.set(self.tv)
        server.seen_playing.pop("_wn_rows", None)
        server.seen_playing["_untitled"] = None
        server.playing["item"] = None

    def tearDown(self):
        import config
        config.PEOPLE, config.PEOPLE_IDS = self._people

    def ozark_line(self, when=PLAYED, season=1, episode=10):
        store.add_history({"title": "Ozark", "year": 2017, "type": "tv", "service": "netflix",
                           "who": "person1", "tv": self.tv, "season": season, "episode": episode,
                           "episode_title": None, "when": when.isoformat(timespec="seconds"),
                           "method": "deeplink"})

    async def send_rows(self, rows):
        """What the TV home sends (POST /api/watch-next): engaged in milliseconds."""
        req, b = request({"rows": rows})
        with b, patch.object(server.tv, "adb_ready", new=AsyncMock(return_value=False)):
            await server.h_watch_next(req)

    async def netflix_rows(self, engaged=ENGAGED):
        # the live TV's two Netflix rows for Ozark: the one with the episode, and an older one with none
        await self.send_rows([
            {"package": "com.netflix.ninja", "title": "Ozark", "season": "2", "episode": "3",
             "engaged": ms(engaged), "id": "5546446"},
            {"package": "com.netflix.ninja", "title": "Ozark", "season": None, "episode": None,
             "engaged": ms(PLAYED - timedelta(hours=7))},
        ])

    def card(self):
        cards = [c for c in server.continue_items("person1") if c["title"] == "Ozark"]
        self.assertEqual(len(cards), 1, cards)   # still one card per show
        return cards[0]

    async def test_newer_watch_next_row_wins_on_the_card(self):
        self.ozark_line()
        await self.netflix_rows()
        c = self.card()
        self.assertEqual((c["season"], c["episode"]), (2, 3))
        self.assertEqual(datetime.fromisoformat(c["last_played"]).timestamp(), int(ENGAGED.timestamp()))

    async def test_the_card_opens_and_records_the_newer_episode(self):
        self.ozark_line()
        await self.netflix_rows()
        cid = self.card()["id"]
        best = {"title": "Ozark", "year": 2017, "type": "tv", "poster": None, "backdrop": None}

        async def fake_play(title, season, episode, service, who, resume=False):
            # what play() does once the app is open: finish_play() writes the history line
            return server.finish_play(best, server.apps.BY_ID[service], "deeplink", "", season, episode, who)

        req, b = request({"id": cid, "who": "person1"})
        with b, patch.object(server, "play", new=AsyncMock(side_effect=fake_play)) as play, \
                patch.object(server, "push_now"):
            await server.h_continue_open(req)
        self.assertEqual(play.await_args.args[:4], ("Ozark", 2, 3, "netflix"))
        newest = store.history()[0]
        self.assertEqual((newest["title"], newest["season"], newest["episode"]), ("Ozark", 2, 3))
        c = self.card()   # and the card stays on it, from our own line now
        self.assertEqual((c["season"], c["episode"]), (2, 3))

    async def test_an_older_watch_next_row_does_not_win(self):
        self.ozark_line()
        await self.netflix_rows(engaged=PLAYED - timedelta(minutes=5))
        c = self.card()
        self.assertEqual((c["season"], c["episode"]), (1, 10))

    async def test_no_watch_next_row_changes_nothing(self):
        self.ozark_line()
        c = self.card()
        self.assertEqual((c["season"], c["episode"], c["last_played"]),
                         (1, 10, PLAYED.isoformat(timespec="seconds")))
        with patch.object(server, "play", new=AsyncMock(return_value={"title": "Ozark"})) as play:
            req, b = request({"id": c["id"], "who": "person1"})
            with b:
                await server.h_continue_open(req)
        self.assertEqual(play.await_args.args[:3], ("Ozark", 1, 10))

    async def test_rows_from_another_app_or_show_or_with_no_episode_change_nothing(self):
        self.ozark_line()
        await self.send_rows([
            {"package": "com.amazon.amazonvideo.livingroom", "title": "Ozark", "season": "3",
             "episode": "1", "engaged": ms(ENGAGED)},
            {"package": "com.netflix.ninja", "title": "Ozark: Behind the Scenes", "season": "1",
             "episode": "2", "engaged": ms(ENGAGED)},
            {"package": "com.netflix.ninja", "title": "Ozark", "season": None, "episode": None,
             "engaged": ms(ENGAGED)},
        ])
        c = self.card()
        self.assertEqual((c["season"], c["episode"]), (1, 10))

    async def test_an_opened_play_that_resumes_another_episode_is_logged(self):
        """A Netflix play couch-tv opened is logged as the episode it asked for. If Netflix's row for
        that show then says another episode, that episode is logged too, so history is right."""
        since = time.time() - 300
        server.playing["item"] = {"title": "Ozark", "season": 1, "episode": 10, "package": "com.netflix.ninja",
                                  "who": None, "ts": since - 5}
        with patch.object(server, "cur_who", return_value=None):
            server.untitled_step("com.netflix.ninja", NETFLIX, True, None)
        u = server.seen_playing["_untitled"]
        self.assertEqual(u["named_by"], "opened")
        self.assertFalse(u["done"])
        await self.send_rows([{"package": "com.netflix.ninja", "title": "Ozark", "season": "2", "episode": "3",
                               "engaged": int(time.time() * 1000)}])
        u.update(since=since, qualified=True)   # past the minute only now: the resolve below is the one
        server.seen_playing["_untitled"] = u
        with patch.object(server, "log_seen", new=AsyncMock()) as seen, \
                patch.object(server.tv, "adb_ready", new=AsyncMock(return_value=False)):
            await server.untitled_resolve()
        seen.assert_awaited_once()
        self.assertEqual(seen.await_args.args[0], "Ozark")
        self.assertEqual((seen.await_args.args[3]["season"], seen.await_args.args[3]["episode"]), (2, 3))
        self.assertEqual(seen.await_args.kwargs["method"], "watch-next")
        self.assertTrue(server.seen_playing["_untitled"]["done"])

    async def test_an_opened_play_on_the_same_episode_is_not_logged_twice(self):
        since = time.time() - 300
        server.playing["item"] = {"title": "Ozark", "season": 2, "episode": 3, "package": "com.netflix.ninja",
                                  "who": None, "ts": since - 5}
        with patch.object(server, "cur_who", return_value=None):
            server.untitled_step("com.netflix.ninja", NETFLIX, True, None)
        u = server.seen_playing["_untitled"]
        await self.send_rows([
            {"package": "com.netflix.ninja", "title": "Ozark", "season": "2", "episode": "3",
             "engaged": int(time.time() * 1000)},
            # another show's row in the same app is not this play
            {"package": "com.netflix.ninja", "title": "Dark", "season": "1", "episode": "1",
             "engaged": int(time.time() * 1000) + 1000},
        ])
        u.update(since=since, qualified=True)
        server.seen_playing["_untitled"] = u
        with patch.object(server, "log_seen", new=AsyncMock()) as seen, \
                patch.object(server.tv, "adb_ready", new=AsyncMock(return_value=False)):
            await server.untitled_resolve()
        seen.assert_not_called()
        self.assertTrue(server.seen_playing["_untitled"]["done"])

    async def test_jellyfin_and_rtp_play_are_read(self):
        """#404: an app missing from apps.py has no id, so the media watch never read it."""
        import apps
        for pkg in ("org.jellyfin.androidtv", "pt.rtp.play"):
            self.assertNotIn(apps.describe_package(pkg)["id"], server.NOT_VIEWING)

    async def test_an_untitled_jellyfin_play_is_named_from_its_watch_next_row(self):
        import apps
        jellyfin = apps.describe_package("org.jellyfin.androidtv")
        since = time.time() - 300
        with patch.object(server, "cur_who", return_value=None):
            server.untitled_step("org.jellyfin.androidtv", jellyfin, True, None)
        await self.send_rows([{"package": "org.jellyfin.androidtv", "title": "Blue Bloods", "season": "6",
                               "episode": "7", "engaged": int(time.time() * 1000)}])
        u = server.seen_playing["_untitled"]
        u.update(since=since, qualified=True)
        with patch.object(server, "log_seen", new=AsyncMock()) as seen, \
                patch.object(server.tv, "adb_ready", new=AsyncMock(return_value=False)):
            await server.untitled_resolve()
        seen.assert_awaited_once()
        self.assertEqual(seen.await_args.args[0], "Blue Bloods")
        # Jellyfin's row is up next (S6 E7), not the episode just watched: no episode rather than a wrong one
        self.assertEqual(seen.await_args.args[3], {"season": None, "episode": None, "episode_title": None})
        self.assertEqual(seen.await_args.kwargs["method"], "watch-next")

    async def test_an_opened_jellyfin_play_is_not_logged_again_from_its_up_next_row(self):
        """A Keep watching card opened S6 E20 and logged it. Played to the end, Jellyfin's row moves on
        to S6 E21, which was not watched."""
        import apps
        jellyfin = apps.describe_package("org.jellyfin.androidtv")
        since = time.time() - 300
        server.playing["item"] = {"title": "Blue Bloods", "season": 6, "episode": 20,
                                  "package": "org.jellyfin.androidtv", "who": None, "ts": since - 5}
        with patch.object(server, "cur_who", return_value=None):
            server.untitled_step("org.jellyfin.androidtv", jellyfin, True, None)
        u = server.seen_playing["_untitled"]
        await self.send_rows([{"package": "org.jellyfin.androidtv", "title": "Blue Bloods", "season": "6",
                               "episode": "21", "engaged": int(time.time() * 1000)}])
        u.update(since=since, qualified=True)
        server.seen_playing["_untitled"] = u
        with patch.object(server, "log_seen", new=AsyncMock()) as seen, \
                patch.object(server.tv, "adb_ready", new=AsyncMock(return_value=False)):
            await server.untitled_resolve()
        seen.assert_not_called()
        self.assertTrue(server.seen_playing["_untitled"]["done"])

    async def test_an_untitled_play_in_an_app_whose_row_is_not_up_next_keeps_the_episode(self):
        rtp = server.apps.describe_package("pt.rtp.play")
        since = time.time() - 300
        with patch.object(server, "cur_who", return_value=None):
            server.untitled_step("pt.rtp.play", rtp, True, None)
        await self.send_rows([{"package": "pt.rtp.play", "title": "Cuidado com a Língua!", "season": "3",
                               "episode": "4", "episode_title": "Ep. 4", "engaged": int(time.time() * 1000)}])
        u = server.seen_playing["_untitled"]
        u.update(since=since, qualified=True)
        with patch.object(server, "log_seen", new=AsyncMock()) as seen, \
                patch.object(server.tv, "adb_ready", new=AsyncMock(return_value=False)):
            await server.untitled_resolve()
        seen.assert_awaited_once()
        self.assertEqual(seen.await_args.args[3], {"season": "3", "episode": "4", "episode_title": "Ep. 4"})


    # #404: Jellyfin's media session says NONE with no metadata while it plays; the audio service sees it
    PLAYERS = (
        "  players:\n"
        "(not logged)  AudioPlaybackConfiguration piid:127 deviceId:0 type:android.media.SoundPool u/pid:1000/781 "
        "state:idle attr:AudioAttributes: usage=USAGE_ASSISTANCE_SONIFICATION content=CONTENT_TYPE_SONIFICATION flags=0x800\n"
        "  AudioPlaybackConfiguration piid:215 deviceId:3 type:android.media.AudioTrack u/pid:10114/4321 "
        "state:started attr:AudioAttributes: usage=USAGE_MEDIA content=CONTENT_TYPE_MOVIE flags=0x800\n"
        "\n"
        "  ducked players piids:\n"
        "  AudioPlaybackConfiguration piid:300 type:android.media.AudioTrack u/pid:10120/999 "
        "state:started attr:AudioAttributes: usage=USAGE_MEDIA content=CONTENT_TYPE_MUSIC\n")

    def test_only_started_media_tracks_in_the_current_players_count(self):
        self.assertEqual(server._started_media_pids(self.PLAYERS), {"4321"})
        self.assertEqual(server._started_media_pids(self.PLAYERS.replace("state:started", "state:paused", 1)), set())
        self.assertEqual(server._started_media_pids(""), set())

    async def test_the_front_app_must_own_the_started_track(self):
        fake = MagicMock(adb=AsyncMock(return_value="4321 4330\n@@\n" + self.PLAYERS))
        with patch.object(server, "tv", fake):
            self.assertTrue(await server.front_app_audio("org.jellyfin.androidtv"))
            cmd = fake.adb.await_args.args[1]
            self.assertTrue(cmd.startswith("pidof org.jellyfin.androidtv;"), cmd)
            fake.adb.return_value = "5555\n@@\n" + self.PLAYERS   # another app's track
            self.assertFalse(await server.front_app_audio("org.jellyfin.androidtv"))
            fake.adb.reset_mock()
            self.assertFalse(await server.front_app_audio("org.jellyfin.androidtv; reboot"))
            fake.adb.assert_not_awaited()   # check_package refuses it before the shell

    async def watch_once(self, session, audio):
        class Stop(Exception):
            pass
        fake_tv = MagicMock(picture_cfg=None, connected=True, is_on=True, current_package="org.jellyfin.androidtv",
                            adb_ready=AsyncMock(return_value=True), native_media=False)
        server.media_now.clear()
        server.media_now.update({"title": None, "state": "stopped", "position_ms": 0})
        with patch.object(server, "tv", fake_tv), patch.object(server, "media_read", new=AsyncMock(return_value=session)), \
                patch.object(server, "front_app_audio", new=AsyncMock(return_value=audio)), \
                patch.object(server, "untitled_step") as step, patch.object(server, "log_seen", new=AsyncMock()), \
                patch.object(server, "_paused_idle_step", new=AsyncMock()), \
                patch.object(server, "untitled_resolve", new=AsyncMock()), \
                patch.object(server.asyncio, "sleep", new=AsyncMock(side_effect=Stop())):
            with self.assertRaises(Stop):
                await server.media_watch_loop()
        return step.call_args

    async def test_a_none_session_with_a_started_track_is_an_untitled_play(self):
        none = {"package": "org.jellyfin.androidtv", "state": "NONE", "title": None, "position": 0}
        args = await self.watch_once(none, audio=True)
        self.assertEqual(args.args[0], "org.jellyfin.androidtv")
        self.assertIs(args.args[2], True)
        self.assertIsNone(args.args[3])   # the session's 0 position cannot hold back the minute
        args = await self.watch_once(none, audio=False)   # Jellyfin's menus: NONE and no track
        self.assertIs(args.args[2], False)

    async def test_a_none_play_is_counted_after_the_minute_and_named_from_its_row(self):
        import apps
        jellyfin = apps.describe_package("org.jellyfin.androidtv")
        with patch.object(server, "cur_who", return_value=None):
            server.untitled_step("org.jellyfin.androidtv", jellyfin, True, None)
            server.seen_playing["_untitled"]["since"] -= server.SEEN_AFTER_S + 5
            server.untitled_step("org.jellyfin.androidtv", jellyfin, True, None)
        self.assertTrue(server.seen_playing["_untitled"]["qualified"])
        with patch.object(server, "log_seen", new=AsyncMock()) as seen:
            await self.send_rows([{"package": "org.jellyfin.androidtv", "title": "Blue Bloods", "season": "6",
                                   "episode": "10", "engaged": int(time.time() * 1000)}])
        seen.assert_awaited_once()
        self.assertEqual(seen.await_args.args[0], "Blue Bloods")
        self.assertEqual(seen.await_args.kwargs["method"], "watch-next")
        self.assertIsNone(seen.await_args.args[3]["episode"])
        self.assertTrue(server.seen_playing["_untitled"]["done"])


if __name__ == "__main__":
    unittest.main()
