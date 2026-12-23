// The Night look with a song on the local music card, in a real browser.
//   - the scene's clock keeps its own place: centred, below the date line, as with no song (the Spotify row
//     layout used to move it to left: 23rem, top: 5rem, over the date line)
//   - every button of the narrow card is inside it, however long the speaker's name is
//   - Hide rows when idle: the music card stays beside the beats while Keep watching and the dock fade
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_spotify_row_clock_idle_browser.mjs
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
// offline=1: the home app with no computer (option A), where media session access gives the local music card
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html?mock=1&offline=1";

let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + m); } };

const SONG = { available: true, title: "A song", artist: "Someone", state: "playing", position: 17000, duration: 191000,
  speed: 1, actions: 3125244, package: "com.spotify.tv.android" };

const browser = await chromium.launch();
async function open(scene, spotify = {}) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.errors = errors;
  await page.addInitScript(() => {
    window.spotifyNow = { available: false, state: "stopped" };
    window.TVOS = {
      spotifyState: () => JSON.stringify(window.spotifyNow), spotifyMusic: () => JSON.stringify(window.spotifyNow),
      spotifyHasPermission: () => true, musicAccess: () => true, spotifyControl: () => true, apps: () => "[]",
      audioOutputInfo: () => JSON.stringify({ type: "bluetooth", name: "Living room soundbar 5.1" })
    };
  });
  await page.goto(BASE + "&reset=1");
  await page.evaluate((s) => { localStorage.clear(); localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s, updated: 1 })); },
    { spotify: { enabled: true, ...spotify }, scenes: [scene] });
  await page.goto(BASE);
  await page.waitForFunction(() => window.tv && document.querySelector("#shelf"));
  await page.waitForTimeout(700);
  return page;
}
const play = (page, s) => page.evaluate((s) => { window.spotifyNow = s; window.tv.spotifyUpdate(s); }, s);
const clock = (page) => page.evaluate(() => {
  const g = [...document.querySelectorAll(".scene.on .gclock, .scene.active .gclock, .gclock")]
    .find((el) => el.getBoundingClientRect().width > 0);
  const d = document.querySelector(".theme-night .date") || document.querySelector(".date");
  const gr = g.getBoundingClientRect(), dr = d.getBoundingClientRect();
  const cs = getComputedStyle(g);
  return { left: cs.left, top: cs.top, fontSize: cs.fontSize, textAlign: cs.textAlign, dateBottom: dr.bottom, clockTop: gr.top };
});
const shown = (page, sel) => page.evaluate((sel) => {
  const el = document.querySelector(sel);
  if (!el) return null;
  const cs = getComputedStyle(el);
  return cs.visibility !== "hidden" && cs.opacity !== "0" && cs.display !== "none";
}, sel);

try {
  // 1. the clock is where the scene puts it, with and without a song
  for (const scene of ["night", "golden", "dawn"]) {
    const page = await open(scene);
    const before = await clock(page);
    await play(page, SONG);
    await page.waitForTimeout(500);
    const row = await page.evaluate(() => document.documentElement.classList.contains("spotify-row") && document.getElementById("np").classList.contains("on"));
    ok(row, scene + ": the song puts the music card on in the Spotify row layout");
    const m = await clock(page);
    ok(m.left === before.left && m.top === before.top && m.fontSize === before.fontSize,
      scene + ": the clock keeps its place and size (" + before.left + "/" + before.top + "/" + before.fontSize + " -> " + m.left + "/" + m.top + "/" + m.fontSize + ")");
    ok(m.clockTop >= m.dateBottom - 1, scene + ": the clock starts below the date line (" + m.clockTop.toFixed(0) + " vs " + m.dateBottom.toFixed(0) + ")");
    ok(page.errors.length === 0, scene + ": no page errors (" + page.errors.join(" | ").slice(0, 200) + ")");
    await page.close();
  }

  // Card alignment never puts the card off screen, with nothing in Keep watching (#419)
  for (const align of ["center", "dock_center"]) {
    const page = await open("night", { align });
    await play(page, SONG);
    await page.waitForTimeout(500);
    const box = await page.evaluate(() => { const r = document.getElementById("np").getBoundingClientRect(); return { left: r.left, right: r.right, width: r.width }; });
    ok(box.width > 0 && box.left >= 0 && box.right <= 1920, align + ": the music card is on screen (" + box.left.toFixed(0) + " to " + box.right.toFixed(0) + ")");
    await page.close();
  }

  // Every button of the narrow card is inside it, with a long speaker name and shuffle and repeat on
  for (const more of [{}, { can_shuffle: true, can_repeat: true }]) {
    const page = await open("night");
    await play(page, { ...SONG, ...more });
    await page.waitForTimeout(500);
    const out = await page.evaluate(() => {
      const c = document.getElementById("np").getBoundingClientRect();
      const all = [...document.querySelectorAll("#np .nb")];
      return { n: all.length, cut: all.filter((b) => {
        const r = b.getBoundingClientRect();
        return r.left < c.left || r.right > c.right || r.top < c.top || r.bottom > c.bottom;
      }).map((b) => b.getAttribute("aria-label")) };
    });
    ok(out.n >= 6 && out.cut.length === 0, "the card's " + out.n + " buttons are all inside it (outside: " + (out.cut.join(", ") || "none") + ")");
    // the button the remote is on is white, in both rows of buttons
    const lit = await page.evaluate(() => [...document.querySelectorAll("#np .nb")].map((b) => {
      b.style.transition = "none"; b.classList.add("focus");
      const bg = getComputedStyle(b).backgroundColor; b.classList.remove("focus"); return bg;
    }));
    ok(lit.every((c) => c === "rgb(255, 255, 255)"), "the button the remote is on is white (" + [...new Set(lit)].join(" | ") + ")");
    await page.close();
  }

  // 2. Hide rows when idle: the card stays, Keep watching and the dock go; with no song nothing of the row shows
  const page = await open("night");
  await play(page, SONG);
  await page.waitForTimeout(500);
  await page.evaluate(() => document.documentElement.classList.add("idle-photo"));
  await page.waitForTimeout(600);
  ok(await shown(page, "#np") === true, "idle with a song: the music card stays");
  ok(await shown(page, ".shelf-head") === false, "idle with a song: the row's heading fades");
  ok(await shown(page, ".shelf-clip") === false, "idle with a song: Keep watching fades");
  ok(await shown(page, ".apps") === false, "idle with a song: the dock fades");
  await play(page, { available: false, state: "stopped" });
  await page.waitForTimeout(500);
  ok(await shown(page, "#np") !== true, "idle with no song: no music card");
  ok(await shown(page, ".shelf-clip") === false, "idle with no song: Keep watching stays faded");
  ok(page.errors.length === 0, "idle: no page errors (" + page.errors.join(" | ").slice(0, 200) + ")");
  await page.close();
} finally {
  await browser.close();
  server.close();
}

console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
