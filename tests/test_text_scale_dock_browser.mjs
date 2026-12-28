// A full dock with larger text (home.text_scale): twelve icons are 105 rem wide, and at text 1.3 the screen has 92, so
// the first and the last app ran off its sides, in the Night and the Loop look and in More apps
//   - now the dock is drawn smaller by what it is too wide; with normal text it is as before
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_text_scale_dock_browser.mjs
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(process.env.COUCHTV_ROOT || path.join(path.dirname(fileURLToPath(import.meta.url)), ".."));
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".ttf": "font/ttf" };
const server = http.createServer((req, res) => {
  const p = path.normalize(decodeURIComponent(req.url.split("?")[0])).replace(/^(\.\.[/\\])+/, "");
  const f = path.join(ROOT, p);
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html?mock=1&people=4&wx=30,51";

let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + m); } };

const browser = await chromium.launch();
async function look(o) {
  const page = await browser.newPage({ viewport: { width: o.w || 1920, height: o.h || 1080 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript((s) => localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s, updated: 1 })), Object.assign({ text_scale: o.scale, clock: "24h" }, o.set));
  await page.goto(BASE + "&depth=0&people=1&look=" + o.look + (o.q || ""));
  const at = o.look + ", " + (o.w || 1920) + "x" + (o.h || 1080) + ", text " + o.scale + (o.set ? ", " + Object.keys(o.set) : "") + (o.q || "") + ": ";
  await page.waitForFunction(() => window.tv && document.querySelectorAll(".grid .app").length > 5, null, { timeout: 20000 });
  await page.waitForTimeout(800);
  const measure = () => page.evaluate(() => {
    const root = document.documentElement, faces = [...document.querySelectorAll(".grid .app")].filter((e) => getComputedStyle(e).visibility !== "hidden").map((e) => e.querySelector(".face").getBoundingClientRect());
    const dock = document.querySelector(".apps").getBoundingClientRect(), f = document.querySelector(".grid .app.focus .label"), label = f && f.getBoundingClientRect(), still = document.querySelector(".grid .app:not(.focus) .face").getBoundingClientRect();
    return { w: innerWidth, h: innerHeight, n: faces.length, left: Math.min(...faces.map((b) => b.left)), right: Math.max(...faces.map((b) => b.right)), dock: [dock.left, dock.right], label: label && [label.left, label.right],
      tile: still.height / parseFloat(getComputedStyle(root).fontSize), wide: root.classList.contains("dock-wide"), expanded: root.classList.contains("expanded") };
  });
  const check = (r, what) => {
    const n = " " + JSON.stringify(r, (k, v) => typeof v === "number" ? +v.toFixed(2) : v);
    ok(r.left >= 0 && r.right <= r.w, at + what + "every app is on the screen" + n);
    ok(r.dock[0] >= -0.5 && r.dock[1] <= r.w + 0.5, at + what + "the dock itself too" + n);
    ok(!r.label || (r.label[0] >= 0 && r.label[1] <= r.w), at + what + "and the name of the app the remote is on" + n);
    if (o.scale === 1) ok(!r.wide && (o.set || Math.abs(r.tile - 7) < 0.1), at + what + "normal text: the icons keep their size" + n);
  };
  check(await measure(), "");
  if (!/music/.test(o.q || "")) {
    const on = (which) => page.evaluate((which) => document.querySelector(".grid")[which].classList.contains("focus"), which);
    const go = async (key, which) => { for (let i = 0; i < 14 && !(await on(which)); i++) { await page.keyboard.press(key); await page.waitForTimeout(50); } await page.waitForTimeout(450); };
    const rtl = /lang=he/.test(o.q || "");
    await page.keyboard.press("ArrowDown"); await page.waitForTimeout(100); await page.keyboard.press("ArrowDown"); await page.waitForTimeout(100);
    if (!(await page.evaluate(() => !!document.querySelector(".grid .app.focus")))) await page.keyboard.press("ArrowDown");
    await go(rtl ? "ArrowRight" : "ArrowLeft", "firstElementChild"); check(await measure(), "on the first app, ");
    if (!(o.set && o.set.dock_banners)) {
      await go(rtl ? "ArrowLeft" : "ArrowRight", "lastElementChild"); check(await measure(), "on the last app, ");
      await page.keyboard.press("Enter"); await page.waitForTimeout(500);
      const r = await measure(); ok(r.expanded && r.n > 12, at + "More apps opens " + JSON.stringify(r)); check(r, "More apps, ");
    }
  }
  ok(errors.length === 0, at + "no page errors (" + errors.join(" | ").slice(0, 200) + ")");
  await page.close();
}
const runs = [];
for (const l of ["night", "loop"]) for (const scale of [1, 1.1, 1.15, 1.2, 1.3]) runs.push({ look: l, scale });
for (const l of ["night", "loop"]) runs.push({ look: l, scale: 1.3, q: "&lang=he" }, { look: l, scale: 1.3, w: 1280, h: 720 }, { look: l, scale: 1.3, w: 3840, h: 2160 }, { look: l, scale: 1.3, w: 2560 }, { look: l, scale: 1.3, q: "&music=1" });
for (const scale of [1, 1.3]) runs.push({ look: "night", scale, set: { dock: "mac" } }, { look: "night", scale, set: { dock_banners: true } });
try {
  for (let i = 0; i < runs.length; i += 6) await Promise.all(runs.slice(i, i + 6).map(look));
} finally {
  await browser.close(); server.close();
}
console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
