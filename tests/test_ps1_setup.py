"""apply.ps1 and undo.ps1 run start to end against a fake TV (no adb, no network, no real TV).

Runs with Windows PowerShell 5.1 or PowerShell 7, whichever COUCH_PS names or the computer has;
skipped where there is neither.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PS = os.environ.get("COUCH_PS") or shutil.which("pwsh") or shutil.which("powershell")

FAKE_TVADB = r'''
import os
import sys

a = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(" ".join(a) + "\n")
print("warning: reconnecting", file=sys.stderr)   # stderr must not stop the script
if a[0] != "shell":
    sys.exit(0)
c = a[1]
if c == "pm list packages":
    for p in ("com.google.android.apps.tv.launcherx", "com.google.android.apps.tv.dreamx",
              "com.example.ads", "app.couchtv.launcher"):
        print("package:" + p)
elif "query-activities" in c or "resolve-activity" in c:
    print("com.google.android.apps.tv.launcherx/.home.HomeActivity")
elif "get-default-launcher" in c:
    print("Launcher: ComponentInfo{app.couchtv.launcher/app.couchtv.launcher.MainActivity}")
elif c.startswith("settings get secure enabled_accessibility"):
    print("app.couchtv.launcher/.FireWatch")
elif c.startswith("settings get secure accessibility_enabled"):
    print("1")
elif "am start" in c:
    print("Starting: Intent")
elif "mCurrentFocus" in c:
    print("mCurrentFocus=app.couchtv.launcher")
'''


@unittest.skipUnless(PS, "no PowerShell on this computer")
class PowerShellSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        for part in ("bridge", "tv-home/tools"):
            shutil.copytree(os.path.join(ROOT, part), os.path.join(self.dir, part),
                            ignore=shutil.ignore_patterns("data", "__pycache__", "config.json", "app-*", "loops"))
        with open(os.path.join(self.dir, "tv-home", "tools", "tvadb.py"), "w") as f:
            f.write(FAKE_TVADB)
        open(os.path.join(self.dir, "fake.apk"), "w").close()
        self.log = os.path.join(self.dir, "calls.log")

    def run_script(self, name):
        env = dict(os.environ, TV_IP="192.0.2.1", APK=os.path.join(self.dir, "fake.apk"),
                   PY=sys.executable, EXTRA_OFF="com.example.ads", FAKE_LOG=self.log)
        for k in ("TV_ID", "TV_NAME", "BRIDGE_URL", "PRIVACY", "DRY_RUN", "KEEP_AMBIENT",
                  "PAUSE_UPDATES", "APP_PICKS", "SCREEN_TIME", "PSModulePath"):
            env.pop(k, None)
        r = subprocess.run([PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            os.path.join(self.dir, "tv-home", "tools", name)],
                           cwd=self.dir, env=env, capture_output=True, text=True, timeout=240)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])
        with open(self.log) as f:
            calls = f.read().splitlines()
        os.remove(self.log)
        return calls

    def test_apply_then_undo(self):
        calls = self.run_script("apply.ps1")
        self.assertIn("shell pm disable-user --user 0 com.example.ads", calls)
        self.assertNotIn("shell pm disable-user --user 0 com.google.android.apps.tv.launcherx", calls)
        start = [c for c in calls if "am start" in c]
        self.assertTrue(start and "--es config_b64 " in start[0] and "--es key " in start[0], start)

        calls = self.run_script("undo.ps1")
        self.assertIn("shell pm enable com.example.ads", calls)
        self.assertIn("shell cmd package set-home-activity com.google.android.apps.tv.launcherx/.home.HomeActivity", calls)


if __name__ == "__main__":
    unittest.main()
