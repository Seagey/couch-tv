// The dock keeps its tiles across returns to the home when an icon set (glass, tile, ...) draws the gear and More
// apps tiles. icon-sets.js gives every SVG it draws fresh ids (tvi12, tvi13, ...), so a tile's HTML never matched
// the tile already in the grid: each return to the home made those tiles again and kept the old ones out of the
// page in the tile cache, up to 300 of them. This checks the home in its ?mock preview in a real browser: after
// 20 trips away and back the grid holds the same tiles, and the page holds no more nodes than before.
// Needs Playwright (Chromium). Without it the test says so and passes:
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_tile_cache_icon_set_browser.mjs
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

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".jpg": "image/jpeg",
  ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2" };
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

const browser = await chromium.launch();
async function home(settings) {
  const page = await browser.newPage({ viewport: { width: 960, height: 540 } });
  page.errors = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  await page.goto(BASE + "?mock=1&reset=1");
  await page.evaluate((s) => { localStorage.clear(); localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s, updated: Date.now() })); }, settings);
  await page.goto(BASE + "?mock=1&look=night&scenes=golden&people=0&dock=10");
  await page.waitForFunction(() => window.tv && document.querySelectorAll("#grid > *").length > 3);
  await page.waitForFunction(() => !document.documentElement.classList.contains("home-wait"), null, { timeout: 15000 });
  await page.waitForTimeout(3000);   // past warmMoreApps (2 s after the dock is drawn)
  return page;
}
async function nodes(page) {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Performance.enable");
  await cdp.send("HeapProfiler.collectGarbage");
  const m = (await cdp.send("Performance.getMetrics")).metrics.find((x) => x.name === "Nodes").value;
  await cdp.detach();
  return m;
}
// marks every tile in the grid, goes away and back 20 times, then says which tiles are new
async function trips(page) {
  await page.evaluate(() => { [...document.getElementById("grid").children].forEach((el, i) => { el.__kept = i; }); });
  const before = await nodes(page);
  for (let i = 0; i < 20; i++) {
    await page.evaluate(() => { tv.pause(); tv.resume(); });
    await page.waitForTimeout(150);
  }
  await page.waitForTimeout(2500);   // warmMoreApps again
  const after = await nodes(page);
  const grid = await page.evaluate(() => {
    const kids = [...document.getElementById("grid").children];
    const ids = [...document.querySelectorAll("[id]")].map((e) => e.id);
    return { tiles: kids.length, fresh: kids.filter((el) => el.__kept === undefined).map((el) => el.className + " " + (el.textContent || "").trim()),
      svgTools: kids.filter((el) => el.querySelector(".face.tool svg")).length, dupIds: ids.filter((id, i) => ids.indexOf(id) !== i) };
  });
  return { before, after, ...grid };
}

try {
  for (const set of ["glass", "tile", "builtin"]) {
    const page = await home({ icon_set: set });
    const r = await trips(page);
    ok(r.tiles > 3, set + ": the dock has its tiles (" + r.tiles + ")");
    ok(r.fresh.length === 0, set + ": 20 returns to the home keep the same tiles, made again: " + JSON.stringify(r.fresh));
    ok(r.after - r.before < 60, set + ": the page holds about as many nodes after 20 returns (" + r.before + " then " + r.after + ")");
    ok(r.dupIds.length === 0, set + ": no id is in the page twice: " + r.dupIds.join(", "));
    if (set !== "builtin") ok(r.svgTools >= 1, set + ": the gear or More apps tile is still drawn by the icon set (" + r.svgTools + ")");
    ok(page.errors.length === 0, set + ": no page errors: " + page.errors.join("; "));
    await page.close();
  }
  console.log("OK " + n + " checks");
} finally {
  await browser.close();
  server.close();
}
