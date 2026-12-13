"""#276: TCL accessibility resets at boot; apply.sh must set auto-start app ops and re-assert the home role."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
APPLY = (ROOT / "tv-home" / "tools" / "apply.sh").read_text()

class TestAccessibilityBoot(unittest.TestCase):
    def test_auto_start_app_ops_set(self):
        self.assertIn('appops set app.couchtv.launcher AUTO_START allow', APPLY)
        self.assertIn('appops set app.couchtv.launcher APP_AUTO_START allow', APPLY)

    def test_home_role_reasserted_after_install(self):
        self.assertGreaterEqual(APPLY.count('cmd package set-home-activity $HOME_ACT'), 3)

    def test_restricted_settings_op_set(self):
        # #368: Android 13+ refuses the accessibility watch when this op is deny.
        self.assertIn('appops set app.couchtv.launcher ACCESS_RESTRICTED_SETTINGS allow', APPLY)

    def test_script_still_parses(self):
        r = subprocess.run(["sh", "-n", str(ROOT / "tv-home" / "tools" / "apply.sh")])
        self.assertEqual(r.returncode, 0)

if __name__ == "__main__":
    unittest.main()