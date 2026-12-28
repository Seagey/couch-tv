// The live settings menu (tune.js, and "the live settings menu" in app.js), in a real browser.
//   - closed it is not there: nothing in the page, its files not even loaded before the first time
//   - Settings, an app's menu and a show's menu open it, the last two on their own part
//   - moving in it changes nothing on the home; a value shows on the home at once and is saved once the pressing stops
//   - Left takes a step back, holding OK puts one setting back, the last row puts everything back exactly as it was
//   - Back goes one step at a time; Home, leaving the page and the TV going to sleep close it and save
//   - with no music on it shows a sample song, which is never left behind; real music takes its place
//   - kids mode or files that did not arrive: the settings themselves are still there
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_tune_browser.mjs [only this check]
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(process.env.COUCHTV_ROOT || path.join(path.dirname(fileURLToPath(import.meta.url)), ".."));
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".ttf": "font/ttf" };
const server = http.createServer((req, res) => {
  const f = path.join(ROOT, path.normalize(decodeURIComponent(req.url.split("?")[0])).replace(/^(\.\.[/\\])+/, ""));
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html?mock=1&offline=1&people=0";
const browser = await chromium.launch();

let passed = 0, name = "";
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + name + ": " + m); } };
const same = (a, b, m) => ok(JSON.stringify(a) === JSON.stringify(b), m + " (" + JSON.stringify(a) + ", expected " + JSON.stringify(b) + ")");

const SONG = { available: true, title: "First song", artist: "Someone", state: "playing", position: 17000, duration: 191000, speed: 1, actions: 3125244, package: "com.spotify.tv.android" };
// o.set: the settings kept on the TV; o.tv false: the mock's own TV, which has shows and no music
async function home(o = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 } }), p = await ctx.newPage(), errors = [];
  p.on("pageerror", (e) => errors.push(String(e.stack || e)));
  await p.addInitScript((o) => {
    if (!localStorage.getItem("test.set")) {
      localStorage.setItem("test.set", "1");
      localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s: o.set || {}, updated: 1 }));
      if (o.set && o.set.look) localStorage.setItem("mock:tvhome.look", o.set.look);
    }
    if (o.config) { let c = {}; Object.defineProperty(window, "COUCH_CONFIG", { get: () => c, set: (v) => { c = Object.assign({}, v, o.config); } }); }
    window.__saves = 0;
    const put = Storage.prototype.setItem;
    Storage.prototype.setItem = function (k) { if (k === "mock:tvhome.settings") window.__saves++; return put.apply(this, arguments); };
    window.spotifyNow = o.song || { available: false, state: "stopped" };
    if (o.pc) {   // a computer at home: it keeps the settings as bridge/server.py does, "pc.phone" is what the phone changed there
      const at = () => JSON.parse(localStorage.getItem("pc") || '{"settings":{},"updated":"1"}'), put = (v) => localStorage.setItem("pc", JSON.stringify(v));
      if (!localStorage.getItem("pc")) put({ settings: o.set, updated: "1" });
      window.__phone = (place) => { const c = at(); c.settings.place = place; c.updated = String(+c.updated + 1); put(c); };
      let real = null;
      Object.defineProperty(window, "MOCK_API", { get: () => real && ((m, path, body) => {
        const late = (v, ms) => new Promise((done) => setTimeout(() => done(typeof v === "function" ? v() : v), ms));
        if (path.startsWith("/api/continue")) return late(null, 1500).then(() => real(m, path, body));
        if (!path.startsWith("/api/settings")) return real(m, path, body);
        if (m === "GET") return late(() => Object.assign({ ok: true, mode: "bridge" }, at()), 150);
        return late(() => {
          const c = at(), s = JSON.parse(JSON.stringify(body.settings)), kept = [];
          if (body.seen && body.seen !== c.updated) ["place", "photos"].forEach((k) => { if (c.settings[k] === undefined) delete s[k]; else s[k] = c.settings[k]; kept.push(k); });
          put({ settings: s, updated: String(+c.updated + 1) }); return { ok: true, settings: s, updated: at().updated, kept };
        }, 150);
      }), set: (v) => { real = v; } });
    }
    if (o.tv !== false) {
      const apps = ["Netflix", "YouTube", "Disney+", "Prime Video", "Apple TV"].map((n, i) => ({ package: "test.app" + i, label: n }));
      window.TVOS = { spotifyState: () => JSON.stringify(window.spotifyNow), spotifyMusic: () => JSON.stringify(window.spotifyNow), spotifyHasPermission: () => true, musicAccess: () => true,
        spotifyControl: () => true, apps: () => JSON.stringify(apps), launch: (x) => { window.__opened = x; return true; }, appInfo: () => true };
    }
  }, o);
  const late = { on: false };   // on: tune.js arrives late, as it does on a TV
  await p.route("**/tune.js*", async (r) => { if (late.on) await new Promise((d) => setTimeout(d, 500)); await r.continue().catch(() => {}); });
  if (o.route) await o.route(p);
  await p.goto((o.tv === false ? BASE.replace("&offline=1", "") : BASE) + (o.q || ""));
  const up = () => p.waitForFunction(() => window.tv && document.querySelectorAll("#grid .app").length > 3);
  await up(); await p.waitForTimeout(500);
  const KEYS = { U: "ArrowUp", D: "ArrowDown", L: "ArrowLeft", R: "ArrowRight", O: "Enter", B: "Escape" };
  // "D D O" presses, H holds OK, a number waits
  const k = async (list) => { for (const x of list.split(" ")) {
    if (x === "H") { await p.keyboard.down("Enter"); await p.waitForTimeout(750); await p.keyboard.up("Enter"); }
    else if (KEYS[x]) await p.keyboard.press(KEYS[x]); else await p.waitForTimeout(+x);
    await p.waitForTimeout(30);
  } };
  const menu = () => p.evaluate(() => {
    const m = document.querySelector("#tune.on");
    return m && { head: m.querySelector(".tn-head b").textContent, foot: m.querySelector(".tn-foot").textContent, at: (m.querySelector(".tn-list .focus") || { getAttribute() {} }).getAttribute("aria-label"),
      rows: [...m.querySelectorAll(".tn-list .tn-row")].map((r) => r.getAttribute("aria-label")), changed: m.querySelectorAll(".tn-list .ch").length };
  });
  const open = async () => { await p.evaluate(() => window.tv.settingsKey()); await k("D O"); await p.waitForSelector("#tune.on"); await p.waitForTimeout(120); };
  const go = async (label) => { for (let i = 0; i < 30; i++) { const m = await menu(); if (m.at.split(", ")[0] === label) return true; await k(m.rows.findIndex((x) => x.split(", ")[0] === label) < m.rows.indexOf(m.at) ? "U" : "D"); } ok(false, "no row " + label); return false; };
  const part = async (label, row) => { await go(label); await k("O 150"); if (row) await go(row); };
  return { p, k, menu, open, late, go, part, up, errors, saved: () => p.evaluate(() => JSON.parse(localStorage.getItem("mock:tvhome.settings")).s), html: (c) => p.evaluate((c) => document.documentElement.classList.contains(c), c), close: () => ctx.close() };
}

const CHECKS = {
  async "closed, it is not there"() {
    const h = await home({ set: { look: "night" } });
    const count = () => h.p.evaluate(() => [!!document.getElementById("tune"), document.body.querySelectorAll("*").length]);
    ok(!(await h.p.evaluate(() => !!(window.CouchTune || document.querySelector('[src*="tune"], [href*="tune"]')))), "its files are not loaded before it is asked for");
    await h.p.evaluate(() => window.tv.settingsKey()); await h.k("B 100");   // the Settings menu keeps its own rows
    const before = await count();
    await h.open(); await h.k("O 200 B B 300");
    same(await count(), before, "nothing of it stays in the page");
    ok(await h.p.evaluate(() => !!document.querySelector("#grid .focus")), "the remote is on the home again");
    return h;
  },
  async "moving changes nothing on the home"() {
    const h = await home({ set: { look: "night" } });
    await h.open(); await h.part("Clock"); await h.k("1300");
    await h.p.evaluate(() => { window.__m = []; new MutationObserver((l) => l.forEach((x) => { const e = x.target.nodeType === 1 ? x.target : x.target.parentNode; if (e.id !== "sr" && !e.closest("[aria-live]")) window.__m.push((e.closest("#tune") ? "" : "home ") + (e.id || e.className)); })).observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true }); });
    await h.k("D 200");
    const m = await h.p.evaluate(() => window.__m);
    same(m.filter((x) => x.startsWith("home")), [], "the home is not touched");
    ok(m.length <= 7, "two rows, their screen reader marks and the count change: " + m.join(", "));
    return h;
  },
  async "a change shows at once and is saved once"() {
    const h = await home({ set: { look: "night" } });
    await h.open(); await h.part("Clock");
    await h.p.evaluate(() => { window.__saves = 0; });
    for (let i = 0; i < 5; i++) await h.k("R");
    ok(await h.html("no-clock"), "the clock is off on the home");
    same(await h.p.evaluate(() => window.__saves), 0, "not saved while pressing");
    ok(await h.p.evaluate(() => document.querySelector("#tune").classList.contains("adj")), "only its row stays in front while it changes");
    await h.k("900");
    same(await h.p.evaluate(() => window.__saves), 1, "saved once");
    same((await h.saved()).show_clock, false, "what is saved");
    await h.k("700");
    ok(!(await h.p.evaluate(() => document.querySelector("#tune").classList.contains("adj"))), "and the whole menu is back");
    return h;
  },
  async "one step back, one setting back, everything back"() {
    const set = { look: "night", scene_seconds: 30 }, h = await home({ set });
    await h.open(); await h.part("Background", "Each scene stays");
    same((await h.menu()).at, "Each scene stays, 30 seconds", "as it was set");
    await h.k("R R L"); same((await h.menu()).at, "Each scene stays, 45 seconds", "Left is one step back");
    same((await h.menu()).changed, 1, "it has the dot of a changed setting");
    await h.k("H"); same((await h.menu()).at, "Each scene stays, 30 seconds", "holding OK puts it back");
    same((await h.menu()).changed, 0, "and the dot is gone");
    await h.k("L"); await h.go("Glass panels"); await h.k("R R B"); await h.part("Clock"); await h.k("R B");
    await h.go("Put everything back"); same((await h.menu()).at, "Put everything back, 3 changed", "the last row counts them");
    await h.k("O 100");
    ok((await h.menu()).rows.every((x) => !x.startsWith("Put everything back")), "nothing left to put back");
    ok(!(await h.html("no-clock")) && !(await h.html("glass")), "the home is as it was");
    await h.k("B 100"); same(await h.saved(), set, "and so are the settings, with nothing added");
    return h;
  },
  async "one of several goes back, or cannot"() {
    const h = await home({ set: { look: "night", scene_order: ["night", "golden", "water", "fog", "dawn"], scenes_off: ["golden", "water", "fog", "dawn"] } });
    await h.open(); await h.part("Clock"); await h.k("R B"); await h.part("Background", "Each scene stays"); await h.k("R R H 900");
    let s = await h.saved(); same([s.show_clock, "scene_seconds" in s], [false, false], "only what is still changed stays saved");
    await h.k("R L 900"); s = await h.saved(); ok(!("scene_seconds" in s), "stepped back by hand it is not kept either");
    const all = (await h.menu()).rows.filter((x) => /, (On|Off)$/.test(x) && !/^Glass|^Christmas/.test(x)), one = all.find((x) => / On$/.test(x)), off = all.find((x) => / Off$/.test(x));
    ok(one && off, "one scene on: " + all.join("; "));
    await h.go(off.split(",")[0]); await h.k("O"); await h.go(one.split(",")[0]); await h.k("O"); await h.go(off.split(",")[0]); await h.k("H");
    const m = await h.menu(); ok(/, On$/.test(m.at) && m.changed === 2 && !/Hold OK/.test(m.foot), "the last scene that is on stays, still marked, and it says why: " + m.foot);
    await h.k("B"); await h.go("Put everything back"); await h.k("O 900 B 100"); same(await h.saved(), { look: "night", scene_order: ["night", "golden", "water", "fog", "dawn"], scenes_off: ["golden", "water", "fog", "dawn"] }, "everything back is exact");
    return h;
  },
  async "with a computer at home: the phone's change is kept"() {
    const h = await home({ set: { look: "night", keep_watching: false }, tv: false, pc: true }), pc = () => h.p.evaluate(() => JSON.parse(localStorage.getItem("pc")).settings);
    await h.k("800"); await h.open(); await h.part("Clock"); await h.k("R 1400"); same((await pc()).show_clock, false, "a change reaches the computer");
    await h.p.evaluate(() => window.__phone({ name: "Ballarat" }));
    await h.k("B"); await h.part("Keep watching"); await h.k("R 200"); await h.k("L 100 R 1800");
    let s = await pc(); same([s.place && s.place.name, s.show_clock], ["Ballarat", false], "the phone's town and the menu's change are both there");
    same(((await h.saved()).place || {}).name, "Ballarat", "on the TV too");
    await h.k("B"); await h.go("Put everything back"); await h.k("O 1500"); s = await h.saved();
    same([s.place && s.place.name, "show_clock" in s, s.keep_watching], ["Ballarat", false, false], "everything back, but not the phone's town");
    await h.close();
    const g = await home({ set: { look: "night" }, tv: false, pc: true });
    await g.k("800"); await g.open(); await g.part("Background", "Look"); await g.k("R");
    await Promise.all([g.p.waitForNavigation(), g.k("O")]); await g.up(); await g.p.waitForSelector("#tune.on"); await g.k("2500");
    same((await g.menu() || {}).at, "Look, OLED Cinema", "after a new look the menu is still there when the shows arrive");
    return g;
  },
  async "Back, Home, sleep and leaving the page"() {
    const h = await home({ set: { look: "night" } });
    await h.open(); await h.part("Clock"); await h.k("R B"); same((await h.menu()).head, "Change the look", "Back: to the parts");
    await h.k("B"); same(await h.menu(), null, "Back again: closed"); same((await h.saved()).show_clock, false, "and saved");
    for (const how of ["home", "pause"]) {
      await h.k("300"); await h.open(); await h.part("Clock"); await h.k("R");
      const was = (await h.saved()).show_clock;
      await h.p.evaluate((w) => window.tv[w](), how);
      same([await h.menu(), (await h.saved()).show_clock], [null, !was], "tv." + how + " closes it and saves straight away");
      if (how === "pause") await h.p.evaluate(() => window.tv.resume && window.tv.resume());
    }
    await h.k("300"); await h.open(); await h.part("Clock"); await h.k("R");
    const was = (await h.saved()).show_clock;
    await h.p.reload(); await h.up();
    same((await h.saved()).show_clock, !was, "a page that goes away saves first");
    return h;
  },
  async "an arrow held down does not race"() {
    const h = await home({ set: { look: "night" } });
    await h.open(); await h.part("Background", "Each scene stays");
    await h.p.evaluate(() => { window.__n = 0; new MutationObserver(() => window.__n++).observe(document.querySelector("#tune .tn-hand"), { childList: true }); });
    await h.p.keyboard.down("ArrowRight");
    for (let i = 0; i < 20; i++) { await h.p.waitForTimeout(30); await h.p.keyboard.down("ArrowRight"); }
    await h.p.keyboard.up("ArrowRight");
    const n = await h.p.evaluate(() => window.__n);
    ok(n >= 2 && n <= 9, "held for about a second it goes a few steps: " + n);
    return h;
  },
  async "a sample song where nothing plays"() {
    const h = await home({ set: { look: "night", spotify: { enabled: true } } });
    const card = () => h.p.evaluate(() => { const n = document.querySelector("#np.on"); return n ? n.textContent : ""; });
    same(await card(), "", "no music, no card");
    await h.open(); await h.part("Now playing card");
    ok(/Sample song/.test(await card()), "the sample is on the card"); ok(/sample/.test((await h.menu()).foot), "and the menu says so");
    await h.p.evaluate((s) => { window.spotifyNow = s; window.tv.spotifyUpdate(s); }, SONG); await h.k("300");
    ok(/First song/.test(await card()), "real music takes its place"); ok(!/sample/.test((await h.menu()).foot), "and the menu no longer says sample");
    await h.p.evaluate(() => { window.spotifyNow = { available: false, state: "stopped" }; window.tv.spotifyUpdate(window.spotifyNow); }); await h.k("300");
    ok(/Sample song/.test(await card()), "the music stopped: the sample is back");
    await h.k("B 300"); same(await card(), "", "gone when the part is left");
    await h.part("Now playing card"); await h.p.evaluate(() => window.tv.home()); await h.k("300");
    same(await card(), "", "and after Home");
    return h;
  },
  async "the music pop-up shows while it is changed"() {
    const h = await home({ set: { look: "night", spotify: { enabled: true, pop_up: true } } });
    const pop = () => h.p.evaluate(() => { const m = document.querySelector("#music-pop.mp-open .mp-pop"); return m ? [Math.round(m.getBoundingClientRect().width), !!document.querySelector("#tune.on")] : null; });
    await h.open(); await h.part("Music pop-up", "Pop-up size"); await h.k("500");
    const was = await pop(); ok(was && was[1], "it is open beside the menu");
    ok(await h.p.evaluate(() => document.querySelector(".mp-pop").getBoundingClientRect().right <= document.querySelector(".tn-panel").getBoundingClientRect().left + 1), "and not under it");
    await h.k("R 500"); const now = await pop(); ok(now && now[0] !== was[0], "another size shows straight away: " + was + " to " + now);
    await h.k("B 300"); same(await pop(), null, "it goes with its part"); same((await h.menu()).head, "Change the look", "and the menu stays");
    return h;
  },
  async "Loop and Classic have no scenes to turn"() {
    let h;
    for (const look of ["loop", "classic"]) { if (h) await h.close(); h = await home({ set: { look, scene_seconds: 5 } }); await h.open(); await h.part("Clock"); await h.k("R B B 5600"); same(h.errors, [], look); }
    return h;
  },
  async "a Couch TV Studio design: only what it uses, and Back never switches it off"() {
    const design = (clock) => ({ v: 1, owner_config: true, home: { dock: "classic" }, elements: { clock, people: { hidden: true } }, objects: [{ id: "a", type: "widget", kind: "clock", on_home: true, x: 80, y: 60, w: 240, h: 240 }] });
    const start = async (config) => { const h = await home({ set: { look: "night", spotify: { enabled: true, pop_up: true } }, config }); await h.k("D 200"); return h; };   // the first key only wakes a design
    const on = (h) => h.p.evaluate(() => CouchDesign.on());
    let h = await start({ design: design({ style: "solid" }) });
    ok(await on(h), "the design is on"); await h.open();
    await h.part("Clock"); ok(!(await h.menu()).rows.some((x) => /^(Clock style|Show the clock)/.test(x)), "not what the design has decided"); await h.k("R 1000");
    ok((await h.saved()).clock, "a change is kept"); await h.k("B");
    await h.part("Background"); ok(!(await h.menu()).rows.some((x) => /^Look/.test(x)), "no other look"); await h.k("B");
    for (let i = 0; i < 4; i++) await h.k("O B");
    await h.k("B 300"); same([await h.menu(), await on(h)], [null, true], "many Backs later the design is still on");
    for (let i = 0; i < 5; i++) await h.k("B");
    ok(!(await on(h)), "on the home itself five of them still switch it off"); await h.close();
    h = await start({ design: Object.assign(design({ hidden: true }), { objects: [], background: { colour: "#223344" } }) });
    await h.open(); const parts = (await h.menu()).rows; ok(!parts.includes("Clock") && parts.includes("Dock"), "no part with nothing in it: " + parts);
    return h;
  },
  async "the sample song's time, without Spotify"() {
    const h = await home({ set: { look: "night", spotify: { enabled: false, pop_up: true } }, tv: false });
    await h.open(); await h.part("Music pop-up"); await h.k("900");
    const x = await h.p.evaluate(() => document.querySelector(".mp-pop").textContent);
    ok(/0:4\d/.test(x) && /3:11/.test(x), "in minutes and seconds: " + x);
    return h;
  },
  async "music from another player while the sample shows"() {
    const h = await home({ set: { look: "night", spotify: { enabled: true } } }), card = () => h.p.evaluate(() => (document.querySelector("#np.on") || {}).textContent || "");
    await h.open(); await h.part("Now playing card"); await h.k("R B");
    await h.p.evaluate((s) => { window.TVOS.spotifyMusic = () => JSON.stringify(s); }, Object.assign({}, SONG, { title: "Other song", package: "test.app1" })); await h.k("6000");
    await h.go("Put everything back"); await h.k("O 1500"); await h.up(); await h.k("B 300"); same((await h.saved()).spotify, { enabled: true }, "put back, though its row is another one now");
    await h.p.evaluate((s) => { window.spotifyNow = s; window.tv.spotifyUpdate(s); }, SONG); await h.k("300"); ok(/First song/.test(await card()), "and the card is on");
    return h;
  },
  async "its own part from a show and from an app"() {
    const h = await home({ set: { look: "night" }, tv: false });
    const row = () => h.p.evaluate(() => { const e = document.querySelector("#shelf-section .shelf-clip"); return !!(e && e.getClientRects().length && document.querySelector("#shelf > *")); });
    const pick = async (id) => { for (let i = 0; i < 12; i++) { if (/Change the look/.test(await h.p.evaluate((id) => (document.querySelector(id + " .focus") || {}).textContent, id))) { await h.k("O 400"); return; } await h.k("D"); } ok(false, "no Change the look in the menu"); };
    ok(await row(), "there are shows"); await h.k("H 200"); await pick("#app-pop");
    same((await h.menu() || {}).head, "Keep watching", "a show's menu opens it on Keep watching");
    await h.k("R 300"); ok(!(await row()), "the row can be switched off under it");
    await h.k("B B 300"); ok(await h.p.evaluate(() => !!document.querySelector("#grid .focus")), "then the remote goes to the dock");
    await h.k("H 200"); await pick("#app-pop"); same((await h.menu() || {}).head, "Dock", "an app's menu opens it on the dock");
    await h.k("B"); await h.part("Keep watching"); await h.k("R 1500"); ok(await row(), "and on again, with its shows");
    return h;
  },
  async "the look changes and it comes back"() {
    const set = { look: "night" }, h = await home({ set });
    await h.open(); await h.part("Clock"); await h.k("R B"); await h.part("Background", "Look");
    await h.k("R"); ok(/OLED Cinema, Press OK/.test((await h.menu()).at), "only named first"); ok(!(await h.html("theme-oled")), "nothing changes yet");
    await Promise.all([h.p.waitForNavigation(), h.k("O")]); await h.up(); await h.p.waitForSelector("#tune.on");
    ok(await h.html("theme-oled"), "the new look"); same((await h.menu()).at, "Look, OLED Cinema", "on the same row");
    await h.k("B"); await h.go("Put everything back"); same((await h.menu()).at, "Put everything back, 2 changed", "what was changed before is still known");
    await Promise.all([h.p.waitForNavigation(), h.k("O")]); await h.up(); await h.p.waitForSelector("#tune.on"); await h.k("300");
    ok(await h.html("theme-night") && !(await h.html("theme-oled")) && !(await h.html("no-clock")), "everything is back"); same(await h.saved(), set, "exactly");
    await h.k("B 200"); await h.p.reload(); await h.up(); await h.k("800"); same(await h.menu(), null, "it does not come back by itself later");
    for (const key of ["O", "B", "home"]) {   // pressed while the page has started again and the menu is not there yet
      await h.open(); await h.part("Background", "Look"); await h.k("R");
      h.late.on = true;
      await Promise.all([h.p.waitForNavigation({ waitUntil: "commit" }), h.k("O")]); await h.up();
      same(await h.menu(), null, "not back yet"); if (key === "home") await h.p.evaluate(() => window.tv.home()); else await h.k(key);
      await h.k("1100"); h.late.on = false;
      if (key === "O") { same([(await h.menu() || {}).head, await h.p.evaluate(() => window.__opened)], ["Background", undefined], "one OK too many opens no app"); await h.k("B B 300"); }
      else same(await h.menu(), null, (key === "B" ? "Back" : "Home") + " calls it off");
    }
    return h;
  },
  async "the screensaver, asked for and by itself"() {
    const h = await home({ set: { look: "night" } });
    const saver = () => h.p.evaluate(() => { return document.getElementById("idle-ambient-overlay").classList.contains("active"); });
    await h.open(); await h.part("Screensaver", "Show it now"); await h.k("O 300"); ok(await saver(), "it shows");
    await h.k("D 300"); ok(!(await saver()) && (await h.menu()).head === "Screensaver", "any button comes back to the menu");
    await h.k("B B 200"); same(await h.menu(), null, "which still closes");
    return h;
  },
  async "where it is not offered, or cannot load"() {
    const titles = (h) => h.p.evaluate(() => { window.tv.settingsKey(); return document.querySelector("#gear-pop").textContent; });
    let h = await home({ set: { look: "night" }, route: (p) => p.route("**/tune.js*", (r) => r.abort()) });
    ok(/Change the look/.test(await titles(h)), "in the Settings menu"); await h.k("D O 500");
    ok(await h.p.evaluate(() => !document.querySelector("#tune") && document.querySelector("#settings").classList.contains("on")), "its file did not arrive: Home settings open");
    await h.close();
    h = await home({ set: { look: "night" }, route: (p) => p.route("**/tune.css*", (r) => r.abort()) });
    for (let i = 0; i < 2; i++) {
      await h.p.evaluate(() => window.tv.settingsKey()); await h.k("D O 500");
      ok(await h.p.evaluate(() => !document.querySelector("#tune") && document.querySelector("#settings").classList.contains("on")), "never without its styles, try " + (i + 1)); await h.k("B B 200");
    }
    await h.close();
    h = await home({ set: { look: "night" } });
    await h.p.goto(BASE.replace("&offline=1&people=0", "") + "&kids=1");
    await h.p.waitForFunction(() => window.KidsMode && window.KidsMode.active(), null, { timeout: 8000 });
    ok(!/Change the look/.test(await titles(h)), "not in kids mode: Settings asks for the PIN");
    await h.k("D O 300 H 300");
    ok(await h.p.evaluate(() => window.KidsMode.active() && !document.querySelector("#tune") && !/Change the look/.test(document.body.innerText)), "nor by any other key");
    await h.p.evaluate(() => localStorage.setItem("tvhome.who", "person1"));
    await h.p.evaluate(() => window.MOCK_API("POST", "/api/who", { who: "person1" }));
    await h.p.reload(); await h.up(); await h.k("3500");   // the first answer about who is watching only sets the baseline
    await h.open();
    await h.p.evaluate(() => window.MOCK_API("POST", "/api/who", { who: "ruby" }));
    await h.p.waitForFunction(() => window.KidsMode.active(), null, { timeout: 9000 }); await h.k("400");
    ok(await h.p.evaluate(() => !document.querySelector("#tune")), "it closes when the phone switches this TV to a kids profile");
    return h;
  },
  async "every language fits, right to left on the other side"() {
    const h = await home({ set: { look: "night" } });
    for (const lang of ["en", "zh-CN", "cs", "es", "it", "de", "tr", "fr", "nl", "sr-Latn-RS", "pl", "he", "pt", "ar", "bg", "ro", "ko"]) {
      await h.p.evaluate((l) => { localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s: { look: "night", language: l }, updated: 1 })); }, lang);
      await h.p.goto(BASE + "&lang=" + lang); await h.up(); await h.k("150"); await h.open();
      const bad = await h.p.evaluate(() => {
        const out = [], inn = innerWidth, pan = document.querySelector(".tn-panel").getBoundingClientRect();
        if ((document.documentElement.dir === "rtl") !== (pan.left < inn / 2)) out.push("side");
        const look = () => document.querySelectorAll("#tune .tn-list .tn-w b, #tune .tn-list .tn-w small, #tune .tn-foot, #tune .tn-head b, #tune .tn-head small").forEach((e) => { if (e.scrollWidth > e.clientWidth + 1) out.push(e.textContent); });
        look();
        const f = document.querySelector(".tn-foot").getBoundingClientRect(), c = document.querySelector(".tn-clip").getBoundingClientRect(); if (f.top < c.bottom - 1) out.push("foot over the list");
        return out;
      });
      same([bad, await h.p.evaluate(() => document.documentElement.lang.slice(0, 2))], [[], lang.slice(0, 2)], lang);
      await h.k("O 60"); const f = await h.p.evaluate(() => { const f = document.querySelector(".tn-foot").getBoundingClientRect(), c = document.querySelector(".tn-clip").getBoundingClientRect(); return f.top >= c.bottom - 1; });
      ok(f, lang + ": the line at the bottom stays clear of the list");
    }
    return h;
  },
  async "any keys in any order"() {
    let seed = 7; const rnd = (n) => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed % n; };
    const set = { look: "night", spotify: { enabled: true, pop_up: true } }, h = await home({ set });
    for (let i = 0; i < 260; i++) {
      if (!(await h.menu())) await h.open();
      const x = "DDDUURRRLLOOB"[rnd(13)], m = await h.menu();
      if (x === "O" && m && /^(Look|Show it now|Put everything)/.test(m.at)) continue;
      await h.p.keyboard.press({ U: "ArrowUp", D: "ArrowDown", L: "ArrowLeft", R: "ArrowRight", O: "Enter", B: "Escape" }[x]);
      if (i === 120) await h.p.evaluate((s) => window.tv.spotifyUpdate(s), SONG);
    }
    await h.p.evaluate(() => window.tv.home()); await h.k("500");
    ok(await h.p.evaluate(() => !document.getElementById("tune") && !document.querySelector("#music-pop.mp-open") && !!document.querySelector(".focus")), "Home leaves only the home");
    return h;
  }
};
for (const c in CHECKS) {
  if (process.argv[2] && !c.includes(process.argv[2])) continue;
  name = c;
  try { const h = await CHECKS[c](); same(h.errors, [], "no errors in the page"); await h.close(); } catch (e) { ok(false, String(e.stack || e).slice(0, 400)); }
}
await browser.close(); server.close();
if (fails.length) { console.log(fails.length + " failed, " + passed + " passed"); process.exit(1); }
console.log("Live settings menu: " + passed + " checks passed.");
