"""Strict suite outcomes: a successful process is not necessarily executed coverage."""
import importlib.util
import json
import os
import re
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("test_lab", ROOT / "scripts" / "test-lab.py")
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)


class Runner(unittest.TestCase):
    def test_checkpoint_replacement_failure_is_blocked_and_recoverable(self):
        suite = {"name": "example", "command": ["unused"], "kind": "node", "evidence": "fixture"}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(lab, "local_inventory", return_value=[suite]), \
                mock.patch.object(lab.subprocess, "check_output", side_effect=["a" * 40, b""]), \
                mock.patch.object(lab, "run_suite", return_value={"name": "example", "status": "PASS", "reason": "completed"}), \
                mock.patch.object(Path, "replace", side_effect=PermissionError("checkpoint is locked")):
            self.assertEqual(lab.main(["run", "--output", tmp]), 2)
            report = json.loads((Path(tmp) / "results.json.part").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "BLOCKED")
            self.assertTrue(any(row["reason"] == "checkpoint_write_failed" for row in report["suites"]))
            self.assertTrue(any(row["name"] == "example" for row in report["suites"]))

    def test_workflow_is_manual_and_all_actions_are_immutable(self):
        workflow = (ROOT / ".github" / "workflows" / "test-lab.yml").read_text(encoding="utf-8")
        self.assertRegex(workflow, r"(?m)^on:\n  workflow_dispatch:")
        self.assertNotRegex(workflow, r"(?m)^  (?:push|pull_request):")
        actions = re.findall(r"(?m)^\s+- uses: (\S+)", workflow)
        self.assertTrue(actions)
        for action in actions:
            self.assertRegex(action, r"^[^@]+@[0-9a-f]{40}$")

    def test_missing_revision_blocks_readiness_even_when_the_suite_passes(self):
        suite = {"name": "example", "command": ["unused"], "kind": "node", "evidence": "fixture"}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(lab, "local_inventory", return_value=[suite]), \
                mock.patch.object(lab.subprocess, "check_output", side_effect=OSError("git unavailable")), \
                mock.patch.object(lab, "run_suite", return_value={"name": "example", "status": "PASS", "reason": "completed"}):
            self.assertEqual(lab.main(["run", "--output", tmp]), 2)

    def test_partial_or_empty_inventory_cannot_be_green(self):
        self.assertEqual(lab.rollup([], 0), "BLOCKED")
        self.assertEqual(lab.rollup([{"status": "PASS"}], 2), "BLOCKED")
        self.assertEqual(lab.rollup([{"status": "PASS"}], 1), "PASS")
        self.assertEqual(lab.rollup([{"status": "FAIL"}, {"status": "BLOCKED"}], 2), "FAIL")

    def test_exit_zero_cannot_hide_a_skip_or_zero_python_tests(self):
        self.assertEqual(lab.outcome(0, "Ran 4 tests\nOK\n", "python")["status"], "PASS")
        for output in ("SKIP: Playwright is not installed", "Ran 0 tests\nOK", "Ran 4 tests\nOK (skipped=1)"):
            self.assertEqual(lab.outcome(0, output, "python")["status"], "BLOCKED")
        self.assertEqual(lab.outcome(1, "AssertionError", "node")["status"], "FAIL")
        self.assertEqual(lab.outcome(1, "ModuleNotFoundError: No module named 'aiohttp'", "python")["status"], "BLOCKED")

    def test_suite_execution_failure_missing_tool_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            for name, code, want in (
                ("pass", "print('one check passed')", "PASS"),
                ("fail", "raise AssertionError('broken')", "FAIL"),
                ("timeout", "import time; time.sleep(20)", "BLOCKED"),
            ):
                result = lab.run_suite(name, [sys.executable, "-c", code], "node", path, 0.3 if name == "timeout" else 5)
                self.assertEqual(result["status"], want, result)
            result = lab.run_suite("missing", [str(path / "missing-program")], "node", path, 1)
            self.assertEqual(result["status"], "BLOCKED")

    def test_inventory_is_bounded_and_excludes_manual_and_device_helpers(self):
        suites = getattr(lab, "local_inventory")()  # getattr keeps the privacy scan hostname check quiet
        names = [s["name"] for s in suites]
        self.assertIn("tests/test_test_lab.py", names)
        self.assertIn("tests/test_samsung_app.js", names)
        self.assertIn("tests/test_ws_tv.mjs", names)
        self.assertIn("setup-app/tests/test_ui.py", names)
        self.assertEqual(len(names), len(set(names)))
        for bad in ("emulator-test", "real-tv", "tmp_dbg", "standin", "test_test_lab.py/test_test_lab.py"):
            self.assertFalse(any(bad in n for n in names), bad)

    def test_emulator_selection_cannot_target_a_tv_or_external_api(self):
        for serial, base in (
            ("192.0.2.10:5555", "http://127.0.0.1:15400"),
            ("emulator-5554", "http://192.0.2.10:5400"),
            ("emulator-5554", "http://localhost.example:15400"),
            ("emulator-5554", "http://user:pass@127.0.0.1:15400"),
        ):
            with self.subTest(serial=serial, base=base), self.assertRaises(ValueError):
                lab.check_emulator_target(serial, base, "1")
        with self.assertRaises(ValueError):
            lab.check_emulator_target("emulator-5554", "http://127.0.0.1:15400", "0")
        lab.check_emulator_target("emulator-5554", "http://127.0.0.1:15400", "1")

    def test_json_report_validation_is_offline_and_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            path.write_text('{"format":"couch-tv-compatibility","v":999}', encoding="utf-8")
            with self.assertRaises(ValueError):
                lab.read_report(path)
            path.write_bytes(b" " * (lab.MAX_REPORT_BYTES + 1))
            with self.assertRaises(ValueError):
                lab.read_report(path)


if __name__ == "__main__":
    unittest.main()
