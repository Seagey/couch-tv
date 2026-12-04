"""Custom cards on the TV home (idea from geissmannz on Instagram).

The household points home.custom_cards in config.json at a small JSON file, either a file on this
computer or an http(s) link (a raw GitHub file, a Raspberry Pi on the home network). couch-tv only
shows what is in it: a title, a short line or value, a picture, and what OK opens (an installed app
or a web link). It never runs anything from the file. Whatever writes the file is up to you.

The file:

    {"cards": [
      {"title": "Solar today", "value": "18.4 kWh", "subtitle": "Roof panels",
       "image": "https://example.com/sun.png", "app": "com.example.solar"},
      {"title": "Fantus", "app": "lg.dk.dr.drtv.webos2",
       "contentTarget": "https://www.dr.dk/drtv/serie/fantus-og-maskinerne_278022"},
      {"title": "Bin night", "value": "Recycling", "url": "https://example.com/bins"}
    ]}

A bare list of cards works too. Anything else in the file is ignored, and so is any card without
a title. With `app`, optional `contentId`, `contentTarget`, and `params` are kept for LG (and
similar) content launches. The TV home asks the bridge (GET /api/custom-cards) every 10 minutes.
"""
import json
import os
import pathlib
import re
import time

MAX_CARDS = 8
MAX_BYTES = 64 * 1024        # the whole file
TITLE_MAX, SUBTITLE_MAX, VALUE_MAX = 40, 60, 24
URL_MAX = 1000
CONTENT_MAX = 1000           # contentId / contentTarget / each params value
PARAMS_MAX_KEYS = 16
FETCH_EVERY = 60             # seconds the bridge keeps an answer before reading the source again

PACKAGE_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+")   # the same check as tv.check_package
# http(s) only, and nothing a shell or an HTML attribute could trip on (quotes, spaces, backslashes, $ and `)
URL_RE = re.compile(r"https?://[^\s'\"<>\\`$]+", re.IGNORECASE)
# LG launch strings: http(s) links, ids, or short deeplink URIs (no spaces / shell metacharacters)
CONTENT_RE = re.compile(r"[^\s'\"<>\\`$]+")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
_PARAM_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


def _text(v, most):
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        return ""
    s = _CONTROL.sub(" ", str(v)).strip()
    return s[:most].rstrip()


FORCE_GAP = 5                # seconds a forced refresh (?force=1) still waits since the last read


def web_url(v):
    """The link if it is a plain http(s) link with a host, else "" (for the LG and Samsung browsers)."""
    u = _url(v)
    if not u:
        return ""
    host = u.split("://", 1)[1].split("/", 1)[0].split("?", 1)[0].split("#", 1)[0].rsplit("@", 1)[-1]
    return u if host.strip(":") else ""


def _url(v):
    if isinstance(v, str) and len(v) <= URL_MAX and URL_RE.fullmatch(v.strip()):
        return v.strip()
    return ""


def _content(v):
    """A contentId or contentTarget string for LG (or other) launch params."""
    if not isinstance(v, str):
        return ""
    s = _CONTROL.sub("", v).strip()
    if not s or len(s) > CONTENT_MAX or not CONTENT_RE.fullmatch(s):
        return ""
    return s


def _params(v):
    """A small JSON object of launch params. Keys are identifiers; values are plain scalars."""
    if not isinstance(v, dict) or len(v) > PARAMS_MAX_KEYS:
        return None
    out = {}
    for k, raw in v.items():
        if not isinstance(k, str) or not _PARAM_KEY.fullmatch(k):
            continue
        if isinstance(raw, bool):
            out[k] = raw
        elif isinstance(raw, (int, float)):
            out[k] = raw
        elif isinstance(raw, str):
            s = _content(raw)
            if s:
                out[k] = s
        if len(out) >= PARAMS_MAX_KEYS:
            break
    return out or None


def launch_fields(data):
    """From a card or POST /api/launch body: (content_id, params).

    `contentTarget` is folded into params (LG Application Manager style). Empty → (None, None).
    """
    if not isinstance(data, dict):
        return None, None
    content_id = _content(data.get("contentId")) or None
    params = _params(data.get("params"))
    target = _content(data.get("contentTarget"))
    if target:
        params = dict(params or {})
        params.setdefault("contentTarget", target)
    if not content_id and not params:
        return None, None
    return content_id, params


def clean(data):
    """The cards the TV may show, from whatever the file held. Never raises."""
    raw = data.get("cards") if isinstance(data, dict) else data
    out = []
    for c in raw if isinstance(raw, list) else []:
        if len(out) >= MAX_CARDS:
            break
        if not isinstance(c, dict):
            continue
        title = _text(c.get("title"), TITLE_MAX)
        if not title:
            continue
        card = {"title": title}
        sub = _text(c.get("subtitle"), SUBTITLE_MAX)
        if sub:
            card["subtitle"] = sub
        val = _text(c.get("value"), VALUE_MAX)
        if val:
            card["value"] = val
        img = _url(c.get("image"))
        if img:
            card["image"] = img
        app = c.get("app")
        if isinstance(app, str) and len(app) <= 200 and PACKAGE_RE.fullmatch(app):
            card["app"] = app
            cid = _content(c.get("contentId"))
            if cid:
                card["contentId"] = cid
            ct = _content(c.get("contentTarget"))
            if ct:
                card["contentTarget"] = ct
            params = _params(c.get("params"))
            if params:
                card["params"] = params
        else:
            link = _url(c.get("url"))
            if link:
                card["url"] = link
        out.append(card)
    return out


def source(value, config_dir):
    """home.custom_cards -> ("url", link) or ("file", absolute path), or None when it is not set."""
    if not isinstance(value, str) or not value.strip() or len(value) > 2000:
        return None
    value = value.strip()
    if re.match(r"https?://", value, re.IGNORECASE):
        return ("url", value) if _url(value) else None
    if re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", value):   # any other scheme (file:, javascript:, ftp://)
        return None
    path = os.path.expanduser(value)
    if not os.path.isabs(path):
        path = os.path.join(config_dir, path)
    return ("file", pathlib.Path(os.path.normpath(path)).as_posix())


_cache = {"at": 0.0, "cards": []}


async def _read(src):
    kind, where = src
    if kind == "file":
        with open(where, "rb") as f:
            raw = f.read(MAX_BYTES + 1)
    else:
        import aiohttp
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as s:
            async with s.get(where, headers={"Accept": "application/json"}) as r:
                if r.status != 200:
                    raise ValueError(f"HTTP {r.status}")
                raw = await r.content.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("larger than 64 KB")
    return json.loads(raw.decode("utf-8"))


async def get(src, log=None, now=None, force=False):
    """The cards to show. A file or link that cannot be read, or is not JSON, keeps the last good
    cards (none if there never were any), so a hiccup never empties the row or slows the home."""
    if not src:
        return []
    now = time.time() if now is None else now
    # force (a page asking for a fresh read) still keeps a short gap, so a client cannot hammer the source
    gap = FORCE_GAP if force else FETCH_EVERY
    if _cache["at"] and now - _cache["at"] < gap:
        return _cache["cards"]
    _cache["at"] = now
    try:
        _cache["cards"] = clean(await _read(src))
    except Exception as e:
        if log:
            log.warning("custom cards: %s", e)
    return _cache["cards"]
