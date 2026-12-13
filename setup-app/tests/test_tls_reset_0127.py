"""Windows reports a TV turning the client certificate down as a reset link (0.13.27 CI, test_transport on
windows-2022). Over Wireless debugging, a reset on a port that still answers is a refused key ("not_paired"),
not a TV that is asleep. A reset on a port that does not answer, or over plain ADB, keeps the old meaning."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("COUCHTV_SETUP_HOME", tempfile.mkdtemp())

from couchtv_setup import tv as tvmod  # noqa: E402


class Ident:
    cert_path = key_path = "/nonexistent"

    def signer(self):
        return None


def attempt(route, exc, reached):
    def boom(*a, **k):
        raise exc
    with mock.patch.object(tvmod, "TlsTransport", boom), \
            mock.patch.object(tvmod, "AdbDeviceTcp", boom), \
            mock.patch.object(tvmod.Tv, "_knock", lambda self: reached), \
            mock.patch.object(tvmod.errors, "is_local_network_block", lambda e, dest=None: False):
        with unittest.TestCase().assertRaises(tvmod.TvError) as cm:
            tvmod.Tv("192.0.2.40", Ident(), route=route, port=37000)
    return cm.exception


class TlsReset(unittest.TestCase):
    def test_reset_with_the_port_answering_over_tls_is_not_paired(self):
        e = attempt("tls", ConnectionResetError(10054, "An existing connection was forcibly closed"), True)
        self.assertEqual(e.code, "not_paired")
        self.assertTrue(e.extra.get("refused"))

    def test_aborted_over_tls_is_not_paired(self):
        self.assertEqual(attempt("tls", ConnectionAbortedError(10053, "aborted"), True).code, "not_paired")

    def test_reset_with_the_port_silent_is_lost(self):
        e = attempt("tls", ConnectionResetError(10054, "reset"), False)
        self.assertEqual(e.code, "lost")
        self.assertFalse(e.extra.get("refused"))

    def test_reset_over_plain_adb_is_still_lost(self):
        self.assertEqual(attempt("tcp", ConnectionResetError(54, "Connection reset by peer"), True).code, "lost")

    def test_timeout_over_tls_with_the_port_silent_is_lost(self):
        self.assertEqual(attempt("tls", TimeoutError("timed out"), False).code, "lost")


if __name__ == "__main__":
    unittest.main()
