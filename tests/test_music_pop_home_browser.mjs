// The music pop-up (spotify.pop_up) wired into the home (app.js), in a real browser. What the pop-up itself draws is
// music-pop.js's; here is when it opens and closes, which keys it takes, and what the player is told.
//   - the card shows only spotify.card_buttons and the button that opens the pop-up; alone, the whole card is the target
//   - OK opens it on the press, not on the way up; Back closes it and the remote is on that button again
//   - held, OK plays or pauses and letting go closes it (spotify.card_hold)
//   - it never opens the full screen music screen, and never stays open over anything else
//   - with pop_up off nothing of it is in the page
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_music_pop_home_browser.mjs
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
const play = async (page, s) => { await page.evaluate((s) => { window.spotifyNow = s; window.tv.spotifyUpdate(s); }, s); await page.waitForTimeout(250); };
const look = (page) => page.evaluate(() => {
  const root = document.getElementById("music-pop"), np = document.getElementById("np"), f = document.querySelector("#music-pop .focus");
  return {
    there: !!root, open: !!(root && root.classList.contains("mp-open")), at: f ? f.id : "",
    playing: !!document.querySelector("#mp-play_pause.alt"),
    title: ((root && root.querySelector(".mp-one")) || {}).textContent || "",
    card: [...np.querySelectorAll(".np-ctl .nb")].map((b) => b.dataset.act || b.getAttribute("aria-label")),
    ring: np.classList.contains("focus-card"), one: np.classList.contains("np-one"), btn: !!np.querySelector(".nb.focus"),
    width: np.offsetWidth, full: document.documentElement.classList.contains("ambient-active"),
    controls: window.controls.slice(), home: document.querySelectorAll("#grid .focus").length
  };
});
// the music card: Up from the dock, then left until its last button has the focus
async function toCard(page) {
  if (await page.evaluate(() => !!document.querySelector("#np .nb:last-child.focus"))) return;
  for (const k of ["ArrowUp", "ArrowLeft", "ArrowLeft", "ArrowLeft"]) { await page.keyboard.press(k); await page.waitForTimeout(60); }
  for (let i = 0; i < 4; i++) {
    const at = await page.evaluate(() => { const b = [...document.querySelectorAll("#np .nb")]; return b.length ? b.length - 1 - b.findIndex((x) => x.classList.contains("focus")) : -1; });
    if (at <= 0) break;
    await page.keyboard.press("ArrowRight");
    await page.waitForTimeout(60);
  }
}
const wait = (page, ms) => page.waitForTimeout(ms);
const POP = (more) => ({ spotify: Object.assign({ enabled: true, pop_up: true }, more), ambient_music: true, skin: "night" });

try {
  // 1. the card, opening, moving, pressing, closing
  let page = await open(POP());
  await play(page, SONG);
  let m = await look(page);
  ok(!m.full && !m.open, "a new song opens neither the full screen nor the pop-up");
  ok(m.card.length === 1, "no card_buttons: the card has only the button that opens the pop-up (" + m.card + ")");
  ok(m.one && m.title === "First song", "the pop-up has the song before it is opened (" + m.title + ")");
  await toCard(page);
  m = await look(page);
  ok(m.ring, "the whole card has the focus ring");

  await page.keyboard.down("Enter");
  m = await look(page);
  ok(m.open && m.at === "mp-play_pause", "OK opens it on the press, on Play (" + m.at + ")");
  ok(m.ring, "the ring stays on the card behind it");
  await page.keyboard.up("Enter");
  await wait(page, 700);
  m = await look(page);
  ok(m.open && !m.controls.length, "letting go does nothing more (" + m.controls + ")");

  await page.keyboard.down("Enter");
  m = await look(page);
  ok(m.controls.join() === "play_pause" && !m.playing, "OK in it acts on the press, and shows it at once");
  await wait(page, 800);
  await page.keyboard.up("Enter");
  m = await look(page);
  ok(m.controls.length === 1 && m.open, "held inside it, OK is still one press");
  await page.keyboard.press("ArrowRight");
  ok((await look(page)).at === "mp-next", "right goes to Next");
  await page.keyboard.press("Enter");
  ok((await look(page)).controls.join() === "play_pause,next", "Next is sent");
  await wait(page, 700);   // the card is drawn again behind it
  ok((await look(page)).ring, "drawn again, the card still has the ring");

  await page.keyboard.press("Escape");
  m = await look(page);
  ok(!m.open && m.ring, "Back closes it, the remote is on the card again");
  await page.keyboard.press("ArrowDown");
  await wait(page, 100);
  m = await look(page);
  ok(!m.ring && m.home === 1, "and Down goes to the dock");

  // 2. held: play or pause, closed on the way up
  await toCard(page);
  await page.evaluate(() => { window.controls = []; });
  await page.keyboard.down("Enter");
  await wait(page, 900);
  m = await look(page);
  ok(m.open && m.controls.join() === "play_pause", "held, it plays or pauses (" + m.controls + ")");
  await page.keyboard.up("Enter");
  m = await look(page);
  ok(!m.open && m.ring && m.controls.length === 1, "and letting go closes it");

  // 3. it never stays open over anything
  const again = async () => { await page.keyboard.press("Enter"); ok((await look(page)).open, "open again"); };
  await again();
  await page.evaluate(() => window.tv.home());
  await wait(page, 100);
  ok(!(await look(page)).open, "Home closes it");
  await toCard(page); await again();
  await page.evaluate(() => window.tv.pause());
  ok(!(await look(page)).open, "leaving the home closes it");
  await page.evaluate(() => window.tv.resume());
  await wait(page, 200);
  await toCard(page); await again();
  await page.evaluate(() => document.dispatchEvent(new KeyboardEvent("keydown", { key: "Settings", bubbles: true })));
  await wait(page, 100);
  ok(!(await look(page)).open && await page.evaluate(() => !!document.querySelector(".gear-pop .focus")), "the Settings key closes it and opens its own menu");
  await page.keyboard.press("Escape");
  await wait(page, 200);
  await toCard(page); await again();
  await play(page, STOPPED);
  m = await look(page);
  ok(!m.open && m.home === 1, "the music ends: it closes and the remote is on the home (" + m.home + ")");
  await page.keyboard.press("ArrowRight");
  ok((await look(page)).home === 1, "where the arrows still work");
  ok(page.errors.length === 0, "no page errors (" + page.errors.join(" | ").slice(0, 200) + ")");
  await page.close();

  // 4. card_buttons, card_hold off, slim
  page = await open(POP({ card_buttons: ["play_pause", "next"], card_width: "slim", card_hold: false, wide_card: true, separate_row: false }));
  await play(page, SONG);
  m = await look(page);
  ok(m.card.length === 3 && !m.one, "card_buttons: those two and the pop-up's (" + m.card + ")");
  ok(m.width === 560, "slim is 35rem (" + m.width + ")");
  await toCard(page);
  await page.keyboard.down("Enter");
  await wait(page, 900);
  await page.keyboard.up("Enter");
  m = await look(page);
  ok(m.open && !m.controls.length, "card_hold off: held or not, OK only opens it");
  await page.keyboard.press("Escape");
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("Enter");
  await wait(page, 100);
  m = await look(page);
  ok(!m.open && m.controls.join() === "next", "the card's own buttons still work (" + m.controls + ")");
  // a pointer: a click on the song opens it, a click beside it closes it
  await page.mouse.move(900, 300); await page.mouse.move(880, 310, { steps: 3 });
  const b = await page.locator("#np .np-title, #np .t").first().boundingBox();
  await page.mouse.move(b.x + 20, b.y + 8, { steps: 4 });
  await page.mouse.click(b.x + 20, b.y + 8);
  await wait(page, 300);
  ok((await look(page)).open, "a click on the song opens it");
  await page.mouse.click(960, 540);
  await wait(page, 100);
  ok((await look(page)).open, "a click inside it leaves it open");
  await page.mouse.click(4, 540);
  await wait(page, 100);
  ok(!(await look(page)).open, "a click beside it closes it");
  ok(page.errors.length === 0, "no page errors (" + page.errors.join(" | ").slice(0, 200) + ")");
  await page.close();

  // 5. auto_open: a new playing song opens it from the home, Back returns to where the remote was
  page = await open(POP({ pop: { auto_open: true } }));
  await play(page, SONG);
  m = await look(page);
  ok(m.open && !m.full && m.home === 1, "auto_open: a new song opens it, the ring stays on the dock");
  await page.keyboard.press("Escape");
  await play(page, { ...SONG, position: 30000 });
  m = await look(page);
  ok(!m.open && m.home === 1, "the same song does not open it again");
  await play(page, { ...SONG, title: "Second song", state: "paused" });
  ok(!(await look(page)).open, "a paused new song does not open it");
  await page.keyboard.down("Enter");
  await play(page, { ...SONG, title: "Third song" });
  ok(!(await look(page)).open, "a new song while OK is down does not take the press");
  await page.close();

  // 6. off: nothing of it
  page = await open({ spotify: { enabled: true }, ambient_music: false, skin: "night" });
  await play(page, SONG);
  await wait(page, 2600);
  m = await look(page);
  ok(!m.there && !m.one && m.card.length > 1, "pop_up off: nothing in the page and the card as always (" + m.card + ")");
  ok(page.errors.length === 0, "off: no page errors (" + page.errors.join(" | ").slice(0, 200) + ")");
  await page.close();
} finally {
  await browser.close();
  server.close();
}

console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
