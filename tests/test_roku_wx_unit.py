"""Verify Roku HomeScene.brs applies home.wx_unit with settings taking precedence (#307)."""
from pathlib import Path

src = Path("roku/channel/components/HomeScene.brs").read_text(encoding="utf-8")

assert "m.wxUnitBySettings = false" in src, "init() should initialize m.wxUnitBySettings"
assert 'if j.home.wx_unit = "f" then m.fahrenheit = true' in src, "config should apply home.wx_unit = f"
assert 'if j.home.wx_unit = "c" then m.fahrenheit = false' in src, "config should apply home.wx_unit = c"
assert "if not m.wxUnitBySettings" in src, "config should not override settings wx_unit"
assert 'if s.wx_unit = "f" or s.wx_unit = "c" then m.wxUnitBySettings = true' in src, (
    "applySettings should lock wx_unit when set on TV"
)
assert 'if j.home.wx_unit = "f" or j.home.wx_unit = "c" then drawDate()' in src, (
    "config wx_unit change should redraw date/weather"
)

print("test_roku_wx_unit.py passed.")
