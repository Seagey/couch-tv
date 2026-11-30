// The music screen (home.ambient_music) for the TV's local music card, in a real browser.
//   - a new song that is playing opens it from the home, with the song's title and its time in seconds
//   - Down closes it; the same song does not open it again, the next song does; a paused new song does not
//   - its buttons go to the TV's media session (TV.spotifyControl), as the card's own buttons do
//   - the card has a Full screen button that opens it; with ambient_music off there is no button and no screen
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_spotify_music_screen_browser.mjs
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

const SONG = { available: true, title: "First song", artist: "Someone", state: "playing", position: 17000, duration: 191000,
  speed: 1, actions: 3125244, package: "com.spotify.tv.android" };
const STOPPED = { available: false, state: "stopped" };

const browser = await chromium.launch();
async function open(settings) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.errors = errors;
  await page.addInitScript(() => {
    window.spotifyNow = { available: false, state: "stopped" };
    window.controls = [];
    window.TVOS = {
      spotifyState: () => JSON.stringify(window.spotifyNow), spotifyMusic: () => JSON.stringify(window.spotifyNow),
      spotifyHasPermission: () => true, musicAccess: () => true, apps: () => "[]",
      spotifyControl: (act, arg) => { window.controls.push(act); return true; }
    };
  });
  await page.goto(BASE + "&reset=1");
  await page.evaluate((s) => { localStorage.clear(); localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s, updated: 1 })); }, settings);
  await page.goto(BASE);
  await page.waitForFunction(() => window.tv && document.querySelector("#shelf"));
  await page.waitForTimeout(700);
  return page;
}
const play = async (page, s) => { await page.evaluate((s) => { window.spotifyNow = s; window.tv.spotifyUpdate(s); }, s); await page.waitForTimeout(350); };
const screen = (page) => page.evaluate(() => ({
  on: document.documentElement.classList.contains("ambient-active"),
  title: (document.getElementById("ambient-title") || {}).textContent || "",
  cur: (document.getElementById("ambient-time-cur") || {}).textContent || "",
  total: (document.getElementById("ambient-time-total") || {}).textContent || "",
  expand: !!document.querySelector('#np .nb[aria-label="Full screen"]')
}));

try {
  // 1. on: a new song opens the screen, with its title and its time in seconds
  let page = await open({ spotify: { enabled: true }, ambient_music: true });
  await play(page, SONG);
  let m = await screen(page);
  ok(m.on, "a new playing song opens the music screen");
  ok(m.title === "First song", "the screen shows the song (" + m.title + ")");
  ok(m.total === "3:11", "the length is in minutes and seconds, not milliseconds (" + m.total + ")");
  ok(/^0:1[7-9]$/.test(m.cur), "the time played is in seconds (" + m.cur + ")");

  // its buttons go to the TV's media session: OK on play/pause, then right and OK on next
  await page.keyboard.press("Enter");
  await page.waitForTimeout(150);
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(150);
  let calls = await page.evaluate(() => window.controls.slice());
  ok(calls[0] === "play_pause" && calls[1] === "next", "the screen's buttons drive the media session (" + calls.join(", ") + ")");

  // Down closes it, and the same song (another report) does not open it again
  await page.keyboard.press("ArrowDown");
  await page.waitForTimeout(200);
  ok(!(await screen(page)).on, "Down closes the music screen");
  await play(page, { ...SONG, position: 30000 });
  ok(!(await screen(page)).on, "the same song does not open it again");

  // the card's Full screen button opens it
  m = await screen(page);
  ok(m.expand, "the card has a Full screen button");
  const box = m.expand ? await page.locator('#np .nb[aria-label="Full screen"]').boundingBox({ timeout: 2000 }) : null;
  if (box) {
    // a pointer has to move before its clicks count (HAS_POINTER): an air mouse or a touch remote
    await page.mouse.move(box.x - 40, box.y - 40);
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 5 });
    await page.waitForTimeout(150);
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    await page.waitForTimeout(300);
    m = await screen(page);
  }
  ok(!!box && m.on && m.title === "First song", "pressing Full screen opens the music screen");
  await page.keyboard.press("ArrowDown");
  await page.waitForTimeout(200);

  // the next song opens it again; a paused new song does not
  await play(page, { ...SONG, title: "Second song", position: 1000 });
  m = await screen(page);
  ok(m.on && m.title === "Second song", "the next song opens it again (" + m.title + ")");
  await page.keyboard.press("ArrowDown");
  await page.waitForTimeout(200);
  await play(page, { ...SONG, title: "Third song", state: "paused" });
  ok(!(await screen(page)).on, "a paused new song does not open it");

  // the song goes: the screen goes with it
  await play(page, { ...SONG, title: "Fourth song" });
  ok((await screen(page)).on, "a playing song opens it once more");
  await play(page, STOPPED);
  ok(!(await screen(page)).on, "the screen goes when the song does");
  ok(page.errors.length === 0, "no page errors (" + page.errors.join(" | ").slice(0, 200) + ")");
  await page.close();

  // 2. off: no Full screen button, and a new song leaves the home alone
  page = await open({ spotify: { enabled: true }, ambient_music: false });
  await play(page, SONG);
  m = await screen(page);
  ok(!m.on, "ambient_music off: a new song does not open the screen");
  ok(!m.expand, "ambient_music off: no Full screen button on the card");
  ok(page.errors.length === 0, "off: no page errors (" + page.errors.join(" | ").slice(0, 200) + ")");
  await page.close();
} finally {
  await browser.close();
  server.close();
}

console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
