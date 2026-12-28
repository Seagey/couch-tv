// The TV's Spotify row layout only while its card is on screen, in a real browser (#361).
//   - music access alone (no spotify_player in config.json) used to switch the layout on with nothing
//     playing: the clock shrank and moved right over the date line, and the row made room for a card
//     that was not there
//   - with a song the card shows and the layout comes in; when the song stops it goes again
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

const SONG = { available: true, title: "Clair de Lune", artist: "Debussy", state: "playing", position: 108000, duration: 275000,
  speed: 1, actions: 3125244, can_shuffle: true, can_repeat: true, package: "com.spotify.tv.android" };
const STOPPED = { available: false, state: "stopped" };

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  // a TV that has given Couch TV media session access, with nothing playing
  await page.addInitScript(() => {
    window.musicNow = { available: false, state: "stopped" };
    window.TVOS = {
      spotifyMusic: () => JSON.stringify(window.musicNow), spotifyState: () => JSON.stringify(window.musicNow),
      musicAccess: () => true, spotifyHasPermission: () => true, spotifyControl: () => true, apps: () => "[]"
    };
  });
  await page.goto(BASE + "&reset=1");
  await page.evaluate(() => {
    localStorage.clear();
    localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s: { scene_order: ["fog", "night", "water", "golden", "dawn"],
      scenes_off: ["night", "water", "golden", "dawn"], clock: "24h", clock_style: "liquid" }, updated: 1 }));
  });
  await page.goto(BASE);
  await page.waitForFunction(() => window.tv && document.querySelector(".s-fog .gclock") && document.querySelector(".date"));
  await page.waitForTimeout(800);

  const measure = () => page.evaluate(() => {
    const r = (sel) => document.querySelector(sel).getBoundingClientRect();
    const clock = r(".s-fog .gclock"), date = r(".date");
    return { row: document.documentElement.classList.contains("spotify-row"), card: document.getElementById("np").classList.contains("on"),
      clockTop: clock.top, clockLeft: clock.left, dateBottom: date.bottom };
  });
  const music = async (s) => { await page.evaluate((s) => { window.musicNow = s; window.tv.resume(); }, s); await page.waitForTimeout(600); };

  // 1. music access, nothing playing: no card, no Spotify row layout, the clock under the date line
  let m = await measure();
  ok(!m.card, "no card with nothing playing");
  ok(!m.row, "no Spotify row layout with nothing playing");
  ok(m.clockTop >= m.dateBottom, "the clock starts under the date line (clock " + m.clockTop.toFixed(0) + ", date ends " + m.dateBottom.toFixed(0) + ")");
  const before = m;

  // 2. a song: the card shows and the Spotify row layout comes in
  await music(SONG);
  m = await measure();
  ok(m.card, "the card shows with a song");
  ok(m.row, "the Spotify row layout with the card on");
  ok(Math.abs(m.clockLeft - before.clockLeft) < 1, "the clock keeps its place beside the card (left " + before.clockLeft.toFixed(0) + " to " + m.clockLeft.toFixed(0) + ")");
  ok(m.clockTop >= m.dateBottom, "the date stays above the clock with the card on (clock " + m.clockTop.toFixed(0) + ", date ends " + m.dateBottom.toFixed(0) + ")");

  // 3. the song stops: the card and the layout go, the clock is back in its place
  await music(STOPPED);
  m = await measure();
  ok(!m.card && !m.row, "card and layout go when the song stops");
  ok(Math.abs(m.clockTop - before.clockTop) < 1 && Math.abs(m.clockLeft - before.clockLeft) < 1, "the clock is back where it was");

  // 4. the card is to the left of Keep watching: Left on the first show goes to it, Right comes back
  await page.evaluate(() => {
    window.TVOS.watchNext = () => JSON.stringify([
      { pkg: "com.netflix.ninja", title: "Dark", intent: "https://www.netflix.com/watch/1", pos: 600000, dur: 3000000, last: Date.now() },
      { pkg: "com.netflix.ninja", title: "Ozark", intent: "https://www.netflix.com/watch/2", pos: 900000, dur: 3000000, last: Date.now() - 1000 }
    ]);
  });
  await music({ ...SONG, state: "paused" });
  // The page answers a second refresh within 1.5 s with the first one's shows (refresh() in app.js), so one
  // resume() here can come too early to see them: ask again until they are on
  await page.waitForFunction(() => {
    if (document.querySelectorAll("#shelf .ncard").length === 2) return true;
    window.tv.resume();
    return false;
  }, null, { polling: 400, timeout: 10000 });
  const on = () => page.evaluate(() => {
    const card = document.querySelector("#np .nb.focus"), shows = [...document.querySelectorAll("#shelf .ncard")];
    return card ? card.getAttribute("aria-label") : "show " + shows.findIndex((x) => x.classList.contains("focus")) + " of " + shows.length;
  });
  for (let i = 0; i < 6 && !(await on()).startsWith("show 0"); i++) { await page.keyboard.press(i < 3 ? "ArrowUp" : "ArrowDown"); await page.waitForTimeout(80); }
  ok((await on()).startsWith("show 0"), "the remote is on the first show (" + await on() + ")");
  const beside = await page.evaluate(() => document.getElementById("np").getBoundingClientRect().right <= document.querySelector("#shelf .ncard").getBoundingClientRect().left);
  ok(beside, "the card is to the left of the first show");
  await page.keyboard.press("ArrowLeft"); await page.waitForTimeout(100);
  ok((await on()) === "Next", "Left goes to the card's last playback button (" + await on() + ")");
  await page.keyboard.press("ArrowRight"); await page.waitForTimeout(100);
  ok((await on()).startsWith("show 0"), "Right comes back to the first show (" + await on() + ")");
  await page.keyboard.press("ArrowUp"); await page.waitForTimeout(100);
  ok(!(await on()).startsWith("show"), "Up still goes to the card (" + await on() + ")");
  // 5. "Wide card in the row" (spotify.wide_card, #510): the same song keeps the wide card in the row
  await page.evaluate(() => {
    const k = "mock:tvhome.settings", s = JSON.parse(localStorage.getItem(k));
    s.s.spotify = { enabled: true, wide_card: true }; localStorage.setItem(k, JSON.stringify(s));
  });
  await page.addInitScript((s) => {   // access, shows and a song from the start, as after a restart of the TV
    window.musicNow = s;
    window.TVOS.watchNext = () => JSON.stringify([
      { pkg: "com.netflix.ninja", title: "Dark", intent: "https://www.netflix.com/watch/1", pos: 600000, dur: 3000000, last: Date.now() },
      { pkg: "com.netflix.ninja", title: "Ozark", intent: "https://www.netflix.com/watch/2", pos: 900000, dur: 3000000, last: Date.now() - 1000 }
    ]);
  }, { ...SONG, state: "paused" });
  await page.goto(BASE);
  await page.waitForFunction(() => document.querySelectorAll("#shelf .ncard").length === 2 && document.getElementById("np").classList.contains("on") &&
    document.documentElement.classList.contains("scene-fog"), null, { timeout: 15000 });   // the opening is over
  await page.waitForTimeout(300);
  m = await measure();
  ok(m.card && !m.row, "wide card: the card shows, without the Spotify row layout");
  const inRow = await page.evaluate(() => {
    const c = document.getElementById("np").getBoundingClientRect(), n = document.querySelector("#shelf .ncard").getBoundingClientRect();
    return { wide: c.width > c.height * 2, gap: n.left - c.right, level: Math.abs(c.top - n.top) };
  });
  ok(inRow.wide && inRow.gap > 0 && inRow.gap < 60 && inRow.level < 40, "wide card: a wide card right beside the first show (" + JSON.stringify(inRow) + ")");
  for (let i = 0; i < 8 && !(await on()).startsWith("show 0"); i++) { await page.keyboard.press(i < 4 ? "ArrowUp" : "ArrowDown"); await page.waitForTimeout(80); }
  ok((await on()).startsWith("show 0"), "wide card: the remote is on the first show (" + await on() + ")");
  await page.keyboard.press("ArrowLeft"); await page.waitForTimeout(100);
  ok(!(await on()).startsWith("show"), "wide card: Left goes to the card (" + await on() + ")");
  await page.keyboard.press("ArrowRight"); await page.waitForTimeout(100);
  ok((await on()).startsWith("show 0"), "wide card: Right comes back to the first show (" + await on() + ")");
  await page.keyboard.press("ArrowUp"); await page.waitForTimeout(100);
  ok(await page.evaluate(() => !document.querySelector("#np .nb.focus")), "wide card: Up from the first show does not go sideways into the card");
  const withCard = await measure();
  await music(STOPPED);
  m = await measure();
  ok(!m.card && !m.row, "wide card: nothing playing, no card and no Spotify row layout");
  for (let i = 0; i < 8 && !(await on()).startsWith("show 0"); i++) { await page.keyboard.press(i < 4 ? "ArrowUp" : "ArrowDown"); await page.waitForTimeout(80); }
  await page.keyboard.press("ArrowRight"); await page.waitForTimeout(100);
  ok((await on()).startsWith("show 1"), "wide card, nothing playing: Right goes to the second show (" + await on() + ")");
  await page.keyboard.press("ArrowLeft"); await page.waitForTimeout(100);
  ok((await on()).startsWith("show 0"), "wide card, nothing playing: Left comes back to the first show (" + await on() + ")");
  await page.keyboard.press("ArrowLeft"); await page.waitForTimeout(100);
  ok((await on()).startsWith("show 1"), "wide card, nothing playing: Left again goes round to the last show, not to the hidden card (" + await on() + ")");
  // the home settles by a few pixels when it comes back to the front; the Spotify row moves the clock by about 50
  ok(Math.abs(m.clockTop - withCard.clockTop) < 8 && Math.abs(m.clockLeft - withCard.clockLeft) < 8,
    "wide card: the clock keeps its place with the card on or off (" + withCard.clockTop.toFixed(0) + ", " + m.clockTop.toFixed(0) + ")");
  ok(errors.length === 0, "no page errors (" + errors.join(" | ").slice(0, 200) + ")");
  await page.close();
} finally {
  await browser.close();
  server.close();
}

console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
