// Larger text (home.text_scale) and screens wider than 16:9 on the Night look, in a real browser (#553).
//   - the cards are placed from the top and the dock from the bottom, so with fewer rem between them the
//     cards went under the dock
//   - now the cards go up and the clock gets smaller; a 16:9 screen with normal text is laid out as before
//   - the longer date line reached the quick buttons and went down under them, and pushed the clock down
//     behind the hills (seen on a TCL Google TV): it now gets shorter first
//   - on an ultra-wide screen with larger text the clock ran into the date, the people and the row's heading
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_text_scale_layout_browser.mjs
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
const SCENES = ["night", "golden", "water", "fog", "dawn"];

const browser = await chromium.launch();
async function look(scene, music, scale, width, height, quick) {
  const page = await browser.newPage({ viewport: { width, height } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript(([song, scene, scenes, scale]) => {
    const now = () => JSON.stringify(song || { available: false, state: "stopped" });
    window.TVOS = {
      spotifyMusic: now, spotifyState: now, musicAccess: () => true, spotifyHasPermission: () => true, spotifyControl: () => true, apps: () => "[]",
      watchNext: () => JSON.stringify([1, 2, 3].map((n) => ({ pkg: "com.netflix.ninja", title: "Show " + n, intent: "https://www.netflix.com/watch/" + n, pos: 600000, dur: 3000000, last: Date.now() - n })))
    };
    localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s: { text_scale: scale, clock: "24h", scene_order: scenes,
      scenes_off: scenes.filter((x) => x !== scene) }, updated: 1 }));
  }, [music ? SONG : null, scene, SCENES, scale]);
  await page.goto(BASE + (quick ? "&quick=" + quick : ""));
  await page.waitForFunction(([scene, music]) => window.tv && document.documentElement.classList.contains("scene-" + scene) &&
    document.documentElement.classList.contains("spotify-row") === music && document.querySelectorAll("#shelf .ncard").length > 2 &&
    document.querySelector(".grid .app") && document.querySelector("#scenes .scene.on .gclock"), [scene, music], { timeout: 20000 });
  await page.waitForTimeout(1200);   // the opening is over and the date line has found its place
  const r = await page.evaluate(() => {
    const root = document.documentElement, rem = parseFloat(getComputedStyle(root).fontSize);
    const box = (e) => { const b = e.getBoundingClientRect(); return b.width ? { top: b.top / rem, bottom: b.bottom / rem, left: b.left / rem, right: b.right / rem } : null; };
    const np = document.getElementById("np"), card = np.classList.contains("on") ? box(np) : null;
    const cards = [...document.querySelectorAll("#shelf .ncard")].map(box);
    const clockEl = document.querySelector("#scenes .scene.on .gclock:not(.under)"), clock = box(clockEl), digits = document.createRange();
    digits.selectNodeContents(clockEl.querySelector(".fill"));   // a centred clock's own box is as wide as the screen
    clock.left = digits.getBoundingClientRect().left / rem; clock.right = digits.getBoundingClientRect().right / rem;
    return { short: root.classList.contains("short"), clock,
      date: box(document.getElementById("date").firstChild), head: box(document.querySelector("#shelf-section .shelf-head")),
      people: box(document.getElementById("people")), buttons: box(document.getElementById("qbtns")), drop: parseFloat(root.style.getPropertyValue("--date-drop")) || 0, dock: box(document.querySelector(".grid")),
      cards: Math.max(...cards.map((x) => x.bottom), card ? card.bottom : 0), size: innerHeight / rem };
  });
  const at = width + "x" + height + ", text " + scale + ", " + scene + (music ? ", music" : "") + (quick ? ", quick buttons" : "") + ": ";
  const n = " " + JSON.stringify(r, (k, v) => typeof v === "number" ? +v.toFixed(2) : v);
  const over = (a, b) => a && b && a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
  ok(r.short === (r.size < 67.4), at + "html.short only when the screen has fewer rem" + n);
  ok(r.cards <= r.dock.top, at + "the cards end above the dock" + n);
  ok(r.clock.bottom <= r.head.top, at + "the clock ends above the cards" + n);
  ok(r.date.top >= 0 && r.date.bottom <= r.clock.top, at + "the date is on the screen, above the clock" + n);
  ok(!over(r.clock, r.people) && !over(r.date, r.people), at + "the clock and the date are clear of the people" + n);
  if (quick) {
    ok(r.buttons && !over(r.date, r.buttons) && !over(r.clock, r.buttons), at + "the clock and the date are clear of the quick buttons" + n);
    if (music) ok(r.drop === 0, at + "the date stays beside the quick buttons and the clock in its place" + n);
  }
  ok(errors.length === 0, at + "no page errors (" + errors.join(" | ").slice(0, 200) + ")");
  await page.close();
}
const runs = [];
for (const scene of SCENES) for (const music of [false, true]) for (const scale of [1, 1.3]) runs.push([scene, music, scale, 1920, 1080]);
for (const music of [false, true]) runs.push(["night", music, 1.1, 1280, 720], ["fog", music, 1, 2560, 1080], ["night", music, 1, 4096, 2160]);
// ultra-wide and larger text: under 50 rem from top to bottom (html.tiny)
for (const scene of SCENES) for (const music of [false, true]) runs.push([scene, music, 1.3, 2560, 1080, "look,soundscape,screen_off"]);
for (const music of [false, true]) runs.push(["fog", music, 1.1, 3440, 1440, "look,soundscape,screen_off"], ["fog", music, 1.3, 2560, 1080, "look,soundscape,screen_off&lang=he"]);
// quick buttons beside the date line
for (const scene of SCENES) runs.push([scene, true, 1.3, 1920, 1080, "look,soundscape,screen_off"]);
runs.push(["fog", false, 1.3, 1920, 1080, "look,screen_off"], ["fog", true, 1, 1920, 1080, "look,soundscape,screen_off"], ["fog", true, 1, 2560, 1080, "look,soundscape,screen_off"],
  ["fog", true, 1.3, 1920, 1080, "look,soundscape,screen_off&lang=he"]);   // right to left: the people and the buttons change sides
try {
  for (let i = 0; i < runs.length; i += 6) await Promise.all(runs.slice(i, i + 6).map((x) => look(...x)));
} finally {
  await browser.close();
  server.close();
}

console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
