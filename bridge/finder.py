"""Show finder: where a title streams in your country ("country" in config.json), from JustWatch's public GraphQL (no key).

JustWatch also gives Android TV deep links (intent:// URIs) per offer and per episode, which is
what the bridge opens on the TV. On LG it also returns ready-made webOS launch payloads via
`deeplinkURL(platform: WEBOS)` (`{"id", "params": {"contentTarget": ...}}`).
"""
import html
import json
import re

import aiohttp

import apps
import config

URL = "https://apis.justwatch.com/graphql"
COUNTRY, LANGUAGE = config.COUNTRY, "en"   # "country" in config.json
POSTER = "https://images.justwatch.com{path}"

KIND = {"FREE": "free", "ADS": "free", "FAST": "free", "FLATRATE": "subscription",
        "RENT": "rent", "BUY": "buy"}
KIND_ORDER = {"free": 0, "subscription": 1, "rent": 2, "buy": 3}

_OFFER = ("monetizationType deeplinkURL(platform: ANDROID_TV) standardWebURL "
          "package { clearName technicalName }")

# Samsung TVs take a title as {"id": <Tizen app id>, "action_data": <what that app expects>}, the
# form Samsung's own Universal Guide uses (Prime: a gti, Stan: a guid, Binge: an EventId, ...).
_TIZEN_OFFER = "monetizationType deeplinkURL(platform: TIZENOS) package { technicalName }"

# LG webOS: JustWatch returns a JSON launch payload (app id + params/contentId) ready for SSAP.
_WEBOS_OFFER = "monetizationType deeplinkURL(platform: WEBOS) package { technicalName }"

SEARCH = """
query($country: Country!, $language: Language!, $first: Int!, $filter: TitleFilter) {
  popularTitles(country: $country, first: $first, filter: $filter) {
    edges { node { id objectType
      content(country: $country, language: $language) {
        title originalReleaseYear posterUrl shortDescription runtime backdrops { backdropUrl }
        externalIds { imdbId } }
      offers(country: $country, platform: ANDROID_TV) { %s }
      tizen: offers(country: $country, platform: TIZENOS) { %s }
      webos: offers(country: $country, platform: WEBOS) { %s } } } } }
""" % (_OFFER, _TIZEN_OFFER, _WEBOS_OFFER)

EPISODES = """
query($country: Country!, $language: Language!, $id: ID!) {
  node(id: $id) { ... on Show { seasons {
    content(country: $country, language: $language) { seasonNumber }
    episodes { content(country: $country, language: $language) { episodeNumber title runtime }
      offers(country: $country, platform: ANDROID_TV) { %s }
      webos: offers(country: $country, platform: WEBOS) { %s } } } } } }
""" % (_OFFER, _WEBOS_OFFER)

_session = None


async def _post(query, variables):
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))
    variables = {"country": COUNTRY, "language": LANGUAGE, **variables}
    async with _session.post(URL, json={"query": query, "variables": variables},
                             headers={"user-agent": "couch-tv-bridge/1"}) as r:
        data = await r.json(content_type=None)
    if data.get("errors"):
        raise RuntimeError(data["errors"][0].get("message", "JustWatch error"))
    return data["data"]


def poster_url(path, size="s592"):
    if not path:
        return None
    return POSTER.format(path=path.replace("{profile}", size).replace("{format}", "jpg"))


def backdrop_url(content):
    b = (content.get("backdrops") or [None])[0]
    return POSTER.format(path=b["backdropUrl"].replace("{profile}", "s1440").replace("{format}", "jpg")) if b else None


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _loose(s):
    """The title without a trailing bracket: Plex and others name a show "The Office (US)", JustWatch
    "The Office", and a year in brackets is the same film."""
    return _norm(re.sub(r"\s*\([^)]*\)\s*$", "", s or ""))


def _bracket(s):
    """The trailing bracket's text, normalised ("us" for "The Office (US)"), or "" when there is none."""
    m = re.search(r"\(([^)]*)\)\s*$", s or "")
    return _norm(m.group(1)) if m else ""


def same_title(a, b):
    """The two names are the same title: exactly, or one is the other with a trailing bracket
    ("The Office (US)" and "The Office"). Two different brackets are two shows ("The Office (UK)"
    and "The Office (US)", "Dune (1984)" and "Dune (2021)")."""
    na, nb = _norm(a), _norm(b)
    if not na:
        return False
    if na == nb:
        return True
    return _loose(a) == _loose(b) and not (_bracket(a) and _bracket(b))


def _tizen_links(offers):
    out = {}
    for o in offers or []:
        try:
            d = json.loads(o.get("deeplinkURL") or "")
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("id"):
            out.setdefault(o["package"]["technicalName"], {"id": d["id"], "action_data": d.get("action_data") or ""})
    return out


def _webos_links(offers):
    """JustWatch WEBOS deeplinkURL → {id, params?, contentId?} per technicalName."""
    out = {}
    for o in offers or []:
        try:
            d = json.loads(o.get("deeplinkURL") or "")
        except ValueError:
            continue
        if not isinstance(d, dict) or not d.get("id"):
            continue
        entry = {"id": d["id"]}
        params = d.get("params")
        if isinstance(params, dict) and params:
            entry["params"] = params
        cid = d.get("contentId")
        if isinstance(cid, str) and cid.strip():
            entry["contentId"] = cid.strip()
        out.setdefault(o["package"]["technicalName"], entry)
    return out


def webos_launchable(w):
    """True when the WEBOS payload has a non-empty contentTarget or contentId to open."""
    if not w or not isinstance(w, dict):
        return False
    if (w.get("contentId") or "").strip():
        return True
    params = w.get("params") or {}
    return bool((params.get("contentTarget") or "").strip())


def _providers(offers, tizen_offers=None, webos_offers=None):
    """One entry per app, cheapest way to watch first. Unknown services are kept, unplayable.

    Android TV offers carry the usual deeplink/web fields. Tizen / WEBOS-only packages (no Android
    row — common for free broadcasters on LG) still get a provider from those platform offers.
    """
    tizen = _tizen_links(tizen_offers)
    webos = _webos_links(webos_offers)
    best = {}

    def add(tech, kind, *, name=None, deeplink=None, web=None):
        app = apps.BY_JW.get(tech)
        key = app["id"] if app else tech
        row = {
            "service": key,
            "name": app["name"] if app else (name or tech),
            "kind": kind,
            "playable": bool(app and app["deeplink"] != "none"),
            "deeplink": deeplink,
            "tizen": tizen.get(tech),
            "webos": webos.get(tech),
            "web": web,
        }
        cur = best.get(key)
        if not cur or KIND_ORDER.get(kind, 9) < KIND_ORDER.get(cur["kind"], 9):
            if cur:
                row["deeplink"] = row["deeplink"] or cur.get("deeplink")
                row["web"] = row["web"] or cur.get("web")
                row["tizen"] = row["tizen"] or cur.get("tizen")
                row["webos"] = row["webos"] or cur.get("webos")
            best[key] = row
            return
        if not cur.get("deeplink") and deeplink:
            cur["deeplink"] = deeplink
        if not cur.get("web") and web:
            cur["web"] = web
        if not cur.get("tizen") and tizen.get(tech):
            cur["tizen"] = tizen.get(tech)
        if not cur.get("webos") and webos.get(tech):
            cur["webos"] = webos.get(tech)

    for o in offers or []:
        tech = o["package"]["technicalName"]
        add(tech, KIND.get(o["monetizationType"], "other"),
            name=o["package"].get("clearName"),
            deeplink=o.get("deeplinkURL"),
            web=html.unescape(o.get("standardWebURL") or "") or None)
    for o in webos_offers or []:
        tech = o["package"]["technicalName"]
        add(tech, KIND.get(o["monetizationType"], "other"),
            name=o["package"].get("clearName") or tech)
    for o in tizen_offers or []:
        tech = o["package"]["technicalName"]
        add(tech, KIND.get(o["monetizationType"], "other"))

    return sorted(best.values(), key=lambda p: (not p["playable"], KIND_ORDER.get(p["kind"], 9)))


def _shape(node):
    c = node["content"]
    return {
        "jw_id": node["id"],
        "title": c["title"],
        "year": c.get("originalReleaseYear"),
        "type": "tv" if node["objectType"] == "SHOW" else "movie",
        "poster": poster_url(c.get("posterUrl")),
        "backdrop": backdrop_url(c),
        "overview": c.get("shortDescription"),
        "runtime_min": c.get("runtime"),
        "imdb": (c.get("externalIds") or {}).get("imdbId"),
        "providers": _providers(node.get("offers"), node.get("tizen"), node.get("webos")),
    }


async def search(title, type_=None, first=8):
    flt = {"searchQuery": title}
    if type_ in ("tv", "movie"):
        flt["objectTypes"] = ["SHOW" if type_ == "tv" else "MOVIE"]
    data = await _post(SEARCH, {"first": first, "filter": flt})
    return [_shape(e["node"]) for e in data["popularTitles"]["edges"]]


async def find(title, type_=None):
    """Best match for a title plus the other candidates. None when nothing matches."""
    results = await search(title, type_)
    if not results:
        return None, []
    want, want_loose = _norm(title), _loose(title)
    # Exact title with somewhere to watch it, then exact title, then the same title but for a
    # trailing bracket ("The Office (US)"), then the most popular result.
    ranked = sorted(range(len(results)), key=lambda i: (
        _norm(results[i]["title"]) != want,
        _loose(results[i]["title"]) != want_loose,
        not results[i]["providers"],
        i,
    ))
    best = results[ranked[0]]
    others = [{"title": r["title"], "year": r["year"], "type": r["type"]}
              for i, r in enumerate(results) if i != ranked[0]]
    return best, others


_episodes_cache = {}  # jw_id -> (fetched_at, seasons)


async def _seasons(jw_id):
    import time
    hit = _episodes_cache.get(jw_id)
    if hit and time.time() - hit[0] < 12 * 3600:
        return hit[1]
    data = await _post(EPISODES, {"id": jw_id})
    seasons = (data.get("node") or {}).get("seasons") or []
    _episodes_cache[jw_id] = (time.time(), seasons)
    return seasons


def _ep(s, e):
    c = e["content"]
    return {"season": s["content"]["seasonNumber"], "episode": c["episodeNumber"],
            "name": c.get("title"), "runtime_min": c.get("runtime"),
            "providers": _providers(e.get("offers"), webos_offers=e.get("webos"))}


async def episode_providers(jw_id, season, episode=None):
    """One episode (or the first episode of a season): providers, name and runtime."""
    for s in await _seasons(jw_id):
        if s["content"]["seasonNumber"] != season:
            continue
        for e in s["episodes"]:
            if episode is None or e["content"]["episodeNumber"] == episode:
                return _ep(s, e)
    return None


async def episode_by_name(jw_id, name):
    """The episode whose title matches exactly (ignoring case and punctuation), only if exactly
    one episode of the show has that title. None otherwise: never a guess."""
    want = _norm(name)
    if not want:
        return None
    hits = [(s, e) for s in await _seasons(jw_id) for e in s["episodes"]
            if _norm(e["content"].get("title")) == want]
    return _ep(*hits[0]) if len(hits) == 1 else None


async def popular(services, first=20):
    """Popular titles in the home's country on the given JustWatch services (for day one picks)."""
    flt = {"packages": services} if services else {}
    data = await _post(SEARCH, {"first": first, "filter": flt})
    return [_shape(e["node"]) for e in data["popularTitles"]["edges"]]


DETAILS = """
query($country: Country!, $language: Language!, $first: Int!, $filter: TitleFilter) {
  popularTitles(country: $country, first: $first, filter: $filter) {
    edges { node { id objectType
      content(country: $country, language: $language) {
        title originalReleaseYear runtime genres { shortName translation(language: $language) } }
      ... on Show { seasons { totalEpisodeCount
        content(country: $country, language: $language) { seasonNumber } } } } } } }
"""


async def details(title, type_=None):
    """Genres, runtime and episodes per season for the title that matches exactly, else None."""
    flt = {"searchQuery": title}
    if type_ in ("tv", "movie"):
        flt["objectTypes"] = ["SHOW" if type_ == "tv" else "MOVIE"]
    data = await _post(DETAILS, {"first": 5, "filter": flt})
    for e in data["popularTitles"]["edges"]:
        n = e["node"]
        c = n["content"]
        if _norm(c["title"]) != _norm(title):
            continue
        return {"jw_id": n["id"], "title": c["title"], "year": c.get("originalReleaseYear"),
                "type": "tv" if n["objectType"] == "SHOW" else "movie",
                "runtime_min": c.get("runtime"),
                "genres": [g["translation"] for g in c.get("genres") or []],
                "seasons": {str(s["content"]["seasonNumber"]): s.get("totalEpisodeCount")
                            for s in n.get("seasons") or []}}
    return None
