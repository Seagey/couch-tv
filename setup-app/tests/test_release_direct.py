"""Couch TV Setup getting the apps when GitHub's API says no (0.13.35).

A real person on a Windows computer with a VPN saw "Could not reach GitHub to get couch-tv. Is this computer
online?" while GitHub was up: the unauthenticated API allows 60 looks an hour for one address, and a VPN shares one
address between many people (or an antivirus / work network breaks the secure connection). release.latest() now
falls back to the direct links, and each failure says what really happened. No network is used here."""
import hashlib
import http.client
import io
import os
import socket
import ssl
import sys
import tempfile
import time
import unittest
import urllib.error
from email.message import Message
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("COUCHTV_SETUP_HOME", tempfile.mkdtemp())

from couchtv_setup import homeinfo, release  # noqa: E402
from couchtv_setup.helper import update  # noqa: E402
from couchtv_setup.tv import TvError  # noqa: E402

TAG = "v9.9.9"
DIRECT = f"https://github.com/Seagey/couch-tv/releases/download/{TAG}/"


def http_error(code, **headers):
    m = Message()
    for k, v in headers.items():
        m[k.replace("_", "-")] = v
    return urllib.error.HTTPError(release.LATEST, code, "no", m, io.BytesIO(b""))


def tls_error():
    return urllib.error.URLError(ssl.SSLCertVerificationError("self signed certificate in certificate chain"))


def offline_error():
    return urllib.error.URLError(socket.gaierror(8, "nodename nor servname provided"))


class Base(unittest.TestCase):
    def setUp(self):
        release._RATE["until"] = 0.0
        release._KEPT.update(at=-1e9, rel=None)
        self.addCleanup(release._RATE.update, until=0.0)
        self.addCleanup(release._KEPT.update, at=-1e9, rel=None)
        self.data = b"pretend apk" * 1000
        self.sha = hashlib.sha256(self.data).hexdigest()
        self.sums = f"{self.sha}  couch-tv-home.apk\n"
        self.opened = []
        self.said = []
        for f in release.paths.cache().glob(TAG + "-*"):     # a file cached by another test would skip the download
            f.unlink()

    def fake_open(self, api, files=None):
        """release._open standing in for the network: `api` is what the API link does (a dict to return, or an
        exception to raise); the direct files come from `files` ({url: bytes or exception})."""
        import json
        files = files if files is not None else {DIRECT + "couch-tv-home.apk": self.data, DIRECT + "SHA256SUMS.txt": self.sums.encode()}

        def _open(url, timeout=30):
            self.opened.append(url)
            if url == release.LATEST:
                if isinstance(api, BaseException):
                    raise api
                return io.BytesIO(json.dumps(api).encode())
            body = files.get(url, http_error(404))
            if isinstance(body, BaseException):
                raise body
            return io.BytesIO(body)
        return _open

    def tag_is(self, tag=TAG):
        """The redirect of github.com/.../releases/latest, which names the newest tag."""
        return mock.patch.object(release, "_latest_tag", lambda: tag)


class ApiWorks(Base):
    def test_api_answer_is_used_and_nothing_direct_is_tried(self):
        rel = {"tag_name": "v1.2.3", "assets": []}
        with mock.patch.object(release, "_open", self.fake_open(rel)), \
                mock.patch.object(release, "_latest_tag", side_effect=AssertionError("direct route used")):
            self.assertEqual(release.latest(), rel)
        self.assertEqual(self.opened, [release.LATEST])


class OneLookPerRun(Base):
    def test_many_downloads_and_tvs_ask_github_once(self):
        files = {DIRECT + "couch-tv-home.apk": self.data, DIRECT + "SHA256SUMS.txt": self.sums.encode()}
        rel = {"tag_name": TAG, "assets": [{"name": "couch-tv-home.apk", "size": len(self.data), "browser_download_url": DIRECT + "couch-tv-home.apk"},
                                           {"name": "SHA256SUMS.txt", "size": 1, "browser_download_url": DIRECT + "SHA256SUMS.txt"}]}
        with mock.patch.object(release, "_open", self.fake_open(rel, files)):
            for _ in range(5):                                   # five TVs, one after the other
                release.get("couch-tv-home.apk")
            update.check("0.13.34")
        self.assertEqual(self.opened.count(release.LATEST), 1)
        release._KEPT["at"] -= release.KEEP_S + 1                # ten minutes later it looks again
        with mock.patch.object(release, "_open", self.fake_open(rel, files)):
            release.latest()
        self.assertEqual(self.opened.count(release.LATEST), 2)


class ApiRateLimited(Base):
    def test_403_with_no_looks_left_falls_back_to_the_direct_download(self):
        api = http_error(403, X_RateLimit_Remaining="0", X_RateLimit_Reset=str(int(time.time()) + 1800))
        with mock.patch.object(release, "_open", self.fake_open(api)), self.tag_is():
            r = release.get("couch-tv-home.apk", lambda f, m=None: self.said.append(m), None)
        self.assertEqual(r["version"], TAG)
        self.assertEqual(r["sha256"], self.sha)
        self.assertEqual(r["checked"], "SHA256SUMS.txt")        # no GitHub digest on the direct route: the sums alone
        self.assertIn(release.BUSY, self.said)
        self.assertEqual(release.BUSY, "GitHub is busy right now. Trying the direct download...")
        self.assertIn(DIRECT + "couch-tv-home.apk", self.opened)
        self.assertIn(DIRECT + "SHA256SUMS.txt", self.opened)

    def test_429_does_the_same(self):
        with mock.patch.object(release, "_open", self.fake_open(http_error(429, Retry_After="120"))), self.tag_is():
            rel = release.latest(say=self.said.append)
        self.assertEqual(rel["tag_name"], TAG)
        self.assertEqual(self.said, [release.BUSY])
        self.assertTrue(rel["direct"])

    def test_the_api_is_left_alone_until_the_limit_is_over(self):
        with mock.patch.object(release, "_open", self.fake_open(http_error(429, Retry_After="600"))), self.tag_is():
            release.latest()
            self.opened.clear()
            release._KEPT.update(at=-1e9, rel=None)
            release.latest()
            release._KEPT.update(at=-1e9, rel=None)
            release.latest()
        self.assertNotIn(release.LATEST, self.opened)           # backed off: no more looks at the API
        self.assertGreater(release._RATE["until"], time.time() + 500)
        release._RATE["until"] = time.time() - 1                # the limit is over: the API is asked again
        release._KEPT.update(at=-1e9, rel=None)
        with mock.patch.object(release, "_open", self.fake_open({"tag_name": "v1", "assets": []})):
            self.assertEqual(release.latest()["tag_name"], "v1")

    def test_a_plain_403_is_not_called_busy(self):
        with mock.patch.object(release, "_open", self.fake_open(http_error(403))), self.tag_is():
            rel = release.latest(say=self.said.append)
        self.assertEqual(self.said, [])                         # still falls back, without the busy words
        self.assertEqual(rel["tag_name"], TAG)

    def test_rate_limited_and_the_direct_download_fails_too(self):
        with mock.patch.object(release, "_open", self.fake_open(http_error(429))), \
                mock.patch.object(release, "_latest_tag", side_effect=offline_error()):
            with self.assertRaises(TvError) as e:
                release.latest()
        self.assertEqual(e.exception.code, "rate_limited")
        self.assertIn("GitHub is busy right now", str(e.exception))
        self.assertNotIn("Is this computer online", str(e.exception))


class OfflineAndBlocked(Base):
    def test_really_offline_keeps_the_offline_words(self):
        with mock.patch.object(release, "_open", self.fake_open(offline_error())), \
                mock.patch.object(release, "_latest_tag", side_effect=offline_error()):
            with self.assertRaises(TvError) as e:
                release.latest()
        self.assertEqual(e.exception.code, "offline")
        self.assertEqual(str(e.exception), "Could not reach GitHub to get couch-tv. Is this computer online?")

    def test_a_certificate_error_names_the_vpn(self):
        with mock.patch.object(release, "_open", self.fake_open(tls_error())), \
                mock.patch.object(release, "_latest_tag", side_effect=tls_error()):
            with self.assertRaises(TvError) as e:
                release.latest()
        self.assertEqual(e.exception.code, "tls_blocked")
        self.assertEqual(str(e.exception), "A VPN, antivirus or work network is blocking GitHub's secure connection. "
                                           "Switch the VPN off or try another network.")

    def test_a_bare_ssl_error_in_the_api_call_and_an_offline_direct_call_still_names_the_vpn(self):
        with mock.patch.object(release, "_open", self.fake_open(ssl.SSLError("handshake failure"))), \
                mock.patch.object(release, "_latest_tag", side_effect=offline_error()):
            with self.assertRaises(TvError) as e:
                release.latest()
        self.assertEqual(e.exception.code, "tls_blocked")

    def test_a_download_cut_by_a_certificate_error_names_the_vpn(self):
        files = {DIRECT + "couch-tv-home.apk": tls_error(), DIRECT + "SHA256SUMS.txt": self.sums.encode()}
        with mock.patch.object(release, "_open", self.fake_open(http_error(429), files)), self.tag_is():
            with self.assertRaises(TvError) as e:
                release.get("couch-tv-home.apk")
        self.assertEqual(e.exception.code, "tls_blocked")
        self.assertFalse(any(p.name.endswith(".part") for p in release.paths.cache().iterdir()))

    def test_a_download_cut_by_the_network_keeps_the_old_words(self):
        files = {DIRECT + "couch-tv-home.apk": offline_error(), DIRECT + "SHA256SUMS.txt": self.sums.encode()}
        with mock.patch.object(release, "_open", self.fake_open(http_error(429), files)), self.tag_is():
            with self.assertRaises(TvError) as e:
                release.get("couch-tv-home.apk")
        self.assertEqual(e.exception.code, "offline")
        self.assertIn("The download stopped part way", str(e.exception))

    def test_a_file_the_release_does_not_have_is_said_so(self):
        files = {DIRECT + "SHA256SUMS.txt": self.sums.encode()}          # no apk: the direct link answers 404
        with mock.patch.object(release, "_open", self.fake_open(http_error(429), files)), self.tag_is():
            with self.assertRaises(TvError) as e:
                release.get("couch-tv-home.apk")
        self.assertEqual(e.exception.code, "no_asset")


class ChecksumsStillRule(Base):
    def get_with(self, files):
        with mock.patch.object(release, "_open", self.fake_open(http_error(429), files)), self.tag_is():
            return release.get("couch-tv-home.apk")

    def test_a_file_that_does_not_match_its_sums_line_is_deleted(self):
        with self.assertRaises(TvError) as e:
            self.get_with({DIRECT + "couch-tv-home.apk": self.data + b"tampered",
                           DIRECT + "SHA256SUMS.txt": self.sums.encode()})
        self.assertEqual(e.exception.code, "checksum")
        self.assertEqual([p for p in release.paths.cache().iterdir() if TAG in p.name], [])

    def test_no_sums_file_no_install(self):
        with self.assertRaises(TvError) as e:
            self.get_with({DIRECT + "couch-tv-home.apk": self.data})
        self.assertEqual(e.exception.code, "no_checksum")

    def test_a_sums_file_without_this_file_no_install(self):
        with self.assertRaises(TvError) as e:
            self.get_with({DIRECT + "couch-tv-home.apk": self.data,
                           DIRECT + "SHA256SUMS.txt": (self.sha + "  other.apk\n").encode()})
        self.assertEqual(e.exception.code, "no_checksum")

    def test_a_sums_page_from_a_captive_portal_is_not_trusted(self):
        with self.assertRaises(TvError) as e:
            self.get_with({DIRECT + "couch-tv-home.apk": self.data,
                           DIRECT + "SHA256SUMS.txt": b"<html>Please sign in to the Wi-Fi</html>"})
        self.assertEqual(e.exception.code, "no_checksum")

    def test_a_good_file_is_cached_and_found_again_without_a_size(self):
        files = {DIRECT + "couch-tv-home.apk": self.data, DIRECT + "SHA256SUMS.txt": self.sums.encode()}
        first = self.get_with(files)
        self.opened.clear()
        again = self.get_with({DIRECT + "SHA256SUMS.txt": self.sums.encode()})    # the apk is not downloaded again
        self.assertEqual(again["path"], first["path"])
        self.assertNotIn(DIRECT + "couch-tv-home.apk", self.opened)

    def test_downloads_never_leave_github(self):
        with self.assertRaises(TvError):
            release._open("https://example.com/x.apk")
        for name in release.DIRECT_ASSETS:
            self.assertTrue(release.DOWNLOAD.startswith("https://github.com/"))
            self.assertRegex(name, r"^[A-Za-z0-9._-]+$")


class TagFromTheRedirect(unittest.TestCase):
    def opener(self, location=None, code=302):
        class Op:
            def open(self, req, timeout=0):
                if location is None:
                    return io.BytesIO(b"")
                raise urllib.error.HTTPError(req.full_url, code, "Found", {"Location": location}, io.BytesIO(b""))
        return mock.patch.object(release.urllib.request, "build_opener", lambda *a, **k: Op())

    def test_the_tag_is_read_from_where_latest_points(self):
        with self.opener("https://github.com/Seagey/couch-tv/releases/tag/v0.13.35"):
            self.assertEqual(release._latest_tag(), "v0.13.35")

    def test_a_link_to_somewhere_else_or_no_tag_gives_none(self):
        for where in ("https://evil.example/Seagey/couch-tv/releases/tag/v0.13.35", "https://github.com/Seagey/couch-tv/releases",
                      "https://github.com/Seagey/couch-tv/releases/tag/not-a-version"):
            with self.opener(where):
                self.assertIsNone(release._latest_tag(), where)
        with self.opener(None):
            self.assertIsNone(release._latest_tag())

    def test_no_tag_uses_the_latest_download_links_and_the_helper_will_not_call_it_up_to_date(self):
        with mock.patch.object(release, "_latest_tag", lambda: None):
            rel = release.direct_release()
        self.assertEqual(rel["tag_name"], "latest")
        self.assertTrue(all(a["browser_download_url"].startswith(release.LATEST_DOWNLOAD + "/") for a in rel["assets"]))
        self.assertEqual(update.check("0.13.34", latest=lambda: rel), {"state": "error"})

    def test_the_direct_release_lists_what_the_helper_asks_for(self):
        with mock.patch.object(release, "_latest_tag", lambda: TAG):
            rel = release.direct_release()
        names = {a["name"] for a in rel["assets"]}
        self.assertTrue(set(update.NAMES.values()) | {update.SUMS, update.SIG, release.SUMS, release.HOME_APK, release.ONTV_APK} <= names)
        self.assertEqual(update.check("0.13.34", latest=lambda: rel)["state"], "available")


class Helper(Base):
    def test_the_helper_update_check_does_not_hammer_a_busy_api(self):
        with mock.patch.object(release, "_open", self.fake_open(http_error(429))), self.tag_is():
            first = update.check("0.13.34")
            self.opened.clear()
            release._KEPT.update(at=-1e9, rel=None)
            second = update.check("0.13.34")
        self.assertEqual((first["state"], first["tag"]), ("available", TAG))
        self.assertEqual(second["state"], "available")
        self.assertNotIn(release.LATEST, self.opened)

    def test_the_helper_says_error_when_nothing_works_and_never_raises(self):
        with mock.patch.object(release, "_open", self.fake_open(tls_error())), \
                mock.patch.object(release, "_latest_tag", side_effect=tls_error()):
            self.assertEqual(update.check("0.13.34"), {"state": "error"})

    def test_a_certificate_error_while_downloading_an_update_names_the_vpn(self):
        rel = {"tag_name": TAG, "assets": [{"name": update.SUMS, "browser_download_url": DIRECT + update.SUMS}]}
        with mock.patch.object(release, "_open", side_effect=tls_error()):
            with self.assertRaises(TvError) as e:
                update._asset_bytes(rel, update.SUMS)
        self.assertEqual(e.exception.code, "tls_blocked")
        with mock.patch.object(release, "_open", side_effect=http.client.IncompleteRead(b"")):
            with self.assertRaises(TvError) as e:
                update._asset_bytes(rel, update.SUMS)
        self.assertEqual(e.exception.code, "offline")


class HomeScreen(unittest.TestCase):
    def test_a_failed_look_is_not_repeated_for_five_minutes(self):
        homeinfo.reset()
        self.addCleanup(homeinfo.reset)
        calls, clock = [], [1000.0]

        def bad():
            calls.append(1)
            raise TvError("x", "rate_limited")
        self.assertIsNone(homeinfo.latest_tag(bad, now=lambda: clock[0]))
        self.assertIsNone(homeinfo.latest_tag(bad, now=lambda: clock[0] + 60))
        self.assertEqual(len(calls), 1)
        clock[0] += homeinfo.FAILED_S + 1
        self.assertEqual(homeinfo.latest_tag(lambda: {"tag_name": "v1.2.3"}, now=lambda: clock[0]), "v1.2.3")


if __name__ == "__main__":
    unittest.main()
