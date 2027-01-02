#!/usr/bin/env python3
"""Live now (home.twitch_live): fill config.json with the Twitch channels you follow.

Reads TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET from .env (or the environment), signs in once with
Twitch's device code (you type a short code at twitch.tv/activate; read access to your follows only,
user:read:follows), lists every channel you follow and writes home.twitch_live in config.json: the
channels, and the favourites given with --fav (pushed to the front when live). The key itself stays in
.env and never goes in config.json: apply.sh hands it to the TV app on its own, and a key an older
version wrote into config.json is taken out. The sign in token is used once and never saved. Run it
again to pick up new follows, then apply.sh.

  .venv/bin/python scripts/twitch-follows.py --fav channelone,channeltwo
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

try:   # python.org's Python on a Mac ships no certificates of its own
    import certifi
    import ssl
    _CTX = ssl.create_default_context(cafile=certifi.where())
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.HTTPSHandler(context=_CTX)))
except ImportError:
    pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.environ.get("COUCH_CONFIG") or os.path.join(ROOT, "config.json")


def creds():
    vals = {}
    # ~/.couchtv-twitch is where an older version kept them; .env (the one apply.sh reads) wins
    for path in (os.path.expanduser("~/.couchtv-twitch"), os.path.join(ROOT, ".env")):
        if os.path.isfile(path):
            for line in open(path, encoding="utf-8"):
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    vals[k.strip()] = v.strip().strip("\"'")
    cid = os.environ.get("TWITCH_CLIENT_ID") or vals.get("TWITCH_CLIENT_ID", "")
    sec = os.environ.get("TWITCH_CLIENT_SECRET") or vals.get("TWITCH_CLIENT_SECRET", "")
    if not cid or not sec:
        sys.exit("twitch-follows: put TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET in .env (see env.example)")
    return cid, sec


def write_follows(cfg, logins, favs, app=None):
    """Put the channels in cfg's home.twitch_live, keeping what else is set there. Never the key:
    that stays in .env, and one an older version wrote here is taken out."""
    home = cfg.setdefault("home", {})
    tl = home.get("twitch_live") if isinstance(home.get("twitch_live"), dict) else {}
    tl.pop("client_id", None)
    tl.pop("client_secret", None)
    tl["channels"] = logins
    tl["favourites"] = favs
    tl["app"] = app or tl.get("app") or "com.s0und.s0undtv"
    tl.setdefault("max", 12)
    home["twitch_live"] = tl
    return cfg


def read_config(path=CONFIG):
    """config.json as a dict ({} when there is none). It is UTF-8 whatever the computer's own
    encoding: on Windows a bare open() reads it as cp1252, and the "é" of a weather place came
    back as "Ã©" and was written back that way."""
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_config(cfg, path=CONFIG):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def post(url, data):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:
            return e.code, {}


def helix(path, cid, token):
    req = urllib.request.Request("https://api.twitch.tv/helix/" + path,
                                 headers={"Client-Id": cid, "Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fav", default="", help="comma separated logins pushed to the front when live")
    ap.add_argument("--app", default=None, help="the Twitch app OK opens (S0undTV unless one is set already)")
    a = ap.parse_args()
    cid, sec = creds()

    code, dev = post("https://id.twitch.tv/oauth2/device", {"client_id": cid, "scopes": "user:read:follows"})
    if code != 200 or "device_code" not in dev:
        sys.exit("twitch-follows: Twitch refused the sign in: %s" % dev)
    print("SIGN IN: open %s and enter the code %s" % (dev.get("verification_uri"), dev.get("user_code")), flush=True)
    token, deadline = None, time.time() + int(dev.get("expires_in", 1800))
    while time.time() < deadline:
        time.sleep(max(2, int(dev.get("interval", 5))))
        for extra in ({"client_secret": sec}, {}):
            code, res = post("https://id.twitch.tv/oauth2/token", dict({
                "client_id": cid, "scopes": "user:read:follows", "device_code": dev["device_code"],
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}, **extra))
            if code == 200 and res.get("access_token"):
                token = res["access_token"]
                break
            if res.get("message") not in ("authorization_pending", "slow_down") and code == 400 and extra:
                continue   # a public app wants no secret: try again without it
            break
        if token:
            break
    if not token:
        sys.exit("twitch-follows: the code ran out before it was entered. Run it again.")

    me = helix("users", cid, token)["data"][0]
    logins, after = [], ""
    while True:
        page = helix("channels/followed?first=100&user_id=%s%s" % (me["id"], "&after=" + after if after else ""), cid, token)
        logins += [x["broadcaster_login"].lower() for x in page.get("data", [])]
        after = (page.get("pagination") or {}).get("cursor") or ""
        if not after:
            break
    favs = [f.strip().lower() for f in a.fav.split(",") if f.strip()]
    for f in favs:   # a favourite you do not follow is checked too
        if f not in logins:
            logins.insert(0, f)

    cfg = read_config()
    write_follows(cfg, logins, favs, a.app)
    save_config(cfg)
    print("OK: %s follows %d channels; favourites %s. Written to config.json." % (me["login"], len(logins), ", ".join(favs) or "none"))


if __name__ == "__main__":
    main()
