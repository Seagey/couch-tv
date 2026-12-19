"""Check that on-tv HomeActivity redraws its WebView on ACTION_SCREEN_ON (#442)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "on-tv/android/app/src/main/java/dev/couchtv/ontv/HomeActivity.kt").read_text(encoding="utf-8")

assert "registerScreenOn()" in SRC, "onCreate must call registerScreenOn()"
assert "unregisterReceiver(screenOnReceiver)" in SRC, "onDestroy must unregister screenOnReceiver"
assert "Intent.ACTION_SCREEN_ON" in SRC, "must listen for ACTION_SCREEN_ON"
assert "RECEIVER_NOT_EXPORTED" in SRC, "must use RECEIVER_NOT_EXPORTED on API 33+"
assert "if (i.action != Intent.ACTION_SCREEN_ON || !front) return" in SRC, "must guard on ACTION_SCREEN_ON and front"
assert "web?.resumeTimers()" in SRC, "must resume WebView timers"
assert "web?.onResume()" in SRC, "must resume WebView"
assert "web?.invalidate()" in SRC, "must invalidate WebView to force redraw"
assert "window.couchAway && couchAway(false); window.tv && tv.resume && tv.resume()" in SRC, "must clear away state and resume page"

print("test_ontv_screen_on.py passed.")
