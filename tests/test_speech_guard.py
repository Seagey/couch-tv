"""Checks for #407 speech-recognition guards in MainActivity.kt and reminders.js."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN = (ROOT / "tv-home/android/app/src/main/java/app/couchtv/launcher/MainActivity.kt").read_text(encoding="utf-8")
REM = (ROOT / "tv-home/web/reminders.js").read_text(encoding="utf-8")

assert "private var listeningSpeech = false" in MAIN, "listeningSpeech flag missing"
assert "if (listeningSpeech) return true" in MAIN, "re-entry guard missing in listen()"
assert "EXTRA_CALLING_PACKAGE, packageName" in MAIN, "EXTRA_CALLING_PACKAGE missing in speechIntent()"
assert "listeningSpeech = false" in MAIN, "listeningSpeech must be reset after result/error"
assert "if (st && st.listening) return;" in REM, "reminders.js must ignore duplicate listen() while active"

print("test_speech_guard.py passed.")
