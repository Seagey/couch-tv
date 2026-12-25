"""MCP server for this home's TVs. Every tool is a thin call to the bridge HTTP API,
so the bridge stays the only thing that talks to the TV.

Registered for the workspace in .mcp.json as "tv". /api/ask also starts it for each request (stdio).
COUCH_MCP_HTTP=1 runs it as an HTTP server instead, for Home Assistant's MCP client (docs/AI-AGENT.md):
a smaller, safer tool set with a tv_ prefix, on 127.0.0.1 only.
"""
import asyncio
import functools
import json
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

from mcp.server.fastmcp import FastMCP, Image
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations

BRIDGE = os.environ.get("BRIDGE_URL", "http://127.0.0.1:5400")
ASK_ID = os.environ.get("ASK_ID")
TV_ID = os.environ.get("TV_ID")  # set by /api/ask: the TV the person asked from
# a per-question stdio child (ASK_ID, from /api/ask) is never the HTTP server, even if the variable leaks in
HTTP = os.environ.get("COUCH_MCP_HTTP") == "1" and not ASK_ID
ALLOW_POWER_OFF = os.environ.get("COUCH_MCP_ALLOW_POWER_OFF") == "1"   # HTTP only
ALLOW_SETTINGS = os.environ.get("COUCH_MCP_ALLOW_SETTINGS") == "1"     # HTTP only
try:   # the bridge's pairing key (bridge.pairing_key in config.json, or BRIDGE_KEY), if it has one
    import config
    KEY = config.PAIRING_KEY
except (Exception, SystemExit):
    KEY = os.environ.get("BRIDGE_KEY", "").strip()

mcp = FastMCP("tv", instructions=(
    "Controls this home's TVs (Android TV, Google TV) through the couch-tv bridge. "
    "Use play to put a show or film on, find to see where it streams in this home's country, key/volume/"
    "launch for remote control, now to see what is on. Never power the TV off unless asked. "
    "list_widgets and set_widget_setting read and change one widget on the TV home's design. "
    "There can be more than one TV (tvs); tools default to the TV the person asked from."))


NO_POWER_OFF = {"ok": False, "error": "Turning the TV off from here is switched off. The person can use the TV remote, "
                "or switch it on in the bridge's settings (COUCH_MCP_ALLOW_POWER_OFF=1)."}
HTTP_KEYS = set("""up down left right ok select enter back home play_pause play pause stop next previous rewind
    fast_forward volume_up volume_down mute settings menu info guide input search captions channel_up channel_down
    0 1 2 3 4 5 6 7 8 9""".split())
NO_RAW_KEY = {"ok": False, "error": "Only the keys named in tv_key work from here: " + " ".join(sorted(HTTP_KEYS)) + "."}
def _settings_targets():
    """Every name tv_launch takes for the TV's own settings: the ids, and each kind of TV's package or app id."""
    import apps
    pkgs = {apps.BY_ID["settings"]["package"], *apps.BY_ID["settings"].get("packages", [])}
    own = {k for t in (apps.TIZEN_TO_PACKAGE, apps.WEBOS_TO_PACKAGE, apps.ROKU_TO_PACKAGE) for k, v in t.items() if v in pkgs}
    # plus the stock Settings packages other builds ship that apps.py does not list
    return {"settings", "bluetooth", "network", "com.android.settings", "com.google.android.tvsettings"} | pkgs | own


SETTINGS_TARGETS = _settings_targets()
NO_SETTINGS = {"ok": False, "error": "Opening the TV's settings from here is switched off. The person can use the TV remote, "
               "or switch it on in the bridge's settings (COUCH_MCP_ALLOW_SETTINGS=1)."}
NO_LINKS = {"ok": False, "error": "Links can't be opened from here. Use an app id from tv_apps or a package name, "
            "or tv_play to put a show on."}


def call(method, path, payload=None, raw=False, tv=None, timeout=60, headers_out=None):
    tv = tv or TV_ID
    if tv:
        path += ("&" if "?" in path else "?") + urllib.parse.urlencode({"tv": tv})
    req = urllib.request.Request(BRIDGE + path, method=method)
    if ASK_ID:
        req.add_header("X-Ask-Id", ASK_ID)
    if KEY:
        req.add_header("Authorization", f"Bearer {KEY}")
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data=data, timeout=timeout) as r:
            body = r.read()
            if headers_out is not None:
                headers_out.update(r.headers)
    except urllib.error.HTTPError as e:
        body = e.read()
        if raw:
            try:
                error = json.loads(body)
                if isinstance(error, dict) and error.get("ok") is False:
                    return error
            except (ValueError, UnicodeDecodeError):
                pass
            return {"ok": False, "error": f"bridge returned HTTP {e.code}", "error_key": "err_bridge_http"}
    except urllib.error.URLError as e:
        return {"ok": False, "error": f"bridge not running ({e.reason})"}
    if raw:
        return body
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return {"ok": False, "error": body.decode(errors="replace")[:200]}


@mcp.tool()
def now(tv: str | None = None) -> dict:
    """What is on the TV right now: power, the app in front, volume, and what is playing. tv: an id from config.json (the default if left out)."""
    return call("GET", "/api/now", tv=tv)


@mcp.tool()
def play(title: str, season: int | None = None, episode: int | None = None,
         service: str | None = None, tv: str | None = None) -> dict:
    """Find a show or film and start it on the TV in the right app (looks up where it streams in
    this home's country, then opens it by deep link, or opens the app's search). `service` forces an app id,
    e.g. netflix, stan, binge, abc-iview, sbs-on-demand, disney-plus, prime-video, youtube.
    Pass season and episode only when the person said them. The answer has started=true when
    the app was seen playing; only then say it is playing."""
    payload = {"title": title}
    if season:
        payload["season"] = season
    if episode:
        payload["episode"] = episode
    if service:
        payload["service"] = service
    return call("POST", "/api/play", payload, tv=tv)


@mcp.tool()
def find(title: str, type: str | None = None) -> dict:
    """Where a show or film streams in this home's country (free, subscription, rent, buy), without playing it.
    type is "tv" or "movie" to narrow it."""
    q = {"title": title}
    if type:
        q["type"] = type
    return call("GET", "/api/find?" + urllib.parse.urlencode(q))


@mcp.tool()
def key(key: str, hold: bool = False, tv: str | None = None) -> dict:
    """Press a remote button. Keys: up down left right ok back home play_pause play pause stop
    next previous rewind fast_forward volume_up volume_down mute power settings menu info guide
    input search captions channel_up channel_down 0-9. hold=true for a long press."""
    # Over HTTP only the named keys: every TV maker's own raw names include one that turns it off
    # (KEYCODE_POWER, KEY_POWER, PowerOff, power_toggle), so a list of the bad ones would miss one.
    if HTTP:
        k = key.strip().lower()
        if k in ("power", "sleep"):
            if not ALLOW_POWER_OFF:
                return NO_POWER_OFF
        elif k == "settings":
            if not ALLOW_SETTINGS:
                return NO_SETTINGS
        elif k not in HTTP_KEYS:
            return NO_RAW_KEY
    return call("POST", "/api/key", {"key": key, "hold": hold}, tv=tv)


@mcp.tool()
def type_text(text: str, enter: bool = False, tv: str | None = None) -> dict:
    """Type text into the text box that is open on the TV (a search box). enter=True also presses
    Enter afterwards (runs the search); Android TV only."""
    return call("POST", "/api/text", {"text": text, **({"enter": True} if enter else {})}, tv=tv)


@mcp.tool()
def launch(app: str, tv: str | None = None) -> dict:
    """Open an app on the TV by id (netflix, youtube, stan, binge, abc-iview, sbs-on-demand,
    disney-plus, prime-video, apple-tv, paramount-plus, kayo, foxtel-go, 9now, 7plus, 10play,
    hbo-max, spotify, home, settings), by Android package name, or by link."""
    if HTTP and "://" in app:   # a link can open any screen of any app, the TV's own settings included
        return NO_LINKS
    if HTTP and not ALLOW_SETTINGS and app.strip() in SETTINGS_TARGETS:
        return NO_SETTINGS
    return call("POST", "/api/launch", {"app": app}, tv=tv)


@mcp.tool()
def apps() -> dict:
    """The apps on the TV, with ids and whether each is installed."""
    return call("GET", "/api/apps")


@mcp.tool()
def volume(action: str = "up", steps: int = 1, tv: str | None = None) -> dict:
    """Change the volume: action is up, down or mute; steps repeats up or down (1 to 20)."""
    return call("POST", "/api/volume", {"action": action, "steps": steps}, tv=tv)


@mcp.tool()
def power(state: str, tv: str | None = None) -> dict:
    """Turn the TV on or off: state is on, off or toggle. Only turn it off when clearly asked."""
    if HTTP and state != "on" and not ALLOW_POWER_OFF:
        return NO_POWER_OFF
    return call("POST", "/api/power", {"state": state}, tv=tv)


@mcp.tool()
def tvs() -> dict:
    """The TVs the bridge knows (see config.json), whether each is paired, connected and on.
    Every other tool takes an optional tv id; leave it out for the TV the person is using."""
    return call("GET", "/api/tvs")


@mcp.tool()
def history(days: int | None = None, who: str | None = None) -> dict:
    """What has been played on our TVs, newest first, with the date and time (the home's time zone) of each
    play, the app, and season and episode when known. days limits it to the last N days (7 for
    "last week"); who is a person id from config.json, or both. Use it for "what was I watching" and to resume."""
    r = call("GET", "/api/history")
    if not r.get("ok"):
        return r
    from datetime import datetime, timedelta, timezone
    items = r["items"]
    if days:
        cut = datetime.now(timezone.utc) - timedelta(days=days)
        def recent(h):
            try:
                return datetime.fromisoformat(h["when"]) >= cut
            except (KeyError, TypeError, ValueError):
                return False
        items = [h for h in items if recent(h)]
    if who and who not in ("both", "all", "everyone"):
        items = [h for h in items if h.get("who") in (who, "both", None)]
    keep = ("title", "type", "season", "episode", "episode_title", "service", "who", "when")
    r["items"] = [{k: h.get(k) for k in keep if h.get(k) is not None} for h in items[:60]]
    r["count"] = len(items)
    return r


@mcp.tool()
def taste(who: str | None = None) -> dict:
    """What this household likes, from all watch history (TV plays plus imported Netflix and
    YouTube history): genres, shows finished, dropped and rewatched, films, YouTube channels,
    recent versus long term. who: a person id from config.json, or both. Use it before recommending."""
    path = "/api/taste" + (f"?who={urllib.parse.quote(who)}" if who else "")
    return call("GET", path)


@mcp.tool()
def recs() -> dict:
    """Claude's cached picks for this household, plus continue watching."""
    return call("GET", "/api/recs")


@mcp.tool()
def screens() -> dict:
    """The house screens that can be opened on the TV (see config.json). Nothing shows unless opened."""
    return call("GET", "/api/screens")


@mcp.tool()
def open_screen(id: str) -> dict:
    """Open a house screen on the TV, by its id from config.json. Only when someone asked for it."""
    return call("POST", "/api/screens/open", {"id": id})


@mcp.tool()
def screenshot(tv: str | None = None, share: bool = False, replace: str | None = None):
    """A picture of what is on the TV screen right now. Netflix and other protected video show
    as black: then use now (what is playing) and ui (the buttons) instead.
    share=true also keeps one temporary PNG in RAM for 15 minutes and returns an image-only
    home-Wi-Fi link. It never opens preview on the TV. To replace a pending picture, ask first,
    then pass its exact id as replace. Only finish_screenshot explicitly deletes it; downloading
    or sharing does not. Copies received here or downloaded elsewhere are not deleted."""
    if share:
        payload = {"action": "capture", "preview_on_tv": False}
        if replace is not None:
            payload["replace"] = replace
        result = call("POST", "/api/captures", payload, tv=tv)
        if result.get("ok") is not True:
            return result
        capture = result["capture"]
        img = call("GET", "/api/captures/" + urllib.parse.quote(capture["id"], safe="") + "/image",
                   raw=True, tv=tv)
        if isinstance(img, dict):
            return img
        return [Image(data=img, format="png"), {"ok": True, "capture": capture}]
    head = {}
    img = call("GET", "/api/screen-small", raw=True, tv=tv, headers_out=head)
    if isinstance(img, dict):
        return img
    if head.get("X-Screen-Black") == "1":
        return ("The screenshot is blank or protected; a dark picture alone does not show why. "
                "Use now and ui to see what is on.")
    fmt = "jpeg" if (head.get("Content-Type") or "").startswith("image/jpeg") else "png"
    return Image(data=img, format=fmt)


@mcp.tool()
def finish_screenshot(id: str, tv: str | None = None) -> dict:
    """Explicitly delete that exact temporary screenshot and revoke its image-only link.
    Does not delete downloaded/shared copies. An old id never deletes a newer picture."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,80}", id):
        return {"ok": False, "error": "Invalid screenshot id.", "error_key": "err_capture_missing"}
    return call("POST", f"/api/captures/{id}/finish", {}, tv=tv)


@mcp.tool()
def ui(tv: str | None = None) -> dict:
    """The screen as text: the app in front, what has focus, and every visible label (* has
    focus, + can be pressed, @x,y is its centre). Works where screenshots are black. stop_screen
    true means a sign in, sign up or payment screen: stop and tell the person to finish it."""
    return call("GET", "/api/ui", tv=tv, timeout=40)


@mcp.tool()
def tap(label: str, tv: str | None = None) -> dict:
    """Press the thing on screen with this label (from ui). Most TV screens also work with the
    arrow keys and ok. It refuses buy, subscribe and sign in buttons, and reset,
    erase, uninstall and the like."""
    return call("POST", "/api/tap", {"label": label}, tv=tv, timeout=40)


@mcp.tool()
def install_app(name: str, tv: str | None = None) -> dict:
    """Install an app from the Play Store (the TV's App Store) by name, e.g. Disney+, Plex,
    Crunchyroll. Takes 20 to 90 seconds; it presses Install itself and waits until the app is on
    the TV. installed=true when done. If it stopped (paid app, sign in, no Install button), say
    so and leave the screen for the person. Never pay, never sign up, never type passwords."""
    return call("POST", "/api/install", {"name": name}, tv=tv, timeout=200)


@mcp.tool()
def uninstall_app(name: str, tv: str | None = None) -> dict:
    """Remove an app. ONLY when the person clearly asked to delete or uninstall that app."""
    return call("POST", "/api/uninstall", {"name": name}, tv=tv, timeout=60)


@mcp.tool()
def inputs(tv: str | None = None) -> dict:
    """The TV's HDMI inputs: number, label, devices seen on each (names like PlayStation 5 when
    the device is on), and state."""
    return call("GET", "/api/inputs", tv=tv, timeout=40)


@mcp.tool()
def input(name: str, remember_as: str | None = None, tv: str | None = None) -> dict:
    """Switch the TV to an input: a device ("playstation", "xbox"), a number ("hdmi 2"), or
    "home" for the apps. It makes a best guess when the TV cannot tell which HDMI a device is on.
    remember_as saves the name for that input, e.g. input("hdmi 3", remember_as="playstation")
    when the person says that is where it is."""
    payload = {"name": name}
    if remember_as:
        payload["remember_as"] = remember_as
    return call("POST", "/api/input", payload, tv=tv, timeout=40)


@mcp.tool()
def off_after_episode(cancel: bool = False, tv: str | None = None) -> dict:
    """Turn the TV off when what is playing now ends (at the credits, or when the next episode
    starts). The home screen and phone show it as the sleep timer. cancel=true stops it."""
    if HTTP and not cancel and not ALLOW_POWER_OFF:
        return NO_POWER_OFF
    payload = {"cancel": True} if cancel else {}
    return call("POST", "/api/off-after", payload, tv=tv, timeout=40)


@mcp.tool()
def restart_app(app: str | None = None, tv: str | None = None) -> dict:
    """Fix an app that is playing up ("Netflix is being weird", frozen, no sound, stuck): close
    it fully, open it again and carry on with what was playing. app is an app id; leave it out
    for the app on screen."""
    payload = {"app": app} if app else {}
    return call("POST", "/api/restart-app", payload, tv=tv, timeout=90)


@mcp.tool()
def latest_episode(title: str) -> dict:
    """Is the new episode out: the newest episode available in this home's country (season, number,
    name, date, apps), any announced upcoming release, and the last episode watched here."""
    return call("GET", "/api/latest?" + urllib.parse.urlencode({"title": title}), timeout=40)


@mcp.tool()
def both_like() -> dict:
    """For "something we'd both like": each person's genres and shows, what they share,
    what either dropped, who has little history, and the household's ready picks (app, reason)."""
    return call("GET", "/api/both", timeout=40)


@mcp.tool()
def show_message(text: str, sender: str | None = None, seconds: int = 30, tv: str | None = None) -> dict:
    """Show a short message on the TV home (up to 280 characters, plain words, no links). It shows over
    the home for `seconds` (5 to 600) and in an Ask AI widget if the home has one. sender is the name
    shown above it (for example "Claude"); "Your AI" if left out. Works over the home computer and the
    couch-tv TV app (docs/AI-AGENT.md)."""
    payload = {"text": text, "seconds": seconds}
    if sender:
        payload["from"] = sender
    return call("POST", "/api/say/message", payload, tv=tv)


@mcp.tool()
def set_home_design(code: str, tv: str | None = None) -> dict:
    """Put a couch-tv Studio design on the TV home by its code (ABCDE-FGHJK, or the long CTV1-... code).
    Get a code from couch-tv Studio's own MCP server (its send_to_tv tool) or from Send to my TV in
    couch-tv Studio. The TV fetches the design itself and always asks "Use this design?" first, so tell
    the person to press OK on the TV. Nothing changes until they do."""
    return call("POST", "/api/say/design", {"code": code}, tv=tv)


# ---- a design's widgets: read and change one setting, the way the phone's Home settings page does ----
# The TV home hands the bridge its own view of the widgets on screen (app.js designView, through
# /api/athome), and takes one widget's change the same way the phone's Widgets on this TV does
# (widget_set). Only settings in widget-caps.js that a phone may change are sent
# (bridge/widget_settings.json, made from it by scripts/widget-settings-json.mjs).
TV_CLOSED = "The Couch TV home is not open on the TV. Open Couch TV on the TV, then try again."
NO_DESIGN = "No couch-tv Studio design is on the TV home now, so it has no widgets to change."
_SETTINGS = None


def widget_settings():
    """kind -> {"name", "settings": [{"key", "label", "type"}]}: what may be changed from a phone or an AI."""
    global _SETTINGS
    if _SETTINGS is None:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "widget_settings.json"), encoding="utf-8") as f:
            _SETTINGS = json.load(f)["kinds"]
    return _SETTINGS


def _design_widgets(tv):
    """(widgets, error): the widgets on the TV home's design now, as the TV home itself lists them."""
    r = call("GET", "/api/athome", tv=tv)
    if r.get("ok") is False:
        return None, r
    if not r.get("live"):
        return None, {"ok": False, "error": TV_CLOSED}
    d = (r.get("athome") or {}).get("design") or {}
    if not d.get("on"):
        return None, {"ok": False, "error": NO_DESIGN}
    return [w for w in d.get("widgets") or [] if isinstance(w, dict)], None


def _setting_out(s):
    o = {"key": s.get("key"), "label": s.get("label"), "type": s.get("type"), "value": s.get("value")}
    if s.get("words"):
        o["now"] = s["words"]
    if s.get("help"):
        o["help"] = s["help"]
    if s.get("options"):
        o["choices"] = [{"value": x[0], "words": x[1]} for x in s["options"] if isinstance(x, list) and len(x) >= 2]
    for k in ("many", "min", "max", "step"):
        if s.get(k) is not None:
            o[k] = s[k]
    return o


@mcp.tool()
def list_widgets(tv: str | None = None) -> dict:
    """The widgets on the TV home's couch-tv Studio design that have settings, each with its key (pass it to
    set_widget_setting), its kind, its name and where it sits ("Weather, top right"), and its settings: key,
    label, type, the value now and the choices. A private value (a calendar link) only says it is set.
    The Couch TV home must be open on the TV."""
    widgets, err = _design_widgets(tv)
    if err:
        return err
    caps = widget_settings()
    out = []
    for w in widgets:
        allowed = {s["key"] for s in (caps.get(w.get("kind")) or {}).get("settings", [])}
        sets = [_setting_out(s) for s in w.get("settings") or [] if isinstance(s, dict) and s.get("key") in allowed]
        if sets:
            out.append({"key": w.get("key"), "kind": w.get("kind"), "name": w.get("name"), "where": w.get("title"), "settings": sets})
    return {"ok": True, "widgets": out}


@mcp.tool()
def set_widget_setting(widget: str, setting: str, value: str | int | float | bool | list | dict | None,
                       tv: str | None = None) -> dict:
    """Change one setting of one widget on the TV home's design, as the phone's Home settings page does.
    widget is a key from list_widgets; setting is one of that widget's setting keys; value is one of its
    choices' values, true or false for a toggle, a number, or words. A place setting takes
    {"name": "Byron Bay", "area": "New South Wales, Australia", "lat": -28.64, "lon": 153.61} (look the
    town's latitude and longitude up first). null puts the design's own value back. Example: the weather
    widget's place (its town setting) to Byron Bay. The TV checks the value and says plainly when it cannot
    use it. The Couch TV home must be open on the TV."""
    widgets, err = _design_widgets(tv)
    if err:
        return err
    w = next((x for x in widgets if x.get("key") == widget), None)
    if w is None:
        return {"ok": False, "error": "That widget is not on the TV home now. list_widgets shows the ones there are."}
    kind = w.get("kind")
    rec = widget_settings().get(kind)
    names = [s["key"] for s in (rec or {}).get("settings", [])]
    if setting not in names:
        name = (rec or {}).get("name") or kind
        return {"ok": False, "error": f"{name} has no setting called {setting}." + (f" Its settings: {', '.join(names)}." if names else " It has nothing to change.")}
    r = call("POST", "/api/athome", {"edit": {"widget_set": {"key": widget, "values": {setting: value}}}}, tv=tv)
    if r.get("ok") is False:
        if r.get("error_key") == "err_tv_home_closed":
            return {"ok": False, "error": TV_CLOSED}
        return {"ok": False, "error": str(r.get("error") or "The TV did not take that change.")}
    if not r.get("live"):
        return {"ok": False, "error": TV_CLOSED}
    after = next((x for x in (((r.get("athome") or {}).get("design") or {}).get("widgets") or []) if isinstance(x, dict) and x.get("key") == widget), None)
    now = next((_setting_out(s) for s in (after or {}).get("settings") or [] if isinstance(s, dict) and s.get("key") == setting), None)
    return {"ok": True, "widget": widget, "setting": now or {"key": setting}, "said": "Changed on the TV."}


@mcp.tool()
def tv_says(tv: str | None = None) -> dict:
    """What the TV home is showing from Ask AI and from you: the last question and answer, the last
    message, and the last design code sent."""
    return call("GET", "/api/say", tv=tv)


# ---- HTTP mode (COUCH_MCP_HTTP=1): Home Assistant's MCP client ----
# It gives a tool 30 s in all, shows the model only text, and sends no token, so: a tool that is not done
# in COUCH_MCP_WAIT (24) seconds answers "pending" and finishes in the background; no screenshot and no uninstall; names
# start with tv_; the server listens on 127.0.0.1 only (and FastMCP checks the Host header).
PENDING = {"ok": True, "pending": True, "said": "Still working on it on the TV. Check with tv_now in a minute."}
HTTP_DROP = {"screenshot", "finish_screenshot", "uninstall_app"}
HTTP_READ_ONLY = {"now", "find", "apps", "tvs", "history", "taste", "recs", "screens", "ui", "inputs",
                  "latest_episode", "both_like", "tv_says", "list_widgets"}
HTTP_PENDING_NOTE = " In this mode the answer may come back as pending while it carries on: check with tv_now."
HTTP_NOTES = {"install_app": HTTP_PENDING_NOTE, "restart_app": HTTP_PENDING_NOTE,
              "launch": " Links are not taken here: use an app id or a package name.",
              "key": " Raw key names (KEYCODE_...) are not taken here: only the keys listed."}
HTTP_TV_NOTE = (" tv: the TV's id from tv_list. Without it the tool uses the bridge's default TV. Pass it when"
                " the home has more than one TV and the person named one.")
HTTP_INSTRUCTIONS = (
    "Controls this home's TVs (Android TV, Google TV) through the couch-tv bridge. "
    "Use tv_play to put a show or film on (it finds the app itself), tv_find to see where it streams, "
    "tv_key/tv_volume/tv_launch for remote control, tv_now to see what is on, tv_ui to read the screen. "
    "Turning the TV off may be refused. Tools use the bridge's default TV; when the person names a TV, "
    "pass its id (from tv_list) as tv.")


def _within_wait(fn, srv):
    """Run fn in a thread; if it is not done in COUCH_MCP_WAIT seconds, answer PENDING and let it finish alone.
    Meanwhile a log line goes down the request's own stream every 2 s: Home Assistant's client gives up on a
    stream that is silent for 5 s ("SSE stream ended without a response")."""
    @functools.wraps(fn)
    async def run(*a, **k):
        loop = asyncio.get_running_loop()
        done = loop.create_future()

        def work():
            try:
                out = fn(*a, **k)
            except Exception as e:
                out = e
            try:
                loop.call_soon_threadsafe(lambda: done.done() or done.set_result(out))
            except RuntimeError:   # the server has stopped
                pass
        threading.Thread(target=work, daemon=True).start()
        ctx = srv.get_context()
        end = loop.time() + float(os.environ.get("COUCH_MCP_WAIT") or 24)
        while not done.done():
            left = end - loop.time()
            if left <= 0:
                return PENDING
            try:
                await asyncio.wait_for(asyncio.shield(done), min(2, left))
            except asyncio.TimeoutError:
                try:
                    await ctx.info("Working on it on the TV.")
                except Exception:   # the client has gone: the thread still finishes
                    return PENDING
        out = done.result()
        if isinstance(out, Exception):
            raise out
        return out
    return run


def http_server(port):
    # stateless: Home Assistant opens a new session for every call, so there is none to keep (and no
    # "standalone SSE writer" error when it closes)
    srv = FastMCP("Couch TV", instructions=HTTP_INSTRUCTIONS, host="127.0.0.1", port=port, stateless_http=True,
                  transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True, allowed_hosts=["127.0.0.1:*", "localhost:*"],
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*"]))
    tools = mcp._tool_manager.list_tools()
    names = {t.name: (t.name if t.name.startswith("tv") else "tv_" + t.name) for t in tools}
    names["tvs"] = "tv_list"
    for t in tools:
        if t.name in HTTP_DROP:
            continue
        text = t.description.replace(", or by link.", ".") + HTTP_NOTES.get(t.name, "") + (HTTP_TV_NOTE if "tv" in t.parameters["properties"] else "")
        for old, new in names.items():   # names that are not plain words, so the text points at the HTTP names
            if "_" in old or old == "tvs":
                text = re.sub(r"\b%s\b" % old, new, text)
        srv.add_tool(_within_wait(t.fn, srv), name=names[t.name], description=text,
                     annotations=ToolAnnotations(readOnlyHint=True) if t.name in HTTP_READ_ONLY else None)
    return srv


if __name__ == "__main__":
    if HTTP:
        http_server(int(os.environ.get("COUCH_MCP_PORT") or 5401)).run("streamable-http")
    else:
        mcp.run()
