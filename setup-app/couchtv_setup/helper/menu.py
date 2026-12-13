"""The menu bar and tray menu as plain data, so the Mac, Windows and Linux trays and the browser page
show the same thing, and a test can check it without any tray library.

State (from helper.status.snapshot):
    {"running": bool, "paused": bool, "port": 5400, "tvs": [{"name", "kind", "ready": bool}], "autostart": bool,
     "update": {"state": "up_to_date" | "downloading" | "ready" | "error", "version": "0.13.14"} or None,
     "awake": {"needed": bool, "allow_sleep": bool} or None}
Items: {"id", "label", "enabled", "checked"} or {"id": "-"} for a separator. Lines are 14 words or fewer.
"""

KIND_NAMES = {"android": "Google TV", "samsung": "Samsung", "lg": "LG", "roku": "Roku", "fire": "Fire TV", "vidaa": "VIDAA",
              "panasonic": "Panasonic", "philips": "Philips", "vizio": "VIZIO", "tivo": "TiVo OS"}
STUDIO_URL = "https://couchtv.joshuaseage.com"


def _link_row(tv, state):
    """The helper's own look at this TV's link (state["wake"]), matched by address, else by name."""
    for w in state.get("wake") or []:
        if (tv.get("ip") and w.get("ip") == tv.get("ip")) or (not tv.get("ip") and w.get("name") and w.get("name") == tv.get("name")):
            return w
    return None


def tv_status(tv, state=None):
    """ready | connect (the TV turned this computer's key down) | asleep | waiting | down. Only "ready" counts as connected:
    a TV that answers on its port but turned the key down, is asleep or is still being found is never ready."""
    link = ((_link_row(tv, state or {}) or {}).get("state") or "")
    if link == "rejected":
        return "connect"
    if link == "asleep":
        return "asleep"
    if link == "reconnecting":
        return "waiting"
    return "ready" if tv.get("ready") else "down"


def dot(state):
    """green: running with every TV reachable. amber: running, a TV unreachable. grey: paused or starting."""
    if state.get("paused") or not state.get("running"):
        return "grey"
    return "green" if all(tv_status(t, state) == "ready" for t in state.get("tvs") or []) else "amber"


def headline(state):
    n = len(state.get("tvs") or [])
    ready = sum(1 for t in state.get("tvs") or [] if tv_status(t, state) == "ready")
    if state.get("paused"):
        return "Paused"
    if not state.get("running"):
        return "Starting"
    if not n:
        return "Running. No TV added."
    if ready == n:
        return "Running. %d TV%s connected." % (n, "" if n == 1 else "s")
    return "Running. %d of %d TVs reachable." % (ready, n)


TV_WORDS = {"ready": "ready", "connect": "needs linking again", "asleep": "asleep", "waiting": "waiting for the TV", "down": "not reachable"}


def tv_line(tv, state=None):
    kind = KIND_NAMES.get(tv.get("kind"), "TV")
    return "%s: %s, %s" % (tv.get("name") or "TV", kind, TV_WORDS[tv_status(tv, state)])


def wake_line(w):
    """One plain line for a TV the helper opens Couch TV on, from what its link is doing right now."""
    name = w.get("name") or "TV"
    link = w.get("state") or w.get("link")
    if link == "rejected":
        return "%s: open Couch TV Setup and press Find the TV" % name
    if link == "reconnecting":
        if w.get("route") == "tls":
            # a restart turns Wireless debugging off or gives it a new port: the person has a step to do
            return "%s: switch Wireless debugging on again in the TV's Developer options, then press Find the TV in Couch TV Setup" % name
        return "%s: waiting for the TV to answer" % name
    if w.get("watch_off"):
        return "%s: the TV keeps switching Couch TV's Home button watch off. Open Couch TV on the TV once, or press Fix it for me" % name
    if link == "asleep":
        return "%s: asleep, ready for when it switches on" % name
    return "%s: opens Couch TV when it switches on" % name


def update_line(state):
    u = state.get("update") or {}
    s = u.get("state")
    if s == "ready":
        return "Update ready, restart"
    if s == "downloading":
        return "Downloading %s" % (u.get("version") or "the update")
    if s == "error":
        return "Could not check for updates"
    return "Up to date, %s" % (u.get("version") or "")


def build(state):
    items = [{"id": "status", "label": "Couch TV Helper", "enabled": False},
             {"id": "headline", "label": headline(state), "enabled": False}]
    for i, tv in enumerate(state.get("tvs") or []):
        items.append({"id": "tv%d" % i, "label": tv_line(tv, state), "enabled": False})
    for i, w in enumerate(state.get("wake") or []):
        items.append({"id": "wake%d" % i, "label": wake_line(w), "enabled": False})
    if state.get("bridge_note"):
        items.append({"id": "bridgenote", "label": state["bridge_note"], "enabled": False})
    items += [{"id": "-"},
              {"id": "studio", "label": "Open Couch TV Studio", "enabled": True},
              {"id": "setup", "label": "Add or change a TV...", "enabled": True},
              {"id": "autostart", "label": "Start with this computer", "enabled": True, "checked": bool(state.get("autostart"))}]
    if (state.get("awake") or {}).get("needed"):
        items.append({"id": "sleep", "label": "Let this computer sleep", "enabled": True, "checked": bool(state["awake"].get("allow_sleep"))})
    if state.get("update"):
        items.append({"id": "update", "label": update_line(state), "enabled": state["update"].get("state") == "ready"})
    items += [{"id": "-"},
              {"id": "pause", "label": "Resume the helper" if state.get("paused") else "Pause the helper", "enabled": True},
              {"id": "off", "label": "Turn off extra features...", "enabled": True},
              {"id": "remove", "label": "Remove Couch TV from this computer...", "enabled": True},
              {"id": "quit", "label": "Quit", "enabled": True}]
    return items


def labels(items):
    return [i.get("label") for i in items if i.get("id") != "-"]
