// Card alignment with a Couch TV Studio design that places the Keep watching row, in a real browser at
// 1920x1080 (#627). Centre and Centre of dock used to move the row's left edge to the middle of the screen
// while the design's own move replaced the half-width shift back, so the row and the Now playing card
// ran off the right side.
//   - a row the design moved, resized or made compact stays where the design put it, whatever the setting
//   - with Now playing off it is still there
//   - a design that leaves the row alone, and no design, keep the alignment
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_design_card_align_browser.mjs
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
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html?mock=1&music=1&design=local";

let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + m); } };

const browser = await chromium.launch();
const errors = [];
async function open(row, settings) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(BASE + "&reset=1");
  await page.evaluate(([s, design]) => {
    localStorage.clear();
    localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s, updated: 1 }));
    if (design) localStorage.setItem("tvdesigner.design", JSON.stringify(design));
  }, [{ scenes: ["night"], ...settings }, row ? { v: 1, elements: { keep_watching: { locked: true, ...row } } } : null]);
  await page.goto(BASE);
  await page.waitForFunction(() => document.querySelector("#shelf .ncard"));
  await page.waitForTimeout(1500);
  return page;
}
const box = (page) => page.evaluate(() => {
  const r = document.getElementById("shelf-section").getBoundingClientRect();
  return [r.left, r.top, r.width, r.height].map(Math.round).join(",");
});
async function boxFor(row, spotify, more) {
  const page = await open(row, { spotify, ...more });
  const b = await box(page);
  await page.close();
  return b;
}

try {
  const placed = {
    "moved and resized": { x: 70, scale: 0.85 },
    "moved down only": { y: 40 },
    "lifted out of a wrapped dock": { auto_y: -120 },
    "compact": { compact: "one" }
  };
  for (const [name, row] of Object.entries(placed)) {
    for (const more of [{}, { now_playing: false }]) {
      const what = name + (more.now_playing === false ? ", Now playing off" : "");
      const want = await boxFor(row, { align: "classic" }, more);
      for (const align of ["center", "dock_center"]) {
        const got = await boxFor(row, { align }, more);
        ok(got === want, what + ": " + align + " leaves the row where the design put it (" + want + " -> " + got + ")");
      }
    }
  }

  // the row the design says nothing about still follows the setting
  for (const [name, row] of [["no design", null], ["a design that leaves the row alone", {}]]) {
    for (const [align, cls] of [["center", "spotify-align-center"], ["dock_center", "spotify-align-dock-center"]]) {
      const page = await open(row, { spotify: { align } });
      const on = await page.evaluate((c) => document.documentElement.classList.contains(c), cls);
      const mid = await page.evaluate(() => { const r = document.getElementById("shelf-section").getBoundingClientRect(); return (r.left + r.right) / 2; });
      ok(on && Math.abs(mid - 960) < 2, name + ": " + align + " centres the row (" + mid.toFixed(0) + ")");
      await page.close();
    }
  }

  // live, as Couch TV Studio's preview sends it (the home in a frame): a design drawn over an open home
  // takes the row at once, and a design taken off gives the setting back
  const row = { x: 70, scale: 0.85 };
  const page = await open({}, { spotify: { align: "center" } });
  // a plain page to hold the frame: the home's own page does not frame pages
  const wrap = new URL("wrap.html", BASE).href;
  await page.route(wrap, (r) => r.fulfill({ contentType: "text/html", body: "<iframe style=\"width:1920px;height:1080px;border:0\"></iframe>" }));
  await page.goto(wrap);
  await page.evaluate((src) => { document.querySelector("iframe").src = src; }, BASE + "&designer=1");
  const home = await (await page.waitForSelector("iframe")).contentFrame();
  await home.waitForURL(/designer=1/);
  await home.waitForFunction(() => document.querySelector("#shelf .ncard"));
  await home.waitForTimeout(1500);
  const has = () => home.evaluate(() => document.documentElement.classList.contains("spotify-align-center"));
  const send = async (design) => {
    await page.evaluate((d) => document.querySelector("iframe").contentWindow.postMessage({ type: "couchtv:design", design: d }, location.origin), design);
    await home.waitForTimeout(600);
  };
  await send({ v: 1, elements: { keep_watching: row } });
  ok(!(await has()), "design moves the row: no alignment class");
  await send(null);
  ok(await has(), "design taken off: the alignment is back");
  await send({ v: 1, elements: { keep_watching: row } });
  ok(!(await has()), "design put on again: no alignment class");
  await page.close();

  ok(errors.length === 0, "no page errors (" + errors.join(" | ").slice(0, 200) + ")");
} finally {
  await browser.close();
  server.close();
}

console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
