// The Loop look with larger text (home.text_scale) or on a screen wider than 16:9 (#553):
//   - its row is placed from the top and its dock from the bottom, so the row went under the dock, the More apps
//     panel ran off the screen, and the cut-out in front of the clock no longer lay on the picture
//   - now the row and the panel go up, the clock gets smaller once the row reaches it, and the cut-out goes
//   - a 16:9 screen with normal text is laid out as before
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_text_scale_loop_browser.mjs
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
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html?mock=1&offline=1&people=4&wx=30,51";

let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + m); } };

const SONG = { available: true, title: "Clair de Lune", artist: "Debussy", state: "paused", position: 108000, duration: 275000,
  speed: 1, actions: 3125244, can_shuffle: true, can_repeat: true, package: "com.spotify.tv.android" };
const browser = await chromium.launch();
async function look(o) {
  const page = await browser.newPage({ viewport: { width: o.w, height: o.h } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript(([song, scale, line]) => {
    if (!line) window.TVOS = { spotifyMusic: () => JSON.stringify(song || { available: false }), spotifyState: () => JSON.stringify(song || { available: false, state: "stopped" }),
      musicAccess: () => !!song, spotifyHasPermission: () => !!song, spotifyControl: () => true, apps: () => "[]",
      watchNext: () => JSON.stringify([1, 2, 3].map((n) => ({ pkg: "com.netflix.ninja", title: "Show " + n, intent: "https://www.netflix.com/watch/" + n, pos: 6e5, dur: 3e6, last: Date.now() - n }))) };
    localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s: { text_scale: scale, clock: "24h" }, updated: 1 }));
  }, [o.music ? SONG : null, o.scale, !!o.line]);
  await page.goto((o.line ? BASE.replace("&offline=1", "") + "&music=1" : BASE) + "&look=loop&quick=look,soundscape,screen_off&depth=" + (o.depth ? 1 : 0) + (o.rtl ? "&lang=he" : ""));
  const at = o.w + "x" + o.h + ", text " + o.scale + (o.music ? ", music" : "") + (o.line ? ", the Now playing line" : "") + (o.depth ? ", cut-out" : "") + (o.rtl ? ", right to left" : "") + ": ";
  await page.waitForFunction((o) => window.tv && document.documentElement.classList.contains("theme-loop") &&
    document.documentElement.classList.contains("spotify-row") === !!o.music && document.documentElement.classList.contains("loop-depth") === !!o.depth &&
    document.querySelectorAll("#shelf > *").length > (o.line ? 0 : 2) && (!o.line || document.getElementById("np").classList.contains("on")) && document.querySelector(".grid .app") && /\d/.test(document.getElementById("time").textContent), o, { timeout: 20000 });
  await page.waitForTimeout(600);
  const measure = () => page.evaluate(() => {
    const root = document.documentElement, rem = parseFloat(getComputedStyle(root).fontSize);
    const box = (e) => { if (!e || getComputedStyle(e).visibility === "hidden") return null; const b = e.getBoundingClientRect(); return b.width ? { top: b.top / rem, bottom: b.bottom / rem, left: b.left / rem, right: b.right / rem } : null; };
    const time = document.getElementById("time"), clock = box(time), digits = document.createRange();
    if (clock) { digits.selectNodeContents(time.firstChild); clock.left = digits.getBoundingClientRect().left / rem; clock.right = digits.getBoundingClientRect().right / rem; }
    const low = [...document.querySelectorAll("#shelf-section *:not(.shelf-clip)")].map(box).filter(Boolean).map((b) => b.bottom);
    return { short: root.classList.contains("short"), size: innerHeight / rem, clock, font: parseFloat(getComputedStyle(time).fontSize) / rem, date: box(document.getElementById("date").firstChild),
      row: box(document.getElementById("shelf-section")), low: Math.max(0, ...low), dock: box(document.querySelector(".grid")), panel: box(document.querySelector(".apps")), hint: box(document.querySelector(".hint.on")),
      people: box(document.getElementById("people")), buttons: box(document.getElementById("qbtns")), cut: box(document.getElementById("loop-fg")), np: box(document.getElementById("np")) };
  });
  const over = (a, b) => !!(a && b && a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top);
  let r = await measure(), n = " " + JSON.stringify(r, (k, v) => typeof v === "number" ? +v.toFixed(2) : v);
  ok(r.short === (r.size < 67.4), at + "html.short only when the screen has fewer rem" + n);
  ok(r.low <= r.dock.top && r.row.bottom <= r.dock.top && r.dock.bottom <= r.size, at + "the row ends above the dock, on the screen" + n);
  ok(r.clock.bottom <= r.row.top, at + "the clock ends above the row" + n);
  ok(r.date.top >= 0 && r.date.bottom <= r.clock.top, at + "the date is on the screen, above the clock" + n);
  ok(![r.people, r.buttons].some((b) => over(b, r.clock) || over(b, r.date) || over(b, r.row)), at + "the people and the quick buttons are clear of the clock, the date and the row" + n);
  if (o.line && r.short) ok(r.np && ![r.clock, r.date, r.people, r.buttons, r.row].some((b) => over(b, r.np)), at + "the Now playing line is clear of the clock, the date and the row" + n);
  ok(!!r.cut === !!(o.depth && !r.short), at + "the cut-out only where it lies on the picture" + n);
  if (!r.short) ok(Math.abs(r.font - 15) < 0.05 && Math.abs(r.clock.top - (o.depth ? 12.75 : 7.75)) < 0.05 && (o.music || Math.abs(r.row.top - 37.25) < 0.05), at + "normal text is laid out as before" + n);
  if (!o.music) {
    // More apps: down to the dock, along to its last button, OK
    const open = () => page.evaluate(() => document.documentElement.classList.contains("expanded"));
    await page.keyboard.press("ArrowDown"); await page.waitForTimeout(150);
    for (let i = 0; i < 14 && !(await page.evaluate(() => document.querySelector(".grid").lastElementChild.classList.contains("focus"))); i++) {
      await page.keyboard.press(o.rtl ? "ArrowLeft" : "ArrowRight"); await page.waitForTimeout(60);
    }
    await page.keyboard.press("Enter"); await page.waitForTimeout(500);
    r = await measure(); n = " " + JSON.stringify(r, (k, v) => typeof v === "number" ? +v.toFixed(2) : v);
    ok(await open() && r.panel.top >= 0 && r.panel.bottom <= r.size, at + "the More apps panel is on the screen" + n);
    ok(![r.clock, r.date, r.people, r.buttons].some((b) => over(b, r.panel) || over(b, r.hint)), at + "nothing lies under the More apps panel or its hint" + n);
  }
  ok(errors.length === 0, at + "no page errors (" + errors.join(" | ").slice(0, 200) + ")");
  await page.close();
}
const runs = [];
for (const [w, h] of [[1920, 1080], [1280, 720], [3840, 2160], [1920, 1200], [2560, 1080], [3440, 1440]]) for (const scale of [1, 1.15, 1.3]) for (const music of [false, true]) runs.push({ w, h, scale, music });
for (const [w, scale] of [[1920, 1], [1920, 1.05], [1920, 1.3], [2560, 1], [2560, 1.3]]) runs.push({ w, h: 1080, scale, depth: true });
for (const [w, scale] of [[1920, 1], [1920, 1.15], [1920, 1.3], [2560, 1], [2560, 1.1], [2560, 1.3]]) runs.push({ w, h: 1080, scale, line: true });
runs.push({ w: 1920, h: 1080, scale: 1.3, rtl: true }, { w: 2560, h: 1080, scale: 1.3, rtl: true });
try {
  for (let i = 0; i < runs.length; i += 6) await Promise.all(runs.slice(i, i + 6).map(look));
} finally {
  await browser.close(); server.close();
}
console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
