"""Regression tests verifying explicit UTF-8 encoding on bridge file I/O (follow-up to #491)."""
import ast
import os
import unittest


HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRIDGE_DIR = os.path.join(HERE, "bridge")

# Modules covered by this PR's UTF-8 sweep.
CHECKED_FILES = [
    "spotify_now.py",
    "claude.py",
    "tv.py",
    "server.py",
    "pair_tv.py",
    "appletv.py",
    "samsung_frame.py",
]

# Scripts outside bridge/ that read or write config.json or .env.
CHECKED_SCRIPTS = [
    os.path.join("scripts", "twitch-follows.py"),
]


def _bare_text_opens(path):
    """Return list of (lineno, call_name) for open()/os.fdopen() calls missing encoding= in text mode."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=path)
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        is_open = isinstance(node.func, ast.Name) and node.func.id == "open"
        is_fdopen = (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "fdopen"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "os"
        )
        if not (is_open or is_fdopen):
            continue
        # Skip binary mode calls.
        mode_arg = node.args[1] if len(node.args) >= 2 else None
        if isinstance(mode_arg, ast.Constant) and isinstance(mode_arg.value, str) and "b" in mode_arg.value:
            continue
        has_encoding = any(kw.arg == "encoding" for kw in node.keywords)
        if not has_encoding:
            bad.append((node.lineno, "os.fdopen" if is_fdopen else "open"))
    return bad


class TestUtf8FileIO(unittest.TestCase):
    def test_checked_modules_specify_encoding(self):
        for name in CHECKED_FILES:
            path = os.path.join(BRIDGE_DIR, name)
            with self.subTest(module=name):
                self.assertEqual(_bare_text_opens(path), [], f"{name} has open()/os.fdopen() without encoding=")

    def test_checked_scripts_specify_encoding(self):
        for name in CHECKED_SCRIPTS:
            with self.subTest(script=name):
                self.assertEqual(_bare_text_opens(os.path.join(HERE, name)), [], f"{name} has open()/os.fdopen() without encoding=")


if __name__ == "__main__":
    unittest.main()
