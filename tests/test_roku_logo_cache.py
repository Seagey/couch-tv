"""Verify Roku HomeScene.brs caches roFileSystem logo existence checks (#307)."""
from pathlib import Path

src = Path("roku/channel/components/HomeScene.brs").read_text(encoding="utf-8")

start = src.index("function logoFor(a as Object) as String")
end = src.index("end function", start)
body = src[start:end]

assert "m.logoCache" in body, "logoFor must memoize roFileSystem lookups in m.logoCache"
assert "m.logoCache.DoesExist(a.package)" in body, "logoFor must check m.logoCache before calling roFileSystem"
assert 'm.logoCache[a.package] = CreateObject("roFileSystem").exists(file)' in body, (
    "logoFor must cache the roFileSystem.exists(file) result per package"
)

print("test_roku_logo_cache.py passed.")
