// People on the phone page of the Couch TV home app with no computer (#379): add, rename, remove and
// reorder with no account, in a real browser. The phone opens setup.html from a stand-in for the TV's own
// server (PhoneServer.kt's routes; its checks are unit tested in PhoneServerTest.kt), which hands each
// change to a real TV home page in a second tab (?offline=1&alone=1, mock apps) through tv.phonePage,
// the way the app does. Listens on a free port on this computer only; no TV and no home computer.
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_phone_people_browser.mjs
//   SHOTS=<folder> also saves screenshots of the phone page.
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };
const eq = (a, b, m) => { assert.deepEqual(a, b, m); n++; };
const SHOTS = process.env.SHOTS || "";
const TOKEN = "phone-people-test-token";

// ---- the stand-in for the TV's phone server ----
let tv = null;   // the TV home page
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "application/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".woff2": "font/woff2" };
const send = (res, status, body, type) => { res.writeHead(status, { "content-type": type || "application/json", "cache-control": "no-store" }); res.end(type ? body : JSON.stringify(body)); };
const file = (res, p) => {
  const full = path.normalize(path.join(ROOT, p));
  if (!full.startsWith(ROOT) || !fs.existsSync(full) || !fs.statSync(full).isFile()) return send(res, 404, { ok: false, error: "no" });
  send(res, 200, fs.readFileSync(full), TYPES[path.extname(full)] || "application/octet-stream");
};
const ask = (op, arg) => tv.evaluate(([o, a]) => (window.tv && window.tv.phonePage ? window.tv.phonePage(o, a) : null), [op, arg]);
const server = http.createServer(async (req, res) => {
  try {
    const u = new URL(req.url, "http://x");
    if (u.pathname === "/setup") return file(res, "on-tv/web/setup.html");
    if (u.pathname === "/ontv/shim.js") return file(res, "on-tv/web/shim.js");
    if (u.pathname.startsWith("/tv/")) return file(res, "tv-home/web/" + decodeURIComponent(u.pathname.slice(4)));
    if (!u.pathname.startsWith("/api/")) return send(res, 404, { ok: false, error: "no" });
    const authed = req.headers.authorization === "Bearer " + TOKEN;
    if (u.pathname === "/api/health") return send(res, 200, { ok: true, mode: "launcher", auth: authed ? "ok" : "required" });
    if (!authed) return send(res, 401, { ok: false, error: "pair this phone first" });
    let body = "";
    for await (const c of req) body += c;
    if (u.pathname === "/api/settings" && req.method === "GET") {
      const r = await ask("read", null);
      return r ? send(res, 200, { ok: true, mode: "launcher", settings: r.settings, people: r.people, weather: r.weather }) : send(res, 503, { ok: false, error: "Open the Couch TV home on the TV first, then try again." });
    }
    if (u.pathname === "/api/people" && req.method === "POST") {
      const r = await ask("people", JSON.parse(body));
      if (!r) return send(res, 503, { ok: false, error: "Open the Couch TV home on the TV first, then try again." });
      return r.ok ? send(res, 200, { ok: true, people: r.people }) : send(res, 400, { ok: false, error: r.error });
    }
    if (u.pathname === "/api/athome") return send(res, 200, { ok: true, live: false });
    if (u.pathname === "/api/home") return send(res, 200, { ok: true, on: true, held: true, fire_tv: false, watch: false });
    if (u.pathname === "/api/phones") return send(res, 200, { ok: true, phones: 1 });
    return send(res, 404, { ok: false, error: "no such endpoint" });
  } catch (e) { send(res, 500, { ok: false, error: String(e) }); }
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const ORIGIN = "http://127.0.0.1:" + server.address().port;

console.log("Running phone People (no computer) browser tests...");
const browser = await chromium.launch();
const errors = [];
try {
  // ---- the TV: the home with no computer, with the one person Couch TV Setup puts there ----
  const tvCtx = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
  async function tvOpen(extra, seed) {
    if (tv) await tv.close();
    tv = await tvCtx.newPage();
    tv.on("pageerror", (e) => errors.push("tv: " + e));
    const q = "?mock=1&offline=1&alone=1" + (extra || "");
    if (seed) {
      await tv.goto(ORIGIN + "/tv/index.html" + q + "&reset=1");
      await tv.evaluate((list) => { localStorage.clear(); if (list) localStorage.setItem("mock:tvhome.people.list", JSON.stringify({ people: list, pending: false })); }, seed === true ? null : seed);
    }
    await tv.goto(ORIGIN + "/tv/index.html" + q);
    await tvReady();
  }
  async function tvReady() {
    await tv.waitForFunction(() => window.tv && window.tv.phonePage && window.tv.phonePage("read").ok && document.getElementById("people"))
      .catch((e) => { throw new Error("the TV home did not come up: " + errors.join("; ") + " " + e.message); });
    await tv.waitForTimeout(500);
  }
  const keptList = () => tv.evaluate(() => (JSON.parse(localStorage.getItem("mock:tvhome.people.list") || "null") || {}).people);
  const names = async () => (await ask("read")).people.map((p) => p.name);
  const switcher = () => tv.evaluate(() => Array.from(document.querySelectorAll("#people .person")).map((e) => e.textContent));

  await tvOpen("", [{ id: "person1", name: "Me" }]);
  eq(await names(), ["Me"], "the TV starts with Me, as Setup leaves it");

  // ---- the phone ----
  const phoneCtx = await browser.newContext({ viewport: { width: 390, height: 664 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
  await phoneCtx.addInitScript((t) => { try { localStorage.setItem("couchtv.token", t); } catch (e) { /* about:blank */ } }, TOKEN);
  const pg = await phoneCtx.newPage();
  pg.on("pageerror", (e) => errors.push("phone: " + e));
  const rows = () => pg.$$eval("#people-list li input", (a) => a.map((i) => i.value));
  const msg = (re) => pg.waitForFunction((s) => new RegExp(s).test(document.getElementById("people-msg").textContent), re.source, { timeout: 8000 });
  const row = (i) => pg.locator("#people-list li").nth(i);
  async function openPeople(url) {
    await pg.goto("about:blank");   // a fresh load: the same address with a #part would not load again
    await pg.goto(ORIGIN + (url || "/setup#people"));
    await pg.waitForFunction(() => document.querySelectorAll("#people-list li").length > 0);
    await pg.evaluate(() => { const s = document.getElementById("people"); if (s.classList.contains("shut")) s.querySelector(".fold-btn").click(); s.scrollIntoView(); });
  }
  const shot = async (name) => { if (SHOTS) { fs.mkdirSync(SHOTS, { recursive: true }); await pg.evaluate(() => document.getElementById("people").scrollIntoView()); await pg.screenshot({ path: path.join(SHOTS, name + ".png") }); } };
  const noOverflow = async (what) => ok(await pg.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth &&
    Array.from(document.querySelectorAll("#people button, #people input")).filter((e) => e.offsetParent).every((e) => { const r = e.getBoundingClientRect(); return r.left >= 0 && r.right <= window.innerWidth + 0.5 && r.height >= 40; })),
    what + ": nothing off the side, every control at least 40 px tall");

  await openPeople();
  eq(await rows(), ["Me"], "the phone shows Me");
  ok(/No account needed/.test(await pg.textContent("#people-how")), "it says no account is needed");
  ok(!/free Couch TV account|\.com\/account/.test(await pg.textContent("#people")), "it no longer sends people to an account");
  ok(await pg.isHidden("#people-links") && await pg.isHidden("#people-now") && await pg.isHidden("#people-account"), "no phone remote links, no account note");
  eq(await row(0).locator("button[data-do]").count(), 0, "one person: no Remove, Up or Down");
  ok(await row(0).locator("button[type=submit]").isHidden(), "Save shows only once a name is changed");
  await shot("1-only-me-390x664");

  // ---- add ----
  await pg.fill("#people-new", "  Sam ");
  await pg.click("#people-add-go");
  await msg(/Added\./);
  eq(await rows(), ["Me", "Sam"], "Sam added");
  eq(await pg.inputValue("#people-new"), "", "the box is empty again");
  eq(await switcher(), ["Me", "Sam"], "the TV shows the switch at once, with no restart");
  await pg.fill("#people-new", "Alex");
  await pg.press("#people-new", "Enter");
  await pg.waitForFunction(() => document.querySelectorAll("#people-list li").length === 3);
  ok(await tv.evaluate(() => document.getElementById("people").classList.contains("head")), "three people: the TV shows the round icon");
  eq((await keptList()).map((p) => p.id), ["person1", "sam", "alex"], "kept on the TV, each with an id");

  // a name already there is refused, and what was typed stays
  await pg.fill("#people-new", "sam");
  await pg.click("#people-add-go");
  await msg(/already someone called sam/);
  eq(await pg.inputValue("#people-new"), "sam", "refused: the typed name stays");
  eq(await names(), ["Me", "Sam", "Alex"], "refused: nothing changed");
  await pg.fill("#people-new", "   ");
  await pg.click("#people-add-go");
  await msg(/Type a name first/);
  await pg.fill("#people-new", "");

  // ---- rename ----
  await row(0).locator("input").fill("Josie");
  ok(await row(0).locator("button[type=submit]").isVisible(), "Save appears on a changed name");
  await row(1).locator("input").fill("Sammy half typed");
  await row(0).locator("input").press("Enter");
  await msg(/Saved\./);
  eq(await names(), ["Josie", "Sam", "Alex"], "renamed on the TV");
  eq((await keptList())[0].id, "person1", "the same person: the id stays");
  eq(await row(1).locator("input").inputValue(), "Sammy half typed", "a name half typed in another row is kept");
  await row(1).locator("input").fill("Sam");
  await row(1).locator("input").fill("alex");
  await row(1).locator("button[type=submit]").click();
  await msg(/already someone called alex/);
  eq(await names(), ["Josie", "Sam", "Alex"], "renaming to someone else's name is refused");
  await row(1).locator("input").fill("Sam");
  ok(await row(1).locator("button[type=submit]").isHidden(), "back to the old name: nothing to save");

  // names are words, never markup
  await pg.fill("#people-new", "<img src=x onerror=window.pwned=1>");
  await pg.click("#people-add-go");
  await pg.waitForFunction(() => document.querySelectorAll("#people-list li").length === 4);
  ok(!(await pg.evaluate(() => window.pwned)) && !(await tv.evaluate(() => window.pwned)), "a name with markup runs nowhere");
  pg.once("dialog", (d) => d.accept());
  await row(3).locator("button[data-do=remove]").click();
  await msg(/Removed\./);

  // ---- reorder ----
  ok(await row(0).locator("button[data-do=up]").isDisabled() && await row(2).locator("button[data-do=down]").isDisabled(), "the ends cannot move further");
  await row(2).locator("button[data-do=up]").click();
  await pg.waitForFunction(() => document.querySelectorAll("#people-list li input")[1].value === "Alex");
  eq(await names(), ["Josie", "Alex", "Sam"], "moved up on the TV");
  await row(0).locator("button[data-do=down]").click();
  await pg.waitForFunction(() => document.querySelectorAll("#people-list li input")[0].value === "Alex");
  eq(await names(), ["Alex", "Josie", "Sam"], "moved down on the TV");
  await noOverflow("390x664");
  await shot("2-three-people-390x664");
  await pg.setViewportSize({ width: 375, height: 553 });
  await noOverflow("375x553");
  await shot("3-three-people-375x553");
  await pg.setViewportSize({ width: 1440, height: 900 });
  await noOverflow("1440x900");
  await shot("4-three-people-1440x900");
  await pg.setViewportSize({ width: 390, height: 664 });

  // ---- remove: asked first ----
  let asked = "";
  pg.once("dialog", (d) => { asked = d.message(); d.dismiss(); });
  await row(2).locator("button[data-do=remove]").click();
  await pg.waitForTimeout(300);
  eq(asked, "Take Sam off this TV?", "Remove asks first");
  eq(await names(), ["Alex", "Josie", "Sam"], "No: nobody removed");
  pg.once("dialog", (d) => d.accept());
  await row(2).locator("button[data-do=remove]").click();
  await pg.waitForFunction(() => document.querySelectorAll("#people-list li").length === 2);
  eq(await names(), ["Alex", "Josie"], "removed on the TV");

  // ---- the list is kept: the TV home starts again ----
  await tv.reload(); await tvReady();
  eq(await names(), ["Alex", "Josie"], "after the home starts again: the same names in the same order");
  await openPeople();
  eq(await rows(), ["Alex", "Josie"], "and the phone shows them");

  // a phone with an old list: the change is made to the TV's list as it is now
  await ask("people", { op: "add", name: "Kit" });
  await pg.fill("#people-new", "Lee");
  await pg.click("#people-add-go");
  await pg.waitForFunction(() => document.querySelectorAll("#people-list li").length === 4);
  eq(await names(), ["Alex", "Josie", "Kit", "Lee"], "someone added elsewhere is not written over");
  const gone = await ask("people", { op: "remove", id: "nobody-here" });
  ok(!gone.ok && /not on the TV/.test(gone.error), "an id that is not there: refused");

  // ---- the last person stays ----
  for (const id of ["alex", "josie-nope", "person1", "kit"]) await ask("people", { op: "remove", id });
  eq(await names(), ["Lee"], "down to one");
  const last = await ask("people", { op: "remove", id: "lee" });
  ok(!last.ok && /at least one person/.test(last.error), "the last person cannot be removed");
  eq(await names(), ["Lee"], "and is still there");
  await openPeople();
  eq(await row(0).locator("button[data-do=remove]").count(), 0, "no Remove for the last person");

  // ---- twelve is the most ----
  for (let i = 2; i <= 12; i++) await ask("people", { op: "add", name: "Guest " + i });
  const over = await ask("people", { op: "add", name: "One too many" });
  ok(!over.ok && /Twelve/.test(over.error), "a thirteenth is refused");
  await openPeople();
  ok(await pg.isHidden("#people-add") && await pg.isVisible("#people-full"), "full: the add box gives way to a note");

  // ---- the settings screen open on the TV: still applied ----
  await tvOpen("", [{ id: "person1", name: "Me" }]);
  await tv.evaluate(() => window.tv.settingsKey()); await tv.waitForTimeout(300); await tv.keyboard.press("Enter"); await tv.waitForTimeout(500);
  ok((await ask("people", { op: "add", name: "Sam" })).ok, "with the TV's settings open: added");
  ok(await tv.evaluate(() => document.getElementById("settings").classList.contains("on")), "and the settings stay open");

  // ---- a Couch TV account: its names are changed there, and its next send still works ----
  await tvOpen("", [{ id: "person1", name: "Me" }]);
  await ask("people", { op: "add", name: "Sam" });
  const hold = (rev, people) => tv.evaluate((h) => window.CouchDesignCode.holdHome(window.CouchDesignCode.readHome(h)), { v: 1, rev, people });
  ok(await hold(5, [{ id: "p_abc123", name: "Ana" }]), "a send from the account waits");
  await tv.reload(); await tvReady();
  eq(await names(), ["Ana", "Me", "Sam"], "the account's person first, then the ones added on the phone");
  await openPeople();
  ok(await row(0).locator("input").getAttribute("readonly") !== null, "the account's name cannot be typed over");
  eq(await row(0).locator("button[data-do=remove]").count(), 0, "and has no Remove");
  ok(/From your Couch TV account/.test(await row(0).textContent()) && await pg.isVisible("#people-account"), "marked as the account's, with where to change it");
  for (const change of [{ op: "rename", id: "p_abc123", name: "Bob" }, { op: "remove", id: "p_abc123" }]) {
    const r = await ask("people", change);
    ok(!r.ok && /Couch TV account/.test(r.error), change.op + " of an account name is refused");
  }
  ok((await ask("people", { op: "rename", id: "sam", name: "Sam B" })).ok, "a name added on the phone is still changed there");
  ok((await ask("people", { op: "move", id: "p_abc123", by: 1 })).ok, "the order can still be changed");
  eq((await keptList()).filter((p) => p.src === "account").map((p) => p.id), ["p_abc123"], "the account mark is kept through a change");
  await shot("5-with-account-name-390x664");
  ok(await hold(6, [{ id: "p_abc123", name: "Anna" }]), "the next send");
  await tv.reload(); await tvReady();
  eq(await names(), ["Anna", "Me", "Sam B"], "the account's new name arrives and the phone's names stay");

  // ---- kids mode (set up in config.json) stays with its person ----
  await tvOpen("&kids=1", true);
  const before = (await ask("read")).people;
  const ruby = before.find((p) => p.id === "ruby");
  ok(ruby && ruby.kids_mode === true, "the kids profile is marked");
  ok((await ask("people", { op: "rename", id: "ruby", name: "Ruby May" })).ok, "a kids profile can be renamed");
  const no = await ask("people", { op: "remove", id: "ruby" });
  ok(!no.ok && /Kids mode is set up/.test(no.error), "but not removed");
  ok(!JSON.stringify(await ask("read")).includes("pin_hash"), "the phone is never sent the PIN's hash");
  await tv.reload(); await tvReady();
  const after = (await ask("read")).people.find((p) => p.id === "ruby");
  ok(after && after.name === "Ruby May" && after.kids_mode === true, "after the home starts again the new name still has kids mode");

  // ---- the page in another language ----
  await tvOpen("", [{ id: "person1", name: "Me" }, { id: "sam", name: "Sam" }]);
  await openPeople("/setup?l=de#people");
  ok(/Kein Konto nötig/.test(await pg.textContent("#people-how")), "German: the line about no account");
  eq(await row(0).locator("button[data-do=down]").textContent(), "Runter", "German: the buttons");
  await pg.fill("#people-new", "Sam");
  await pg.click("#people-add-go");
  await msg(/Es gibt schon jemanden namens Sam\./);
  let q = "";
  pg.once("dialog", (d) => { q = d.message(); d.dismiss(); });
  await row(1).locator("button[data-do=remove]").click();
  await pg.waitForTimeout(300);
  eq(q, "Sam von diesem Fernseher entfernen?", "German: the question before removing");

  eq(errors, [], "no page errors");
} finally {
  await browser.close();
  server.close();
}
console.log("phone people: " + n + " checks passed");
