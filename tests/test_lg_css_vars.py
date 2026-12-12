"""lg/build.py writes plain values before var() for webOS 3.x (Chrome 38 has no CSS variables)."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parents[1] / "lg"))
import build

CSS = """:root { --safe-x: 5rem; --ease: ease; --tint: red; }
.top { left: var(--safe-x); right: var(--safe-x); top: calc(var(--safe-x) + 1rem); }
.a { transition: opacity 1s var(--ease); }
.b { color: var(--kid); background: var(--tint); }
.c { --tint: blue; }
"""


class CssVarFallbacks(unittest.TestCase):
    def test_constants_get_a_plain_value_first(self):
        out = build.css_var_fallbacks(CSS)
        self.assertIn("left: 5rem; left: var(--safe-x);", out)
        self.assertIn("top: calc(5rem + 1rem); top: calc(var(--safe-x) + 1rem);", out)
        self.assertIn("transition: opacity 1s ease; transition: opacity 1s var(--ease);", out)

    def test_runtime_and_overridden_vars_are_left_alone(self):
        out = build.css_var_fallbacks(CSS)
        self.assertIn(".b { color: var(--kid); background: var(--tint); }", out)   # --kid set by JS, --tint redefined

    def test_real_app_css_keeps_every_var(self):
        css = (Path(__file__).parents[1] / "tv-home" / "web" / "app.css").read_text()
        out = build.css_var_fallbacks(css)
        self.assertEqual(out.count("var("), css.count("var("))
        self.assertIn("top: 3.75rem; top: var(--safe-y);", out)
        # the text colours too, though the Loop look changes them: without one the dock icons do not show
        self.assertIn("stroke: #f5f5f7; stroke: var(--text);", out)


class FontWeightFallbacks(unittest.TestCase):
    """webOS 3.x and 4.x (Chrome 38, 53) only know font-weight in hundreds."""
    def test_in_between_weights_get_the_nearest_hundred_first(self):
        out = build.font_weight_fallbacks(".a { font-weight: 620; } .b{font-weight:650} .c { font-weight: 250 !important; }")
        self.assertIn("font-weight: 600; font-weight: 620;", out)
        self.assertIn("font-weight: 600; font-weight:650}", out)
        self.assertIn("font-weight: 200 !important; font-weight: 250 !important;", out)

    def test_hundreds_and_the_font_face_range_are_left_alone(self):
        css = '@font-face { font-family: "Inter"; font-weight: 100 900; }\n.a { font-weight: 600; }'
        self.assertEqual(build.font_weight_fallbacks(css), css)


if __name__ == "__main__":
    unittest.main()
