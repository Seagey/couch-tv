// Move (hold OK) with a Couch TV Studio design on that keeps the home's own dock, in a real browser at
// 1920x1080 (mock.js stands in for the TV). A design's dock has its own order or its own number of
// apps, so an app moved from More apps used to be announced as "on your Couch TV home now" while the
// dock stayed as it was. Checked here, with a design that names its apps, with one that only limits
// how many, and with no design:
//  1. Move in More apps puts the app in the dock, with the focus on it, and it survives a reload;
//  2. a full dock sends its last app to More apps, and the message names that one;
//  3. Move on an app that is in the dock picks it up there: Left and Right move it, Down sends it to More apps;
//  4. Home settings, Remote and apps lists the design's dock as it is, and OK there changes it;
//  5. the order of the standard home (shared with the phone) is not changed by any of it;
//  6. a design that says nothing about the dock's apps keeps following the standard home's order, and an
//     app a design put out on the screen stays there, with the dock as it was;
//  7. a design that hides the dock offers no Move in More apps, since the app could not be seen.
// Needs Playwright (Chromium). Without it the test says so and passes:
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_design_dock_move_browser.mjs
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert";
import { fileURLToPath } from "node:url";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2" };
const server = http.createServer((req, res) => {
  const p = path.normalize(decodeURIComponent(req.url.split("?")[0])).replace(/^(\.\.[/\\])+/, "");
  const f = path.join(ROOT, p);
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html";
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };
const same = (a, b, m) => { assert.deepStrictEqual(a, b, m); n++; };
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));

async function open(design) {
  await page.goto(BASE + "?mock=1" + (design ? "&design=local" : ""));
  await page.waitForFunction((d) => [...document.querySelectorAll("#grid .tile")].some((e) => e.getAttribute("aria-label") === "More apps") && (!d || (window.CouchDesign && window.CouchDesign.on())), !!design);
  await page.waitForTimeout(500);
}
async function start(design) {
  await page.goto(BASE + "?mock=1&reset=1");
  await page.evaluate((d) => { localStorage.clear(); if (d) localStorage.setItem("tvdesigner.design", JSON.stringify(d)); }, design);
  await open(design);
}
const press = async (k, wait) => { await page.keyboard.press(k); await page.waitForTimeout(wait || 150); };
async function hold() { await page.keyboard.down("Enter"); await page.waitForTimeout(900); await page.keyboard.up("Enter"); await page.waitForTimeout(250); }
const tiles = () => page.evaluate(() => [...document.querySelectorAll("#grid .tile")].map((e) => e.getAttribute("aria-label") || ""));
const apps = async () => (await tiles()).filter((x) => !/^(Settings|More apps|Show less|Less)$/i.test(x));
const focused = () => page.evaluate(() => (document.querySelector("#grid .tile.focus") || { getAttribute() { return ""; } }).getAttribute("aria-label"));
const hint = () => page.evaluate(() => document.getElementById("hint").textContent);
const menu = () => page.evaluate(() => [...document.querySelectorAll("#app-pop.on .grow b")].map((e) => e.textContent));
const stdSaved = async () => (await page.evaluate(() => window.MOCK_API("GET", "/api/app-order"))).saved;   // the order shared with the phone
async function to(name) {
  for (let i = 0; i < 80; i++) {
    const at = await page.evaluate((w) => {
      const all = [...document.querySelectorAll("#grid .tile")], f = all.find((e) => e.classList.contains("focus")), t = all.find((e) => e.getAttribute("aria-label") === w);
      if (!t) return "none";
      if (!f) return "ArrowDown";
      if (f === t) return "";
      const a = f.getBoundingClientRect(), b = t.getBoundingClientRect();
      if (Math.abs(a.top - b.top) > 60) return b.top > a.top ? "ArrowDown" : "ArrowUp";
      return b.left > a.left ? "ArrowRight" : "ArrowLeft";
    }, name);
    if (!at) return;
    assert.notStrictEqual(at, "none", name + " is listed (" + (await tiles()).join(", ") + ")");
    await press(at, 90);
  }
  assert.fail("the remote reaches " + name);
}
async function moreApps() { await to("More apps"); await press("Enter", 400); }
async function move(name) {
  await to(name); await hold();
  const m = await menu(), i = m.indexOf("Move");
  assert.ok(i >= 0, "the menu has Move (" + m.join(", ") + ")");
  for (let k = 0; k < i; k++) await press("ArrowDown", 60);
  await press("Enter", 350);
}
console.log("Running design dock move browser tests...");

const named = { v: 1, apps: { order: ["com.netflix.ninja", "com.disney.disneyplus", "com.stremio.one"] }, elements: {} };
const limited = { v: 1, elements: { dock: { max_apps: 3 } } };

for (const [what, design] of [["a design that names its apps", named], ["a design that limits the dock", limited], ["no design", null]]) {
  await start(design);
  const before = await apps();
  await moreApps();
  const all = await apps(), extra = all.filter((x) => before.indexOf(x) < 0)[0];
  ok(extra, what + ": More apps lists an app that is not in the dock");
  await move(extra);
  let now = await apps();
  ok(now.indexOf(extra) >= 0, what + ": " + extra + " is in the dock (" + now.join(", ") + ")");
  ok((await hint()).indexOf(extra + " is on your Couch TV home now.") === 0, what + ": and the message says so");
  same(await focused(), extra, what + ": the focus is on it");
  const gone = before.filter((x) => now.indexOf(x) < 0);
  if (design === limited) {
    same(gone, [before[before.length - 1]], what + ": a full dock sends its last app to More apps");
    ok((await hint()).indexOf(gone[0] + " moved to More apps.") > 0, what + ": and the message names it");
  }
  if (design === named) same(now, before.concat([extra]), what + ": it joins the end, the others stay");

  // picked up in the dock: Left moves it, OK drops it; then Down sends it to More apps
  await move(extra);
  await press("ArrowLeft"); await press("Enter", 300);
  const at = now.indexOf(extra), want = now.slice(); want.splice(at, 1); want.splice(at - 1, 0, extra);
  same(await apps(), want, what + ": Left moves it one place");
  // from More apps, an app that is in the dock already is picked up there
  await moreApps(); await move(extra);
  ok(/is already on your Couch TV home/.test(await hint()), what + ": Move in More apps picks up an app of the dock");
  await press("Enter", 300);
  await open(design);
  same(await apps(), want, what + ": kept after a restart");
  if (design) {
    ok(await page.evaluate(() => !!window.CouchDesign.appEdits()["dock|home"]), what + ": with the design's other app changes");
  }
  await move(extra); await press("ArrowDown", 350);
  ok((await apps()).indexOf(extra) < 0, what + ": Down sends it to More apps");
  same(await stdSaved(), !design, what + ": the standard home's own order is " + (design ? "untouched" : "saved"));
}

// Home settings, Remote and apps: the list says what the dock shows, and OK (More apps, hidden, home) changes it
await start(named);
{
  const dock = await apps();
  await page.evaluate(() => window.tv.settingsKey()); await page.waitForTimeout(250); await press("Enter", 500);
  await page.evaluate(() => window.tv.settingsMore()); await page.waitForTimeout(250);
  for (let i = 0; i < 20 && !/^Remote/.test(await page.evaluate(() => (document.querySelector("#set-secs .ssec.focus") || {}).textContent || "")); i++) await press("ArrowDown", 120);
  await press("ArrowRight", 250);
  const rows = () => page.evaluate(() => [...document.querySelectorAll("#set-rows > *")].map((e) => ({ text: e.textContent, focus: e.classList.contains("focus") })));
  const list = await rows(), head = list.findIndex((r) => /^On your home/i.test(r.text) || /\(\d+ of \d+\)|\d+\/\d+/.test(r.text));
  ok(head >= 0 && dock.every((name, i) => list[head + 1 + i].text.indexOf(name) >= 0), "Home settings lists the design's dock, in its order");
  const next = list[head + 2 + dock.length].text;
  const name = (await page.evaluate(() => window.MOCK_APPS.map((a) => a.name))).filter((x) => next.indexOf(x) === 0).sort((a, b) => b.length - a.length)[0];
  ok(name, "the first app under it is in More apps (" + next + ")");
  for (let i = 0; i < 80 && !(await rows()).some((r) => r.focus && r.text.indexOf(name) === 0); i++) await press("ArrowDown", 70);
  await press("Enter", 250); await press("Enter", 250);
  await open(named);
  same(await apps(), dock.concat([name]), "OK in Home settings puts " + name + " in the design's dock, kept after a restart");
}

// a design that says nothing about the dock's apps: its dock is the standard home's, and so is a move
await start({ v: 1, background: { colour: "#26303f" } });
{
  const before = await apps();
  await moreApps();
  const extra = (await apps()).filter((x) => before.indexOf(x) < 0)[0];
  await move(extra);
  ok((await apps()).indexOf(extra) >= 0, "a design with only a background: " + extra + " is in the dock");
  same(await page.evaluate(() => window.CouchDesign.appEdits()), {}, "a design with only a background: nothing kept for the design");
  ok(await stdSaved(), "a design with only a background: the standard home's order is saved, as with no design");
}

// an app the design put out on the screen: Move leaves it, and the dock, as they are
await start({ v: 1, apps: { order: ["com.netflix.ninja", "com.disney.disneyplus", "com.stremio.one", "com.google.android.youtube.tv"], tiles: { "com.google.android.youtube.tv": { free: true, x: 1500, y: 200, size: 120 } } }, elements: { dock: { max_apps: 2 } } });
{
  const before = await apps();
  ok(before.indexOf("YouTube") >= 0, "a pulled out app is on the screen (" + before.join(", ") + ")");
  await moreApps(); await move("YouTube");
  ok(/YouTube always stays where it is/.test(await hint()), "Move on a pulled out app says it stays");
  await press("Escape", 400);
  same(await apps(), before, "a pulled out app: the dock is unchanged");
  same(await page.evaluate(() => window.CouchDesign.appEdits()), {}, "a pulled out app: nothing kept");
  await to("Netflix"); await press("ArrowDown", 250);   // the remote goes down from the dock to it
  await move("YouTube");
  same(await apps(), before, "Move on it where it is on the screen: the same");
}

// a design with no dock to put it in
await start({ v: 1, elements: { dock: { hidden: true } } });
await moreApps();
const some = (await apps())[0];
await to(some);
ok(!/add it to home/.test(await hint()), "a hidden dock: no hint to add an app to it");
await hold();
const m = await menu();
ok(m.length && m.indexOf("Move") < 0, "a hidden dock: no Move in More apps (" + m.join(", ") + ")");

same(errors, [], "no page errors");
await browser.close(); server.close();
console.log("Design dock move browser tests passed (" + n + " checks).");
