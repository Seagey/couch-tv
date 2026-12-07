"""Link this TV to your account, on the Roku channel (roku/channel/components/AccountLib.brs and AccountLink.brs).

The pure part, AccountLib.brs, runs for real in the off-Roku BrightScript interpreter (@rokucommunity/brs from
`npm ci --prefix roku`; without it those tests are skipped): every reader of Couch TV Studio's answers, the profile
this Roku sends, the inbox and the home pack. Then the whole HomeScene runs in the same interpreter with the requests
caught instead of sent, and the flow is driven answer by answer: the code, the poll, the link kept in the registry, the
home details, the design that waits, and Unlink.

This is a simulator, not a Roku. It says nothing about how the screen looks on a real TV or how roUrlTransfer behaves."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).parents[1]
ROKU = ROOT / "roku"
COMP = ROKU / "channel" / "components"
BRS = ROKU / "node_modules" / ".bin" / "brs"
FIX = Path(__file__).parent / "fixtures" / "designs"

DEVICE = "D" * 43
TOKEN = "T" * 43
LINK = "L" * 43
OLDLINK = "O" * 43
TVID = "0b6f2a54-1c3d-4e5f-8a9b-0c1d2e3f4a5b"
CODE = "CTV1-" + "c" * 43
INBOX_CODE = "CTV1-" + "i" * 43

DRIVER = r'''
sub Main()
    cases = ParseJson(ReadAsciiFile("pkg:/cases.json"))
    out = []
    for each c in cases
        k = c.kind
        a = c.args
        r = invalid
        if k = "start"
            r = alReadStart(a[0], a[1], a[2])
        else if k = "poll"
            r = alReadPoll(a[0], a[1])
        else if k = "profile"
            r = alProfile(a[0])
        else if k = "name"
            r = alName(a[0], a[1])
        else if k = "tvbody"
            r = ParseJson(alTvBody(a[0], a[1], a[2]))
        else if k = "tv"
            r = alReadTv(a[0], a[1])
        else if k = "done"
            r = ParseJson(alDoneBody(a[0], a[1], a[2], a[3]))
        else if k = "inbox"
            r = alReadInbox(a[0], a[1], a[2])
        else if k = "home"
            r = alReadHome(a[0])
        else if k = "clean"
            r = alClean(a[0], a[1])
        else if k = "enc"
            r = alEnc(a[0])
        else if k = "ok"
            r = { link: alLinkOk(a[0]), user: alUserCodeOk(a[0]), uuid: alUuidOk(a[0]), code: alCodeOk(a[0]) }
        end if
        if r = invalid then r = "<invalid>"
        out.push(r)
    end for
    print "RESULT " + FormatJson(out)
end sub
'''


def run_brs(cases):
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "source").mkdir()
        (Path(d) / "source" / "main.brs").write_text(DRIVER)
        (Path(d) / "cases.json").write_text(json.dumps([{"kind": k, "args": a} for k, a in cases]))
        r = subprocess.run([str(BRS), "-r", d, str(Path(d) / "source" / "main.brs"),
                            str(COMP / "DesignLib.brs"), str(COMP / "AccountLib.brs")],
                           capture_output=True, text=True, timeout=180)
    at = r.stdout.find("RESULT ")
    if r.returncode != 0 or at < 0:
        raise AssertionError("brs failed:\n" + (r.stdout + r.stderr)[-4000:])
    return json.loads(r.stdout[at + len("RESULT "):].strip(), strict=False)


def one(kind, *args):
    return run_brs([(kind, list(args))])[0]


def jb(s):
    return json.loads(s.replace("'", '"'))


def j(o):
    return json.dumps(o)


START = {"device_code": DEVICE, "user_code": "KQ7M-4PZX", "verify": "https://couchtv.joshuaseage.com/link-setup", "interval": 5, "expires_in": 600}
PACK = {"v": 1, "rev": 4, "at": "2026-12-07T00:00:00Z", "wipe": False,
        "people": [{"id": "p_abc1234", "name": "Ella", "kids": False, "colour": "#ff0000", "photo": "data:image/jpeg;base64,AAAA"},
                   {"id": "p_def5678", "name": "Sam", "kids": True}, {"id": "bad id", "name": "Nope"}, {"id": "p_abc1234", "name": "Twice"}],
        "town": {"name": "Springfield", "lat": 12.3456, "lon": -45.6789}, "wifi": {"name": "Guest net", "password": "pw 1234"}}


@unittest.skipUnless(BRS.exists(), "run `npm ci --prefix roku` for the BrightScript interpreter")
class Readers(unittest.TestCase):
    def test_the_shapes_it_accepts(self):
        r = one("ok", "KQ7M-4PZX")
        self.assertTrue(r["user"])
        self.assertFalse(one("ok", "KQ7M-4PZ0")["user"])     # 0 and O are never in a code
        self.assertFalse(one("ok", "kq7m-4pzx")["user"])
        self.assertTrue(one("ok", LINK)["link"])
        self.assertFalse(one("ok", "short")["link"])
        self.assertFalse(one("ok", "x" * 129)["link"])
        self.assertFalse(one("ok", LINK + "!")["link"])
        self.assertTrue(one("ok", TVID)["uuid"])
        self.assertFalse(one("ok", TVID.upper())["uuid"])
        self.assertTrue(one("ok", CODE)["code"])
        self.assertFalse(one("ok", "CTV1-short")["code"])

    def test_start(self):
        got = run_brs([("start", [201, j(START), "TCL TV"]), ("start", [429, "", "x"]), ("start", [-1, "", "x"]),
                       ("start", [500, "", "x"]), ("start", [201, "nonsense", "x"]),
                       ("start", [201, j(dict(START, user_code="nope")), "x"]),
                       ("start", [201, j(dict(START, verify="https://evil.example/steal")), "TV"]),
                       ("start", [201, j(dict(START, interval=1, expires_in=99999)), "TV"])])
        a = got[0]
        self.assertTrue(a["ok"])
        self.assertEqual(a["code"], "KQ7M-4PZX")
        self.assertEqual(a["device"], DEVICE)
        self.assertEqual(a["page"], "https://couchtv.joshuaseage.com/link-setup?c=KQ7M4PZX&n=TCL%20TV&t=1")
        self.assertEqual((a["every"], a["secs"]), (5, 600))
        self.assertEqual(got[1], {"ok": False, "kind": "slow"})
        self.assertEqual(got[2]["kind"], "offline")
        self.assertEqual(got[3]["kind"], "busy")
        self.assertEqual(got[4]["kind"], "busy")
        self.assertEqual(got[5]["kind"], "busy")
        # a page that is not Studio's own is never shown: Studio's own is used
        self.assertTrue(got[6]["verify"].startswith("https://couchtv.joshuaseage.com/"))
        self.assertEqual((got[7]["every"], got[7]["secs"]), (3, 900))     # never faster than 3 s, never longer than 15 minutes

    def test_poll(self):
        got = run_brs([("poll", [428, ""]), ("poll", [429, ""]), ("poll", [401, ""]), ("poll", [-1, ""]),
                       ("poll", [200, j({"token": TOKEN})]), ("poll", [200, j({"token": "short"})]), ("poll", [200, "x"])])
        self.assertEqual([g["state"] for g in got], ["waiting", "waiting", "denied", "offline", "token", "waiting", "waiting"])
        self.assertEqual(got[4]["token"], TOKEN)

    def test_this_roku_is_described_as_a_roku(self):
        got = run_brs([("profile", [{"brand": "TCL", "model": "6-Series 4K", "w": 3840, "h": 2160}]),
                       ("profile", [{"brand": "", "model": "", "w": 0, "h": 0}]),
                       ("name", [{"brand": "TCL"}, ""]), ("name", [{"brand": "Roku"}, ""]), ("name", [{"brand": "TCL"}, "Lounge <b>"]),
                       ("tvbody", [{"platform": "Roku OS"}, "TCL TV", TVID]), ("tvbody", [{"platform": "Roku OS"}, "TCL TV", "not an id"])])
        self.assertEqual(got[0], {"platform": "Roku OS", "brand": "TCL", "model": "6-Series 4K", "res": "3840x2160"})
        self.assertEqual(got[1], {"platform": "Roku OS", "brand": "Roku"})     # nothing made up
        self.assertEqual(got[2], "TCL TV")
        self.assertEqual(got[3], "Roku TV")
        self.assertEqual(got[4], "Lounge b")
        body = got[5]
        self.assertEqual(body["tv"]["platform"], "Roku OS")
        self.assertTrue(body["tv_page"])
        self.assertEqual(body["tv_id"], TVID)
        self.assertNotIn("tv_id", got[6])

    def test_the_link_answer(self):
        ok = {"tv_id": TVID, "name": "TCL TV", "link": LINK, "code": CODE, "design": "Night", "home": PACK}
        got = run_brs([("tv", [200, j(ok)]), ("tv", [409, ""]), ("tv", [404, ""]), ("tv", [-1, ""]), ("tv", [200, "x"]),
                       ("tv", [200, j(dict(ok, link="short"))]), ("tv", [200, j(dict(ok, tv_id="nope"))]),
                       ("tv", [200, j(dict(ok, code="https://evil.example"))]), ("tv", [500, ""])])
        a = got[0]
        self.assertEqual((a["state"], a["link"], a["tvId"], a["name"], a["code"]), ("linked", LINK, TVID, "TCL TV", CODE))
        self.assertEqual([g["state"] for g in got[1:5]], ["full", "gone", "offline", "failed"])
        self.assertEqual(got[5]["state"], "failed")
        self.assertEqual(got[6]["state"], "failed")
        self.assertEqual(got[7]["code"], "")          # a link is never taken for a design code
        self.assertEqual(got[8]["state"], "failed")

    def test_done_says_what_it_must(self):
        b = (one("done", TVID, LINK, True, {"platform": "Roku OS"}))
        self.assertEqual((b["tv_id"], b["ok"], b["linked"], b["link"]), (TVID, True, True, LINK))
        b = (one("done", TVID, LINK, False, {"platform": "Roku OS"}))
        self.assertEqual((b["ok"], b["linked"]), (False, False))

    def test_inbox(self):
        two = {"items": [{"code": "CTV1-" + "a" * 43, "title": "Old"}, {"code": INBOX_CODE, "title": "Night <i>"}], "poll": 99}
        got = run_brs([("inbox", [200, j(two), 0]), ("inbox", [200, j({"items": []}), 0]), ("inbox", [401, "", 0]),
                       ("inbox", [429, "", 5]), ("inbox", [429, "", 999999]), ("inbox", [500, "", 0]), ("inbox", [200, "x", 0]),
                       ("inbox", [200, j({"items": [{"code": "bad"}]}), 0])])
        self.assertEqual((got[0]["state"], got[0]["code"], got[0]["title"], got[0]["poll"]), ("item", INBOX_CODE, "Night i", 99))
        self.assertEqual((got[1]["state"], got[1]["poll"]), ("none", 604800))
        self.assertEqual(got[2]["state"], "unlinked")
        self.assertEqual((got[3]["state"], got[3]["wait"]), ("wait", 30))
        self.assertEqual(got[4]["wait"], 86400)
        self.assertEqual(got[5]["state"], "error")
        self.assertEqual(got[6]["state"], "error")
        self.assertEqual(got[7]["state"], "none")

    def test_home_pack(self):
        v2 = dict(PACK, details={"rooms": {TVID: {"label": "Lounge", "climate": ["climate.lounge"]}, "not-a-tv": {"label": "X"}}})
        got = run_brs([("home", [PACK]), ("home", [v2]), ("home", [{"v": 1, "rev": 5, "wipe": True}]), ("home", ["x"]),
                       ("home", [{"v": 1}]), ("home", [dict(PACK, town={"name": "X", "lat": 99, "lon": 0})]),
                       ("home", [dict(PACK, wifi={"name": "x" * 40, "password": "p"})]),
                       ("home", [dict(PACK, people=[{"id": "p_abc1234", "name": "A" * 60}])])])
        h = got[0]
        self.assertEqual([p["name"] for p in h["people"]], ["Ella", "Sam"])      # the bad id and the repeat are dropped
        self.assertEqual([p["kids"] for p in h["people"]], [False, True])
        self.assertNotIn("photo", h["people"][0])        # a Roku draws no photos, so none is kept
        self.assertEqual(h["town"], {"name": "Springfield", "lat": 12.35, "lon": -45.68})
        self.assertEqual(h["wifi"], {"name": "Guest net", "password": "pw 1234"})
        self.assertEqual(h["rooms"], [])
        self.assertEqual(got[1]["rooms"], ["Lounge"])
        self.assertEqual(got[2], {"wipe": True, "rev": 5})
        self.assertEqual(got[3], "<invalid>")
        self.assertEqual(got[4], "<invalid>")
        self.assertNotIn("town", got[5])
        self.assertNotIn("wifi", got[6])
        self.assertEqual(len(got[7]["people"][0]["name"]), 24)

    def test_words_and_addresses(self):
        got = run_brs([("clean", ["  a\tb\n<c>  ", 40]), ("clean", ["x" * 100, 5]), ("clean", [5, 5]),
                       ("enc", ["TCL TV & co/é"]), ("enc", ["a-b_c.d~e"])])
        self.assertEqual(got[0], "a b c")
        self.assertEqual(got[1], "xxxxx")
        self.assertEqual(got[2], "")
        self.assertEqual(got[3], "TCL%20TV%20%26%20co%2F%20")
        self.assertEqual(got[4], "a-b_c.d~e")


# ---------- the whole scene, with the requests caught ----------
HOOK = r'''
function testRegistry() as Object
    r = { data: {} }
    r.read = trRead
    r.write = trWrite
    r.exists = trExists
    r.delete = trDelete
    r.flush = trFlush
    return r
end function
function trRead(k as String) as String
    if m.data.doesExist(k) then return m.data[k]
    return ""
end function
function trWrite(k as String, v as String) as Boolean
    m.data[k] = v
    return true
end function
function trExists(k as String) as Boolean
    return m.data.doesExist(k)
end function
function trDelete(k as String) as Boolean
    m.data.delete(k)
    return true
end function
function trFlush() as Boolean
    return true
end function
function testFs() as Object
    return { exists: trNo }
end function
function trNo(p as String) as Boolean
    return false
end function

sub testWalk(n as Object, out as Object)
    if n.subtype() = "Label" and n.text <> "" then out.push(n.text)
    for i = 0 to n.getChildCount() - 1
        testWalk(n.getChild(i), out)
    end for
end sub

function testScreen() as Object
    out = []
    g = m.top.findNode("alink")
    testWalk(g, out)
    return { visible: g.visible, text: out }
end function

' brs prints a quote inside a string as it is, so a request body is handed over with ' for ", and read back in Python
function testQ(s as String) as String
    return CreateObject("roRegex", Chr(34), "").replaceAll(s, "'")
end function

function testLast() as Object
    s = m.sent[m.sent.count() - 1]
    return { tag: s.tag, url: s.url, method: s.method, body: testQ(s.body), auth: s.auth }
end function

function testSent() as Object
    list = []
    for each s in m.sent
        list.push({ tag: s.tag, url: s.url, method: s.method, body: testQ(s.body), auth: s.auth })
    end for
    return list
end function

sub testHook()
    c = ParseJson(ReadAsciiFile("pkg:/cases.json"))
    out = {}
    m.sent = []
    out.start_unlinked = acctLinked()
    acctOpen()
    out.opening = { screen: testScreen(), req: testLast() }
    acctFetched("al-start", 201, c.start, 0)
    out.waiting = { screen: testScreen(), state: m.al.state }
    acctOnTick()
    out.poll = testLast()
    acctFetched("al-poll", 428, "", 0)
    out.pending = m.al.state
    acctFetched("al-poll", 200, c.pollok, 0)
    out.linking = { state: m.al.state, screen: testScreen(), req: testLast() }
    acctFetched("al-tv", 200, c.tvok, 0)
    out.kept = { linked: acctLinked(), same: m.acct.read("link") = c.link, tvid: m.acct.read("tvid"), req: testLast() }
    acctFetched("al-done", 200, "{}", 0)
    out.done = { state: m.al.state, screen: testScreen() }
    sent = testSent()
    out.after_done = []
    for each s in sent
        out.after_done.push(s.tag)
    end for
    out.end_auth = ""
    for each s in sent
        if s.tag = "al-end" and s.auth = c.token then out.end_auth = "token"
    end for
    ' the store's answer to the code that came with the link: home details, and a design (none on this TV: kept and asked)
    acctFetched("al-code", 200, c.codeanswer, 0)
    out.home = { people: m.people.count(), who: m.who, shown: m.peopleG.getChildCount() > 0, kept: m.reg.exists("fetched"), asked_first: m.reg.read("ok") <> "1", pack: ParseJson(m.acct.read("home")) }
    out.inbox_req = testLast()
    acctFetched("al-inbox", 200, c.inboxnone, 0)
    ' a design sent later, with a design on this TV: held, never replaced without a yes
    m.reg.write("ok", "1")
    before = m.reg.read("fetched")
    acctFetched("al-inbox", 200, c.inboxitem, 0)
    out.item_req = testLast()
    acctFetched("al-code", 200, c.codeanswer2, 0)
    out.held = { held: m.alHeld <> invalid, own_kept: m.reg.read("fetched") = before }
    m.alHeld = invalid
    ' pressing Back after it is done closes the screen
    out.key_done = acctKey("OK")
    out.closed = testScreen().visible
    ' Unlink
    acctUnlink()
    out.unlinked = { linked: acctLinked(), home: m.acct.exists("home"), people: m.people.count(), req: testLast(), tvid: m.acct.read("tvid") }
    out.sent = testSent()
    print "RESULT " + FormatJson(out)
end sub

sub testDenied()
    c = ParseJson(ReadAsciiFile("pkg:/cases.json"))
    out = {}
    m.sent = []
    acctOpen()
    acctFetched("al-start", 201, c.start, 0)
    acctFetched("al-poll", 401, "", 0)
    out.gone = { state: m.al.state, screen: testScreen() }
    r = acctKey("OK")
    out.again = m.al.state
    acctFetched("al-start", 429, "", 0)
    out.slow = { state: m.al.state, screen: testScreen() }
    r = acctKey("back")
    out.closed = m.al = invalid
    acctOpen()
    acctFetched("al-start", 201, c.start, 0)
    acctFetched("al-poll", 200, c.pollok, 0)
    acctFetched("al-tv", 409, "", 0)
    out.full = testScreen()
    r = acctKey("back")
    ' a row removed from the account: asks again as a new TV
    m.acct.write("tvid", c.tvid)
    acctOpen()
    acctFetched("al-start", 201, c.start, 0)
    acctFetched("al-poll", 200, c.pollok, 0)
    first = testLast()
    acctFetched("al-tv", 404, "", 0)
    out.retry = { first: first.body, second: testLast().body, tvid: m.acct.exists("tvid") }
    ' Back is ignored while linking
    r = acctKey("back")
    out.linking_kept = m.al <> invalid
    ' an account that is gone: Studio does not know the link
    m.acct.write("link", c.link)
    m.alAsked = c.link
    acctInboxAnswer({ state: "unlinked" })
    out.forgot = acctLinked()
    ' a link that came back with an inbox answer after a newer one was written stays
    m.acct.write("link", c.link)
    m.alAsked = c.oldlink
    acctInboxAnswer({ state: "unlinked" })
    out.newer_stays = acctLinked()
    print "RESULT " + FormatJson(out)
end sub
'''


def run_scene(entry, extra=None):
    cases = {"start": j(START), "pollok": j({"token": TOKEN}), "token": TOKEN, "link": LINK, "oldlink": OLDLINK, "tvid": TVID,
             "tvok": j({"tv_id": TVID, "name": "TCL TV", "link": LINK, "code": CODE, "design": "Night", "home": PACK}),
             "codeanswer": j({"design": json.loads((FIX / "store-answer-gradient.json").read_text())["design"], "home": PACK}),
             "codeanswer2": j({"design": json.loads((FIX / "store-answer-gradient.json").read_text())["design"]}),
             "inboxnone": j({"items": [], "poll": 604800}),
             "inboxitem": j({"items": [{"code": INBOX_CODE, "title": "Night"}], "poll": 604800})}
    cases.update(extra or {})
    with tempfile.TemporaryDirectory() as d:
        ch = Path(d) / "ch"
        shutil.copytree(ROKU / "channel", ch)
        xml = (ch / "components" / "HomeScene.xml").read_text()
        xml = re.sub(r"<Animation.*?</Animation>", '<Node id="fade" />', xml, flags=re.S)
        xml = xml.replace('<script type="text/brightscript" uri="pkg:/components/DesignDraw.brs" />',
                          '<script type="text/brightscript" uri="pkg:/components/DesignDraw.brs" />\n'
                          '    <script type="text/brightscript" uri="pkg:/components/TestHook.brs" />')
        (ch / "components" / "HomeScene.xml").write_text(xml)
        (ch / "components" / "TestHook.brs").write_text(HOOK)
        for f in ("DesignDraw.brs", "AccountLink.brs"):
            p = ch / "components" / f
            src = p.read_text()
            src = src.replace('CreateObject("roRegistrySection", "couchtv-design")', "testRegistry()")
            src = src.replace('CreateObject("roRegistrySection", "couchtv-account")', "testRegistry()")
            src = src.replace('"cachefs:/couchtv-design-"', '"tmp:/cachefs-couchtv-design-"')
            p.write_text(src)
        home = (ch / "components" / "HomeScene.brs").read_text()
        # the requests are caught, not sent
        caught = ('    if m.sent = invalid then m.sent = []\n    m.sent.push({ tag: tag, url: url, method: method, body: body, auth: auth })\n')
        assert home.count('    m.tasks.push(t)\n    t.control = "run"\n') == 1
        home = home.replace('    m.tasks.push(t)\n    t.control = "run"\n', caught)
        home = home.replace("    loadAll()\nend sub", "    loadAll()\n    " + entry + "()\nend sub", 1)
        home = home.replace('CreateObject("roFileSystem")', "testFs()")
        (ch / "components" / "HomeScene.brs").write_text(home)
        (ch / "config.json").write_text(json.dumps({"bridge": "", "tv": ""}))
        (ch / "cases.json").write_text(json.dumps(cases))
        (ch / "source" / "main.brs").write_text(
            'sub Main()\n    screen = CreateObject("roSGScreen")\n    port = CreateObject("roMessagePort")\n'
            '    screen.setMessagePort(port)\n    screen.CreateScene("HomeScene")\n    screen.show()\nend sub\n')
        r = subprocess.run([str(BRS), "-r", str(ch), str(ch / "source" / "main.brs")], capture_output=True, text=True, timeout=180)
    everything = r.stdout + r.stderr
    at = r.stdout.find("RESULT ")
    known = ("Failed to create roSGNode with type Standard",)
    errors = [ln for ln in everything.splitlines() if not ln.startswith("RESULT ") and ("ERROR" in ln or "attempted" in ln or "rror" in ln) and not any(k in ln for k in known)]
    if at < 0 or errors:
        raise AssertionError("the scene did not run:\n" + everything[-4000:])
    # the link, the token and the device code are never printed, whatever happens
    for secret in (LINK, OLDLINK, TOKEN, DEVICE):
        if secret in everything.replace(r.stdout[at:], ""):
            raise AssertionError("a secret was printed")
    return json.loads(r.stdout[at + len("RESULT "):].strip(), strict=False)


@unittest.skipUnless(BRS.exists(), "run `npm ci --prefix roku` for the BrightScript interpreter")
class Flow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = run_scene("testHook")

    def test_it_asks_for_a_code_with_no_account_and_no_cookie(self):
        r = self.r
        self.assertFalse(r["start_unlinked"])
        self.assertEqual(r["opening"]["screen"]["text"][-1], "Making a code...")
        q = r["opening"]["req"]
        self.assertEqual((q["tag"], q["method"], q["url"]), ("al-start", "POST", "https://couchtv.joshuaseage.com/v1/setup/device"))
        self.assertEqual(q["auth"], "")

    def test_the_screen_shows_the_code_big_and_the_short_page(self):
        t = self.r["waiting"]["screen"]
        self.assertTrue(t["visible"])
        self.assertIn("KQ7M-4PZX", t["text"])
        self.assertIn("couchtv.joshuaseage.com/link-setup", t["text"])
        self.assertTrue(any("Yes, link it" in x for x in t["text"]))
        self.assertEqual(self.r["waiting"]["state"], "waiting")

    def test_it_polls_with_the_device_code_until_allow(self):
        p = self.r["poll"]
        self.assertEqual((p["tag"], p["url"]), ("al-poll", "https://couchtv.joshuaseage.com/v1/setup/device/poll"))
        self.assertEqual(jb(p["body"]), {"device_code": DEVICE})
        self.assertEqual(self.r["pending"], "waiting")
        self.assertEqual(self.r["linking"]["state"], "linking")

    def test_it_registers_as_a_roku_with_the_setup_token_only_in_the_header(self):
        q = self.r["linking"]["req"]
        self.assertEqual((q["tag"], q["url"], q["auth"]), ("al-tv", "https://couchtv.joshuaseage.com/v1/setup/tv", TOKEN))
        self.assertNotIn(TOKEN, q["body"])
        b = jb(q["body"])
        self.assertEqual(b["tv"]["platform"], "Roku OS")
        self.assertTrue(b["tv_page"])
        self.assertNotIn("tv_id", b)                     # a first link

    def test_the_link_is_kept_and_studio_is_told(self):
        k = self.r["kept"]
        self.assertTrue(k["linked"] and k["same"])
        self.assertEqual(k["tvid"], TVID)
        q = k["req"]
        self.assertEqual((q["tag"], q["auth"]), ("al-done", TOKEN))
        self.assertTrue(jb(q["body"])["linked"])
        self.assertEqual(self.r["done"]["state"], "done")
        self.assertIn("Linked", self.r["done"]["screen"]["text"])
        self.assertEqual(self.r["end_auth"], "token")    # the 2 hour sign in is let go

    def test_the_link_goes_only_in_a_header(self):
        for s in self.r["sent"]:
            self.assertNotIn(LINK, s["url"])
            if s["tag"] != "al-done":
                self.assertNotIn(LINK, s["body"], s["tag"])
            self.assertTrue(s["url"].startswith("https://"))
            if s["auth"]:
                self.assertIn(s["tag"], ("al-tv", "al-done", "al-end", "al-inbox", "al-leave"))

    def test_the_home_comes_with_the_link_and_the_design_asks_first(self):
        h = self.r["home"]
        self.assertEqual(h["people"], 2)
        self.assertTrue(h["shown"])
        self.assertEqual(h["pack"]["town"]["name"], "Springfield")
        self.assertEqual(h["pack"]["wifi"]["name"], "Guest net")
        self.assertTrue(h["kept"])                       # no design on this TV: the account's is kept...
        self.assertTrue(h["asked_first"])                # ...and asked about before it shows
        tags = self.r["after_done"]
        self.assertIn("al-code", tags)                   # the code that came with the link was redeemed
        self.assertEqual(self.r["inbox_req"]["tag"], "al-inbox")
        self.assertEqual(self.r["inbox_req"]["auth"], LINK)
        self.assertEqual(self.r["inbox_req"]["method"], "GET")
        # a design that waits is redeemed at the design store with its code
        q = self.r["item_req"]
        self.assertEqual((q["tag"], q["url"], q["auth"]), ("al-code", "https://tvdesigner.sites.underseage.studio/v1/designs/fetch", ""))
        self.assertEqual(jb(q["body"]), {"code": INBOX_CODE})

    def test_a_design_sent_later_never_replaces_the_one_on_the_tv_without_a_yes(self):
        self.assertTrue(self.r["held"]["held"])
        self.assertTrue(self.r["held"]["own_kept"])

    def test_ok_closes_the_screen(self):
        self.assertTrue(self.r["key_done"])
        self.assertFalse(self.r["closed"])

    def test_unlink_tells_studio_and_forgets_it_here(self):
        u = self.r["unlinked"]
        self.assertFalse(u["linked"])
        self.assertFalse(u["home"])
        self.assertEqual(u["people"], 0)
        self.assertEqual((u["req"]["tag"], u["req"]["auth"], u["req"]["url"]), ("al-leave", LINK, "https://couchtv.joshuaseage.com/v1/setup/leave"))
        self.assertEqual(u["tvid"], TVID)                # linking again finds the same TV


@unittest.skipUnless(BRS.exists(), "run `npm ci --prefix roku` for the BrightScript interpreter")
class Failures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = run_scene("testDenied")

    def test_no_or_run_out(self):
        self.assertEqual(self.r["gone"]["state"], "gone")
        self.assertTrue(any("ran out" in x for x in self.r["gone"]["screen"]["text"]))
        self.assertEqual(self.r["again"], "opening")     # OK tries again

    def test_too_many_tries_and_back_closes(self):
        self.assertEqual(self.r["slow"]["state"], "error")
        self.assertTrue(any("Too many tries" in x for x in self.r["slow"]["screen"]["text"]))
        self.assertTrue(self.r["closed"])

    def test_a_full_account_says_so(self):
        self.assertTrue(any("most TVs" in x for x in self.r["full"]["text"]))

    def test_a_removed_row_is_asked_for_again_as_a_new_tv(self):
        self.assertIn("tv_id", jb(self.r["retry"]["first"]))
        self.assertNotIn("tv_id", jb(self.r["retry"]["second"]))
        self.assertFalse(self.r["retry"]["tvid"])

    def test_back_waits_while_linking(self):
        self.assertTrue(self.r["linking_kept"])

    def test_a_link_studio_forgot_is_forgotten_but_a_newer_one_stays(self):
        self.assertFalse(self.r["forgot"])
        self.assertTrue(self.r["newer_stays"])


class Package(unittest.TestCase):
    def test_the_scene_loads_the_account_scripts(self):
        xml = (COMP / "HomeScene.xml").read_text()
        self.assertIn('uri="pkg:/components/AccountLib.brs"', xml)
        self.assertIn('uri="pkg:/components/AccountLink.brs"', xml)
        self.assertIn('id="alink"', xml)
        self.assertIn('id="alTick"', xml)

    def test_the_library_makes_no_nodes_and_asks_nothing(self):
        src = (COMP / "AccountLib.brs").read_text()
        for bad in ('"roSGNode"', "ReadAsciiFile", "roUrlTransfer", "roRegistrySection", "m.top", "print "):
            self.assertNotIn(bad, src)

    def test_nothing_logs(self):
        for f in ("AccountLib.brs", "AccountLink.brs", "Fetch.brs"):
            self.assertNotRegex((COMP / f).read_text(), r"(?m)^\s*print\b", f)

    def test_the_link_is_only_sent_to_studios_own_https_address(self):
        src = (COMP / "AccountLink.brs").read_text()
        self.assertNotIn("http://", src)
        self.assertEqual(re.findall(r'fetch\("al-[a-z]+", ([^,]+),', src).count("alStudio() + \"/v1/setup/inbox\""), 1)
        fetch = (COMP / "Fetch.brs").read_text()
        self.assertIn('"Authorization", "Bearer "', fetch)

    def test_the_zip_carries_the_files(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("roku_build", ROKU / "build.py")
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        import zipfile
        path = build.build(out=tempfile.mkdtemp())
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
        self.assertIn("components/AccountLib.brs", names)
        self.assertIn("components/AccountLink.brs", names)


if __name__ == "__main__":
    unittest.main()
