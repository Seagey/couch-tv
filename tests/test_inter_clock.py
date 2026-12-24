"""Own scenes with the Inter clock: clean digits from their own font files, the clock up to 7% from the top, and the
date line centred over a side clock (home.my_scenes clock.font, clock.y, date_align)."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bridge"))
import config  # noqa: E402

WEB = os.path.join(ROOT, "tv-home", "web")


def scene(**kw):
    return config._my_scenes([dict({"id": "beach"}, **kw)])[0]


class InterClock(unittest.TestCase):
    def test_every_weight_has_its_file(self):
        with open(os.path.join(WEB, "app.css"), encoding="utf-8") as f:
            css = f.read()
        for w in range(100, 1000, 100):
            name = "inter-clock-%d.woff2" % w
            self.assertIn("url(fonts/%s)" % name, css)
            with open(os.path.join(WEB, "fonts", name), "rb") as f:
                self.assertEqual(f.read(4), b"wOF2")
        self.assertIn('.s-mine.f-inter .gclock { font-family: "Inter Clock", "Inter"', css)

    def test_clock_near_the_top(self):
        self.assertEqual(scene(clock={"y": 0.07})["clock"]["y"], 0.07)
        self.assertNotEqual(scene(clock={"y": 0.01})["clock"].get("y"), 0.01)

    def test_date_align(self):
        self.assertEqual(scene(date_align="centre")["date_align"], "centre")
        for bad in ("left", True, None, "x"):
            self.assertNotIn("date_align", scene(date_align=bad))


if __name__ == "__main__":
    unittest.main()
