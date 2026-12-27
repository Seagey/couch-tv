// The music pop-up's settings (spotify.pop_up, card_buttons, card_width, card_hold, pop):
//   - app.js reads them: junk falls back, lists keep their order, the TV's own choices win key by key, also inside pop
//   - Home settings shows the rows, and changing one saves only that one
//   - the words are in every language
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_spotify_pop_settings_browser.mjs
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(process.env.COUCHTV_ROOT || path.join(path.dirname(fileURLToPath(import.meta.url)), ".."));
const app = fs.readFileSync(path.join(ROOT, "tv-home/web/app.js"), "utf8");

// 1. what app.js makes of config.json (c) and of the settings saved on the TV (s)
const src = app.slice(app.indexOf("var spRaw = {}"), app.indexOf("applySpotifyAlign();", app.indexOf("var spRaw = {}")));
const read = (c, s, MusicPop) => new Function("CFG", "ST", "HOME", "window", "MusicPop", "var SPOTIFY;" + src + "return SPOTIFY;")({ spotify: c }, { spotify: s }, {}, { MusicPop }, MusicPop);
const five = (o) => ({ pop_up: o.pop_up, card_buttons: o.card_buttons, card_width: o.card_width, card_hold: o.card_hold, pop: o.pop });
const DEF = { pop_up: false, card_buttons: [], card_width: "wide", card_hold: true, pop: {} };
assert.deepEqual(five(read(undefined, undefined)), DEF, "nothing set: the defaults");
assert.deepEqual(five(read({ pop_up: "yes", card_buttons: "next", card_width: "thin", card_hold: 0, pop: "glass" }, { pop: null })), DEF, "junk falls back");
assert.deepEqual(read({ card_buttons: ["next", "expand", "previous", "next", 5] }).card_buttons, ["next", "previous"], "the order stays; unknown and repeated names go");
assert.deepEqual(read({ card_buttons: ["next"] }, { card_buttons: [] }).card_buttons, [], "an empty list saved on the TV stays empty");
const both = read({ pop_up: true, card_width: "slim", card_hold: false, pop: { style: "solid", size: "l", buttons: ["next"] } }, { card_hold: true, pop: { size: "s" } });
assert.deepEqual(five(both), { pop_up: true, card_buttons: [], card_width: "slim", card_hold: true, pop: { style: "solid", size: "s", buttons: ["next"] } }, "the TV's choices win key by key, also in pop");
assert.deepEqual(read({ pop: { style: "solid" } }, { pop: { size: "s" } }, { norm: (raw) => ({ normed: raw }) }).pop, { normed: { style: "solid", size: "s" } }, "MusicPop.norm checks the two together");

// 2. every word of the rows is in every language (es-MX and en-GB fall back to their base)
const ctx = { window: {} };
vm.runInNewContext(fs.readFileSync(path.join(ROOT, "tv-home/web/i18n.js"), "utf8"), ctx);
const { strings: W, langs } = ctx.window.I18N;
const keys = Object.keys(W.en).filter((k) => /^spotify_(pop_|card_width|card_hold)/.test(k));
const CHOICES = { style: ["glass", "solid", "cover", "minimal"], layout: ["wide", "tall", "compact"], size: ["s", "m", "l"],
  position: ["center", "bottom", "left", "right"], animation: ["grow", "fade", "slide"], title_scroll: ["same", "pingpong", "continuous"] };
for (const [k, all] of Object.entries(CHOICES)) for (const v of ["", ...all.map((x) => "_" + x)]) assert.ok(keys.includes("spotify_pop_" + k + v), "spotify_pop_" + k + v);
for (const l of langs) for (const k of keys) {
  const own = (W[l.id] || {})[k] || (l.base && W[l.base][k]);
  assert.ok(own, l.id + " has " + k);
  assert.ok(!/[–—]/.test(own), l.id + " " + k + ": no long dash");
}
console.log("settings read and worded: ok");

// 3. the rows, in a real browser
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".ttf": "font/ttf" };
const server = http.createServer((req, res) => {
  const f = path.join(ROOT, path.normalize(decodeURIComponent(req.url.split("?")[0])).replace(/^(\.\.[/\\])+/, ""));
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html?mock=1&offline=1&people=1";

const browser = await chromium.launch();
try {
  const openPicture = async (page) => {   // the home from the start, then Home settings, Picture and sound
    await page.goto(BASE);
    await page.waitForFunction(() => window.tv && document.getElementById("settings"));
    await page.waitForTimeout(700);
    await page.evaluate(() => { window.tv.settingsKey(); });
    await page.waitForTimeout(250);
    await page.keyboard.press("Enter"); await page.waitForTimeout(400);
    for (let i = 0; i < 12 && (await page.evaluate(() => (document.querySelector("#set-secs .ssec.focus") || {}).textContent || "")).trim() !== "Picture and sound"; i++) { await page.keyboard.press("ArrowDown"); await page.waitForTimeout(80); }
    await page.keyboard.press("ArrowRight"); await page.waitForTimeout(150);
  };
  // conf: config.json's spotify block; access: this TV gives its own music, so the wide card has its row
  const open = async (conf, access) => {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
    page.errors = []; page.on("pageerror", (e) => page.errors.push(String(e)));
    await page.addInitScript(([conf, access]) => {
      let cfg; Object.defineProperty(window, "COUCH_CONFIG", { configurable: true, get: () => cfg, set: (v) => { cfg = Object.assign({}, v, { spotify: conf }); } });
      const none = JSON.stringify({ available: false, state: "stopped" });
      if (access) window.TVOS = { spotifyMusic: () => none, spotifyState: () => none, musicAccess: () => true, spotifyHasPermission: () => true, spotifyControl: () => true, apps: () => "[]" };
    }, [conf, access]);
    await openPicture(page);
    return page;
  };
  const rows = (page) => page.evaluate(() => [...document.querySelectorAll("#set-rows .srow")].map((e) => e.innerText.trim().split(/\s*\n\s*/)));
  const value = async (page, label) => { const r = (await rows(page)).filter((x) => x[0] === label)[0]; return r ? r[r.length - 1] : null; };
  const change = async (page, label) => {
    const on = () => page.evaluate(() => ((document.querySelector("#set-rows .srow.focus") || {}).innerText || "").trim().split(/\s*\n\s*/)[0]);
    const all = (await rows(page)).map((r) => r[0]), to = all.indexOf(label);
    assert.ok(to >= 0, "the row " + label + " in " + all.join(", "));
    for (let i = 0; i < 90 && await on() !== label; i++) await page.keyboard.press(all.indexOf(await on()) < to ? "ArrowDown" : "ArrowUp");
    assert.equal(await on(), label);
    await page.keyboard.press("Enter"); await page.waitForTimeout(120);
  };
  const saved = (page) => page.evaluate(() => JSON.parse(localStorage.getItem("mock:tvhome.settings")).s.spotify);
  const POP = ["Pop-up style", "Pop-up layout", "Pop-up size", "Pop-up position", "Pop-up animation", "Long titles in the pop-up", "Hold OK to pause", "Open by itself for a new song"];

  let page = await open({ pop: { style: "solid", size: "l", dim: 20 } }, true);
  let names = (await rows(page)).map((r) => r[0]);
  assert.ok(names.includes("Wide card in the row") && !names.includes("Card width"), "the wide card is off: no Card width");
  await change(page, "Wide card in the row");
  names = (await rows(page)).map((r) => r[0]);
  assert.equal(names.indexOf("Card width"), names.indexOf("Wide card in the row") + 1, "Card width comes right after the wide card's row");
  assert.equal(await value(page, "Music pop-up"), "Off");
  assert.ok(!POP.some((n) => names.includes(n)), "pop-up off: no more rows about it");
  await change(page, "Card width");
  assert.equal(await value(page, "Card width"), "Slim");
  await change(page, "Music pop-up");
  names = (await rows(page)).map((r) => r[0]);
  assert.deepEqual(names.slice(names.indexOf("Music pop-up") + 1, names.indexOf("Music pop-up") + 1 + POP.length), POP, "pop-up on: its rows, in order");
  assert.deepEqual([await value(page, POP[0]), await value(page, POP[2]), await value(page, POP[6]), await value(page, POP[7])], ["Solid", "Large", "On", "Off"], "the rows start from config.json");
  await change(page, "Pop-up style");
  await change(page, "Long titles in the pop-up");
  await change(page, "Hold OK to pause");
  await change(page, "Open by itself for a new song");
  assert.deepEqual([await value(page, POP[0]), await value(page, POP[5]), await value(page, POP[6]), await value(page, POP[7])], ["Cover colours", "Back and forth", "Off", "On"]);
  assert.deepEqual(await saved(page), { wide_card: true, card_width: "slim", pop_up: true, card_hold: false, pop: { style: "cover", title_scroll: "pingpong", auto_open: true } }, "only what was chosen on the TV is saved");
  for (let i = 0; i < 3; i++) await change(page, "Pop-up animation");
  assert.equal(await value(page, "Pop-up animation"), "Off");
  assert.equal((await saved(page)).pop.animation, "none");
  assert.deepEqual(page.errors, []);

  // after a restart the choices are still there, with the rest from config.json
  await openPicture(page);
  assert.deepEqual([await value(page, POP[0]), await value(page, POP[2]), await value(page, "Card width")], ["Cover colours", "Large", "Slim"], "kept after a restart");
  await page.close();

  // a TV whose card has no row of its own
  page = await open({ pop_up: true, card_hold: false }, false);
  names = (await rows(page)).map((r) => r[0]);
  assert.ok(!names.includes("Card width") && !names.includes("Wide card in the row"), "no wide card's row here: no Card width");
  assert.equal(await value(page, "Music pop-up"), "On", "config.json alone switches it on");
  assert.equal(await value(page, "Hold OK to pause"), "Off");
  assert.equal(await value(page, "Pop-up size"), "Medium", "the defaults show");
  assert.deepEqual(page.errors, []);
  await page.close();
} finally {
  await browser.close();
  server.close();
}
console.log("Spotify pop-up settings tests passed.");
