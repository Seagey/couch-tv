"""The TV's saved copy of the bridge's home does not hold pictures the app has inside it already (24 Dec 2026)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "tv-home/android/app/src/main/java/app/couchtv/launcher/MainActivity.kt").read_text(encoding="utf-8")


def body(start):
    s = SRC[SRC.index(start):]
    return s[:s.index("\n    }\n")]


sync, inapp, serve = body("private fun syncOffline"), body("private fun inApp"), body("private fun offlineFileRaw")
assert "if (inApp(rel," in sync, "a picture the app has is not fetched again"
assert 'getInt("offline_app", 0) == BuildConfig.VERSION_CODE' in sync and 'putInt("offline_app"' in sync, "an app update looks again"
assert "available().toLong() == size" in inapp, "only the same size counts as the same picture"
for ext in ("js", "css", "html", "json"):
    assert '"%s"' % ext not in inapp, "the page's own code is always the bridge's: " + ext
assert "if (text) notFound() else try" in serve, "missing pictures come from the app, missing code never does"
print("test_saved_copy_no_doubles.py passed.")
