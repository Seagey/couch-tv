"""Minimal compatibility reports use named reads, never a general device dump."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from couchtv_setup import compatibility


class ReportTv:
    def __init__(self):
        self.commands = []
        self.answers = {
            "getprop ro.product.manufacturer": "Example",
            "getprop ro.product.model": "Example TV",
            "getprop ro.build.version.release": "14",
            "getprop ro.build.version.sdk": "34",
            "getprop ro.build.display.id": "EXAMPLE.001",
            "getprop ro.build.version.fireos": "",
            "wm size": "Physical size: 3840x2160\nOverride size: 1920x1080",
            "wm density": "Physical density: 320\nOverride density: 240",
            "cat /proc/meminfo": "MemTotal: 1887436 kB\nMemAvailable: 100000 kB",
            "dumpsys webviewupdate | grep -m1 'Current WebView package'":
                "Current WebView package (name, version): (com.google.android.webview, 130.0.1)",
            "cmd role help": "add-role-holder",
            "cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME":
                "com.google.android.apps.tv.launcherx/.Home",
            "dumpsys package app.couchtv.launcher | grep -m1 versionName": "versionName=0.13.32",
            "dumpsys package dev.couchtv.ontv | grep -m1 versionName": "",
        }

    def ask(self, command, timeout_s=5):
        self.commands.append(command)
        answer = self.answers[command]
        if isinstance(answer, Exception):
            raise answer
        return answer


class Reports(unittest.TestCase):
    def test_memory_read_failures_retain_their_source_reason(self):
        for answer, status, reason in (
            ("Permission denied", "unavailable", "permission_denied"),
            (OSError("read failed"), "error", "read_failed"),
        ):
            with self.subTest(status=status):
                tv = ReportTv()
                tv.answers["cat /proc/meminfo"] = answer
                field = compatibility.collect(tv, {})["fields"]["memory_mb"]
                self.assertEqual((field["value"], field["status"], field["reason"]),
                                 (None, status, reason))
                self.assertEqual(field["source"], "memory")

    def test_validation_rejects_contradictory_status_reason_pairs(self):
        for status, reason in (
            ("error", "unsupported"), ("unknown", "permission_denied"),
            ("unavailable", "not_reported"),
        ):
            with self.subTest(status=status, reason=reason):
                report = compatibility.collect(ReportTv(), {})
                report["fields"]["sdk"].update(value=None, status=status, reason=reason)
                with self.assertRaises(ValueError):
                    compatibility.validate_report(report)

    def test_selected_reads_with_explicit_provenance(self):
        tv = ReportTv()
        report = compatibility.collect(tv, {})
        self.assertEqual(compatibility.validate_report(report), report)
        fields = report["fields"]
        self.assertEqual(fields["sdk"]["value"], 34)
        self.assertEqual(fields["render_size"]["value"], "1920x1080")
        self.assertEqual(fields["memory_mb"]["value"], 1843)
        self.assertEqual(fields["density"]["value"], 240)
        self.assertEqual(fields["platform"]["value"], "Google TV")
        self.assertEqual(fields["platform"]["status"], "inferred")
        self.assertEqual(fields["home_role_api"]["value"], True)
        self.assertEqual(fields["ontv_version"]["status"], "unknown")
        self.assertFalse(report["complete"])
        self.assertNotIn("MemAvailable", json.dumps(report))
        self.assertEqual(set(tv.commands), set(compatibility.READS.values()))

    def test_no_cached_private_fields_or_raw_errors_are_exported(self):
        tv = ReportTv()
        tv.answers["wm size"] = OSError("private-token at 192.0.2.10")
        report = compatibility.collect(tv, {
            "ip": "192.0.2.10", "serial": "private-serial", "apps": ["com.private.app"],
            "log": "private-log", "token": "private-token", "account": "private@example.test",
        })
        text = json.dumps(report)
        for value in ("192.0.2.10", "private-", "com.private.app"):
            self.assertNotIn(value, text)
        self.assertEqual(report["fields"]["render_size"]["status"], "error")
        self.assertEqual(report["fields"]["render_size"]["reason"], "read_failed")

    def test_refusal_empty_invalid_and_false_remain_distinct(self):
        tv = ReportTv()
        tv.answers["wm density"] = "Permission Denial: private detail"
        tv.answers["getprop ro.build.version.release"] = ""
        tv.answers["getprop ro.build.version.sdk"] = "not-a-number"
        tv.answers["cmd role help"] = "Available commands: help"
        fields = compatibility.collect(tv, {})["fields"]
        self.assertEqual(fields["density"]["status"], "unavailable")
        self.assertEqual(fields["density"]["reason"], "permission_denied")
        self.assertEqual(fields["android"]["reason"], "not_reported")
        self.assertEqual(fields["sdk"]["reason"], "invalid_value")
        self.assertEqual(fields["home_role_api"]["value"], False)
        self.assertEqual(fields["home_role_api"]["status"], "observed")

    def test_fire_and_unknown_are_not_google_tv_guesses(self):
        tv = ReportTv()
        tv.answers["getprop ro.product.manufacturer"] = "Amazon"
        tv.answers["getprop ro.build.version.fireos"] = "6.7.1.1"
        self.assertEqual(compatibility.collect(tv, {})["fields"]["platform"]["value"], "Fire OS")
        tv.answers["getprop ro.build.version.fireos"] = ""
        tv.answers["getprop ro.product.manufacturer"] = ""
        tv.answers["getprop ro.build.version.sdk"] = ""
        tv.answers[next(c for c in tv.answers if c.startswith("cmd package resolve"))] = ""
        self.assertEqual(compatibility.collect(tv, {})["fields"]["platform"]["status"], "unknown")

    def test_validation_rejects_untrusted_structure_and_versions(self):
        good = compatibility.collect(ReportTv(), {})
        for mutate in (
            lambda r: r.update(v=2),
            lambda r: r.update(serial="not-allowed"),
            lambda r: r["fields"].update(command={"value": "reboot"}),
            lambda r: r["fields"]["sdk"].update(value=True),
            lambda r: r["fields"]["sdk"].update(source="getprop; reboot"),
            lambda r: r["fields"]["sdk"].update(status="unknown"),
            lambda r: r.update(complete=True),
            lambda r: r.update(day="2026-99-99"),
            lambda r: r["fields"]["model"].update(value="<script>alert(1)</script>"),
        ):
            with self.subTest(mutate=mutate):
                bad = copy.deepcopy(good)
                mutate(bad)
                with self.assertRaises(ValueError):
                    compatibility.validate_report(bad)


if __name__ == "__main__":
    unittest.main()
