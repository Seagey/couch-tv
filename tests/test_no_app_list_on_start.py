"""A slow start never puts the plain app list over the home (living room TV after a restart, 24 Dec 2026)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "tv-home/android/app/src/main/java/app/couchtv/launcher/MainActivity.kt").read_text(encoding="utf-8")
show = SRC[SRC.index("private fun showWeb(base: String)"):]
show = show[:show.index("\n    }\n")]

assert "pageReady || pageDrawn || loadFailed || offline" in show, "a page that is on screen is left alone"
assert "if (hasOffline()) { showOffline()" in show, "a page that does not come makes way for the saved copy, not the app list"
commit = SRC[SRC.index("override fun onPageCommitVisible"):][:400]
assert "pageDrawn = true" in commit and "removeFallback()" in commit and "removeStarting()" in commit, "drawn: nothing stays on top"
setter = SRC[SRC.index("private var pageReady = false"):][:160]
assert "if (!value) wakeFrame = null" in setter, "pageReady keeps its own setter"
print("test_no_app_list_on_start.py passed.")
