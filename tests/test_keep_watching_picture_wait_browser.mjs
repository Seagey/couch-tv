// A Keep watching picture that does not load is asked for again for about a minute and a quarter (#274)
// before the app's own banner takes its place (g03). Meanwhile the browser drew its broken picture icon
// on the card, each time the home came back into view. Seen with VLC, whose picture provider refuses
// some of the pictures it lists. Checked in a real browser at 1920x1080 (?mock=1), wide cards and posters:
//  1. while a picture is asked for again it is not drawn, and the card keeps its size;
//  2. a picture that loads on a later try is shown;
//  3. a picture given up on becomes the app's banner, shown.
// Needs Playwright (Chromium). Without it the test says so and passes:
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_keep_watching_picture_wait_browser.mjs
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
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64");
let art = false;   // whether the app gives its picture
const server = http.createServer((req, res) => {
  if (req.url.startsWith("/art/")) { res.writeHead(art ? 200 : 404, { "content-type": "image/png", "cache-control": "no-store" }); res.end(art ? PNG : undefined); return; }
  const p = path.normalize(decodeURIComponent(req.url.split("?")[0])).replace(/^(\.\.[/\\])+/, "");
  const f = path.join(ROOT, p);
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const HOST = "http://127.0.0.1:" + server.address().port, BASE = HOST + "/tv-home/web/index.html";
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
const img = () => page.evaluate(() => { const e = document.querySelector("#shelf img[data-test]"), r = e.getBoundingClientRect();
  return { shown: getComputedStyle(e).visibility === "visible", loaded: e.complete && e.naturalWidth > 0, banner: e.classList.contains("kw-banner"), w: Math.round(r.width), h: Math.round(r.height) }; });
const until = (f, m) => page.waitForFunction(f, null, { timeout: 8000 }).catch(() => assert.fail(m));

console.log("Running Keep watching picture wait browser tests...");
for (const [what, q] of [["wide card", ""], ["Classic poster", "&theme=classic"]]) {
  art = false;
  await page.goto(BASE + "?mock=1" + q);
  await until(() => !!document.querySelector('#shelf img[data-err="kwretry"][data-pkg]'), what + ": a card with a picture");
  await page.waitForTimeout(500);
  await page.evaluate((h) => { const e = document.querySelector('#shelf img[data-err="kwretry"][data-pkg]'); e.setAttribute("data-test", "1"); e.setAttribute("data-pkg", "com.netflix.ninja"); e.removeAttribute("data-retry"); e.removeAttribute("data-src"); e.src = h + "/art/1"; }, HOST);
  await until(() => document.querySelector("#shelf img[data-test]").getAttribute("data-retry") === "1", what + ": the picture is asked for again");
  const wait = await img();
  ok(!wait.shown, what + ": no broken picture while it is asked for again");
  ok(wait.w > 50 && wait.h > 50, what + ": the card keeps its room for it (" + wait.w + "x" + wait.h + ")");
  art = true;
  await until(() => { const e = document.querySelector("#shelf img[data-test]"); return e.complete && e.naturalWidth > 0; }, what + ": the next try loads it");
  await page.waitForTimeout(100);
  ok((await img()).shown, what + ": a picture that loads later is shown");
  // the last try fails too
  art = false;
  await page.evaluate((h) => { const e = document.querySelector("#shelf img[data-test]"); e.setAttribute("data-retry", "5"); e.src = h + "/art/2"; }, HOST);
  await until(() => document.querySelector("#shelf img[data-test]").getAttribute("data-retry") === "6", what + ": the last try");
  ok(!(await img()).shown, what + ": still not drawn");
  await page.evaluate(() => window.kwArtRetry(document.querySelector("#shelf img[data-test]")));
  await until(() => { const e = document.querySelector("#shelf img[data-test]"); return e.classList.contains("kw-banner") && e.complete && e.naturalWidth > 0; }, what + ": the app's banner");
  await page.waitForTimeout(100);
  ok((await img()).shown, what + ": the banner is shown");
}
assert.deepStrictEqual(errors, []);
await browser.close(); server.close();
console.log("Keep watching picture wait browser tests passed (" + n + " checks).");
