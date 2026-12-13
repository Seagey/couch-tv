"""Where this copy of Setup is running from (3 Dec 2026, owner test).

A Mac app opened straight from Downloads is run from a hidden temporary copy ("App Translocation"): its path changes
and goes away, so a login item or a link that points at it breaks. The fix is the person's, one move: drag Couch TV
Setup to Applications. This only says whether that is needed, in one line.
"""
import sys
from pathlib import Path

LINE = "Move Couch TV Setup to your Applications folder, then open it from there."


def _disk_image(volume):
    """True when /Volumes/<name> is a mounted disk image (a .dmg), not a USB drive or a network share. Asks macOS (diskutil)."""
    import plistlib
    import subprocess
    try:
        out = subprocess.run(["/usr/sbin/diskutil", "info", "-plist", volume], capture_output=True, timeout=5).stdout
        info = plistlib.loads(out)
    except Exception:
        return False
    return str(info.get("BusProtocol") or "") == "Disk Image" or bool(info.get("VirtualOrPhysical") == "Virtual" and info.get("Internal") is False and "Disk Image" in str(info.get("MediaName") or ""))


def needs_move(path=None, platform=None, home=None, disk_image=None):
    """Translocated (macOS's hidden temporary copy), run from a mounted disk image, or run from Downloads. A plain drive under /Volumes
    is fine. disk_image: how to tell a mounted .dmg (the tests pass their own)."""
    plat = platform or sys.platform
    if plat != "darwin":
        return False
    p = str(path if path is not None else getattr(sys, "executable", "") if getattr(sys, "frozen", False) else "")
    if not p:
        return False
    if "/AppTranslocation/" in p:
        return True
    if p.startswith("/Volumes/"):
        vol = "/Volumes/" + p[len("/Volumes/"):].split("/", 1)[0]
        return bool((disk_image or _disk_image)(vol))
    down = (str(home) if home else str(Path.home())).rstrip("/") + "/Downloads/"   # a plain string: Path() would turn "/" into "\" when the tests run on Windows
    return p.startswith(down)


TEMP_PARTS = ("/AppTranslocation/", "/private/var/folders/", "/var/folders/", "/private/tmp/", "/tmp/")


def temporary(path):
    """True when a program path is a copy that goes away: macOS's translocated copy, or a temporary folder (an unpacked zip
    in /var/folders or /tmp). A login item must never point there (8 Dec 2026: a signing check's unpacked copy started the
    Helper, the Helper wrote its own path into the login item, and the next login found nothing to start)."""
    p = str(path or "")
    return any(p.startswith(t) or (t == "/AppTranslocation/" and t in p) for t in TEMP_PARTS)


def info(path=None, platform=None, home=None):
    return {"move": needs_move(path, platform, home), "line": LINE}
