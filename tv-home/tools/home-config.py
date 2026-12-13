"""Print the TV home's settings from config.json (the same parts the bridge serves as /tv/config.js),
base64 encoded, for apply.sh to hand to the app on the TV. The app keeps them and uses them for the
copy of the home it carries inside it (option A, or when the computer is off).

Usage: .venv/bin/python tv-home/tools/home-config.py [--json]     (COUCH_CONFIG picks another file)
Never contains secrets: only people, weather, the home's look and each TV's quick buttons. A kids
profile's parent PIN goes as a salted hash only. Each kids shelf show is looked up on JustWatch here
(the TV has no computer to ask later) for its poster and the link that opens it; --no-lookup skips that.

       .venv/bin/python tv-home/tools/home-config.py --ha [--check]
The smart home section ("home_assistant" in config.json, docs/CONFIG.md), base64 encoded, for
apply.sh to hand to the app on its own ("ha_b64"); the app keeps it apart from the page. Prints
"none" when smart home is off, missing or not filled in. This one DOES hold the Home Assistant
token (from HOME_ASSISTANT_TOKEN in .env, else "token" in the section), so it is never printed
to the screen by apply.sh and never written to a file. --check prints only what is set up, no
token, and "doorbell" on its own line when there is a doorbell (apply.sh uses that).

       .venv/bin/python tv-home/tools/home-config.py --twitch
Live now's Twitch app key (home.twitch_live, docs/CONFIG.md), base64 encoded, for apply.sh to hand
to the app on its own ("twitch_b64"), the same way: never in the page's settings. It holds the key
(TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET from .env, else "client_id" and "client_secret" in an
older home.twitch_live), so the same rules: never printed by apply.sh, never written to a file.
Prints "none" when Live now is off or there is no key, which takes a kept key off the TV.
"""
import base64
import json
import os
import re
import sys
from urllib.parse import urlsplit

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "bridge"))
import config  # noqa: E402

ENTITY = {
    "climate": re.compile(r"^climate\.[a-z0-9_]{1,64}$"),
    "scenes": re.compile(r"^(scene|script)\.[a-z0-9_]{1,64}$"),
    "doorbell": re.compile(r"^(binary_sensor|input_boolean|event)\.[a-z0-9_]{1,64}$"),
    "camera": re.compile(r"^camera\.[a-z0-9_]{1,64}$"),
    # the smart home widgets (Control Centre, camera, sensor, energy, speakers). Never lock.*,
    # alarm_control_panel.* or anything else that opens the house: those are refused here and on the TV
    "controls": re.compile(r"^(light|switch|fan|cover)\.[a-z0-9_]{1,64}$"),
    "cameras": re.compile(r"^camera\.[a-z0-9_]{1,64}$"),
    "sensors": re.compile(r"^sensor\.[a-z0-9_]{1,64}$"),
    "speakers": re.compile(r"^media_player\.[a-z0-9_]{1,64}$"),
}
# a garage door, gate, front door, lock or alarm as a switch, blind, script or scene: refused by its name
# too, the same test as the TV's (HomeAssistant.kt and bridge/smarthome.py OPENS_HOUSE); the TV also
# refuses a blind Home Assistant calls a garage door, gate or door, whatever its name
# joined words count (frontgate, backdoor, smartlock, unlock), harmless ones do not (gateway, doorbell,
# indoor, outdoor, clock, block); tests/fixtures/opens_house_ids.json holds the ids every copy is tested with
OPENS_THE_HOUSE = re.compile(r"^(cover|switch|script|scene)\.[a-z0-9_]*(garage|gate(?!way)|(?<![._]in)(?<![._]out)door(?!bell)|(?<![._]c)(?<![._]b)lock|alarm|disarm)[a-z0-9_]*$")


def smart_home():
    """The checked section, or None when smart home is off. Bad entries are dropped with a note."""
    ha = config.CONFIG.get("home_assistant")
    if not isinstance(ha, dict) or ha.get("enabled") is False:
        return None
    url = str(ha.get("url") or "").strip().rstrip("/")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query:
        print("home-config: home_assistant.url must look like http://homeassistant.local:8123, smart home stays off",
              file=sys.stderr)
        return None
    token = (os.environ.get("HOME_ASSISTANT_TOKEN") or str(ha.get("token") or "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{20,1024}", token):
        print("home-config: no Home Assistant token (HOME_ASSISTANT_TOKEN in .env), smart home stays off",
              file=sys.stderr)
        return None

    def named(key, most):
        out = []
        for x in ha.get(key) or []:
            x = {"entity": x} if isinstance(x, str) else x
            ent = str((x or {}).get("entity") or "").strip()
            if not ENTITY[key].match(ent):
                print(f"home-config: skipping {key} entry {ent or '(empty)'!r}: not a {key} entity id", file=sys.stderr)
                continue
            if key in ("controls", "scenes") and OPENS_THE_HOUSE.search(ent):
                print(f"home-config: skipping {ent!r}: nothing that opens the house goes on the TV", file=sys.stderr)
                continue
            out.append({"entity": ent, "name": str(x.get("name") or "").strip()[:40]})
        return out[:most]

    out = {"url": url, "token": token, "climate": named("climate", 8), "scenes": named("scenes", 10)}
    bell = ha.get("doorbell")
    if isinstance(bell, dict) and bell.get("entity"):
        ent, cam = str(bell.get("entity")).strip(), str(bell.get("camera") or "").strip()
        if not ENTITY["doorbell"].match(ent) or (cam and not ENTITY["camera"].match(cam)):
            print("home-config: skipping the doorbell: entity must be binary_sensor., input_boolean. or event., "
                  "camera must be camera.", file=sys.stderr)
        else:
            out["doorbell"] = {"entity": ent, "camera": cam, "name": str(bell.get("name") or "").strip()[:40]}
    for key, most in (("controls", 16), ("cameras", 4), ("sensors", 8), ("speakers", 6)):
        found = named(key, most)
        if found:
            out[key] = found
    energy = ha.get("energy")
    if isinstance(energy, dict) and energy.get("entity"):
        ent, bat = str(energy.get("entity")).strip(), str(energy.get("battery") or "").strip()
        if not ENTITY["sensors"].match(ent) or (bat and not ENTITY["sensors"].match(bat)):
            print("home-config: skipping energy: entity and battery must be sensor.", file=sys.stderr)
        else:
            out["energy"] = {"entity": ent, "name": str(energy.get("name") or "").strip()[:40]}
            if bat:
                out["energy"]["battery"] = bat
    if not out["climate"] and not out["scenes"] and not any(k in out for k in ("doorbell", "controls", "cameras", "sensors", "speakers", "energy")):
        return None
    return out


def summary(ha):
    """The one line apply.sh prints: what is set up, never the address or the token."""
    parts = [f"{len(ha['climate'])} climate", f"{len(ha['scenes'])} scenes"]
    for key, word in (("controls", "controls"), ("cameras", "cameras"), ("sensors", "sensors"), ("speakers", "speakers")):
        if ha.get(key):
            parts.append(f"{len(ha[key])} {word}")
    if "energy" in ha:
        parts.append("energy")
    if "doorbell" in ha:
        parts.append("doorbell")
    return "smart home: " + ", ".join(parts)


if "--key" in sys.argv:
    print(config.PAIRING_KEY)
    sys.exit(0)


if "--ha" in sys.argv:
    ha = smart_home()
    if "--check" in sys.argv:
        if ha:
            print(summary(ha))
            if "doorbell" in ha:
                print("doorbell")
        else:
            print("smart home: off")
    else:
        print(base64.b64encode(json.dumps(ha, separators=(",", ":")).encode()).decode() if ha else "none")
    sys.exit(0)

def twitch_key():
    """{"client_id", "client_secret"} for Live now, or None when it is off or there is no key."""
    t = (config.CONFIG.get("home") or {}).get("twitch_live")
    if not config._twitch_live(t):   # no channels or switched off: no key on the TV either
        return None
    cid = (os.environ.get("TWITCH_CLIENT_ID") or str(t.get("client_id") or "")).strip()
    secret = (os.environ.get("TWITCH_CLIENT_SECRET") or str(t.get("client_secret") or "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9]{10,64}", cid) or not re.fullmatch(r"[A-Za-z0-9]{10,64}", secret):
        print("home-config: no Twitch app key (TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET in .env), Live now stays off",
              file=sys.stderr)
        return None
    return {"client_id": cid, "client_secret": secret}


if "--twitch" in sys.argv:
    tw = twitch_key()
    print(base64.b64encode(json.dumps(tw, separators=(",", ":")).encode()).decode() if tw else "none")
    sys.exit(0)


async def bake_kids(people):
    """Kids mode with no computer (option A): look each shelf show up now, on this computer, and
    hand the TV the app and link that open it, and its poster. A show that is not found still goes
    on the shelf; it opens its app (or says it cannot) instead of the show."""
    import asyncio
    import finder
    import kids
    for p in people:
        for show in (p.get("kids_mode") or {}).get("shows") or []:
            try:
                best, _ = await asyncio.wait_for(finder.find(show["title"]), 20)
                if not best or finder._norm(best["title"]) != finder._norm(show["title"]):
                    print(f"home-config: kids shelf: {show['title']!r} not found, it will open its app only",
                          file=sys.stderr)
                    continue
                show.setdefault("poster", best.get("poster"))
                show.setdefault("backdrop", best.get("backdrop"))
                ep = None
                if show.get("season") and best.get("type") == "tv":
                    ep = await finder.episode_providers(best["jw_id"], show["season"], show.get("episode"))
                got = kids.link_for(best, show, ep)
                if got and not show.get("link"):
                    show.update({k: v for k, v in got.items() if v})
                    app = kids.apps.BY_ID.get(got["service"])
                    if app:
                        show["app"] = {"id": app["id"], "name": app["name"], "package": app["package"]}
            except Exception as e:
                print(f"home-config: kids shelf: could not look up {show['title']!r} ({e})", file=sys.stderr)
    if finder._session and not finder._session.closed:
        await finder._session.close()


pub = config.public()
pub["ask"] = {"enabled": False}
if "--no-lookup" not in sys.argv and any(p.get("kids_mode") for p in pub["people"]):
    import asyncio
    asyncio.run(bake_kids(pub["people"]))
text = json.dumps(pub, separators=(",", ":"))
print(text if "--json" in sys.argv else base64.b64encode(text.encode()).decode())
