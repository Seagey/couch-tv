// Play on the Spotify card right after the TV restarted, in a real browser: Android starts only Spotify's service again,
// which shows the last song, paused, and does nothing with play until the app has been open once
//   - still paused at the same place a few seconds after play: Spotify opens, once (the Spotify card, the plain Now playing card, the music screen, the pop-up)
//   - not when the song plays or loads, after a pause, when the remote has left the music, or for another music app
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_spotify_wakes_browser.mjs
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
// reply: what the player does with play ("none": nothing, as after a restart)
async function open(name, o) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  page.errors = []; page.on("pageerror", (e) => page.errors.push(String(e)));
  await page.addInitScript((o) => {
    localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s: { spotify: { enabled: !o.simple, wide_card: true, pop_up: o.view === "pop" }, ambient_music: o.view === "full" }, updated: 1 }));
    window.controls = []; window.opened = 0;
    window.spotifyNow = { available: true, state: "paused", title: "A song", artist: "Someone", position: 218274, duration: 230000, package: o.pkg || "com.spotify.tv.android", app_name: "Spotify" };
    const now = window.spotifyNow, key = (a) => {
      window.controls.push(a);
      if (a === "play_pause" && o.reply !== "none") now.state = now.state === "paused" ? o.reply : "paused";
      return true;
    };
    window.TVOS = { spotifyHasPermission: () => true, musicAccess: () => true, apps: () => "[]", spotifyOpenApp: () => { if (o.noSession) return false; window.opened++; return true; },
      launch: (p) => { if (p === "com.spotify.tv.android") window.opened++; return true; } };
    if (o.simple) Object.assign(window.TVOS, { spotifyKey: key,   // the plain Now playing card, without the Spotify card
      spotifyMusic: () => JSON.stringify({ title: now.title, artist: now.artist, state: now.state, pos: now.position / 1000, dur: 230, source: "spotify-tv" }) });
    else Object.assign(window.TVOS, { spotifyControl: key, spotifyState: () => JSON.stringify(now) });
  }, o);
  await page.goto(BASE + "&offline=1&look=night");
  await page.waitForFunction(() => window.tv && document.querySelector("#np .nb"), null, { timeout: 20000 });
  await page.waitForTimeout(700);
  page.at = name + ": ";
  return page;
}
const buttons = (page) => page.evaluate(() => [...document.querySelectorAll("#np .nb")].map((b) => (b.classList.contains("focus") ? "*" : "") + (b.dataset.act || b.getAttribute("aria-label") || b.className)));
// the remote goes to the card's play button
async function toPlay(page) {
  const at = () => page.evaluate(() => { const b = [...document.querySelectorAll("#np .nb")]; return [b.findIndex((x) => x.classList.contains("focus")), b.findIndex((x) => x.getAttribute("aria-label") === "Play")]; });
  for (const key of ["ArrowUp", "ArrowUp", "ArrowLeft", "ArrowUp", "ArrowRight", "ArrowRight", "ArrowRight", "ArrowUp", "ArrowRight"]) {
    if ((await at())[0] >= 0) break;
    await page.keyboard.press(key); await page.waitForTimeout(150);
  }
  for (let i = 0; i < 9; i++) {
    const [on, play] = await at();
    if (on === play || on < 0) break;
    await page.keyboard.press(on > play ? "ArrowLeft" : "ArrowRight"); await page.waitForTimeout(120);
  }
}
const got = (page) => page.evaluate(() => ({ controls: window.controls, opened: window.opened }));
const finish = async (page) => { ok(page.errors.length === 0, page.at + "no page errors (" + page.errors.join(" | ").slice(0, 200) + ")"); await page.close(); };
async function press(name, o, want, between) {
  const page = await open(name, o);
  if (o.view === "full") {   // with the music screen on, Up from the home opens it, with the remote on play
    const up = () => page.evaluate(() => { const c = document.documentElement.classList; return c.contains("ambient-active") && !c.contains("ambient-minimized"); });
    for (let i = 0; i < 4 && !(await up()); i++) { await page.keyboard.press("ArrowUp"); await page.waitForTimeout(400); }
    ok(await up(), page.at + "it is open");
  } else await toPlay(page);
  if (o.view === "pop") {   // the card's last button opens the pop-up, with the remote on play
    for (let i = 0; i < 9 && !(await page.evaluate(() => { const b = document.querySelectorAll("#np .nb"); return b[b.length - 1].classList.contains("focus"); })); i++) { await page.keyboard.press("ArrowRight"); await page.waitForTimeout(120); }
    await page.keyboard.press("Enter"); await page.waitForTimeout(900);
    ok(await page.evaluate(() => !!document.querySelector(".mp-open")), page.at + "it is open");
  }
  await page.keyboard.press("Enter"); await page.waitForTimeout(300);
  let r = await got(page);
  ok(r.controls[0] === "play_pause" && r.opened === 0, page.at + "play goes to the player first " + JSON.stringify(r) + " " + JSON.stringify(await buttons(page)));
  if (between) await between(page);
  await page.waitForTimeout(5200);
  r = await got(page);
  ok(r.opened === want, page.at + "Spotify opened " + r.opened + " times, not " + want + " " + JSON.stringify(r));
  await finish(page);
}
const runs = [
  () => press("after a restart", { reply: "none" }, 1),
  () => press("after a restart, the plain card", { reply: "none", simple: true }, 1),
  () => press("after a restart, the music screen", { reply: "none", view: "full" }, 1),
  // the player is not handed to the Spotify card yet, as the first minutes after a restart on a TV: the app opens by its name
  () => press("no session yet, the music screen", { reply: "none", view: "full", simple: true, noSession: true }, 1),
  () => press("no session yet, the card", { reply: "none", simple: true, noSession: true }, 1),
  () => press("after a restart, the pop-up", { reply: "none", view: "pop" }, 1),
  () => press("the song plays, the plain card", { reply: "playing", simple: true }, 0),
  () => press("pressed again while waiting", { reply: "none" }, 1, async (p) => { await p.waitForTimeout(1600); await p.keyboard.press("Enter"); }),
  () => press("the song plays", { reply: "playing" }, 0),
  () => press("the song is loading", { reply: "buffering" }, 0),
  () => press("played, then paused again", { reply: "playing" }, 0, async (p) => { await p.waitForTimeout(1500); await p.keyboard.press("Enter"); }),
  () => press("the remote has left the card", { reply: "none" }, 0, async (p) => { for (let i = 0; i < 3; i++) { await p.keyboard.press("ArrowDown"); await p.waitForTimeout(120); } ok(!(await p.evaluate(() => !!document.querySelector("#np .nb.focus"))), "the remote is off the card"); }),
  () => press("another music app", { reply: "none", pkg: "com.example.music" }, 0),
];
try {
  for (let i = 0; i < runs.length; i += 4) await Promise.all(runs.slice(i, i + 4).map((r) => r()));
} finally {
  await browser.close(); server.close();
}
console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
