"""find-tvs.py keeps going when the LG search has no route (a VPN on, issue #380)."""
import importlib.util
import os
import unittest
from unittest import mock

PATH = os.path.join(os.path.dirname(__file__), "..", "scripts", "find-tvs.py")


def load():
    spec = importlib.util.spec_from_file_location("find_tvs", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NoRouteTests(unittest.TestCase):
    def test_no_route_gives_no_lg_tvs(self):
        find_tvs = load()
        sock = mock.Mock()
        sock.sendto.side_effect = OSError(65, "No route to host")
        with mock.patch.object(find_tvs.socket, "socket", return_value=sock):
            self.assertEqual(find_tvs.find_lg(0.1), {})
        sock.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
