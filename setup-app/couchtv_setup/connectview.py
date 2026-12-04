"""What the "Connect everything" screen shows, and what it counts (mockups 06 and 07, 3 Dec 2026).

The engine (connectall) says what it found. This turns that into honest rows for the page:
- AirTouch: one Connect button (the Smart home card's own flow). Ticked once its zones are read.
- Sonos, Chromecast, AirPlay: "Found. Plays through Home Assistant."  they play through Home Assistant, so they get no
  green tick and are never counted.
- Home Assistant "Sign in once"; Hue "Press the button on the Hue bridge"; Matter "Type its code".
- Calendar, town, people, guest Wi-Fi and the TV itself: "From your account", ticked and counted.
The count on the done screen is only what is truly connected or from the account.
"""
from . import connectall

FOUND_ONLY = ("sonos", "chromecast", "airplay")
FROM_ACCOUNT = ("calendar", "town", "people", "guest_wifi", "tv")
STEP_LABEL = {"home_assistant": "Sign in once", "hue": "Press the button on the Hue bridge", "matter": "Type its code"}
ICON = {"home_assistant": ("HA", "#18BCF2"), "hue": ("Hue", "#6B4BCF"), "sonos": ("So", "#14131A"), "chromecast": ("Cc", "#44424C"),
        "airplay": ("Ap", "#5F5D67"), "matter": ("M", "#14131A"), "airtouch": ("AT", "#11804B"), "calendar": ("Cal", "#11804B"),
        "town": ("Tn", "#F2441B"), "people": ("P", "#FFC81E"), "guest_wifi": ("Wi", "#5F5D67"), "tv": ("TV", "#9CCBF0")}


def row(t):
    """One public thing (connectall.public) as a page row: {kind, title, note, state, step, icon, colour, counted}.
    state: "connected" (green tick), "found" (a small Found pill), "needs_step" (one button), "account" (ticked, from the account)."""
    kind = t.get("kind")
    name = t.get("name") or kind
    count = t.get("count") or 1
    title = "%s (%d)" % (name, count) if kind == "sonos" and count > 1 else name
    if kind in FROM_ACCOUNT:
        state, note, step = "account", t.get("detail") or "From your account", None
    elif kind in FOUND_ONLY:
        state, note, step = "found", "Found. Plays through Home Assistant.", None
    elif kind == "airtouch" and t.get("state") != "connected":
        # AirTouch has its own Connect: the Smart home card's flow (read the zones, or add it by address)
        state, note, step = "needs_step", "Connect", {"label": "Connect", "action": "airtouch"}
    elif t.get("state") == "connected":
        state, note, step = "connected", "", None
    else:
        state, note = "needs_step", "Needs you once"
        step = {"label": STEP_LABEL.get(kind) or (t.get("step") or {}).get("label") or "Finish", "action": (t.get("step") or {}).get("action")}
    ico, colour = ICON.get(kind, ("?", "#44424C"))
    return {"kind": kind, "title": title, "name": name, "detail": t.get("detail"), "note": note, "state": state, "step": step,
            "icon": ico, "colour": colour, "counted": state in ("connected", "account")}


def rows(things):
    return [row(t) for t in things or []]


def count(rs):
    """How many things are truly connected or come from the account (found-only speakers never count)."""
    return sum(1 for r in rs if r.get("counted"))


def done_title(n):
    return "All set. Your TV has %d thing%s connected." % (n, "" if n == 1 else "s")


def account_dict(link_tv, tv_name=None):
    """What connectall.from_account reads, from what Setup already holds for the signed in account (the home pack of the linked TV).
    Never the Wi-Fi password: only whether a guest Wi-Fi exists."""
    home = (link_tv or {}).get("home") or {}
    out = {"tv_name": tv_name}
    if home.get("town"):
        out["town"] = (home["town"] or {}).get("name")
    if home.get("people"):
        out["people"] = [p.get("name") for p in home["people"] if p.get("name")]
    if home.get("wifi"):
        out["guest_wifi"] = True
    if home.get("calendars"):
        out["calendars"] = home["calendars"]
        if isinstance(home.get("calendar_events"), int):
            out["calendar_events"] = home["calendar_events"]
    return out


def combine(found, account):
    """The page's list: what the Wi-Fi scan found (public), then the account items, with the honest rows made."""
    return connectall.public(list(found or []) + connectall.from_account(account))
