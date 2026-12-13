// Link this TV to your account from the TV itself (tv-home/web/account-link.js), for Samsung, LG and the other web TVs:
// the device sign in against a pretend Couch TV Studio, the link kept as a password (only to Studio, only as Bearer,
// never in a body, a log or the page's other stores), the inbox answered in the launcher's shape, Unlink, and Android
// untouched (a launcher that keeps the link itself turns all of it off). Also design-code.js linked()/unlink() and
// get(code, homeOnly), and app.js's row and screen. Run: node tests/test_web_account_link.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const web = path.join(__dirname, "../tv-home/web");
const LINK = "L".repeat(20) + "k_-9".repeat(5) + "abc";        // 43
const DEVICE = "D".repeat(43), TOKEN = "T".repeat(43);
const TV_ID = "1e33edbc-1af1-40cc-ba75-7e5ff83666ad";
const j = (o) => JSON.parse(JSON.stringify(o));
const CODE = "CTV1-" + "Ab3_-".repeat(8) + "xyz";

function load({ answers = [], tvos = null, mem = {}, search = "", logs = [], protocol = "file:" } = {}) {
  const sent = [];
  const sandbox = {
    location: { search, protocol },
    localStorage: { getItem: (k) => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = String(v); }, removeItem: (k) => { delete mem[k]; } },
    navigator: { userAgent: "Mozilla/5.0 (SMART-TV; LINUX; Tizen 6.0) AppleWebKit/537.36 (KHTML, like Gecko) Version/6.0 TV Safari/537.36" },
    screen: { width: 1920, height: 1080 }, devicePixelRatio: 1,
    console: { log: (...a) => logs.push(a.join(" ")), warn: (...a) => logs.push(a.join(" ")), error: (...a) => logs.push(a.join(" ")) },
    setTimeout, clearTimeout, Promise, JSON, encodeURIComponent, decodeURIComponent,
    atob: (s) => Buffer.from(s, "base64").toString("latin1"),
    COUCH_CONFIG: { design_store: "https://designs.example" },
    webapis: { productinfo: { getRealModel: () => "QA55LS03AAWXXY" } },
    fetch: (url, opt) => {
      sent.push({ url, opt, body: opt.body === undefined ? undefined : JSON.parse(opt.body) });
      const a = answers.shift();
      if (!a || a === "offline") return Promise.reject(new Error("down"));
      return Promise.resolve({ ok: a.status >= 200 && a.status < 300, status: a.status,
        headers: { get: (n) => (n.toLowerCase() === "retry-after" && a.retry ? String(a.retry) : null) },
        text: () => Promise.resolve(typeof a.body === "string" ? a.body : JSON.stringify(a.body || {})) });
    },
  };
  sandbox.tizen = {};
  if (tvos) sandbox.TVOS = tvos;
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(path.join(web, "account-link.js"), "utf8"), sandbox);
  vm.runInContext(fs.readFileSync(path.join(web, "design-code.js"), "utf8"), sandbox);
  return { L: sandbox.CouchAccountLink, C: sandbox.CouchDesignCode, mem, sent, logs };
}
const tizenTvos = () => ({ version: () => "0.13.34", kept: () => null, keep: () => {} });   // samsung/app/tizen.js: no accountLinked
const DEV = { status: 201, body: { device_code: DEVICE, user_code: "KQ7M-4PZX", verify: "https://couchtv.joshuaseage.com/link-setup", interval: 5, expires_in: 600 } };
const REG = { status: 200, body: { tv_id: TV_ID, name: "Samsung Frame", link: LINK, code: CODE, design: "Sunday morning", home: { v: 1, rev: 3, people: [] } } };

(async () => {
  console.log("Running web account link tests...");

  // ---- 1. the whole link: a code, waiting, Allow, the TV registered, the link kept, done, the sign in let go ----
  {
    const logs = [];
    const t = load({ tvos: tizenTvos(), logs, answers: [DEV, { status: 428, body: { error: "pending" } }, { status: 200, body: { token: TOKEN, trusted: true } }, REG, { status: 200, body: { ok: true } }, { status: 200, body: { ended: true } }] });
    assert.strictEqual(t.L.can(), true, "a TV with no TVOS.accountLinked links itself");
    assert.strictEqual(t.C.linked(), false);
    const s = await t.L.start();
    assert.strictEqual(s.code, "KQ7M-4PZX");
    assert.strictEqual(s.page, "https://couchtv.joshuaseage.com/link-setup?c=KQ7M4PZX&n=Samsung%20TV&t=1", "the QR: Studio's Allow page, the code, the name, from the TV");
    assert.strictEqual(s.every, 5000);
    assert.strictEqual(t.sent[0].url, "https://couchtv.joshuaseage.com/v1/setup/device");
    assert.strictEqual(t.sent[0].opt.credentials, "omit"); assert.strictEqual(t.sent[0].opt.redirect, "error"); assert.strictEqual(t.sent[0].opt.referrerPolicy, "no-referrer");
    assert.deepStrictEqual(j(await t.L.poll(s)), { state: "waiting" });
    assert.deepStrictEqual(j(t.sent[1].body), { device_code: DEVICE });
    const r = await t.L.poll(s);
    assert.strictEqual(r.state, "linked"); assert.strictEqual(r.name, "Samsung Frame"); assert.strictEqual(r.code, CODE);
    assert.strictEqual(r.home, undefined, "the pack comes with the design code, not here");
    const reg = t.sent[3];
    assert.strictEqual(reg.url, "https://couchtv.joshuaseage.com/v1/setup/tv");
    assert.strictEqual(reg.opt.headers.authorization, "Bearer " + TOKEN);
    assert.deepStrictEqual(j(reg.body), { tv: { platform: "Tizen", brand: "Samsung", model: "QA55LS03AAWXXY", couchtv: "0.13.34", res: "1920x1080" }, name: "Samsung TV", tv_page: true });
    const done = t.sent[4];
    assert.strictEqual(done.url, "https://couchtv.joshuaseage.com/v1/setup/done");
    assert.strictEqual(done.body.linked, true); assert.strictEqual(done.body.link, LINK, "done names the link it took (setup.mjs promotes exactly that one)");
    assert.strictEqual(t.sent[5].url, "https://couchtv.joshuaseage.com/v1/setup/end", "the 2 hour sign in is let go");
    assert.strictEqual(t.mem["couchtv.account.link"], LINK);
    assert.deepStrictEqual(JSON.parse(t.mem["couchtv.account.tv"]), { id: TV_ID, name: "Samsung Frame" });
    assert.strictEqual(t.C.linked(), true, "design-code.js sees the link");
    assert.strictEqual(await t.L.poll(s).then((x) => x.state), "denied", "the device code is never asked with again");
    // the link is a password: only ever in the Authorization header, to Studio, never in a body or a log
    for (const q of t.sent) {
      assert.ok(q.url.startsWith("https://couchtv.joshuaseage.com/"), q.url);
      assert.ok(!JSON.stringify(q.body || {}).includes(LINK) || q.url.endsWith("/v1/setup/done"), "only done names it (to Studio)");
    }
    assert.ok(!logs.join("\n").includes(LINK) && !logs.join("\n").includes(TOKEN), "never logged");
  }

  // ---- 2. linking again: the same TV row by its kept id; a row removed since: a new one; the old link let go ----
  {
    const mem = { "couchtv.account.tv": JSON.stringify({ id: TV_ID, name: "Samsung Frame" }), "couchtv.account.link": "O".repeat(43) };
    const t = load({ tvos: tizenTvos(), mem, answers: [{ status: 200, body: { token: TOKEN } }, { status: 404, body: { error: "not_found" } }, { ...REG, body: { ...REG.body, tv_id: "2e33edbc-1af1-40cc-ba75-7e5ff83666ad" } }, { status: 200 }, { status: 200 }, { status: 200 }] });
    const r = await t.L.poll({ device: DEVICE, expires: Date.now() + 60000, name: "Samsung Frame" });
    assert.strictEqual(r.state, "linked");
    assert.strictEqual(t.sent[1].body.tv_id, TV_ID, "asked for its own row first");
    assert.strictEqual(t.sent[2].body.tv_id, undefined, "a row gone from the account: a new one");
    const leave = t.sent.find((q) => q.url.endsWith("/v1/setup/leave"));
    assert.ok(leave, "the link before is let go"); assert.strictEqual(leave.opt.headers.authorization, "Bearer " + "O".repeat(43));
  }

  // ---- 3. the inbox, in the launcher's shape (AccountLink.kt readInbox) ----
  {
    const items = { status: 200, body: { items: [{ code: "bad", title: "x" }, { code: CODE, title: "<b>Beach</b>\u0007" }], poll: 9 } };
    const t = load({ tvos: tizenTvos(), mem: { "couchtv.account.link": LINK }, answers: [items, { status: 200, body: { items: [], poll: 999999999, drop_keys: true } }, { status: 429, retry: 120 }, { status: 500 }, "offline", { status: 401 }] });
    const a = await t.L.inbox();
    assert.deepStrictEqual(JSON.parse(JSON.stringify(a)), { state: "item", poll: 30, code: CODE, title: "b Beach /b" });
    assert.strictEqual(t.sent[0].opt.method, "GET"); assert.strictEqual(t.sent[0].opt.headers.authorization, "Bearer " + LINK);
    assert.strictEqual(t.sent[0].opt.body, undefined);
    assert.deepStrictEqual(JSON.parse(JSON.stringify(await t.L.inbox())), { state: "none", poll: 1728000, drop_keys: true });
    assert.deepStrictEqual(JSON.parse(JSON.stringify(await t.L.inbox())), { state: "wait", wait: 120 });
    assert.strictEqual((await t.L.inbox()).state, "error");
    assert.strictEqual((await t.L.inbox()).state, "error");
    assert.strictEqual((await t.L.inbox()).state, "unlinked", "a 401: the link is forgotten");
    assert.strictEqual(t.mem["couchtv.account.link"], undefined);
    // the page reads it as it reads the launcher's answer
    assert.strictEqual(t.C.readInboxAnswer(a).state, "item");
  }

  // ---- 4. Unlink: Studio told, the link gone here whatever it answers ----
  {
    const t = load({ tvos: tizenTvos(), mem: { "couchtv.account.link": LINK }, answers: ["offline"] });
    assert.strictEqual(t.C.unlink(), true);
    assert.strictEqual(t.sent[0].url, "https://couchtv.joshuaseage.com/v1/setup/leave");
    assert.strictEqual(t.sent[0].opt.headers.authorization, "Bearer " + LINK);
    assert.strictEqual(t.mem["couchtv.account.link"], undefined);
    assert.strictEqual(t.C.linked(), false);
  }

  // ---- 5. Android: the launcher keeps the link, so none of this runs ----
  {
    const tv = { accountLinked: () => true, unlinkAccount: () => true };
    const t = load({ tvos: tv, mem: { "couchtv.account.link": LINK }, answers: [] });
    assert.strictEqual(t.L.can(), false); assert.strictEqual(t.L.linked(), false);
    assert.strictEqual(t.C.linked(), true, "the launcher's answer");
    assert.strictEqual(t.C.unlink(), true); assert.strictEqual(t.sent.length, 0, "nothing sent from the page");
  }

  // ---- 6. no answer, busy, too many, bad shapes ----
  {
    for (const [ans, kind] of [["offline", "offline"], [{ status: 503 }, "busy"], [{ status: 429, retry: 300 }, "slow"], [{ status: 201, body: { device_code: "x", user_code: "KQ7M-4PZX" } }, "busy"], [{ status: 201, body: { device_code: DEVICE, user_code: "<b>" } }, "busy"]]) {
      const t = load({ tvos: tizenTvos(), answers: [ans] });
      await assert.rejects(t.L.start(), (e) => e.kind === kind, JSON.stringify(ans));
    }
    // a verify page that is not Studio's https page: Studio's own is used
    const t = load({ tvos: tizenTvos(), answers: [{ status: 201, body: { ...DEV.body, verify: "javascript:alert(1)" } }] });
    assert.ok((await t.L.start()).page.startsWith("https://couchtv.joshuaseage.com/link-setup?c="));
    // run out, No pressed: denied; the account full: full; a link of the wrong shape is never kept
    const d = load({ tvos: tizenTvos(), answers: [{ status: 401 }] });
    assert.strictEqual((await d.L.poll({ device: DEVICE, expires: Date.now() + 9000 })).state, "denied");
    assert.strictEqual((await d.L.poll({ device: DEVICE, expires: Date.now() - 1 })).state, "denied");
    const f = load({ tvos: tizenTvos(), answers: [{ status: 200, body: { token: TOKEN } }, { status: 409, body: { error: "tv_limit" } }] });
    assert.strictEqual((await f.L.poll({ device: DEVICE, expires: Date.now() + 9000 })).state, "full");
    const w = load({ tvos: tizenTvos(), answers: [{ status: 200, body: { token: TOKEN } }, { ...REG, body: { ...REG.body, link: "short" } }] });
    assert.strictEqual((await w.L.poll({ device: DEVICE, expires: Date.now() + 9000 })).state, "failed");
    assert.strictEqual(w.mem["couchtv.account.link"], undefined);
    // a ?mock preview may use a local site; the TV page never takes another address
    assert.strictEqual(load({ search: "?mock&linkstore=http%3A%2F%2F127.0.0.1%3A5491" }).L._studio(), "http://127.0.0.1:5491");
    assert.strictEqual(load({ search: "?linkstore=http%3A%2F%2F127.0.0.1%3A5491" }).L._studio(), "https://couchtv.joshuaseage.com");
    assert.strictEqual(load({ search: "?mock&linkstore=https%3A%2F%2Fevil.example" }).L._studio(), "https://couchtv.joshuaseage.com");
  }

  // ---- 6b. only a packaged TV app links: a page the bridge serves over http shows no row (Studio would refuse its origin) ----
  {
    assert.strictEqual(load({ tvos: tizenTvos(), protocol: "file:" }).L.can(), true, "file:// (LG, Samsung): links");
    assert.strictEqual(load({ tvos: tizenTvos(), protocol: "app:" }).L.can(), true, "an app scheme: links");
    assert.strictEqual(load({ tvos: tizenTvos(), protocol: "http:" }).L.can(), false, "served by the bridge over http: no link");
    assert.strictEqual(load({ tvos: tizenTvos(), protocol: "https:" }).L.can(), false, "a website: no link");
    assert.strictEqual(load({ tvos: tizenTvos(), protocol: "http:" }).C.linked(), false);
    assert.strictEqual(load({ tvos: tizenTvos(), protocol: "http:", search: "?mock&linkstore=http%3A%2F%2F127.0.0.1%3A5491" }).L.can(), true, "the ?mock preview with a local site");
  }

  // ---- 7. get(code, homeOnly): the home pack is held, the design on the TV is not replaced ----
  {
    const pack = { v: 1, rev: 4, at: "2026-12-07T00:00:00Z", wipe: false, people: [{ id: "p_abc1234", name: "Sam", kids: false }] };
    const t = load({ tvos: tizenTvos(), answers: [{ status: 200, body: { design: { v: 1, background: { colour: "#112233" } }, home: pack } }] });
    await t.C.get(CODE, true);
    assert.strictEqual(t.mem["couchtv.design.fetched"], undefined, "no design kept");
    const held = t.C.takeHome(true);
    assert.ok(held && held.people && held.people[0].name === "Sam", "the pack waits for the home to start");
  }

  // ---- 8. app.js and index.html: the row, the screen, the inbox through the page's own link ----
  {
    const app = fs.readFileSync(path.join(web, "app.js"), "utf8"), html = fs.readFileSync(path.join(web, "index.html"), "utf8");
    assert.ok(html.indexOf('src="account-link.js"') > html.indexOf('src="design-code.js"') && html.indexOf('src="account-link.js"') < html.indexOf('src="app.js"'));
    assert.ok(app.includes('label: "Link this TV to your account"'), "the row");
    assert.ok(app.includes('W.inbox().then(function (a) { accountInbox(a); }'), "the inbox answer goes the launcher's way");
    assert.ok(app.includes("CouchDesignCode.get(r.code, true)"), "linking keeps the design on the TV");
    assert.ok(/stopInbox\(\);[^\n]*\n\s*stopAccountLink\(\);/.test(app), "closing Home settings stops asking");
    for (const bad of ["beta", "Beta", "coming soon", "Coming soon"]) assert.ok(!fs.readFileSync(path.join(web, "account-link.js"), "utf8").includes(bad));
  }

  console.log("Web account link tests passed.");
})().catch((e) => { console.error(e); process.exit(1); });
