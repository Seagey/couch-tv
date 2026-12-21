// The Samsung home's app tiles and the Move message, in a real browser, on the real Samsung package
// (samsung/build.py --release, the file a Samsung owner installs) with a pretend Tizen behind it:
//  1. Icons, not names: an app couch-tv knows by name but not by this TV's id (ABC iview, SBS On Demand,
//     DAZN with its store tagline) shows its bundled logo; an app with no bundled logo and no bridge shows
//     its name (Tubi: this TV hands no other app's icon file, a 2025 QN90F on Tizen 9.0).
//  2. Hide from home takes an app off the home, and it is not behind More apps either.
//  3. More apps, then Move on an app there puts it on the home, and the hint says so in plain words, with
//     a second line that the remote's Home button stays Samsung's (an Instagram report: "when I said
//     move to home it said already home").
//  4. Move on an app that is already on the home closes More apps and picks it up there, and says so.
//  5. The plain web home (no Samsung) gives the same words without the Samsung line.
// Needs Playwright (Chromium) and python3. Without Playwright the test says so and passes:
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_samsung_tiles_browser.mjs
// COUCHTV_SHOTS=<folder> saves screenshots there.
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert";
import { fileURLToPath } from "node:url";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }

execFileSync("python3", [path.join(ROOT, "samsung/build.py"), "--release"], { stdio: "ignore" });
const APP = path.join(ROOT, "build/samsung/app");
const SHOTS = process.env.COUCHTV_SHOTS || "";

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".ttf": "font/ttf", ".mp4": "video/mp4" };
function serve(dir) {
  return http.createServer((req, res) => {
    const p = path.normalize(decodeURIComponent(req.url.split("?")[0])).replace(/^(\.\.[/\\])+/, "");
    const f = path.join(dir, p);
    if (!f.startsWith(dir) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
    fs.createReadStream(f).pipe(res);
  });
}
const server = serve(APP);
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const web = serve(ROOT);
await new Promise((r) => web.listen(0, "127.0.0.1", r));
const BASE = "http://127.0.0.1:" + server.address().port + "/index.html";
const WEB = "http://127.0.0.1:" + web.address().port + "/tv-home/web/index.html";
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; console.log("  ok  " + m); };

// What a Samsung's tizen.application.getAppsInfo gives: Tizen ids, 10 character store package ids, the
// name as the TV shows it and an icon file the page may not read. Twelve apps, so two sit behind More apps.
const store = (pkgId, app, name) => ({ id: pkgId + "." + app, name, packageId: pkgId, iconPath: "/opt/usr/apps/" + pkgId + "/shared/res/" + app + ".png", show: true });
// an app couch-tv knows: its Tizen app id as samsung/build.py wrote it (from bridge/apps.py)
const MAP = JSON.parse(fs.readFileSync(path.join(APP, "tizen-apps.js"), "utf8").split("window.COUCH_TIZEN_OWN_LOGOS")[0].replace("window.COUCH_TIZEN_APPS = ", "").trim().replace(/;$/, ""));
const known = (pkg, name) => { const id = MAP[pkg].app; return { id, name, packageId: id.split(".")[0], iconPath: "/opt/usr/apps/" + id + "/icon.png", show: true }; };
const TIZEN_APPS = [
  { id: "org.tizen.netflix-app", name: "Netflix", packageId: "org.tizen", iconPath: "/usr/apps/org.tizen.netflix-app/shared/res/icon.png", show: true },
  known("com.google.android.youtube.tv", "YouTube"),
  known("au.com.stan.and", "Stan"),
  store("AbcIview01", "ABCiview", "ABC iview"),        // no checked Tizen id: known by name only
  store("SbsOnDem01", "SBSOnDemand", "SBS On Demand"),  // the same
  store("DaznSport1", "DAZN", "DAZN - Live Sports"),    // an LG-only entry, with a store tagline
  store("TubiFreeTV", "TubiTV", "Tubi - Free Movies & TV"),   // no bundled logo anywhere
  store("PlexMedia1", "Plex", "Plex"),                  // no bundled logo
  known("com.disney.disneyplus", "Disney+"),
  known("com.swm.live", "7plus"),
  known("au.com.ninenow.ctv", "9Now"),
  known("au.com.tenplay", "10play"),
];

function pretendTizen(apps) {
  window.__launched = [];
  localStorage.setItem("couch.tizen.apps", JSON.stringify(apps));
  if (!localStorage.getItem("tvhome.welcome")) localStorage.setItem("tvhome.welcome", JSON.stringify("set"));
  window.tizen = {
    application: {
      getAppsInfo: (done) => done(apps.map((a) => Object.assign({}, a))),
      launch: (id, done) => { window.__launched.push(id); if (done) done(); },
      launchAppControl: () => {},
    },
    tvinputdevice: { registerKey: () => {}, getKey: () => ({ code: 10135 }) },
    systeminfo: { getPropertyValue: (k, done) => done({ connected: [] }) },
    tvwindow: { hide: () => {}, show: () => {}, setSource: () => {} },
  };
}

const browser = await chromium.launch();
async function open(url, init) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  page.errors = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  if (init) await page.addInitScript(init, TIZEN_APPS);
  await page.goto(url);
  await page.waitForFunction(() => document.querySelectorAll("#grid .tile.app[data-pkg]").length > 3);
  await page.waitForTimeout(1200);
  return page;
}
const state = (page) => page.evaluate(() => {
  const tiles = [...document.querySelectorAll("#grid .tile.app[data-pkg]")];
  return {
    expanded: document.documentElement.classList.contains("expanded"),
    focus: (document.querySelector("#grid .tile.focus") || { getAttribute: () => "" }).getAttribute("data-pkg"),
    lifted: (document.querySelector("#grid .tile.lifted") || { getAttribute: () => "" }).getAttribute("data-pkg"),
    menu: document.getElementById("app-pop").classList.contains("on") ? [...document.querySelectorAll("#app-pop .grow")].map((r) => r.textContent) : null,
    hint: document.getElementById("hint").classList.contains("on") ? document.getElementById("hint").textContent : "",
    tiles: tiles.map((t) => {
      const face = t.querySelector(".face"), img = face && face.querySelector("img");
      return { pkg: t.getAttribute("data-pkg"), name: (t.querySelector(".label") || {}).textContent, face: face ? face.className : "",
        src: img ? img.getAttribute("src") : "", drawn: !!(img && img.complete && img.naturalWidth > 0), text: face && !img ? face.textContent : "" };
    }),
  };
});
const key = async (page, k, wait) => { await page.keyboard.press(k); await page.waitForTimeout(wait || 160); };
// press the arrows towards the tile for `want` (its package or its name) until it has the focus, as a
// person with the remote would: down, up, left or right by where it sits on the screen
async function focusOn(page, want) {
  const where = () => page.evaluate((w) => {
    const tiles = [...document.querySelectorAll("#grid .tile.app[data-pkg]")];
    const t = tiles.find((x) => x.getAttribute("data-pkg") === w) || tiles.find((x) => (x.querySelector(".label") || {}).textContent === w);
    const f = document.querySelector("#grid .tile.focus");
    if (!t) return { none: true };
    if (!f) return { lost: true };
    if (t === f) return { at: true };
    const a = f.getBoundingClientRect(), b = t.getBoundingClientRect();
    return { dy: (b.top + b.bottom - a.top - a.bottom) / 2, dx: (b.left + b.right - a.left - a.right) / 2, h: a.height };
  }, want);
  for (let i = 0; i < 40; i++) {
    const w = await where();
    if (w.at || w.none) break;
    if (w.lost) { await key(page, "ArrowDown", 150); continue; }
    await key(page, Math.abs(w.dy) > w.h / 2 ? (w.dy > 0 ? "ArrowDown" : "ArrowUp") : w.dx > 0 ? "ArrowRight" : "ArrowLeft", 110);
  }
  return state(page);
}
async function menu(page, item) {
  await key(page, "ContextMenu", 300);
  let s = await state(page);
  assert.ok(s.menu, "the app menu opened");
  const i = s.menu.indexOf(item);
  assert.ok(i >= 0, "the menu has " + item + ": " + JSON.stringify(s.menu));
  for (let k = 0; k < i; k++) await key(page, "ArrowDown", 120);
  await key(page, "Enter", 500);
  return state(page);
}
async function openMore(page) {
  const s = await focusOn(page, "more");
  assert.strictEqual(s.focus, "more", "More apps has the focus");
  await key(page, "Enter", 600);
  return state(page);
}

console.log("Running Samsung tiles browser tests...");

// ---- 1. icons ----
let page = await open(BASE, pretendTizen);
let s = await state(page);
const tile = (name) => s.tiles.find((t) => t.name === name);
if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "samsung-home-icons.png") });
console.log("  dock: " + s.tiles.map((t) => t.name + (t.drawn ? " [icon]" : t.text ? " [name]" : " [?]")).join(", "));
s = await openMore(page);
await page.waitForTimeout(600);
s = await state(page);
if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "samsung-more-apps.png") });
console.log("  More apps: " + s.tiles.map((t) => t.name + (t.drawn ? " [icon]" : t.text ? " [name]" : " [?]")).join(", "));
for (const [name, logo] of [["Netflix", "logos/com.netflix.ninja.png"], ["ABC iview", "logos/au.net.abc.iview.png"],
  ["SBS On Demand", "logos/com.sbs.ondemand.tv.png"], ["DAZN", "logos/dazn.png"]]) {
  const t = tile(name);
  ok(t && t.src === logo && t.drawn, name + " shows its logo (" + JSON.stringify(t) + ")");
}
const tubi = tile("Tubi");
ok(tubi && /word/.test(tubi.face) && tubi.text === "Tubi", "Tubi (no bundled logo, no bridge, no icon file it may read) shows its name (" + JSON.stringify(tubi) + ")");
s.tiles.filter((t) => /^logos\//.test(t.src)).forEach((t) => assert.ok(t.drawn, t.name + " logo drew"));
const apps = s.tiles.filter((t) => t.pkg && !/tool/.test(t.face));   // not Settings or More apps
const iconTiles = apps.filter((t) => t.drawn).length;
ok(iconTiles === apps.length - 2, "every app but Tubi and Plex is an icon (" + iconTiles + " of " + apps.length + ")");
await key(page, "Escape", 500);

// ---- 2. hide an app from home ----
await page.waitForTimeout(4200);   // tizen.js reads the app list again after 4 s (it must not reload the page)
s = await focusOn(page, "Plex");
const plexPkg = s.focus;
ok(s.tiles.some((t) => t.pkg === plexPkg && t.name === "Plex"), "Plex is on the home and has the focus");
const plexTile = s.tiles.find((t) => t.pkg === plexPkg);
ok(/word/.test(plexTile.face) && plexTile.text === "Plex", "Plex (no logo, no bridge) shows its name on the tile (" + JSON.stringify(plexTile) + ")");
s = await menu(page, "Hide from home");
ok(!s.tiles.some((t) => t.pkg === plexPkg), "Hide from home: Plex is off the home");
ok(/Hidden/.test(s.hint), "the hint says it is hidden and where to show it again (" + s.hint + ")");
s = await openMore(page);
ok(s.expanded && !s.tiles.some((t) => t.pkg === plexPkg), "and it is not behind More apps either");
await key(page, "Escape", 400);
await page.reload();   // kept on the TV itself: no computer here
await page.waitForFunction(() => document.querySelectorAll("#grid .tile.app[data-pkg]").length > 3);
await page.waitForTimeout(800);
s = await state(page);
ok(!s.tiles.some((t) => t.pkg === plexPkg), "Plex stays hidden when the home starts again");

// ---- 3. add an app from More apps to the home ----
await page.close();
page = await open(BASE, pretendTizen);
s = await state(page);
const before = s.tiles.map((t) => t.name);
s = await openMore(page);
ok(s.expanded, "OK on More apps lists every app");
const behind = s.tiles.map((t) => t.name).filter((x) => before.indexOf(x) < 0 && x);
ok(behind.length >= 1, "some apps are only behind More apps (" + behind.join(", ") + ")");
const wanted = behind[0];
s = await focusOn(page, wanted);
ok(s.tiles.some((t) => t.pkg === s.focus && t.name === wanted), wanted + " has the focus in More apps (" + s.focus + ")");
s = await menu(page, "Move");
ok(!s.expanded && s.tiles.some((t) => t.name === wanted), "Move puts " + wanted + " on the home");
ok(s.hint.indexOf(wanted + " is on your Couch TV home now.") === 0, "the hint says so in plain words (" + JSON.stringify(s.hint) + ")");
ok(/Home button still opens Samsung's own home: Samsung lets no app replace it\./.test(s.hint), "and that the remote's Home button stays Samsung's");
if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "samsung-move-added.png") });

// it stays there when the home starts again (kept on the TV with no computer)
await page.reload();
await page.waitForFunction(() => document.querySelectorAll("#grid .tile.app[data-pkg]").length > 3);
await page.waitForTimeout(800);
s = await state(page);
ok(s.tiles.some((t) => t.name === wanted), wanted + " is still on the home after the page starts again");

// ---- 4. Move on an app that is already on the home ----
s = await openMore(page);
s = await focusOn(page, "Netflix");
s = await menu(page, "Move");
ok(!s.expanded, "More apps closes");
ok(s.lifted === s.focus && s.tiles.some((t) => t.pkg === s.lifted && t.name === "Netflix"), "Netflix is picked up on the home, ready to move");
ok(s.hint.indexOf("Netflix is already on your Couch TV home. Left and right to move it, OK to drop.") === 0, "the hint says what is happening (" + JSON.stringify(s.hint) + ")");
ok(s.hint.split("\n").length === 2 && /Samsung/.test(s.hint.split("\n")[1]), "the Samsung line is a second line");
const box = await page.evaluate(() => { const b = document.getElementById("hint").getBoundingClientRect(); return { l: b.left, r: b.right, w: innerWidth }; });
ok(box.l >= 0 && box.r <= box.w, "the two line hint fits on the screen (" + JSON.stringify(box) + ")");
if (SHOTS) await page.screenshot({ path: path.join(SHOTS, "samsung-move-already-home.png") });
await key(page, "ArrowRight", 200);
await key(page, "Enter", 400);
s = await state(page);
ok(!s.lifted && /^Saved/.test(s.hint), "Right then OK drops it in its new place (" + JSON.stringify(s.hint) + ")");
ok(!page.errors.length, "no page errors (" + page.errors.join(" | ") + ")");
await page.close();

// ---- 5. not a Samsung: the same words, no Samsung line ----
page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
page.errors = [];
page.on("pageerror", (e) => page.errors.push(String(e)));
await page.goto(WEB + "?mock=1&reset=1");
await page.evaluate(() => localStorage.clear());
await page.goto(WEB + "?mock=1");
await page.waitForFunction(() => document.querySelectorAll("#grid .tile.app[data-pkg]").length > 3);
await page.waitForTimeout(800);
s = await state(page);
const first = s.tiles.find((t) => t.pkg && t.pkg.indexOf(".") > 0);
s = await openMore(page);
s = await focusOn(page, first.pkg);
s = await menu(page, "Move");
ok(s.hint === first.name + " is already on your Couch TV home. Left and right to move it, OK to drop.", "web home: plain words, no Samsung line (" + JSON.stringify(s.hint) + ")");
ok(!page.errors.length, "web home: no page errors (" + page.errors.join(" | ") + ")");

await browser.close();
server.close();
web.close();
console.log("All " + n + " Samsung tiles browser checks passed.");
