"""Verify MainActivity.openInput scopes Fire TV passthrough intents to the input package (#265)."""
from pathlib import Path

src = Path("tv-home/android/app/src/main/java/app/couchtv/launcher/MainActivity.kt").read_text(encoding="utf-8")

start = src.index("fun openInput(id: String): Boolean")
end = src.index("fun openSettingsScreen(which: String): Boolean", start)
body = src[start:end]

assert "FireWatch.connected" in body, "openInput must gate the direct input package attempt on FireWatch.connected"
assert "id.substringBefore('/')" in body, "openInput must derive the input package from the TV input id"
assert ".setPackage(inputPkg)" in body, "openInput must scope the direct intent to the input package"
assert "Intent(Intent.ACTION_VIEW, uri)" in body, "openInput must keep the fallback ACTION_VIEW passthrough intent"
assert "inputsIntent()?.let { start(it) } ?: false" in body, "openInput must keep the inputsIntent fallback"

print("test_firetv_hdmi_input.py passed.")
