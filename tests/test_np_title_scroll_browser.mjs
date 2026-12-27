// A long song title keeps scrolling when the Now playing card is drawn again, in a real browser. The card is
// drawn on every look at the player (5 seconds) and on every push, and each time the title jumped back to the start.
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_np_title_scroll_browser.mjs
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
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html?mock=1&offline=1&people=0";

let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + m); } };
const LONG = "(They Long To Be) Close To You and a title far too long for the card, Remastered 2009";
const song = (title) => ({ available: true, title, artist: "Carpenters", state: "playing", position: 1000, duration: 267000, speed: 1,
  actions: 3125244, package: "com.spotify.tv.android" });

const browser = await chromium.launch();
try {
  for (const mode of ["pingpong", "continuous"]) {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    await page.addInitScript((s) => {
      window.musicNow = s;
      window.TVOS = { spotifyMusic: () => "{}", spotifyState: () => JSON.stringify(window.musicNow), musicAccess: () => false,
        spotifyHasPermission: () => true, spotifyControl: () => true, apps: () => "[]" };
    }, song(LONG));
    await page.goto(BASE + "&reset=1");
    await page.evaluate((title_mode) => {
      localStorage.clear();
      localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s: { spotify: { enabled: true, title_mode } }, updated: 1 }));
    }, mode);
    await page.goto(BASE);
    await page.waitForFunction(() => document.querySelector("#np .np-title-wrap.overflowing .np-title-track"), null, { timeout: 10000 });
    await page.waitForTimeout(6500);   // well into the scroll (Ping-pong stands still first), past a look at the player
    // the place of the title just before and just after the card is drawn again, in one go
    const redraw = (s) => page.evaluate((s) => {
      const track = () => document.querySelector("#np .np-title-track");
      const x = () => new DOMMatrix(getComputedStyle(track()).transform).m41;
      const old = track(), was = x();
      window.musicNow = s; window.tv.spotifyUpdate(s);
      return { drawn: track() !== old, was, now: x() };
    }, s);
    // only the time played is new: the card is not drawn again. A next song in the line under it: it is.
    let m = await redraw({ ...song(LONG), position: 3600 });
    ok(!m.drawn, mode + ": the card stays when only the time moved");
    ok(m.was < -20 && Math.abs(m.now - m.was) < 4, mode + ": and its title goes on (" + m.was.toFixed(1) + " to " + m.now.toFixed(1) + ")");
    m = await redraw({ ...song(LONG), position: 3600, up_next_title: "Another song" });
    ok(m.drawn, mode + ": the card was drawn again");
    ok(m.was < -20, mode + ": the title was on its way (" + m.was.toFixed(1) + ")");
    ok(Math.abs(m.now - m.was) < 4, mode + ": the title stays where it was (" + m.was.toFixed(1) + " to " + m.now.toFixed(1) + ")");
    // and it goes on from there, for longer than the time between two looks at the player
    const track = await page.evaluate(async () => {
      const out = [];
      for (let i = 0; i < 70; i++) {
        out.push(new DOMMatrix(getComputedStyle(document.querySelector("#np .np-title-track")).transform).m41);
        await new Promise((r) => setTimeout(r, 100));
      }
      return out;
    });
    const jump = Math.max(...track.slice(1).map((v, i) => v - track[i]));
    const width = Math.abs(Math.min(...track));
    ok(mode === "continuous" ? track.filter((v, i) => i && v - track[i - 1] > 30).length <= 1 : jump < 60,
      mode + ": no jump back over 7 seconds (largest " + jump.toFixed(1) + " of " + width.toFixed(0) + ")");
    // another song starts from the start
    m = await redraw(song("Another song: " + LONG));
    ok(Math.abs(m.now) < 2, mode + ": a new title starts at the start (" + m.now.toFixed(1) + ")");
    // a short title does not move
    await redraw(song("Short"));
    ok(await page.evaluate(() => !document.querySelector("#np .np-title-wrap.overflowing")), mode + ": a short title stands still");
    ok(errors.length === 0, mode + ": no page errors (" + errors.join(" | ").slice(0, 200) + ")");
    await page.close();
  }
} finally {
  await browser.close();
  server.close();
}
console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
