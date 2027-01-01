// The web view's own focus ring stays off the song's progress bar, in a real browser with arrow key navigation on, as
// Android's web view has it on a TV. The bar had cursor: pointer, which that navigation takes for a link: when the home
// started with a song, the web view put its focus there and drew a yellow ring round the bar that the remote did not move.
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_song_bar_focus_ring_browser.mjs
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
const browser = await chromium.launch({ args: ["--enable-spatial-navigation"] });
try {
  for (const mouse of [false, true]) {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
    const errors = []; page.on("pageerror", (e) => errors.push(String(e)));
    await page.addInitScript((song) => {
      localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s: { spotify: { enabled: true } }, updated: 1 }));
      window.TVOS = { spotifyState: () => JSON.stringify(song), spotifyMusic: () => JSON.stringify(song), spotifyHasPermission: () => true, musicAccess: () => true, spotifyControl: () => true, apps: () => "[]" };
    }, SONG);
    await page.goto(BASE + "&look=night");
    await page.waitForSelector("#np-prog-wrap", { timeout: 20000 });
    await page.waitForTimeout(700);
    if (mouse) {
      await page.evaluate(() => document.documentElement.classList.add("has-pointer"));
      ok(await page.evaluate(() => getComputedStyle(document.getElementById("np-prog-wrap")).cursor) === "pointer", "with a mouse the bar still shows the hand");
    } else for (let i = 0; i < 6; i++) {   // the web view's own focus, one step at a time, all the way round
      await page.keyboard.press("Tab");
      await page.waitForTimeout(150);
      const on = await page.evaluate(() => { const e = document.activeElement, s = getComputedStyle(e); return { el: e.tagName + "#" + e.id + "." + String(e.className).slice(0, 30), bar: !!e.closest("#np"), ring: e !== document.body && e.getBoundingClientRect().width > 0 && s.visibility !== "hidden" && s.outlineStyle !== "none" }; });
      ok(!on.bar && !on.ring, "step " + (i + 1) + ": the web view's focus draws no ring on the home " + JSON.stringify(on));
    }
    ok(!errors.length, "no page errors (" + errors.join(" | ").slice(0, 200) + ")");
    await page.close();
  }
} finally {
  await browser.close(); server.close();
}
console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
