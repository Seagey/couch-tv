// The time and the bar on the music screen (home.ambient_music) for the plain Now playing card on the TV, in a real browser.
// The song comes from the TV's own player with its place in the song (TV.spotifyMusic: pos and dur, in seconds). The screen
// did not read them: it counted 0:01 to 0:05 and began again with each look, with no length and a bar that stood still.
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_music_screen_time_browser.mjs
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = process.env.COUCHTV_ROOT || path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".ttf": "font/ttf", ".mp4": "video/mp4", ".webm": "video/webm" };
const server = http.createServer((req, res) => {
  const p = path.normalize(decodeURIComponent(req.url.split("?")[0])).replace(/^(\.\.[/\\])+/, "");
  const f = path.join(ROOT, p);
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html?mock=1";
let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + m); } };
const browser = await chromium.launch();
const secs = (s) => { const p = String(s).split(":").map(Number); return p.length === 2 ? p[0] * 60 + p[1] : NaN; };
async function run(name, playing) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  const errors = []; page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript((playing) => {
    localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s: { ambient_music: true }, updated: 1 }));
    window.at = () => 65 + (playing ? performance.now() / 1000 : 0);
    window.TVOS = { musicAccess: () => true, spotifyHasPermission: () => true, apps: () => "[]", spotifyKey: () => true,
      spotifyMusic: () => JSON.stringify({ title: "A song", artist: "Someone", state: playing ? "playing" : "paused", pos: window.at(), dur: 200, source: "spotify-tv", app: { name: "Spotify", package: "com.spotify.tv.android" } }) };
  }, playing);
  await page.goto(BASE + "&offline=1&look=night");
  await page.waitForFunction(() => document.documentElement.classList.contains("ambient-active"), null, { timeout: 20000 });
  await page.waitForTimeout(600);
  const seen = [];
  for (let i = 0; i < 13; i++) {   // longer than two looks at the player (every 5 seconds)
    seen.push(await page.evaluate(() => ({ at: window.at(), cur: document.getElementById("ambient-time-cur").textContent, total: document.getElementById("ambient-time-total").textContent,
      shown: document.getElementById("ambient-time-total").style.display !== "none", bar: parseFloat(document.getElementById("ambient-bar-fill").style.width) })));
    await page.waitForTimeout(1000);
  }
  const all = " " + seen.map((s) => s.cur + "/" + s.total + " " + Math.round(s.bar) + "%").join(", ");
  ok(seen.every((s) => Math.abs(secs(s.cur) - s.at) <= 2.5), name + "the time is where the song is" + all);
  ok(seen.every((s, i) => !i || secs(s.cur) >= secs(seen[i - 1].cur) - 1), name + "it does not begin again" + all);
  ok(seen.every((s) => s.shown && s.total === "3:20"), name + "the length of the song shows" + all);
  ok(seen.every((s) => Math.abs(s.bar - s.at / 2) <= 1.5), name + "the bar is where the song is" + all);
  ok(errors.length === 0, name + "no page errors (" + errors.join(" | ").slice(0, 200) + ")");
  await page.close();
}
try {
  await Promise.all([run("playing: ", true), run("paused: ", false)]);
} finally {
  await browser.close(); server.close();
}
console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
