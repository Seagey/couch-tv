"""Tests for Kids Bedtime Wind-Down (bridge/kids.py)."""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bridge"))
import kids  # noqa: E402


class KidsBedtimeRules(unittest.TestCase):
    def test_clean_bedtime(self):
        bt = kids.clean_bedtime({"enabled": True, "time": "20:30", "wind_down_minutes": 10, "blocked_apps": ["youtube"]})
        self.assertTrue(bt["enabled"])
        self.assertEqual(bt["time"], "20:30")
        self.assertEqual(bt["wind_down_minutes"], 10)
        with self.assertRaises(ValueError):
            kids.clean_bedtime({"enabled": True, "time": "25:99"})
        with self.assertRaises(ValueError):
            kids.clean_bedtime({"enabled": True, "time": "20:00", "wind_down_minutes": "five"})

    def test_bedtime_status_transitions(self):
        m = {"bedtime": {"enabled": True, "time": "20:00", "wind_down_minutes": 5,
                         "blocked_apps": ["com.google.android.youtube.tv"], "grace_until": 0}}
        t_ok = time.mktime((2026, 12, 25, 19, 50, 0, 4, 359, -1))
        self.assertEqual(kids.bedtime_status(m, now=t_ok)["state"], "ok")
        t_wd = time.mktime((2026, 12, 25, 19, 57, 0, 4, 359, -1))
        st_wd = kids.bedtime_status(m, now=t_wd)
        self.assertEqual(st_wd["state"], "wind_down")
        self.assertEqual(st_wd["seconds_left"], 180)
        t_bt = time.mktime((2026, 12, 25, 20, 0, 0, 4, 359, -1))
        self.assertEqual(kids.bedtime_status(m, now=t_bt)["state"], "bedtime")
        m["bedtime"]["grace_until"] = int((t_bt + 600) * 1000)
        st_g = kids.bedtime_status(m, now=t_bt)
        self.assertEqual(st_g["state"], "ok")
        self.assertTrue(st_g["grace"])


if __name__ == "__main__":
    unittest.main()
