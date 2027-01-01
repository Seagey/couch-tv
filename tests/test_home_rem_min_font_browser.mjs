// The Night look's screen fit (fitShort, fitDock) works from the page's own rem, not the root's computed font size.
// Android's WebView reports a computed font size of at least its minimum font size, 8 px, while the page is laid out
// with its real rem (app.css: 100vw / 120). A Fire TV (Fire OS 8, Amazon WebView 152) with home.render_height 720
// laid the page out 640x360 after a cold start: a 5.3 px rem reported as 8 px put the home in html.short and
// html.tiny, with a clock two thirds its size, the date on the top line and a shrunk dock.
// This checks the home in its ?mock preview in a real browser, with getComputedStyle made to report the root's font
// size the way that WebView does.
// Needs Playwright (Chromium). Without it the test says so and passes:
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_home_rem_min_font_browser.mjs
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

// the WebView's minimum font size: the root's computed font size is never reported under 8 px
const WEBVIEW_MIN_FONT = () => {
  const real = window.getComputedStyle;
  window.getComputedStyle = function (el, pseudo) {
    const cs = real.call(window, el, pseudo);
    if (el !== document.documentElement) return cs;
    return new Proxy(cs, { get(t, k) {
      if (k === "fontSize") return Math.max(8, parseFloat(t.fontSize)) + "px";
      const v = t[k];
      return typeof v === "function" ? v.bind(t) : v;
    } });
  };
};

const browser = await chromium.launch();
async function home(width, height, settings) {
  const page = await browser.newPage({ viewport: { width, height } });
  page.errors = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  await page.addInitScript(WEBVIEW_MIN_FONT);
  await page.goto(BASE + "?mock=1&reset=1");
  await page.evaluate((s) => { localStorage.clear(); if (s) localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s, updated: Date.now() })); }, settings || null);
  await page.goto(BASE + "?mock=1&look=night&scenes=golden&people=0");
  await page.waitForFunction(() => window.tv && document.getElementById("date") && document.getElementById("date").textContent.length > 0);
  await page.waitForFunction(() => !document.documentElement.classList.contains("home-wait"), null, { timeout: 15000 });
  await page.waitForTimeout(800);
  return page;
}
const state = (page) => page.evaluate(() => {
  const r = document.documentElement, g = document.querySelector(".scene.s-golden .gclock");
  return { short: r.classList.contains("short"), tiny: r.classList.contains("tiny"), dockWide: r.classList.contains("dock-wide"),
    reported: parseFloat(getComputedStyle(r).fontSize), clock: parseFloat(getComputedStyle(g).fontSize), w: innerWidth };
});

try {
  // 1. The Fire TV's 640x360 page: its rem is 5.33 px, reported as 8. The home is laid out as on any 16:9 screen.
  const small = await home(640, 360);
  const s = await state(small);
  ok(s.reported === 8, "the root's font size is reported as the WebView reports it (8 px): " + s.reported);
  ok(!s.short && !s.tiny, "a 16:9 page 640 px wide is not short (html.short " + s.short + ", html.tiny " + s.tiny + ")");
  ok(!s.dockWide, "the dock is not drawn smaller on a 640 px wide page");
  // the golden scene's clock is 24.375 rem: 130 px at 640 px wide, two thirds of its 195 px at 960
  ok(Math.abs(s.clock - 24.375 * 640 / 120) < 0.5, "the scene clock is its full 24.375 rem at 640 px wide: " + s.clock);
  ok(small.errors.length === 0, "no page errors: " + small.errors.join("; "));
  await small.close();

  // 2. The usual 960x540 page (rem 8 px, nothing clamped) is unchanged.
  const usual = await home(960, 540);
  const u = await state(usual);
  ok(!u.short && !u.tiny && !u.dockWide, "960x540 stays in the normal layout");
  ok(Math.abs(u.clock - 195) < 0.5, "the scene clock is 195 px at 960 px wide: " + u.clock);
  await usual.close();

  // 3. Larger text still makes room (#553): with home.text_scale 1.3 the page is short at both widths, and the clock
  // is drawn at the same share of the screen at both (the fit is worked out from the same rem).
  const bigSmall = await home(640, 360, { text_scale: 1.3 });
  const bigUsual = await home(960, 540, { text_scale: 1.3 });
  const bs = await state(bigSmall), bu = await state(bigUsual);
  ok(bs.short && bu.short, "larger text still gets html.short at 640 and at 960 px wide (" + bs.short + ", " + bu.short + ")");
  ok(bs.tiny === bu.tiny, "html.tiny is the same at both widths");
  ok(Math.abs(bs.clock / bs.w - bu.clock / bu.w) < 0.002, "the larger text's clock is the same share of the width at both: " + bs.clock + " and " + bu.clock);
  await bigSmall.close();
  await bigUsual.close();
} finally {
  await browser.close();
  server.close();
}
console.log("ok: " + n + " checks");
