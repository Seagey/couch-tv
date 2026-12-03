"""connect(thing): what is automatic and what needs the person once, per kind.

Nothing here runs on import. connect() only does network work for Home Assistant (builds the sign in
page address, no request) and, when finish=True, Hue (the existing smarthome.hue_pair, which the person
starts after pressing the bridge button).

Result: {kind, ok, status: "connected" | "needs_step" | "found" | "todo", automatic: [words], person: label or None,
         action, open_url (local only, removed by public())}
"""
from . import finder as _scan


def _result(kind, status, automatic, step=None, **extra):
    r = {"kind": kind, "ok": status != "todo", "status": status, "automatic": automatic,
         "person": step["label"] if step else None, "action": step["action"] if step else None}
    r.update(extra)
    return r


def TODO_control_speakers_without_home_assistant(thing):
    """TODO (new device code needed): Sonos, Chromecast and AirPlay are found and their names are
    reported, but nothing in Setup plays to them yet. Real control means a Sonos local API client,
    a Cast v2 client and an AirPlay 2 sender, or going through Home Assistant. Not built."""
    return {"done": False, "todo": "speaker control"}


def TODO_commission_matter_from_scan(thing, code):
    """TODO: smarthome.matter_add(code) already commissions through Home Assistant once a pairing code
    is typed. Starting that from a scan result (picking the waiting device without the code typed
    first) needs the integrator to pass the code in. Not wired here."""
    return {"done": False, "todo": "matter from scan"}


def connect(thing, port=None, finish=False, smarthome=None, token=None, report=None):
    kind = (thing or {}).get("kind")
    if smarthome is None:
        from .. import smarthome as smarthome
    if (thing or {}).get("state") == "connected":
        return _result(kind, "connected", ["Already connected"])
    if kind == "home_assistant":
        base = (thing.get("local") or {}).get("base") or thing.get("address")
        if not port:
            return _result(kind, "needs_step", ["Found it on your Wi-Fi"], _scan.STEPS[kind])
        url = smarthome.ha_start(base, port)     # builds the sign in address, sends nothing
        return _result(kind, "needs_step", ["Found it on your Wi-Fi", "We make the long lived key and finish"],
                       _scan.STEPS[kind], open_url=url)
    if kind == "hue":
        if not finish:
            return _result(kind, "needs_step", ["Found the bridge", "We finish once the button is pressed"], _scan.STEPS[kind])
        smarthome.hue_pair(thing.get("address"))   # may raise TvError: the button was not pressed
        return _result(kind, "connected", ["Bridge paired", "Lights listed"])
    if kind in ("sonos", "chromecast", "airplay"):
        if kind == "airplay" and token and report:
            report(token, list(thing.get("devices") or []))      # names only
        TODO_control_speakers_without_home_assistant(thing)
        return _result(kind, "found", ["Found on your Wi-Fi", "Couch TV cannot play to it yet without Home Assistant"])
    if kind == "matter":
        return _result(kind, "needs_step" if thing.get("step") else "connected",
                       ["Found on your Wi-Fi"], thing.get("step"))
    if kind == "airtouch":
        try:
            smarthome.airtouch_use(thing.get("address"))    # reads the zones; only a success is "connected"
            return _result(kind, "connected", ["Found on your Wi-Fi", "Zones read"])
        except Exception:
            return _result(kind, "found", ["Found on your Wi-Fi"])
    return _result(kind, "todo", [])


def public_result(r):
    """A connect result that may leave the computer."""
    return {k: v for k, v in r.items() if k != "open_url"}
