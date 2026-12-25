// Guest mode kept on the TV hides personal parts from the first paint, in a real browser.
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_guest_mode_browser.mjs
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.join(path.dirname(fileURLToPath(import.meta.url)), ".."));
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json" };
const server = http.createServer((req, res) => {
  const f = path.join(ROOT, path.normalize(decodeURIComponent(req.url.split("?")[0])));
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const URL_ = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html?mock=1";

const browser = await chromium.launch();
let bad = 0;
const ok = (c, m) => { if (!c) { bad++; console.log("FAIL " + m); } };
for (const on of [false, true]) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(URL_);
  await page.evaluate((v) => { localStorage.clear(); if (v) localStorage.setItem("tvhome.guestmode", JSON.stringify({ enabled: true, apps: [] })); }, on);
  await page.goto(URL_);
  await page.waitForFunction(() => window.tv && document.querySelector("#shelf"));
  await page.waitForTimeout(900);
  const m = await page.evaluate(() => ({ guest: document.documentElement.classList.contains("guest-mode-on"),
    cards: document.querySelector("#shelf").children.length,
    shelf: getComputedStyle(document.querySelector("#shelf-section")).display }));
  ok(m.guest === on, "guest class " + on);
  ok(on ? m.cards === 0 && m.shelf === "none" : m.cards > 0 && m.shelf !== "none", "keep watching row, guest " + on + " " + JSON.stringify(m));
  ok(errors.length === 0, "no page errors " + errors.join(" | ").slice(0, 200));
  await page.close();
}
await browser.close();
server.close();
console.log(bad ? bad + " failed" : "guest mode browser checks passed");
process.exit(bad ? 1 : 0);
