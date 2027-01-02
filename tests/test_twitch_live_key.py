"""Live now's Twitch app key (home.twitch_live) travels the way the Home Assistant token does: from
.env to the app on its own (home-config.py --twitch, "twitch_b64"), never in the page's settings,
/api/config (config.public()) or /tv/config.js, and scripts/twitch-follows.py never writes it into
config.json."""
import base64
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
TOOL = os.path.join(ROOT, "tv-home", "tools", "home-config.py")
sys.path.insert(0, os.path.join(ROOT, "bridge"))
import config  # noqa: E402

CID, SECRET = "testid" + "a" * 8, "testsecret" + "b" * 8  # gitleaks:allow
OLD_CID, OLD_SECRET = "oldclientid0123456789", "oldsecret01234567890"


def run(twitch_live, *args, env_key=True):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "config.json")
        with open(os.path.join(ROOT, "config.example.json")) as f:
            cfg = json.load(f)
        if twitch_live is not None:
            cfg.setdefault("home", {})["twitch_live"] = twitch_live
        with open(path, "w") as f:
            json.dump(cfg, f)
        # set even when empty, so a real .env next to the repo (config.py fills in only what is unset) stays out
        env = dict(os.environ, COUCH_CONFIG=path, TWITCH_CLIENT_ID=CID if env_key else "",
                   TWITCH_CLIENT_SECRET=SECRET if env_key else "")
        r = subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True, env=env, timeout=60)
        return r.stdout.strip(), r.stderr


OLD = {"client_id": OLD_CID, "client_secret": OLD_SECRET, "channels": ["somebody", "Other_One"], "favourites": ["other_one"]}


class TwitchLiveKey(unittest.TestCase):
    def test_settings_never_carry_the_key(self):
        tl = config._twitch_live(OLD)
        self.assertEqual(tl, {"enabled": True, "channels": ["somebody", "other_one"], "favourites": ["other_one"],
                              "app": "com.s0und.s0undtv", "max": 12})
        self.assertNotIn("client_id", tl)
        self.assertNotIn("client_secret", tl)
        # no key in config.json at all (it is in .env) still shows the row; no channels or switched off: none
        self.assertEqual(config._twitch_live({"channels": ["somebody"]})["channels"], ["somebody"])
        self.assertIsNone(config._twitch_live({"client_id": CID, "client_secret": SECRET}))
        self.assertIsNone(config._twitch_live(dict(OLD, enabled=False)))

    def test_page_settings_and_api_config_hold_no_key(self):
        # home-config.py with no flag prints config.public(): what /api/config and the page get
        out, _ = run(OLD, "--json", "--no-lookup")
        self.assertIn('"twitch_live"', out)
        for secret in (OLD_CID, OLD_SECRET, CID, SECRET, "client_secret", "client_id"):
            self.assertNotIn(secret, out)

    def test_twitch_hands_the_key_from_env(self):
        out, _ = run({"channels": ["somebody"]}, "--twitch")
        self.assertEqual(json.loads(base64.b64decode(out)), {"client_id": CID, "client_secret": SECRET})
        # .env wins over a key an older version left in config.json
        out, _ = run(OLD, "--twitch")
        self.assertEqual(json.loads(base64.b64decode(out)), {"client_id": CID, "client_secret": SECRET})

    def test_twitch_falls_back_to_an_older_config(self):
        out, _ = run(OLD, "--twitch", env_key=False)
        self.assertEqual(json.loads(base64.b64decode(out)), {"client_id": OLD_CID, "client_secret": OLD_SECRET})

    def test_twitch_none(self):
        self.assertEqual(run(None, "--twitch")[0], "none")
        self.assertEqual(run({"channels": []}, "--twitch")[0], "none")
        self.assertEqual(run(dict(OLD, enabled=False), "--twitch")[0], "none")
        out, err = run({"channels": ["somebody"]}, "--twitch", env_key=False)
        self.assertEqual(out, "none")
        self.assertIn("TWITCH_CLIENT_ID", err)

    def test_apply_hands_it_over_unprinted(self):
        apply = open(os.path.join(ROOT, "tv-home", "tools", "apply.sh")).read()
        self.assertIn('TW64=$("$PY" "$HERE/home-config.py" --twitch)', apply)
        self.assertIn("--es twitch_b64 $TW64", apply)
        self.assertNotIn("echo \"$TW64", apply)
        self.assertNotIn("echo $TW64", apply)

    def test_twitch_follows_writes_no_key(self):
        spec = importlib.util.spec_from_file_location("twitch_follows", os.path.join(ROOT, "scripts", "twitch-follows.py"))
        tf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tf)
        cfg = {"home": {"twitch_live": dict(OLD, app="tv.twitch.android.app", max=6)}}
        tf.write_follows(cfg, ["new_one"], ["new_one"])
        self.assertEqual(cfg["home"]["twitch_live"], {"channels": ["new_one"], "favourites": ["new_one"],
                                                      "app": "tv.twitch.android.app", "max": 6})
        cfg = tf.write_follows({}, ["a_b"], [])
        self.assertEqual(cfg["home"]["twitch_live"], {"channels": ["a_b"], "favourites": [], "app": "com.s0und.s0undtv", "max": 12})

    def test_twitch_follows_keeps_accents_in_config(self):
        # config.json is UTF-8. On Windows a bare open() read it as cp1252 and wrote "Montr\u00c3\u00a9al" back
        spec = importlib.util.spec_from_file_location("twitch_follows", os.path.join(ROOT, "scripts", "twitch-follows.py"))
        tf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tf)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "config.json")
            with open(path, "wb") as f:
                f.write('{"weather": {"place": "Montr\u00e9al"}}'.encode("utf-8"))
            cfg = tf.read_config(path)
            self.assertEqual(cfg["weather"]["place"], "Montr\u00e9al")
            tf.save_config(tf.write_follows(cfg, ["somebody"], []), path)
            with open(path, "rb") as f:
                saved = json.loads(f.read().decode("utf-8"))
            self.assertEqual(saved["weather"]["place"], "Montr\u00e9al")
            self.assertEqual(saved["home"]["twitch_live"]["channels"], ["somebody"])
            self.assertEqual(tf.read_config(os.path.join(d, "missing.json")), {})


if __name__ == "__main__":
    unittest.main()
