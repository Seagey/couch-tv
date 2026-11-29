"""Keep the per-kind requirements files in step with bridge/requirements.txt (couch-tv#336)."""
import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRIDGE = os.path.join(ROOT, "bridge")
FULL = os.path.join(BRIDGE, "requirements.txt")
SETUP_DOC = os.path.join(ROOT, "docs", "SETUP.md")

EXPECTED_FILES = {
    "requirements-core.txt",
    "requirements-android.txt",
    "requirements-appletv.txt",
    "requirements-panasonic.txt",
    "requirements-photos.txt",
    "requirements-mcp.txt",
    "requirements-airtouch.txt",
}


def read_requirements(path):
    """Return the non-empty, non-comment requirement lines from a requirements file."""
    lines = []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.split("#", 1)[0].strip()
            if line:
                lines.append(line)
    return lines


def package_name(req):
    """Extract the normalized package name from a requirement line."""
    return re.split(r"[=<>!;~\[\s]", req, maxsplit=1)[0].lower()


class RequirementsSyncTests(unittest.TestCase):
    def test_expected_per_kind_files_exist(self):
        found = {os.path.basename(p) for p in glob.glob(os.path.join(BRIDGE, "requirements-*.txt"))}
        self.assertEqual(found, EXPECTED_FILES)

    def test_per_kind_files_match_full_requirements(self):
        full = read_requirements(FULL)
        full_set = set(full)
        self.assertEqual(len(full), len(full_set), "bridge/requirements.txt has duplicate lines")

        union = set()
        for name in sorted(EXPECTED_FILES):
            path = os.path.join(BRIDGE, name)
            reqs = read_requirements(path)
            self.assertTrue(reqs, f"{name} is empty")
            self.assertEqual(len(reqs), len(set(reqs)), f"{name} has duplicate lines")
            for req in reqs:
                self.assertIn(req, full_set, f"{name} has {req!r} which is not in bridge/requirements.txt")
            union.update(reqs)

        self.assertEqual(union, full_set, "union of requirements-*.txt does not match bridge/requirements.txt")

    def test_core_excludes_optional_packages(self):
        core_names = {package_name(r) for r in read_requirements(os.path.join(BRIDGE, "requirements-core.txt"))}
        optional = {"adb-shell", "androidtvremote2", "cryptography", "rsa", "zeroconf", "airtouch5py", "pillow", "mcp"}
        self.assertEqual(core_names & optional, set())

    def test_setup_doc_mentions_all_per_kind_files(self):
        with open(SETUP_DOC, encoding="utf-8") as f:
            doc = f.read()
        for name in sorted(EXPECTED_FILES):
            self.assertIn(f"bridge/{name}", doc, f"docs/SETUP.md does not mention bridge/{name}")


if __name__ == "__main__":
    unittest.main()
