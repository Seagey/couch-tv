"""What the Setup home screen's TV card says (mockup 08, 3 Dec 2026).

The Update button shows ONLY when Couch TV on the TV is older than the newest release, or older than the version
this Setup needs for its direct features (direct.CHECK_INBOX_MIN). Otherwise the card says "Couch TV is up to date".
When the version of the TV or of the newest release is not known, the card says nothing about versions and has no button.
"""
import re
import time

_CACHE = {"at": 0.0, "tag": None, "failed_at": -1e9}
CACHE_S = 600
FAILED_S = 300     # after a failed look, no new look for five minutes (the home screen asks often; GitHub limits it)


def parse(v):
    """(major, minor, patch) from "0.13.20" or "v0.13.20", or None."""
    m = re.match(r"^v?(\d+)\.(\d+)(?:\.(\d+))?", str(v or ""))
    return tuple(int(x or 0) for x in m.groups()) if m else None


def status(installed, latest, minimum=None):
    """{state, update, required, installed, latest, line}. state: "current", "update", "required" or "unknown"."""
    have, new = parse(installed), parse(latest)
    out = {"installed": str(installed) if installed else None, "latest": str(latest) if latest else None,
           "update": False, "required": False, "state": "unknown", "line": "Couch TV is on this TV"}
    if have is None:
        return out
    if minimum and have < tuple(minimum):
        out.update(update=True, required=True, state="required", line="Couch TV needs an update")
    elif new and have < new:
        out.update(update=True, state="update", line="A new version is ready")
    elif new:
        out.update(state="current", line="Couch TV is up to date")
    return out


def latest_tag(get=None, now=time.time):
    """The newest release's tag, kept for ten minutes. None when it cannot be read (offline): no button then."""
    if _CACHE["tag"] and now() - _CACHE["at"] < CACHE_S:
        return _CACHE["tag"]
    if now() - _CACHE["failed_at"] < FAILED_S:
        return _CACHE["tag"]
    try:
        if get is None:
            from . import release
            get = release.latest
        tag = (get() or {}).get("tag_name")
    except Exception:
        _CACHE["failed_at"] = now()
        return None
    if tag:
        _CACHE.update(at=now(), tag=str(tag))
    return _CACHE["tag"]


def reset():
    _CACHE.update(at=0.0, tag=None, failed_at=-1e9)
