// Up and Down between the dock and the cards above it (home.focus_return), in a real browser:
//   - left out ("nearest"): the closest tile or card, as always, and Back goes to the start
//   - "smart": from every dock tile, Up then Down is back on that tile; sideways first, then the closest;
//     Back goes to the tile you left
//   - "row": always the last place in that row
//   - a dock drawn again in another order, or without the tile, never sends the remote to the wrong app
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_focus_return_browser.mjs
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
const APPS = ["A", "B", "C", "D", "E", "F", "G", "H"].map((n) => ({ label: n, package: "test." + n.toLowerCase() }));

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.addInitScript((d) => {
    window.appsNow = JSON.parse(sessionStorage.getItem("appsNow") || "null") || d.apps;
    window.musicNow = JSON.parse(sessionStorage.getItem("musicNow") || "null") || d.song;
    window.TVOS = {
      spotifyMusic: () => JSON.stringify(window.musicNow), spotifyState: () => JSON.stringify(window.musicNow),
      musicAccess: () => true, spotifyHasPermission: () => true, spotifyControl: () => true,
      apps: () => JSON.stringify(window.appsNow),
      watchNext: () => JSON.stringify(["Dark", "Ozark", "Lupin", "Narcos"].map((t, i) => (
        { pkg: "com.netflix.ninja", title: t, intent: "https://www.netflix.com/watch/" + (i + 1), pos: 600000, dur: 3000000, last: 1700000000000 - i * 1000 })))
    };
  }, { apps: APPS, song: SONG });
  await page.goto(BASE + "&reset=1");

  // open the home with these settings; o.music false: nothing playing
  const open = async (set, o = {}) => {
    await page.evaluate(({ set, song }) => {
      localStorage.clear();
      sessionStorage.setItem("musicNow", JSON.stringify(song));
      localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s: Object.assign({ scene_order: ["fog", "night", "water", "golden", "dawn"],
        scenes_off: ["night", "water", "golden", "dawn"], start_focus: "apps", spotify: { enabled: true, wide_card: true } }, set), updated: 1 }));
    }, { set, song: o.music === false ? { available: false, state: "stopped" } : SONG });
    await page.goto(BASE);
    await page.waitForFunction((np) => window.tv && document.querySelectorAll("#shelf > *").length >= 4 && document.querySelectorAll("#grid .app").length >= 8 &&
      document.getElementById("np").classList.contains("on") === np, o.music !== false, { timeout: 15000 });
    await page.waitForTimeout(800);   // the opening is over
  };
  // what the remote is on: "dock A", "np Next", "show 2", "ambient" or "other" (the card's bar, the people)
  const on = () => page.evaluate(() => {
    if (document.documentElement.classList.contains("ambient-active")) return "ambient";
    const tile = document.querySelector("#grid .focus"), btn = document.querySelector("#np .nb.focus");
    const show = [...document.querySelectorAll("#shelf > *")].findIndex((x) => x.classList.contains("focus"));
    return tile ? "dock " + tile.querySelector(".label").textContent : btn ? "np " + btn.getAttribute("aria-label") : show >= 0 ? "show " + show : "other";
  });
  const press = async (...keys) => { for (const k of keys) { await page.keyboard.press(k); await page.waitForTimeout(50); } return on(); };
  const U = "ArrowUp", D = "ArrowDown", L = "ArrowLeft", R = "ArrowRight", BACK = "Escape", OK = "Enter";
  // Down until the remote is in the dock: the card can have a second row of buttons and a bar on the way
  const down = async () => { let at = await press(D); for (let i = 0; i < 3 && !at.startsWith("dock"); i++) at = await press(D); return at; };
  const tiles = () => page.evaluate(() => [...document.querySelectorAll("#grid > *")].filter((x, i, a) => x.offsetTop === a[0].offsetTop).map((x) => "dock " + x.querySelector(".label").textContent));
  // along the dock to a tile, from anywhere in it
  const to = async (name) => { let at = await on(); for (let i = 0; i < 14 && at !== name; i++) at = await press(R); return at; };
  // the tile that is closest to what has the focus, worked out here
  const closest = () => page.evaluate(() => {
    const mid = (e) => { const b = e.getBoundingClientRect(); return b.left + b.width / 2; };
    const at = mid(document.querySelector("#np .nb.focus, #shelf > .focus"));
    return "dock " + [...document.querySelectorAll("#grid > *")].sort((a, b) => Math.abs(mid(a) - at) - Math.abs(mid(b) - at))[0].querySelector(".label").textContent;
  });
  // new apps on the TV: the dock is drawn again while the remote is on a card
  const apps = async (list) => {
    await page.waitForTimeout(1600);   // a second look at the apps within 1.5 seconds is not taken
    await page.evaluate((l) => { window.appsNow = l; window.tv.resume(); }, list);
    await page.waitForTimeout(500);
  };
  // from every tile in the first row of the apps: Up, what it landed on, and Down again
  const round = async () => {
    const out = [];
    for (const name of await tiles()) {
      if (await to(name) !== name) { ok(false, "the remote reaches " + name); continue; }
      const up = await press(U);
      out.push({ name, up, back: await down() });
    }
    return out;
  };
  const LOOKS = [["wide card", {}, {}], ["split row", { spotify: { enabled: true, wide_card: false } }, {}], ["no music", {}, { music: false }],
    ["one row of buttons", { spotify: { enabled: true, wide_card: true, card_style: "mini", show_shuffle_repeat: false, show_sleep_timer: false, show_jump_app: false, show_audio_output: false } }, {}],
    ["Loop look", { look: "loop" }, {}], ["Classic look", { look: "classic" }, {}]];

  // 1. left out: exactly as before
  await open({});
  let r = await round();
  ok(r.some((x) => x.back !== x.name), "left out: Down goes to the closest tile, not always back (" + JSON.stringify(r) + ")");
  await to("dock H"); await press(U);
  let near = await closest();
  ok(await press(D) === near, "left out: Down from a show is the closest tile, " + near);
  await to("dock H"); await press(U);
  ok(await press(BACK) === "dock A", "left out: Back goes to the start (" + await on() + ")");

  // 2. smart: back on the tile you left, from every tile
  for (const [name, set, o] of LOOKS) {
    await open(Object.assign({ focus_return: "smart" }, set), o);
    r = await round();
    ok(r.length >= 6 && r.every((x) => !x.up.startsWith("dock") && x.back === x.name), "smart, " + name + ": every tile comes back (" + JSON.stringify(r.filter((x) => x.up.startsWith("dock") || x.back !== x.name)) + ")");
    if (name === "split row") {   // the card is beside the shows: down from its button and up is that button again
      await press(U); let btn = await press(L);
      for (let i = 0; i < 6 && !btn.startsWith("np"); i++) btn = await press(L);
      let at = btn;
      while (!at.startsWith("dock")) { if (at.startsWith("np")) btn = at; at = await press(D); }
      ok(await press(U) === btn, "smart, split row: Up goes back to the card's button " + btn + " (" + await on() + ")");
    }
  }
  await open({ focus_return: "smart" });
  const wide = await round();
  ok(wide.some((x) => x.up.startsWith("np")) && wide.some((x) => x.up.startsWith("show")), "smart: the dock reaches the card and the shows");
  await to("dock H"); await press(U, R);
  near = await closest();
  ok(near !== "dock H" && await press(D) === near, "smart: sideways first, then Down is the closest tile (" + near + ", " + await on() + ")");
  ok((await press(U)).startsWith("show"), "smart: Up again from there goes back to that show");
  await press(D);
  // the other way round: down from a show, up again
  await to("dock H"); await press(U, R); const show = await on();
  await press(D); ok(await press(U) === show, "smart: Down and Up again is back on the same show (" + show + ")");
  // Back
  for (const [name, keys] of [["dock B", [U]], ["dock H", [U]], ["dock C", [U, R]], ["dock H", [U, R]]]) {
    if (!(await on()).startsWith("dock")) await down();
    await to(name); const up = await press(...keys);
    ok(!up.startsWith("dock") && await press(BACK) === name, "smart: Back from " + up + " goes to the tile you left, " + name + " (" + await on() + ")");
  }
  await to("dock F"); await press(U);
  await page.evaluate(() => window.tv.home()); await page.waitForTimeout(150);
  ok(await on() === "dock A", "smart: the Home button still goes to the start (" + await on() + ")");

  // 3. a dock drawn again while the remote is on a card: the same app wherever it is now, else the closest
  await open({ focus_return: "smart" });
  await to("dock F"); await press(U);
  await apps(APPS.filter((a) => a.label !== "A" && a.label !== "B"));
  ok(await down() === "dock F", "smart: the dock got shorter, Down still finds F (" + await on() + ")");
  await to("dock H"); await press(U);
  await apps(APPS.filter((a) => a.label !== "H"));
  near = await closest();
  ok(await press(D) === near, "smart: the tile is gone, Down is the closest one (" + near + ", " + await on() + ")");
  await to("dock G"); await press(U);
  await apps(APPS.filter((a) => a.label !== "G"));
  ok(await press(BACK) === "dock A", "smart: the tile is gone, Back goes to the start (" + await on() + ")");

  // 4. the full screen music view, opened from the card, and back
  await open({ focus_return: "smart", ambient_music: true });
  await to("dock B"); let at = await press(U);
  for (let i = 0; i < 3 && !/full|expand/i.test(at); i++) at = await press(i ? L : D);
  for (let i = 0; i < 8 && !/full|expand/i.test(at); i++) at = await press(R);
  await press(OK);
  ok(await on() === "ambient", "the full screen music view opens from the card (" + at + ")");
  ok(await press(BACK) === "dock B", "smart: closing it leaves the remote on the tile you came from (" + await on() + ")");
  ok((await press(U)).startsWith("np"), "smart: and Up goes to the card again");
  ok(await down() === "dock B", "smart: and Down is back on that tile (" + await on() + ")");

  // 5. row: always the last place in that row
  await open({ focus_return: "row" });
  await to("dock H"); await press(U, R); const last = await on();
  ok(await press(D) === "dock H", "row: Down goes to the last tile, sideways or not (" + await on() + ")");
  await to("dock B");
  ok(await press(U) === last, "row: Up goes to the last show, from any tile (" + last + ", " + await on() + ")");
  ok(await press(BACK) === "dock B", "row: Back goes to the tile you left (" + await on() + ")");

  // 6. nothing extra to measure: the same layout reads as before on every press, along the dock and across
  const reads = async (mode) => {
    await open({ focus_return: mode });
    await to("dock H");
    return page.evaluate(async () => {
      let n = 0;
      const real = Element.prototype.getBoundingClientRect;
      Element.prototype.getBoundingClientRect = function () { n++; return real.call(this); };
      const out = [];
      for (const k of ["ArrowRight", "ArrowLeft", "ArrowUp", "ArrowRight", "ArrowLeft", "ArrowDown", "ArrowUp"]) {
        n = 0;
        document.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })); out.push(n);
        document.dispatchEvent(new KeyboardEvent("keyup", { key: k, bubbles: true, cancelable: true }));
      }
      Element.prototype.getBoundingClientRect = real;
      return out;
    });
  };
  const before = await reads("nearest"), smart = await reads("smart");
  ok(before.length === 7 && smart.every((n, i) => n <= before[i]), "smart measures nothing more than before (" + before + " and " + smart + ")");

  // 7. Home settings, Remote and buttons: the row, its three choices, saved on this TV, in every language
  await open({});
  await to("dock Settings"); await press(OK, OK);
  const words = () => page.evaluate(() => (document.querySelector("#settings .focus") || {}).textContent || "");
  for (let i = 0; i < 8 && !(await words()).includes("Remote and buttons"); i++) await press(D);
  await press(R);
  for (let i = 0; i < 30 && !(await words()).includes("Up and Down"); i++) await press(D);
  const seen = [await words()];
  for (let i = 0; i < 2; i++) { await press(OK); seen.push(await words()); }
  ok(seen[0].includes("Nearest") && seen[1].includes("Smart return") && seen[2].includes("Each row remembers"), "Home settings has the row (" + seen.join(" / ") + ")");
  ok(await page.evaluate(() => JSON.parse(localStorage.getItem("mock:tvhome.settings")).s.focus_return) === "row", "and saves the choice");
  const missing = await page.evaluate(() => window.I18N.langs.filter((l) => ["", "_sub", "_nearest", "_smart", "_row"].some((k) => {
    const own = (window.I18N.strings[l.id] || {})["focus_return" + k];
    return !own && !(l.base && window.I18N.strings[l.base]["focus_return" + k]);
  })).map((l) => l.id));
  ok(missing.length === 0, "the words are in every language (" + missing + ")");
  ok(errors.length === 0, "no page errors (" + errors.join(" | ").slice(0, 200) + ")");
  await page.close();
} finally {
  await browser.close();
  server.close();
}

console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
