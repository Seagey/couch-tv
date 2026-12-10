// The phone remote's "Then press Enter" switch in a real browser (the built remote/dist, a pretend home
// computer): an Android TV gets the switch under Type on the TV in More, off at first; Send then posts
// {"text"} only, and with the switch on {"text", "enter": true}; the switch is kept after a reload.
// A Samsung gets no switch and its Send stays {"text"}.
// Needs remote/dist (npm run build in remote/) and Playwright (Chromium). Without Playwright it passes:
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_phone_send_enter_browser.mjs
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert";
import { fileURLToPath } from "node:url";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const DIST = path.join(ROOT, "remote", "dist");
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }
if (!fs.existsSync(path.join(DIST, "index.html"))) { console.log("SKIP: no remote/dist (npm run build in remote/)"); process.exit(0); }
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json" };
let kind = "android";
const sent = [];
const server = http.createServer((req, res) => {
  const u = new URL(req.url, "http://x");
  const json = (o) => { res.writeHead(200, { "content-type": "application/json" }); res.end(JSON.stringify(o)); };
  if (u.pathname === "/api/text" && req.method === "POST") {
    let b = ""; req.on("data", (c) => { b += c; }); req.on("end", () => { sent.push(JSON.parse(b)); json({ ok: true }); });
    return;
  }
  if (u.pathname === "/api/health") return json({ ok: true, auth: "ok", paired: true, tv_connected: true });
  if (u.pathname === "/api/config") return json({ ok: true, people: [{ id: "sam", name: "Sam" }] });
  if (u.pathname === "/api/tvs") return json({ ok: true, default: "lounge", tvs: [{ id: "lounge", name: "Lounge", kind, paired: true, tv_connected: true }] });
  if (u.pathname.startsWith("/api/")) return json({ ok: true });
  const f = path.join(DIST, u.pathname === "/" ? "index.html" : path.normalize(decodeURIComponent(u.pathname)));
  if (!f.startsWith(DIST) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const BASE = "http://127.0.0.1:" + server.address().port + "/";
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };
const browser = await chromium.launch();
try {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const open = async (fresh) => {
    const page = await context.newPage();
    page.errors = []; page.on("pageerror", (e) => page.errors.push(String(e)));
    await page.goto(BASE);
    if (fresh) await page.evaluate(() => { localStorage.clear(); localStorage.setItem("tv.who", "sam"); localStorage.setItem("tv.lang", "en"); });
    await page.goto(BASE + "#sheet=more");
    await page.reload();   // a hash-only goto keeps the page: load it again so the app reads #sheet=more
    await page.waitForTimeout(1800);
    return page;
  };
  const sw = (page) => page.locator(".more-block [role=switch].type-enter");
  const send = async (page, text) => {
    const before = sent.length;
    const box = page.locator(".more-block input[aria-label='Text to type on the TV']");
    await box.fill(text);
    await box.press("Enter");
    for (let i = 0; i < 40 && sent.length === before; i++) await page.waitForTimeout(50);
    return sent[sent.length - 1];
  };

  // an Android TV: the switch, off at first
  let page = await open(true);
  ok(await sw(page).count() === 1, "the switch shows in More for an Android TV");
  ok(/Then press Enter/.test(await sw(page).textContent()), "its words");
  ok(await sw(page).getAttribute("aria-checked") === "false", "off at first");
  assert.deepStrictEqual(await send(page, "bluey"), { text: "bluey" }); n++;
  await sw(page).click();
  ok(await sw(page).getAttribute("aria-checked") === "true", "on after a tap");
  if (process.env.COUCHTV_SHOT) await page.screenshot({ path: process.env.COUCHTV_SHOT });
  assert.deepStrictEqual(await send(page, "bluey"), { text: "bluey", enter: true }); n++;
  ok(page.errors.length === 0, "no page errors: " + page.errors.join("; "));
  await page.close();

  // kept on this phone
  page = await open(false);
  ok(await sw(page).getAttribute("aria-checked") === "true", "still on after a reload");
  await page.close();

  // a Samsung: no switch, and Send stays as before even with it saved on
  kind = "samsung";
  page = await open(false);
  ok(await page.locator("[role=switch].type-enter").count() === 0, "no switch for a Samsung (in More or the Type sheet)");
  assert.deepStrictEqual(await send(page, "bluey"), { text: "bluey" }); n++;
  await page.close();
} finally {
  await browser.close();
  server.close();
}
console.log(`phone Send + Enter in the browser: ${n} checks passed`);
