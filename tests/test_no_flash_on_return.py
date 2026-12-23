"""Back or Home into Couch TV shows the home at once, never a plain coloured screen (24 Dec 2026).

Both Android homes lay a picture of the home over the page while it is out of sight, and take it away once the live
page has drawn. The on-TV app's ground was a dark green (#0D1E19) that showed on every return on a TV short of memory.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ONTV = (ROOT / "on-tv/android/app/src/main/java/dev/couchtv/ontv/HomeActivity.kt").read_text(encoding="utf-8")
HOME = (ROOT / "tv-home/android/app/src/main/java/app/couchtv/launcher/MainActivity.kt").read_text(encoding="utf-8")


def body(src, start):
    i = src.index(start)
    j = src.find("\n    }\n", i)
    return src[i:j]


for app in ("on-tv", "tv-home"):
    css = (ROOT / app / "android/app/src/main/res/values/styles.xml").read_text(encoding="utf-8")
    assert re.search(r'<color name="ground">#FF000000</color>', css), app + ": the window's ground is black"
    assert '<item name="android:windowAnimationStyle">@null</item>' in css, app + ": no window animation through the ground"
for name, src in (("on-TV app", ONTV), ("TV home app", HOME)):
    assert "0D1E19" not in src.upper(), name + ": no dark green ground"

# on-TV app: a released page leaves the picture in place, never a plain view instead of the whole screen
release = body(ONTV, "private fun release()")
assert "root.removeView(w)" in release and "setContentView" not in release, "release keeps the picture"
assert ONTV.count("setContentView(") == 1, "one container for the page and the picture"
assert "front = false; takeCopy()" in ONTV, "the picture is taken as the home is left"
assert "stopped = true; layCover()" in ONTV, "and laid over the page once it is out of sight"
assert "uncoverWhenDrawn()" in body(ONTV, "override fun onResume()")[:300], "it goes when the page has drawn"
assert "home-wait" in ONTV and "COVER_MAX_MS" in ONTV, "it waits for a fresh page, with a limit"
assert "isInteractive == false" in body(ONTV, "private fun layCover()"), "no old clock after the TV was off"

# TV home app: the same, except with the aerial clips on, which make their own copy
assert "copyLeft()" in body(HOME, "override fun onPause()"), "the picture is taken as the home is left"
assert "aerialFolder() != null" in body(HOME, "private fun copyLeft()"), "the aerial clips keep their own copy"
assert "isInteractive == false" in body(HOME, "private fun layLeft()"), "no old clock after the TV was off"

# both wait for the scene's photos to be decoded again, or a slow TV shows the plain page after the picture
for name, src in (("on-TV app", ONTV), ("TV home app", HOME)):
    assert "i.decode()" in src and "evaluateJavascript(pageShown(" in src, name + ": waits for the photos"

print("test_no_flash_on_return.py passed.")
