"""The progress bar on the black start screen (StartBar.kt): shown only while the app starts, and never left behind."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "tv-home", "android", "app", "src", "main", "java", "app", "couchtv", "launcher")


def read(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


HOME, BAR = read(SRC, "MainActivity.kt"), read(SRC, "StartBar.kt")


def body(name):
    at = HOME.index(name)
    return HOME[at:HOME.index("\n    }\n", at)]


assert HOME.count("showStartBar()") == 2 and "showStartBar()" in body("override fun onCreate("), "only as the app starts"
assert "START_BAR_MAX_MS" in body("private fun showStartBar()"), "it goes by itself, whatever the page does"
for name in ("private fun showStarting()", "private fun showFallback()"):
    assert "dropStartBar()" in body(name), name + " takes its place"
assert "isFocusable = false" in BAR and "setBackground" not in BAR, "never takes the remote or hides the home"
page = read(ROOT, "tv-home", "web", "home-in.js") + read(ROOT, "tv-home", "web", "index.html")
assert "home-wait" in BAR and "home-wait" in page and 'id="grid"' in page and 'id="scenes"' in page, "the page it asks about"
print("test_start_bar.py passed.")
