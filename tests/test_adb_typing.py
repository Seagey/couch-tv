"""Typing on an Android TV (issue #409): while the TV's own keyboard is open (Jellyfin search, web
pages) the remote protocol's IME edit is accepted and changes nothing. With ADB ready, text whose
every character survives adb_text() is typed with `input text` instead; anything else keeps the IME
edit, so nothing is dropped silently. "enter" and "clear" are off unless asked for."""
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).parents[1] / "bridge"))
import tv  # noqa: E402

CFG = {"id": "tcl", "name": "TCL", "ip": "192.0.2.20"}
CLEAR = " ".join(tv.ADB_CLEAR_FIELD)


class FakeTV(tv.TV):
    """An Android TV (not adb_only) with the ADB transport and the remote protocol recorded."""

    def __init__(self, cfg=CFG, adb=True):
        super().__init__(cfg)
        self.sent = []
        self.adb_ok = adb
        self.paired = self.connected = True
        self.remote = MagicMock()

    async def adb_ready(self):
        return self.adb_ok

    async def adb(self, *args, timeout=15, binary=False):
        self.sent.append(" ".join(args))
        return ""


def run(coro):
    return asyncio.run(coro)


class AdbTextWhole(unittest.TestCase):
    def test_plain_ascii_is_kept_whole(self):
        self.assertEqual(tv.adb_text_whole("bluey s2"), "'bluey%ss2'")

    def test_anything_adb_text_would_shorten_gives_empty(self):
        for text in ("it's", "café", "$HOME", "a`b", 'say "hi"', "tab\there", "เด็ก", "", None):
            self.assertEqual(tv.adb_text_whole(text), "", text)


class AndroidTyping(unittest.TestCase):
    def test_ascii_with_adb_ready_goes_over_adb(self):
        t = FakeTV()
        self.assertEqual(run(t.text("Bluey")), "adb")
        self.assertEqual(t.sent, ["shell input text 'Bluey'"])
        t.remote.send_text.assert_not_called()

    def test_adb_not_ready_uses_the_ime_edit(self):
        t = FakeTV(adb=False)
        self.assertEqual(run(t.text("Bluey")), "remote")
        self.assertEqual(t.sent, [])
        t.remote.send_text.assert_called_once_with("Bluey")

    def test_text_adb_would_shorten_uses_the_ime_edit_unchanged(self):
        for text in ("Amélie", "it's", "$(id)", "흑백요리사"):
            t = FakeTV()
            self.assertEqual(run(t.text(text)), "remote", text)
            self.assertEqual(t.sent, [], f"nothing reaches adb shell for {text!r}")
            t.remote.send_text.assert_called_once_with(text)

    def test_enter_is_off_by_default_and_one_shell_call_when_asked(self):
        t = FakeTV()
        run(t.text("bluey", enter=True))
        self.assertEqual(t.sent, ["shell input text 'bluey' ; input keyevent KEYCODE_ENTER"])
        t.remote.send_key_command.assert_not_called()

    def test_enter_on_the_ime_path_presses_enter_after_the_edit(self):
        t = FakeTV(adb=False)
        run(t.text("bluey", enter=True))
        t.remote.send_text.assert_called_once_with("bluey")
        t.remote.send_key_command.assert_called_once_with("ENTER")
        t = FakeTV(adb=False)
        run(t.text("bluey"))
        t.remote.send_key_command.assert_not_called()

    def test_clear_only_when_asked_and_before_the_text(self):
        t = FakeTV()
        run(t.text("bluey", clear=True, enter=True))
        self.assertEqual(t.sent, [f"shell {CLEAR} ; input text 'bluey' ; input keyevent KEYCODE_ENTER"])
        self.assertEqual(tv.ADB_CLEAR_FIELD.count("KEYCODE_DEL"), 60)

    def test_clear_does_nothing_on_the_ime_path(self):
        t = FakeTV(adb=False)
        run(t.text("bluey", clear=True))
        t.remote.send_text.assert_called_once_with("bluey")
        t.remote.send_key_command.assert_not_called()

    def test_adb_only_keeps_dropping_unsafe_characters_and_takes_the_options(self):
        t = FakeTV(CFG | {"adb_only": True})
        run(t.text("Bluey's", enter=True))
        self.assertEqual(t.sent, ["shell input text 'Blueys' ; input keyevent KEYCODE_ENTER"])
        run(t.text("'\"`", enter=True))
        self.assertEqual(len(t.sent), 1, "nothing sent when nothing safe is left")


class Request:
    """Enough of an aiohttp request for h_text."""

    def __init__(self, data):
        self.body_exists, self._data, self.headers = True, data, {}

    async def json(self):
        return self._data


class TextEndpoint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Leave the bridge as the other test modules set it up; run alone, keep its data in a temp folder.
        if "server" not in sys.modules:
            os.environ.setdefault("COUCH_DATA", tempfile.mkdtemp(prefix="couchtv-adb-typing-"))
        import server
        cls.server = server

    def fake(self, kind):
        calls = []

        class Fake:
            async def text(self, text, **opts):
                calls.append((text, opts))

        f = Fake()
        f.kind = kind
        return f, calls

    def test_options_only_passed_when_true(self):
        f, calls = self.fake("android")
        with patch.object(self.server, "tv", f):
            run(self.server.h_text(Request({"text": "bluey"})))
            run(self.server.h_text(Request({"text": "bluey", "enter": True, "clear": "yes"})))
        self.assertEqual(calls, [("bluey", {}), ("bluey", {"enter": True})])

    def test_options_refused_on_other_tvs(self):
        f, calls = self.fake("samsung")
        with patch.object(self.server, "tv", f):
            run(self.server.h_text(Request({"text": "bluey"})))
            with self.assertRaises(self.server.ApiError) as e:
                run(self.server.h_text(Request({"text": "bluey", "enter": True})))
        self.assertEqual(e.exception.key, "err_text_options_android")
        self.assertEqual(calls, [("bluey", {})])


if __name__ == "__main__":
    unittest.main()
