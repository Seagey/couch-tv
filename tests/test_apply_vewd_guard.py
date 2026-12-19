"""Check that apply.sh's needed() refuses to disable com.vewd.* packages (#260)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPLY = (ROOT / "tv-home/tools/apply.sh").read_text(encoding="utf-8")

assert "needed()" in APPLY, "needed() function must exist"
needed_block = APPLY.split("needed() {")[1].split("\n}\n")[0]
assert "com.vewd.*" in needed_block, "needed() must protect com.vewd.* (Sony AirPlay crash loop, #260)"

print("test_apply_vewd_guard.py passed.")
