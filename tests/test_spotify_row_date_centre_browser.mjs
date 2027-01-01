// The Night look's date line while the local music card shows (html.spotify-row), in a real browser.
// The clock went back to the middle of the screen (#372), but the date stayed where it had been moved aside with it, so it
// sat to the right of the clock. Now:
//   - with a clock in the middle the date is in the middle too, over the clock, from small to very wide screens
//   - it touches neither the people switch nor the quick buttons, and the clock keeps its place under it
//   - with a clock at the side (Fog) it still starts beside the people
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_spotify_row_date_centre_browser.mjs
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

const SONG = { available: true, title: "A song", artist: "Someone", state: "paused", position: 17000, duration: 191000,
  speed: 1, actions: 3125244, package: "com.spotify.tv.android" };
const browser = await chromium.launch();
async function look(w, h, scene, people, quick, set = {}) {
  const at = w + "x" + h + ", " + scene + ", " + people + " people, " + quick.length + " quick buttons" + (set.lang ? ", " + set.lang : "") + ": ";
  const page = await browser.newPage({ viewport: { width: w, height: h } });
  const errors = []; page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript(([s, song]) => {
    localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s, updated: 1 }));
    window.TVOS = { spotifyState: () => JSON.stringify(song), spotifyMusic: () => JSON.stringify(song), spotifyHasPermission: () => true,
      musicAccess: () => true, spotifyControl: () => true, apps: () => "[]" };
  }, [Object.assign({ spotify: { enabled: true }, clock: "24h" }, set), SONG]);
  await page.goto(BASE + "&look=night&wx=18,2&place=Riverside&picture=1&people=" + people + "&quick=" + quick.join(",") + "&scenes=" + scene);
  await page.waitForFunction(() => window.tv && document.documentElement.classList.contains("spotify-row") && /Riverside/.test(document.getElementById("date").textContent) && document.querySelector("#scenes .scene.on .gclock .fill"), null, { timeout: 20000 });
  await page.waitForTimeout(1100);
  const m = await page.evaluate(() => {
    const box = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width }; };
    const d = document.getElementById("date"), line = box(d.firstChild), c = document.querySelector("#scenes .scene.on .gclock:not(.under)"), f = c.querySelector(".fill");
    const digits = document.createRange(); digits.selectNodeContents(f);
    const hit = (id) => { const a = box(document.getElementById(id)); return a.w > 0 && line.l < a.r && line.r > a.l && line.t < a.b && line.b > a.t; };
    return { line, mid: (line.l + line.r) / 2, clockMid: (box(digits).l + box(digits).r) / 2, people: box(document.getElementById("people")), hitP: hit("people"), hitQ: hit("qbtns"), W: innerWidth, H: innerHeight,
      clockTop: f.getBoundingClientRect().top + (parseFloat(getComputedStyle(f).paddingTop) || 0), drop: parseFloat(document.documentElement.style.getPropertyValue("--date-drop")) || 0 };
  });
  const n = " " + JSON.stringify(m, (k, v) => typeof v === "number" ? +v.toFixed(1) : v);
  if (scene === "fog") ok(m.line.l >= m.people.r || m.line.t >= m.people.b, at + "the date of a clock at the side is beside the people" + n);
  else ok(Math.abs(m.mid - m.W / 2) <= 2 && Math.abs(m.mid - m.clockMid) <= m.W * 0.01, at + "the date is in the middle, over the clock" + n);
  ok(!m.hitP && !m.hitQ, at + "the date touches neither the people nor the quick buttons" + n);
  ok(m.line.l >= 0 && m.line.r <= m.W && m.line.t >= 0 && m.line.b <= m.clockTop + 2, at + "the date is on the screen, above the clock" + n);
  ok(m.drop === 0, at + "the clock keeps its place" + n);
  ok(!errors.length, at + "no page errors (" + errors.join(" | ").slice(0, 200) + ")");
  await page.close();
}
const two = ["sleep", "screen_off"], four = ["sleep", "picture", "soundscape", "input"], jobs = [];
for (const s of ["night", "golden", "water", "dawn", "w-dunes", "fog"]) jobs.push([1920, 1080, s, 2, two]);
for (const [w, h] of [[960, 540], [1280, 720], [1366, 768], [2560, 1440], [3840, 2160], [2560, 1080]]) jobs.push([w, h, "night", 2, two]);
jobs.push([1280, 720, "night", 2, four], [1920, 1080, "night", 3, four], [1920, 1080, "water", 2, two, { lang: "ar" }], [1920, 1080, "night", 2, two, { text_scale: 1.15 }]);
try {
  for (let i = 0; i < jobs.length; i += 4) await Promise.all(jobs.slice(i, i + 4).map((j) => look(...j)));
} finally {
  await browser.close(); server.close();
}
console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
