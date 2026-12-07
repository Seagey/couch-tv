"""bridge/server.py load_private_routes: with no bridge/private_routes.py nothing changes; with one, its register(app,
bridge) is called; one that fails leaves the bridge starting without it. No TV, no network."""
import os
import sys
import types
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bridge"))
import server  # noqa: E402


class PrivateRoutes(unittest.TestCase):
    def tearDown(self):
        sys.modules.pop("private_routes", None)

    def test_no_file_nothing_loaded(self):
        calls = []
        sys.modules["private_routes"] = types.SimpleNamespace(register=lambda a, b: calls.append(a))
        with patch.object(server.os.path, "isfile", lambda p: False):
            server.load_private_routes("app")
        self.assertEqual(calls, [])

    def test_file_registers(self):
        calls = []
        sys.modules["private_routes"] = types.SimpleNamespace(register=lambda a, b: calls.append((a, b)))
        with patch.object(server.os.path, "isfile", lambda p: p.endswith("private_routes.py")):
            server.load_private_routes("app")
        self.assertEqual(calls, [("app", server)])

    def test_failure_is_caught(self):
        def boom(a, b):
            raise RuntimeError("broken")
        sys.modules["private_routes"] = types.SimpleNamespace(register=boom)
        with patch.object(server.os.path, "isfile", lambda p: True), self.assertLogs(server.log, "ERROR"):
            server.load_private_routes("app")

    def test_make_app_without_file(self):
        self.assertIsNotNone(server.make_app())


if __name__ == "__main__":
    unittest.main()
