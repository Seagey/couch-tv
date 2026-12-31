// A Couch TV Studio design's Keep watching row never sits behind the dock, in a real browser at 1920x1080 (#627).
// Studio's picture always has a song on, and a Now playing card lifts the row clear of the dock, so a row put
// low looks right there. On the TV with no card there was no lift, and the row was drawn behind the dock.
//   - with Now playing off the row is where it is with the card on, also when the card is switched while the home is open
//   - a design whose row does not meet the dock, and no design, are not lifted
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_design_row_clears_dock_browser.mjs
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(process.env.COUCHTV_ROOT || path.join(path.dirname(fileURLToPath(import.meta.url)), ".."));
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
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html?mock=1&design=local";

let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + m); } };

const browser = await chromium.launch();
const errors = [];
async function open(elements, song, settings) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(BASE + "&reset=1");
  await page.evaluate(([s, design]) => {
    localStorage.clear();
    localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s, updated: 1 }));
    if (design) localStorage.setItem("tvdesigner.design", JSON.stringify(design));
  }, [{ scenes: ["night"], ...settings }, elements ? { v: 1, elements } : null]);
  await page.goto(BASE + (song ? "&music=1" : ""));
  await page.waitForFunction(() => document.querySelector("#shelf .ncard"));
  await page.waitForTimeout(1500);
  return page;
}
const measure = (page) => page.evaluate(() => {
  const row = document.querySelector("#shelf-section .shelf-row").getBoundingClientRect(), dock = document.getElementById("grid").getBoundingClientRect();
  return { top: Math.round(row.top), gap: Math.round(dock.top - row.bottom), on: document.getElementById("np").classList.contains("on"),
    lift: document.getElementById("shelf-section").style.getPropertyValue("--np-lift") };
});
async function at(elements, song, settings) {
  const page = await open(elements, song, settings);
  const m = await measure(page);
  await page.close();
  return m;
}

try {
  const low = { keep_watching: { locked: true, x: 80, y: 205, scale: 0.92 } };
  const card = await at(low, true, {});
  ok(card.on && card.gap >= 37, "with the card on the row clears the dock (gap " + card.gap + ")");
  for (const align of ["classic", "center", "dock_center"]) {
    const m = await at(low, true, { now_playing: false, spotify: { align } });
    ok(!m.on && Math.abs(m.top - card.top) <= 2, "Now playing off, " + align + ": the row stays where it is with the card on (" + card.top + " -> " + m.top + ", gap " + m.gap + ")");
  }
  const none = await at(low, false, {});
  ok(!none.on && Math.abs(none.top - card.top) <= 2, "nothing playing: the same place (" + card.top + " -> " + none.top + ")");

  // as reported: Settings, Change the look, Now playing card, with the switch turned on the home as it is open
  const page = await open(low, false, {});
  const press = async (key, n = 1) => { for (let i = 0; i < n; i++) { await page.keyboard.press(key); await page.waitForTimeout(60); } };
  const label = () => page.evaluate(() => { const e = document.querySelector("#tune.on .tn-list .focus"); return e ? e.getAttribute("aria-label") : ""; });
  const go = async (name) => { for (let i = 0; i < 12 && !(await label()).startsWith(name); i++) await press("ArrowDown"); };
  await page.evaluate(() => window.tv.settingsKey());
  await page.waitForTimeout(300);
  for (let i = 0; i < 4 && !(await page.evaluate(() => { const e = document.querySelector("#gear-pop .focus"); return !!e && /Change the look/.test(e.textContent); })); i++) await press("ArrowDown");
  await press("Enter");
  await page.waitForSelector("#tune.on");
  await page.waitForTimeout(200);
  await go("Now playing card");
  await press("Enter");
  await page.waitForTimeout(400);
  await go("Now playing card");
  for (const want of [true, false, true, false]) {
    if ((await measure(page)).on !== want) await press("ArrowRight");
    await page.waitForTimeout(700);
    const m = await measure(page);
    ok(m.on === want && Math.abs(m.top - card.top) <= 2, "Change the look, card " + (want ? "on" : "off") + ": the row stays (" + card.top + " -> " + m.top + ", card " + m.on + ", on " + (await label()) + ")");
  }
  await page.close();

  // left alone: a row that does not meet the dock, one beside or under a moved dock, and no design
  for (const [name, elements] of [["a row put higher", { keep_watching: { y: -60 } }], ["a small move down that still clears the dock", { keep_watching: { y: 20 } }],
    ["a row under a dock moved up", { keep_watching: { y: 180 }, dock: { y: -220 } }], ["no design", null]]) {
    const m = await at(elements, false, {});
    ok(m.lift === "", name + ": no lift (" + (m.lift || "none") + ", gap " + m.gap + ")");
  }
  ok(errors.length === 0, "no page errors (" + errors.join(" | ").slice(0, 200) + ")");
} finally {
  await browser.close();
  server.close();
}

console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
