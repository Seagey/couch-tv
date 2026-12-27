// The home stays open for days, so nothing it no longer shows may stay in memory, in a real browser: the Keep watching
// cards of before (the row is drawn again on every return to the home) with their glass pictures, and the covers of
// the songs of before (about 80 KB each, inside the message).
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_music_memory_browser.mjs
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
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html?mock=1&offline=1&people=0&look=night&scenes=night&scene=night";

let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + m); } };

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript(() => {
    const now = Date.now, make = URL.createObjectURL, drop = URL.revokeObjectURL;
    window.later = 0; Date.now = () => now() + window.later;   // two looks at the row within 1.5 s count as one
    window.pictures = new Set();
    URL.createObjectURL = (b) => { const u = make.call(URL, b); window.pictures.add(u); return u; };
    URL.revokeObjectURL = (u) => { window.pictures.delete(u); drop.call(URL, u); };
    const shows = [1, 2, 3, 4, 5].map((i) => ({ id: "w" + i, title: "Show " + i, package: "com.app" + i, app: { name: "App " + i, package: "com.app" + i }, progress: 0.3, backdrop: "backgrounds/scene-dawn.jpg", engaged: 1000 - i }));
    window.musicNow = { available: true, title: "Song", artist: "Carpenters", state: "playing", position: 0, duration: 267000, speed: 1, actions: 3125244, package: "com.spotify.tv.android" };
    window.TVOS = { spotifyMusic: () => "{}", spotifyState: () => JSON.stringify(window.musicNow), musicAccess: () => true, spotifyHasPermission: () => true, spotifyControl: () => true,
      apps: () => JSON.stringify([1, 2, 3, 4, 5, 6].map((i) => ({ package: "com.app" + i, label: "App " + i }))), watchNext: () => JSON.stringify(shows) };
  });
  await page.goto(BASE + "&reset=1");
  await page.evaluate(() => {
    localStorage.clear();
    localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s: { ambient_music: true, spotify: { enabled: true, wide_card: true } }, updated: 1 }));
  });
  await page.goto(BASE);
  await page.waitForFunction(() => document.querySelectorAll("#shelf .ncard").length === 5 && document.querySelector("#np.on") && document.documentElement.classList.contains("frost"), null, { timeout: 15000 });

  const cdp = await page.context().newCDPSession(page);
  await cdp.send("HeapProfiler.enable");
  const clean = async () => { for (let i = 0; i < 3; i++) await cdp.send("HeapProfiler.collectGarbage"); };
  // cards that are off the page and still in memory
  const heldCards = async () => {
    await clean();
    const proto = await cdp.send("Runtime.evaluate", { expression: "HTMLElement.prototype" });
    const all = await cdp.send("Runtime.queryObjects", { prototypeObjectId: proto.result.objectId, objectGroup: "q" });
    const n = await cdp.send("Runtime.callFunctionOn", { objectId: all.objects.objectId, returnByValue: true,
      functionDeclaration: "function () { return this.filter(function (e) { try { return !e.isConnected && e.classList.contains('ncard'); } catch (x) { return false; } }).length; }" });
    await cdp.send("Runtime.releaseObjectGroup", { objectGroup: "q" });
    return n.result.value;
  };
  const megabytes = async () => { await clean(); const h = await cdp.send("Runtime.getHeapUsage"); return (h.usedSize + (h.backingStorageSize || 0)) / 1048576; };

  // back at the home six times
  const before = await page.evaluate(() => window.pictures.size);
  const first = await page.evaluateHandle(() => document.querySelector("#shelf .ncard"));
  for (let i = 0; i < 6; i++) { await page.evaluate(() => { window.later += 2000; window.tv.pause(); window.tv.resume(); }); await page.waitForTimeout(900); }
  ok(await first.evaluate((el) => !el.isConnected), "the row was drawn again");
  await first.dispose();
  await page.waitForTimeout(3500);   // a glass picture goes 3 seconds after its card
  const cards = await heldCards(), after = await page.evaluate(() => window.pictures.size);
  ok(cards === 0, "no card of before is still held (" + cards + ")");
  ok(after <= before, "no glass picture of before is still held (" + before + " to " + after + ")");
  ok(await page.evaluate(() => document.querySelectorAll("#shelf .ncard.fz").length === 5), "the cards on the screen have their glass");

  // songs, each with a cover of its own: bytes after a picture's end are not read
  const songs = (from, n) => page.evaluate(async ([from, n]) => {
    const c = document.createElement("canvas"); c.width = c.height = 8;
    c.getContext("2d").fillRect(0, 0, 8, 8);
    for (let i = from; i < from + n; i++) {
      window.musicNow = { ...window.musicNow, title: "Song " + i, art: c.toDataURL("image/jpeg").replace(/=+$/, "").replace(/^(data:[^,]*,(?:.{4})*).*$/, "$1") + btoa(String(1e8 + i).repeat(7000)) };
      window.tv.spotifyUpdate(JSON.parse(JSON.stringify(window.musicNow)));
      await new Promise((r) => setTimeout(r, 30));
    }
  }, [from, n]);
  await songs(0, 5);
  const small = await megabytes();
  await songs(5, 60);
  const grown = await megabytes() - small;
  ok(grown < 1.5, "60 songs later the covers of before are gone (" + grown.toFixed(1) + " MB more, 5 MB with every cover kept)");
  ok(await page.evaluate(() => /Song 64/.test(document.getElementById("np").textContent) && document.querySelector("#np img.np-art").src === window.musicNow.art), "the last song and its cover are on the card");
  ok(errors.length === 0, "no page errors (" + errors.join(" | ").slice(0, 200) + ")");
} finally {
  await browser.close();
  server.close();
}
console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
