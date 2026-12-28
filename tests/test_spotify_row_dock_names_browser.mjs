// The Spotify row's dock: the app the remote is on and its name fit inside the dock, in a real browser.
//   - this layout moves the dock down to make room for the music card, and the name under the app
//     ended past the bottom of the screen
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_spotify_row_dock_names_browser.mjs
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_spotify_row_needs_card_browser.mjs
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
const sizes = [[1920, 1080], [1280, 720], [960, 540], [3840, 2160]];
async function run([width, height], reducedMotion, full) {
  const page = await browser.newPage({ viewport: { width, height }, reducedMotion });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript((song) => {
    window.TVOS = {
      spotifyMusic: () => JSON.stringify(song), spotifyState: () => JSON.stringify(song),
      musicAccess: () => true, spotifyHasPermission: () => true, spotifyControl: () => true, apps: () => "[]"
    };
  }, SONG);
  await page.goto(BASE);
  await page.waitForFunction(() => window.tv && document.documentElement.classList.contains("spotify-row") &&
    document.querySelectorAll(".grid .app .label").length > 0, null, { timeout: 15000 });
  await page.waitForTimeout(300);
  if (full) await page.evaluate(() => {   // a dock with 12 apps, each with a long name
    const grid = document.querySelector(".grid"), one = [...grid.querySelectorAll(".app")].find((x) => x.offsetWidth && x.querySelector(".label"));
    while (grid.querySelectorAll(".app").length < 12) grid.insertBefore(one.cloneNode(true), grid.firstChild);
    grid.querySelectorAll(".app .label").forEach((x) => { x.textContent = "A Very Long Application Name Indeed"; });
  });
  for (const look of ["glass", "plain", "dock-mac"]) {
    const r = await page.evaluate((look) => {
      const root = document.documentElement;
      root.classList.toggle("glass", look !== "plain"); root.classList.toggle("dock-mac", look === "dock-mac");
      document.querySelectorAll(".grid .app").forEach((x) => x.classList.remove("focus"));
      const app = [...document.querySelectorAll(".grid .app")].find((x) => x.offsetWidth && x.querySelector(".label"));
      const label = app.querySelector(".label");
      app.style.transition = label.style.transition = "none"; app.classList.add("focus");
      const box = (e) => { const b = e.getBoundingClientRect(); return { top: b.top, bottom: b.bottom, left: b.left, right: b.right }; };
      const out = { app: box(app), label: box(label), dock: box(document.querySelector(".grid")), card: box(document.getElementById("np")), screen: innerHeight,
        ring: parseFloat((getComputedStyle(app.querySelector(".face")).boxShadow.match(/0px 0px 0px ([\d.]+)px/) || [0, 0])[1]) * 1.05 };
      app.classList.remove("focus");
      return out;
    }, look);
    const at = width + "x" + height + " " + look + (full ? ", full dock" : "") + (reducedMotion === "reduce" ? ", reduced motion" : "") + ": ";
    const n = JSON.stringify(r, (k, v) => typeof v === "number" ? Math.round(v) : v);
    ok(r.label.bottom <= r.screen, at + "the name is on the screen " + n);
    if (look === "dock-mac") { ok(r.label.bottom <= r.app.top + 8, at + "the name stays above the app " + n); continue; }
    ok(r.label.bottom <= r.dock.bottom, at + "the name ends inside the dock " + n);
    ok(r.label.top >= r.app.bottom, at + "the name is under the app, not on it " + n);
    ok(r.app.top - r.ring >= r.dock.top, at + "the app and its ring stay inside the dock " + n);
    ok(r.app.left >= r.dock.left && r.label.left >= 0, at + "the first app is not off the side " + n);
    ok(r.dock.top >= r.card.bottom + r.screen / 135, at + "the dock stays clear of the music card " + n);
  }
  ok(errors.length === 0, "no page errors (" + errors.join(" | ").slice(0, 200) + ")");
  await page.close();
}
try {
  await Promise.all([run(sizes[0], "no-preference"), run(sizes[1], "no-preference"), run(sizes[0], "reduce")]);
  await Promise.all([run(sizes[2], "no-preference"), run(sizes[3], "no-preference"), run(sizes[1], "no-preference", true)]);
} finally {
  await browser.close();
  server.close();
}

console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
