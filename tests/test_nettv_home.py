"""NetTV (SEI Robotics NETTV, Android 14): the Genius Systems launcher is the home (issue #397).

The watch is Kotlin on the TV, so this checks the source: the NetTV launcher is a stock home in
both watches, the TV home app may see it, and apply.sh switches the watch on for it and never
switches it off.
"""
import pathlib, re, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOME_SRC = ROOT / "tv-home/android/app/src/main/java/app/couchtv/launcher"
WATCH = (HOME_SRC / "FireWatch.kt").read_text()
WAKE_HOME = (HOME_SRC / "WakeRules.kt").read_text()
WAKE_ONTV = (ROOT / "on-tv/android/app/src/main/java/dev/couchtv/ontv/WakeRules.kt").read_text()
MANIFEST = (ROOT / "tv-home/android/app/src/main/AndroidManifest.xml").read_text()
APPLY = (ROOT / "tv-home/tools/apply.sh").read_text()
NETTV = "np.com.geniussystems.android.atv.launcher"


class NetTvHome(unittest.TestCase):
    def test_watch_knows_the_nettv_home(self):
        self.assertIn(f'NETTV_HOME = "{NETTV}"', WATCH)
        line = re.search(r"STOCK_HOMES = listOf\((.*)\)", WATCH).group(1)
        self.assertIn("NETTV_HOME", line)
        rule = WATCH.split("NETTV_HOME ->", 1)[1].split("\n", 1)[0]
        self.assertIn("NETTV_ACTIVITY", rule)
        self.assertIn('"np.com.geniussystems.android.stb.launcher.MainActivity"', WATCH)

    def test_both_wake_rules_list_it(self):
        for src in (WAKE_HOME, WAKE_ONTV):
            self.assertIn(f'NETTV_HOME = "{NETTV}"', src)
            line = re.search(r"STOCK_HOMES = setOf\((.*)\)", src).group(1)
            self.assertIn("NETTV_HOME", line)

    def test_manifest_can_see_it(self):
        self.assertIn(f'<package android:name="{NETTV}" />', MANIFEST)

    def test_apply_switches_the_watch_on_and_never_switches_it_off(self):
        checks = [l for l in APPLY.splitlines() if 'grep -qx -E "com.google.android.apps.tv.launcherx' in l]
        self.assertEqual(len(checks), 2)
        for l in checks:
            self.assertIn(NETTV, l)
        self.assertIn(NETTV, next(l for l in APPLY.splitlines() if l.startswith("NEVER_OFF=")))


if __name__ == "__main__":
    unittest.main()
