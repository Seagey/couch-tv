"""Things that come from the account: shown as connected with no network work."""


def _names(v):
    out = []
    for x in v or []:
        n = x.get("name") or x.get("label") or x.get("title") if isinstance(x, dict) else x
        n = " ".join(str(n or "").split())[:40]
        if n:
            out.append(n)
    return out


def _item(kind, name, count=1, detail=None, devices=()):
    return {"kind": kind, "name": name, "count": count, "devices": list(devices), "address": None, "local": {},
            "state": "connected", "step": None, "detail": detail}


def from_account(account):
    """account: a plain dict from the signed-in account. Keys read (all optional):
    calendars (list of names or {name}), calendar_link (bool), calendar_events (int),
    town (text or {name}), people (list of names or {name}), guest_wifi (bool or {name}), tv_name.
    Calendar links, Wi-Fi passwords and addresses are never read, only whether they exist."""
    a = account if isinstance(account, dict) else {}
    out = []
    cals = _names(a.get("calendars"))
    if cals or a.get("calendar_link"):
        ev = a.get("calendar_events")
        detail = "%d events" % ev if isinstance(ev, int) and ev >= 0 else "From your account"
        out.append(_item("calendar", "Calendar", max(1, len(cals)), detail, cals))
    town = a.get("town")
    town = town.get("name") if isinstance(town, dict) else town
    town = " ".join(str(town or "").split())[:60]
    if town:
        out.append(_item("town", "Your town: " + town, 1, "From your account"))
    people = _names(a.get("people"))
    if people:
        out.append(_item("people", "People: " + ", ".join(people[:6]), len(people), "From your account", people))
    if a.get("guest_wifi"):
        out.append(_item("guest_wifi", "Guest Wi-Fi", 1, "From your account"))
    tv = " ".join(str(a.get("tv_name") or "").split())[:40]
    if tv:
        out.append(_item("tv", tv, 1, "Linked"))
    return out
