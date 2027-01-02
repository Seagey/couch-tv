// The music pop-up (music-pop.js, music-pop.css) on its own in a real browser: the settings it accepts, that it fits
// the screen in every look, that opening it costs a class and nothing else, and what the remote does in it.
// COUCHTV_PLAYWRIGHT=<folder with Playwright> node tests/test_music_pop_browser.mjs
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(process.env.COUCHTV_ROOT || path.join(path.dirname(fileURLToPath(import.meta.url)), ".."));
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }

const APP = fs.readFileSync(path.join(ROOT, "tv-home/web/app.js"), "utf8");
const ICONS = /var ICONS = (\{[\s\S]*?\n  \});/.exec(APP)[1], TINT = /function extractArtworkTint[\s\S]*?\n  \}\n/.exec(APP)[0];
// The real style sheet and words, a photo, and a host that writes down what it is asked. Everything the page could use
// to read the layout is counted, and so is every timer that is running.
const PAGE = `<!doctype html><html class="theme-night"><head><meta charset="utf-8"><link rel="stylesheet" href="/tv-home/web/app.css">
<link rel="stylesheet" href="/tv-home/web/music-pop.css"><script>
window.reads = []; window.timers = new Set();
(function () {
  var count = function (o, k) {
    var d = Object.getOwnPropertyDescriptor(o, k);
    if (d && d.get) Object.defineProperty(o, k, { configurable: true, set: d.set, get: function () { reads.push(k); return d.get.call(this); } });
    else if (d) o[k] = function () { reads.push(k); return d.value.apply(this, arguments); };
  };
  ["offsetWidth", "offsetHeight", "offsetLeft", "offsetTop", "offsetParent", "innerText"].forEach(function (k) { count(HTMLElement.prototype, k); });
  ["clientWidth", "clientHeight", "scrollWidth", "scrollHeight", "scrollLeft", "scrollTop", "getBoundingClientRect", "getClientRects"].forEach(function (k) { count(Element.prototype, k); });
  ["innerWidth", "innerHeight", "getComputedStyle"].forEach(function (k) { count(window, k); });
  var si = setInterval, ci = clearInterval, st = setTimeout, ct = clearTimeout;
  setInterval = function (f, ms) { var id = si(f, ms); timers.add(id); return id; };
  setTimeout = function (f, ms) { var id = st(function () { timers.delete(id); f(); }, ms); timers.add(id); return id; };
  clearInterval = function (id) { timers.delete(id); ci(id); };
  clearTimeout = function (id) { timers.delete(id); ct(id); };
  window.rest = function (ms) { return new Promise(function (r) { st(r, ms); }); };
})();
</script></head><body><div id="photo" style="position:fixed;inset:0;background:#456"></div>
<script src="/tv-home/web/i18n.js"></script><script src="/tv-home/web/music-pop.js"></script><script>
var ICONS = ${ICONS};
var asked = [], pos = 72000, photo = null, lighter = false;
var LONG = "(They Long To Be) Close To You and a title far too long for the pop-up, Remastered 2009";
var cover = function (a, b) { var c = document.createElement("canvas"); c.width = c.height = 64; var x = c.getContext("2d"); x.fillStyle = a; x.fillRect(0, 0, 64, 64); x.fillStyle = b; x.fillRect(16, 16, 32, 32); return c.toDataURL(); };
var ART = cover("#17324d", "#e08b5a");
var song = function (o) { return Object.assign({ isSpotify: true, title: "Short song", artist: "Example artist", album: "", duration: 267000, state: "playing", position: 72000, speed: 1, actions: 0,
  art: ART, up_next_title: "The next one", up_next_artist: "Somebody", shuffle: "off", repeat: "off", can_shuffle: true, can_repeat: true, app: { name: "Spotify" } }, o); };
var start = function (pop, s, mode) { MusicPop.setup(pop || {}, mode || "dots"); if (s !== null) MusicPop.song(song(s)); };
var RECT = { left: 640, top: 730, width: 46, height: 46 };
var q = function (s) { return document.querySelector("#music-pop " + s); };
var foc = function () { var e = document.querySelectorAll("#music-pop .focus"); return e.length === 1 ? e[0].id.replace("mp-", "") : e.length + " focused"; };
var words = function () { return q(".mp-one").textContent + "|" + (q(".mp-artist") ? q(".mp-artist").textContent : ""); };
var scale = function () { return +/scaleX\\((.*)\\)/.exec(q(".mp-fill").style.transform)[1]; };
var moving = function () { return document.getAnimations().map(function (a) { return a.transitionProperty || Object.keys(a.effect.getKeyframes()[0]).filter(function (k) { return !/^(offset|easing|composite|computedOffset)$/.test(k); }).join(); }); };
// the work that waits for a quiet moment (the glass, the colours, the title's length) is done
var quiet = async function () { for (var i = 0; i < 2; i++) await new Promise(function (r) { requestIdleCallback(r, { timeout: 450 }); }); await rest(60); };
var npTintCache = {};
${TINT}
MusicPop.init({ tint: extractArtworkTint, icons: ICONS, t: I18N.t, control: function (a, v) { asked.push(v == null ? a : a + " " + v); }, position: function () { return pos; }, photo: function () { return photo; }, lighter: function () { return lighter; } });
</script></body></html>`;
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".jpg": "image/jpeg", ".woff2": "font/woff2" };
const server = http.createServer((req, res) => {
  const p = path.normalize(decodeURIComponent(req.url.split("?")[0])).replace(/^(\.\.[/\\])+/, "");
  if (p.length < 2) { res.writeHead(200, { "content-type": "text/html" }); res.end(PAGE); return; }
  const f = path.join(ROOT, p);
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const BASE = "http://127.0.0.1:" + server.address().port + "/";

let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + m); } };
const same = (a, b, m) => ok(JSON.stringify(a) === JSON.stringify(b), m + " (" + JSON.stringify(a) + ")");

const browser = await chromium.launch();
const errors = [];
const open = async (opts) => {
  const page = await browser.newPage(Object.assign({ viewport: { width: 1920, height: 1080 } }, opts));
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(BASE);
  await page.evaluate(() => document.fonts.ready);
  return page;
};
try {
  let page = await open();

  // ---- the settings ----
  let r = await page.evaluate(() => {
    const d = MusicPop.norm(), junk = MusicPop.norm({ style: "neon", layout: 3, size: null, position: "toString", dim: "a", border: "yes", border_width: NaN, radius: Infinity, border_color: "#fff", animation: [], speed: 160,
      cover: 0, title_scroll: "dots", buttons: "next", small_buttons: [{}, 7, "next"], auto_open: 1, more: 1 });
    return { d, junk, bad: [null, 7, "x", [], undefined].map((x) => JSON.stringify(MusicPop.norm(x)) === JSON.stringify(d)),
      kept: MusicPop.norm({ style: "cover", dim: 120, radius: -4, border_width: 3.4, buttons: ["next", "rewind", "next", "x"], small_buttons: [], border: false, auto_open: true }), inPage: !!document.getElementById("music-pop") };
  });
  same(r.d, { style: "glass", layout: "wide", size: "m", position: "center", border_color: "soft", animation: "grow", speed: "fast", title_scroll: "same", dim: 55, border_width: 2, radius: 36,
    border: true, cover: true, app: true, artist: true, progress: true, up_next: true, auto_open: false, buttons: ["previous", "play_pause", "next"], small_buttons: ["shuffle", "repeat", "open_app"] }, "the defaults");
  same(r.junk, r.d, "junk values fall back to the defaults");
  ok(r.bad.every(Boolean), "anything that is not an object gives the defaults");
  same([r.kept.style, r.kept.dim, r.kept.radius, r.kept.border_width, r.kept.buttons, r.kept.small_buttons, r.kept.border, r.kept.auto_open], ["cover", 85, 0, 3, ["next", "rewind"], [], false, true], "good values are kept, numbers held to their range, an empty list means no buttons");
  ok(!r.inPage, "nothing in the page before setup()");

  // ---- it fits, in every look ----
  for (const [width, height, rem] of [[1920, 1080, 0], [1280, 720, 0], [1920, 1080, 22], [960, 540, 0]]) {
    await page.setViewportSize({ width, height });
    const bad = await page.evaluate(([W, H, rem]) => {
      // a bigger rem is a bigger --text-scale, as app.js sets it (music-pop.js works rem out from it, #636)
      const root = document.documentElement;
      root.style.fontSize = rem ? rem + "px" : "";
      if (rem) root.style.setProperty("--text-scale", String(rem / (W / 120))); else root.style.removeProperty("--text-scale");
      const out = [];
      MusicPop.setup({}); MusicPop.song(song({ title: LONG }));
      const all = { buttons: ["previous", "rewind", "play_pause", "fast_forward", "next"], small_buttons: ["shuffle", "repeat", "music_sleep", "audio_output", "open_app"] };
      for (const style of ["glass", "solid", "cover", "minimal"]) for (const layout of ["wide", "tall", "compact"]) for (const size of ["s", "m", "l"]) for (const position of ["center", "bottom", "left", "right"]) for (const more of [{}, all]) {
        MusicPop.setup(Object.assign({ style, layout, size, position, animation: "none", radius: 70, border_width: 8 }, more));
        const b = q(".mp-pop").getBoundingClientRect();
        const inside = [...q(".mp-in").querySelectorAll(".mp-art,.mp-txt,.mp-prog,.mp-b,.mp-next,.mp-dur")].every((e) => { const c = e.getBoundingClientRect(); return !c.width || c.left >= b.left - 1 && c.right <= b.right + 1 && c.top >= b.top - 1 && c.bottom <= b.bottom + 1; });
        const side = position === "left" ? b.left < W - b.right || b.width > W * 0.9 : position === "right" ? b.left > W - b.right || b.width > W * 0.9 : Math.abs(b.left - (W - b.right)) < 2;
        if (b.left < 0 || b.top < 0 || b.right > W || b.bottom > H || b.width < W * 0.2 || !inside || !side) out.push([style, layout, size, position, Math.round(b.left), Math.round(b.top), Math.round(b.width), Math.round(b.height), inside, side].join(" "));
      }
      return out;
    }, [width, height, rem]);
    ok(bad.length === 0, "every style, layout, size and position fits " + width + "x" + height + (rem ? " with 1rem = " + rem + " px" : "") + ": " + bad.slice(0, 3).join(" / "));
  }
  await page.evaluate(() => { document.documentElement.style.fontSize = ""; document.documentElement.style.removeProperty("--text-scale"); });
  await page.setViewportSize({ width: 1920, height: 1080 });

  // ---- opening costs a class ----
  for (const animation of ["grow", "fade", "slide", "none"]) for (const warm of [true, false]) {
    const name = animation + (warm ? ", warm: " : ", cold: ");
    r = await page.evaluate(async ([animation, warm]) => {
      lighter = false; pos = 72000;
      start({ animation }, { title: LONG }, "pingpong");
      MusicPop.warm(warm);
      await quiet();
      const layers = getComputedStyle(q(".mp-pop")).willChange, out = { cold: layers };
      const seen = [], mo = new MutationObserver((l) => l.forEach((m) => seen.push(m.type + ":" + (m.attributeName || "") + ":" + m.target.nodeName)));
      mo.observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true });
      reads.length = 0;
      MusicPop.open(RECT);
      out.isOpen = MusicPop.isOpen();
      out.moved = [MusicPop.move(1, 0), MusicPop.move(0, 1), MusicPop.move(0, -1)];
      MusicPop.close(); MusicPop.open(RECT);
      out.reads = reads.slice();
      out.seen = [...new Set((mo.takeRecords().forEach((m) => seen.push(m.type + ":" + (m.attributeName || ""))), seen))];
      mo.disconnect();
      await new Promise(requestAnimationFrame);
      out.moving = [...new Set(moving())];
      out.whole = document.getAnimations().filter((a) => !a.effect.target.closest(".mp-b")).length;   // but for the button growing as it gets the focus
      await rest(320);
      out.box = q(".mp-pop").getBoundingClientRect().toJSON(); out.see = getComputedStyle(q(".mp-pop")).opacity; out.dim = getComputedStyle(q(".mp-dim")).opacity;
      out.dimBox = q(".mp-dim").getBoundingClientRect().toJSON(); out.origin = q(".mp-pop").style.transformOrigin;
      MusicPop.close();
      await new Promise(requestAnimationFrame);
      out.leaving = [...new Set(moving())];
      await rest(450);
      out.after = moving(); out.timers = timers.size; out.hidden = getComputedStyle(q(".mp-dim")).visibility; out.layer = getComputedStyle(q(".mp-pop")).willChange;
      out.gone = +getComputedStyle(q(".mp-pop")).opacity; out.aria = document.getElementById("music-pop").getAttribute("aria-hidden");
      MusicPop.warm(false);
      await rest(20);
      out.off = [getComputedStyle(q(".mp-pop")).willChange, getComputedStyle(q(".mp-pop")).visibility, timers.size, moving().length];
      return out;
    }, [animation, warm]);
    ok(r.isOpen, name + "open");
    same(r.reads, [], name + "open(), close() and move() read no layout");
    ok(r.seen.every((s) => /^attributes:(class|style|aria-hidden|aria-activedescendant)/.test(s)), name + "they put nothing in the page (" + r.seen.join(" ") + ")");
    ok(r.moving.concat(r.leaving).every((p) => p === "transform" || p === "opacity"), name + "only transform and opacity move (" + r.moving + " / " + r.leaving + ")");
    ok(animation === "none" ? r.whole === 0 : r.moving.includes("opacity") && (animation === "fade" || r.moving.includes("transform")), name + "it does move (" + r.moving + ")");
    ok(+r.see === 1 && Math.abs(+r.dim - 0.55) < 0.01 && r.dimBox.width === 1920 && r.dimBox.height === 1080, name + "open and still: seen, and the whole home dimmed");
    ok(animation !== "grow" || r.origin === Math.round(663 - r.box.left) + "px " + Math.round(753 - r.box.top) + "px", name + "it grows out of the button (" + r.origin + ")");
    ok(r.after.length === 0 && r.timers === 0, name + "closed: no animation and no timer (" + r.after + ", " + r.timers + ")");
    ok(r.hidden === "hidden" && r.gone < 0.002 && r.aria === "true", name + "closed: nothing to see");
    ok(warm ? r.layer !== "auto" && r.cold !== "auto" : r.layer === "auto" && r.cold === "auto", name + "a layer only while the focus is on the card (" + r.layer + ")");
    same(r.off, ["auto", "hidden", 0, 0], name + "let go: no layer, no timer, no animation");
  }

  // ---- interrupted half way ----
  r = await page.evaluate(async () => {
    start({ speed: "relaxed" }); await rest(100);
    const at = () => new DOMMatrix(getComputedStyle(q(".mp-pop")).transform).a;
    const out = [], all = [];
    MusicPop.open(RECT); await rest(120); const a = at();
    MusicPop.close(); const b = at(); await rest(60); const c = at();
    MusicPop.open({ left: 0, top: 0, width: 10, height: 10 }); const d = at(); const o = q(".mp-pop").style.transformOrigin; await rest(400);
    out.push(Math.abs(a - b) < 0.05, c < b, Math.abs(c - d) < 0.05, at() === 1, getComputedStyle(q(".mp-pop")).opacity === "1", o === q(".mp-pop").style.transformOrigin && o !== "");
    for (let i = 0; i < 9; i++) { MusicPop.open(RECT); await rest(15); MusicPop.close(); await rest(10); }
    all.push(MusicPop.isOpen()); MusicPop.open(RECT); await rest(500); all.push(MusicPop.isOpen(), getComputedStyle(q(".mp-pop")).opacity);
    MusicPop.close(); await rest(500); all.push(getComputedStyle(q(".mp-pop")).visibility, timers.size);
    return { out, all };
  });
  ok(r.out.every(Boolean), "closed half way and opened again: it turns round where it is, with no jump (" + r.out + ")");
  same(r.all, [false, true, "1", "hidden", 0], "OK and Back over and over never leaves it stuck");

  // ---- song() ----
  r = await page.evaluate(async () => {
    start({ small_buttons: ["shuffle", "repeat", "music_sleep", "audio_output", "open_app"] }); await rest(300);
    const seen = [], mo = new MutationObserver((l) => l.forEach((m) => seen.push(m.type + ":" + m.target.className)));
    mo.observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true });
    const go = async (f) => { seen.length = 0; reads.length = 0; f(); await rest(60); return seen.length + reads.length; };
    const out = {};
    out.same = await go(() => { for (let i = 0; i < 50; i++) MusicPop.song(song()); });
    out.later = await go(() => { pos = 90000; MusicPop.song(song({ position: 90000 })); pos = 72000; });
    out.next = await go(() => MusicPop.song(song({ title: "Another" })));
    out.reads = reads.slice();
    MusicPop.open(RECT); await rest(300);
    MusicPop.song(song({ title: "Another", state: "paused" })); await rest(50);
    out.open = await go(() => { for (let i = 0; i < 50; i++) MusicPop.song(song({ title: "Another", state: "paused" })); });
    out.paused = timers.size;
    MusicPop.close(); await rest(400);
    mo.disconnect();
    const t = performance.now(); for (let i = 0; i < 2000; i++) MusicPop.song(song({ title: "Another", state: "paused" })); out.us = (performance.now() - t) / 2;
    return out;
  });
  same([r.same, r.later], [0, 0], "closed: the same song, or only a later place in it, writes and reads nothing");
  ok(r.next === 1 && r.reads.length === 0, "a new title is one write and measures nothing (" + r.next + ")");
  ok(r.open === 0, "open and paused: the same song writes nothing (" + r.open + ")");
  ok(r.paused === 0, "open and paused: no timer (" + r.paused + ")");
  ok(r.us < 200, "song() with nothing new: " + r.us.toFixed(1) + " microseconds");
  console.log("song() with nothing new: " + r.us.toFixed(1) + " microseconds");

  // ---- the cover ----
  r = await page.evaluate(async () => {
    let loads = 0; const src = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, "src");
    Object.defineProperty(HTMLImageElement.prototype, "src", { configurable: true, get: src.get, set(v) { loads++; src.set.call(this, v); } });
    start({ style: "cover", border_color: "cover" }); MusicPop.warm(true); await quiet();
    const first = loads, c1 = getComputedStyle(document.getElementById("music-pop")).getPropertyValue("--mp-c1"), bc = getComputedStyle(document.getElementById("music-pop")).getPropertyValue("--mp-bc");
    MusicPop.song(song({ title: "B" })); MusicPop.song(song({ title: "C" })); await quiet();
    const again = loads, has = q(".mp-art").classList.contains("has");
    MusicPop.song(song({ art: cover("#ffffc0", "#ffff60") })); await quiet();
    const bright = getComputedStyle(document.getElementById("music-pop")).getPropertyValue("--mp-c1");
    MusicPop.song(song({ art: null })); await rest(300);
    const none = [q(".mp-art").classList.contains("has"), getComputedStyle(q(".mp-art svg")).visibility, q(".mp-art img").hasAttribute("src")];
    MusicPop.song(song({ art: "/nothing-here.jpg" })); await rest(300);
    const broken = q(".mp-art").classList.contains("has");
    Object.defineProperty(HTMLImageElement.prototype, "src", src); MusicPop.warm(false);
    return { first, again, c1, bc, has, none, broken, bright };
  });
  ok(r.first === r.again && r.first <= 2, "the same cover is loaded once, and its colours worked out once (" + r.first + ", " + r.again + ")");
  same([r.c1.trim(), r.bc.trim()], ["rgb(139,86,56)", "rgb(255,209,160)"], "the cover's colours");
  ok(r.bright.match(/\d+/g).map(Number).reduce((a, v, i) => a + v * [0.2126, 0.7152, 0.0722][i], 0) < 100, "a bright cover is darkened under the white words (" + r.bright + ")");
  ok(r.has && !r.broken, "a cover that does not load is a note");
  same(r.none, [false, "visible", false], "no cover: a note in its place");

  r = await page.evaluate(async () => {   // cover A, B and A again, while A is still loading and before B is looked at
    const src = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, "src"), c1 = () => document.getElementById("music-pop").style.getPropertyValue("--mp-c1"), wait = window.requestIdleCallback;
    const B = cover("#003300", "#22cc22");
    start({ style: "cover" }, { art: B }); await quiet(); const b = c1();
    Object.defineProperty(HTMLImageElement.prototype, "src", { configurable: true, get: src.get, set(v) { rest(100).then(() => src.set.call(this, v)); } });
    MusicPop.song(song()); await new Promise((f) => wait(f, { timeout: 450 })); await rest(20);
    window.requestIdleCallback = (f) => setTimeout(f, 300);
    MusicPop.song(song({ art: B })); await rest(160); MusicPop.song(song()); await rest(700);
    window.requestIdleCallback = wait; Object.defineProperty(HTMLImageElement.prototype, "src", src);
    return [b, c1()];
  });
  ok(r[0] !== r[1] && r[1] === "rgb(139,86,56)", "cover A, B, A: the colours of A (" + r + ")");

  // ---- the glass ----
  r = await page.evaluate(async () => {
    const g = () => document.getElementById("music-pop").classList.contains("mp-photo"), out = [], c = () => q(".mp-glass");
    photo = null; start({}); await quiet(); out.push(g());
    photo = "/tv-home/web/backgrounds/albury-storm.jpg"; MusicPop.photoChanged(); await quiet(); await rest(300); out.push(g(), c().naturalWidth, c().naturalHeight, c().style.width, getComputedStyle(c()).display);
    const img = new Image(); img.src = "/tv-home/web/backgrounds/grose-valley.jpg"; photo = img; MusicPop.photoChanged(); await quiet(); await rest(400); await quiet(); out.push(g());
    let draws = 0; const d = CanvasRenderingContext2D.prototype.drawImage; CanvasRenderingContext2D.prototype.drawImage = function () { draws++; return d.apply(this, arguments); };
    MusicPop.photoChanged(); await quiet(); out.push(draws);
    MusicPop.open(RECT); await rest(260); photo = "/tv-home/web/backgrounds/albury-storm.jpg"; MusicPop.photoChanged(); await rest(300); out.push(draws);
    MusicPop.close(); await rest(300); await quiet(); await rest(300); out.push(draws > 0);
    CanvasRenderingContext2D.prototype.drawImage = function () { throw new Error("no canvas"); }; photo = img; MusicPop.photoChanged(); await quiet(); out.push(g(), getComputedStyle(q(".mp-shade")).backgroundColor);
    CanvasRenderingContext2D.prototype.drawImage = d; photo = "/nothing.jpg"; MusicPop.photoChanged(); await quiet(); await rest(200); out.push(g());
    photo = img; MusicPop.photoChanged(); await quiet(); photo = location.origin.replace("127.0.0.1", "localhost") + "/tv-home/web/backgrounds/albury-storm.jpg"; out.push(g()); MusicPop.photoChanged(); await quiet(); await rest(400); out.push(g());
    photo = img; MusicPop.photoChanged(); await quiet(); document.documentElement.classList.add("lighter"); out.push(getComputedStyle(c()).display); document.documentElement.classList.remove("lighter");
    photo = null; return out;
  });
  same(r, [false, true, 48, 27, "1920px", "block", true, 0, 0, true, false, "rgba(34, 31, 46, 0.96)", false, true, false, "none"], "the glass: drawn once per photo and never while open; a plain tint without a photo, without a canvas, for a photo from another site and in Lighter home");

  // ---- the remote ----
  r = await page.evaluate(async () => {
    const out = {}; asked.length = 0; pos = 72000;
    start({ buttons: ["previous", "rewind", "play_pause", "fast_forward", "next"] }, { actions: 0 });
    out.closed = [MusicPop.move(1, 0), (MusicPop.press(), asked.length)];
    MusicPop.open(RECT);
    const go = (x, y) => { MusicPop.move(x, y); return foc(); };
    out.walk = [foc(), go(1, 0), go(1, 0), go(1, 0), go(-1, 0), go(0, 1), go(1, 0), go(1, 0), go(1, 0), go(0, 1), go(0, -1), go(0, -1), go(0, -1)];
    out.aria = q(".mp-pop").getAttribute("aria-activedescendant");
    MusicPop.move(1, 0); MusicPop.move(1, 0); MusicPop.move(-1, 0); MusicPop.move(1, 0);
    out.scrub = [q(".mp-now").textContent, asked.slice(), q(".mp-prog").getAttribute("aria-valuetext")];
    await rest(700); out.seek = asked.slice(); out.held = q(".mp-now").textContent;
    MusicPop.move(-1, 0); MusicPop.press(); out.ok = asked.slice(1);
    MusicPop.move(1, 0); MusicPop.move(0, 1); out.leave = [asked.length, foc()];
    MusicPop.press(); out.press = asked[asked.length - 1];
    MusicPop.close(); await rest(400);
    MusicPop.open(RECT); out.again = foc(); MusicPop.move(0, -1); MusicPop.move(1, 0); const n = asked.length; MusicPop.song(song({ title: "Another" })); await rest(700); out.changed = asked.length - n; MusicPop.close(); await rest(300);
    return out;
  });
  same(r.closed, [false, 0], "closed: arrows and OK do nothing");
  same(r.walk, ["play_pause", "fast_forward", "next", "next", "fast_forward", "shuffle", "repeat", "open_app", "open_app", "open_app", "play_pause", "progress", "progress"], "the focus goes where the arrows say and stops at the ends");
  ok(r.aria === "mp-progress", "a screen reader is told where it is");
  same(r.scrub, ["1:32", [], "1:32"], "left and right on the progress move it at once, 10 seconds each, and ask nothing yet");
  ok(r.seek.length === 1 && /^seek 92\d\d\d$/.test(r.seek[0]) && /^1:3[23]$/.test(r.held), "once the arrows rest: one seek, and it stays there (" + r.seek + ", " + r.held + ")");
  ok(r.ok.length === 1 && /^seek 8\d{4}$/.test(r.ok[0]), "OK sends it right away (" + r.ok + ")");
  same(r.leave, [3, "play_pause"], "leaving the progress sends it too");
  same([r.press, r.again], ["play_pause", "play_pause"], "OK presses the button; opened again it starts at play");

  ok(r.changed === 0, "a new song while the arrows still move: no seek into it");
  // a remote with a pointer
  await page.evaluate(async () => { asked.length = 0; start({}); MusicPop.open(RECT); await rest(260); });
  const at = async (s, x) => { const b = await page.evaluate((s) => q(s).getBoundingClientRect().toJSON(), s); await page.mouse.click(b.left + b.width * x, b.top + b.height / 2); };
  await at("#mp-next", 0.5); await at(".mp-bar", 0.5); await page.mouse.click(20, 20);
  r = await page.evaluate(async () => { const out = asked.slice(); MusicPop.close(); await rest(300); return out; });
  ok(r.length === 2 && r[0] === "next" && /^seek 13[34]\d{3}$/.test(r[1]), "a click presses a button and goes to a place in the song (" + r + ")");

  // ---- what the player cannot do ----
  r = await page.evaluate(async () => {
    const see = () => [...document.querySelectorAll("#music-pop .mp-b")].filter((e) => e.offsetWidth && !e.classList.contains("hid")).map((e) => e.dataset.act).join(" ");
    const ALL = { buttons: ["previous", "rewind", "play_pause", "fast_forward", "next"], small_buttons: ["shuffle", "repeat", "music_sleep", "audio_output", "open_app"] }, out = [];
    start(ALL, { actions: 512 | 32, can_shuffle: false }); out.push(see());
    MusicPop.open(RECT); MusicPop.move(0, -1); out.push(foc()); MusicPop.close(); await rest(250);
    start(ALL, { isSpotify: false, source: "bridge", duration: 200, actions: 0 }); out.push(see(), q(".mp-dur").textContent);
    start({ buttons: [], small_buttons: [], progress: false }); MusicPop.open(RECT); out.push(foc(), MusicPop.move(1, 0), (MusicPop.press(), MusicPop.isOpen())); MusicPop.close(); await rest(250);
    start({ buttons: [] }); MusicPop.open(RECT); out.push(foc()); MusicPop.close(); await rest(250);
    start({}, { duration: 0, up_next_title: null, artist: "" }); const low = q(".mp-pop").offsetHeight; out.push([".mp-prog", ".mp-next", ".mp-artist"].map((s) => q(s).offsetHeight).join());
    MusicPop.song(song()); const high = q(".mp-pop").offsetHeight; out.push(high > low);
    MusicPop.open(RECT); await rest(260); MusicPop.song(song({ duration: 0, up_next_title: null, actions: 512 })); await rest(50); out.push(q(".mp-pop").offsetHeight === high, see(), foc());
    MusicPop.close(); await rest(300); out.push(q(".mp-pop").offsetHeight < high);
    MusicPop.song(null); MusicPop.song(song()); MusicPop.open(RECT); MusicPop.song(null); out.push(MusicPop.isOpen()); await rest(300);
    return out;
  });
  same(r, ["play_pause next repeat music_sleep audio_output open_app", "play_pause", "previous play_pause next open_app", "3:20", "0 focused", false, true, "shuffle", "0,0,0", true, true, "play_pause shuffle repeat open_app", "play_pause", true, false],
    "buttons and parts the player does not have are left out; while open their room is kept, so nothing jumps");

  // ---- answering at once ----
  r = await page.evaluate(async () => {
    const out = {}; asked.length = 0; pos = 72000;
    start({}, {}); MusicPop.open(RECT); await rest(260);
    MusicPop.move(1, 0); MusicPop.press();
    out.next = [asked.join(), words(), scale(), q(".mp-now").textContent];
    MusicPop.song(song({ position: 72600 })); await rest(100); MusicPop.song(song({ position: 72700 }));
    out.old = words();
    pos = 400; MusicPop.song(song({ title: "The next one", artist: "Somebody", duration: 100000, up_next_title: "Third", up_next_artist: "" }));
    out.came = [words(), q(".mp-dur").textContent, q(".mp-next").textContent];
    await rest(2700); out.stays = words();
    pos = 30000; MusicPop.press(); out.second = words(); await rest(2200); out.waiting = words(); await rest(500); out.back = [words(), Math.round(scale() * 100)];
    MusicPop.move(-1, 0); MusicPop.press(); out.pause = [q("#mp-play_pause").getAttribute("aria-label"), q("#mp-play_pause").classList.contains("alt"), asked[asked.length - 1]];
    MusicPop.song(song({ title: "The next one", artist: "Somebody", duration: 100000, state: "paused" })); await rest(100);
    out.paused = [q("#mp-play_pause").getAttribute("aria-label")];
    MusicPop.move(-1, 0); pos = 50000; MusicPop.press(); out.prev = [scale(), words()];
    MusicPop.close(); await rest(300);
    return out;
  });
  same(r.next, ["next", "The next one|Somebody", 0, "0:00"], "next answers at once: the next title, from the start");
  ok(r.old === "The next one|Somebody", "a late report of the old song does not bring it back (" + r.old + ")");
  same(r.came, ["The next one|Somebody", "1:40", "Up next: Third"], "the player's own report takes over");
  ok(r.stays === "The next one|Somebody", "and stays");
  same([r.second, r.waiting, r.back], ["Third|", "Third|", ["The next one|Somebody", 30]], "with no report in 2.5 seconds it goes back");
  same([r.pause, r.paused], [["Play", false, "play_pause"], ["Play"]], "pause answers at once");
  same(r.prev, [0, "The next one|Somebody"], "previous goes to the start");

  r = await page.evaluate(async () => {   // next, then previous: back to the song that is still playing
    pos = 72000; start({}); MusicPop.open(RECT); await rest(300); MusicPop.move(1, 0); MusicPop.press(); const out = [words()];
    MusicPop.move(-1, 0); MusicPop.move(-1, 0); MusicPop.press(); out.push(words(), q(".mp-now").textContent); MusicPop.close(); await rest(300); return out;
  });
  same(r, ["The next one|Somebody", "Short song|Example artist", "0:00"], "next and then previous: the first song again");
  r = await page.evaluate(async () => {   // a report with a part more, half way through opening, and through closing
    const out = [], b = () => q(".mp-pop").style.top + " " + q(".mp-pop").style.fontSize, bare = { artist: "", up_next_title: null };
    pos = 72000; start({ speed: "relaxed" }, bare); await rest(100); const a = b();
    MusicPop.open(RECT); await rest(60); reads.length = 0; MusicPop.song(song({ title: "New" })); out.push(reads.length, b() === a, words());
    MusicPop.press(); out.push(q("#mp-play_pause").getAttribute("aria-label"), reads.length); await rest(400); out.push(words(), b() !== a, q("#mp-play_pause").getAttribute("aria-label"));
    MusicPop.close(); await rest(60); const c = b(); reads.length = 0; MusicPop.song(song(Object.assign({ title: "Newer" }, bare))); out.push(reads.length, b() === c); await rest(400); out.push(words(), b() === a);
    return out;
  });
  same(r, [0, true, "Short song|", "Play", 0, "New|Example artist", true, "Play", 0, true, "Newer|", true], "a report while it opens or closes waits for the end; a press is still answered at once");

  // ---- the progress, one timer a second ----
  r = await page.evaluate(async () => {
    const out = []; pos = 10000; start({}); MusicPop.open(RECT); await rest(300); out.push(timers.size, q(".mp-now").textContent);
    pos = 20000; await rest(1100); out.push(q(".mp-now").textContent, timers.size);
    MusicPop.song(song({ state: "paused" })); out.push(timers.size); MusicPop.song(song()); out.push(timers.size);
    MusicPop.close(); await rest(300); out.push(timers.size); return out;
  });
  same(r, [1, "0:10", "0:20", 1, 0, 1, 0], "one timer while it plays, none paused or closed");

  // ---- long titles, both ways of writing ----
  for (const rtl of [false, true]) {
    r = await page.evaluate(async (rtl) => {
      const T = rtl ? "שיר לדוגמה עם שם ארוך מאוד שלא נכנס בשורה אחת של החלון הקטן בשום אופן" : LONG, out = {};
      document.documentElement.dir = rtl ? "rtl" : "ltr";
      const x = () => new DOMMatrix(getComputedStyle(q(".mp-track")).transform).m41;
      for (const mode of ["pingpong", "continuous"]) {
        start({ title_scroll: mode }, { title: T }); await quiet();
        MusicPop.open(RECT); await rest(400);
        const a = document.getAnimations().filter((a) => a.effect.getTiming().iterations === Infinity), box = q(".mp-title").getBoundingClientRect();
        a.forEach((a) => { a.currentTime = a.effect.getTiming().duration * (mode === "pingpong" ? 0.55 : 0.9999); });
        const end = q(mode === "pingpong" ? ".mp-one" : ".mp-dup").getBoundingClientRect();
        out[mode] = { running: a.length, way: Math.sign(x()), at: rtl ? Math.round(mode === "pingpong" ? end.left - box.left : end.right - box.right) : Math.round(mode === "pingpong" ? end.right - box.right : end.left - box.left) };
        MusicPop.close(); await rest(300); out[mode].closed = moving().length;
      }
      start({ title_scroll: "same" }, { title: T }, "continuous"); MusicPop.open(RECT); await rest(400); out.same = moving(); MusicPop.song(song()); await rest(800); out.short = moving(); MusicPop.close(); await rest(300);
      start({ title_scroll: "off" }, { title: T }, "continuous"); MusicPop.open(RECT); await rest(400); out.off = [moving().length, getComputedStyle(q(".mp-title")).textOverflow, q(".mp-title").classList.contains("run")]; MusicPop.close(); await rest(300);
      lighter = true; start({ title_scroll: "pingpong" }, { title: T }); MusicPop.open(RECT); await rest(400); out.lighter = moving().length; MusicPop.close(); await rest(300); lighter = false;
      return out;
    }, rtl);
    const n = rtl ? "right to left: " : "left to right: ";
    for (const m of ["pingpong", "continuous"]) ok(r[m].running === 1 && r[m].way === (rtl ? 1 : -1) && Math.abs(r[m].at) <= 2 && r[m].closed === 0, n + m + " shows the whole title and stops when closed (" + JSON.stringify(r[m]) + ")");
    same([r.same, r.short, r.off, r.lighter], [["transform"], [], [0, "ellipsis", false], 0], n + "same follows the setting of the card, a short title stands still, off and Lighter home use dots");
  }
  r = await page.evaluate(async () => {   // still right to left
    asked.length = 0; pos = 72000; start({}); MusicPop.open(RECT); await rest(260);
    const b = (s) => q(s).getBoundingClientRect(), out = [b(".mp-art").left > b(".mp-txt").left, b("#mp-previous").left < b("#mp-next").left, b("#mp-shuffle").left > b("#mp-open_app").left];
    // app.js turns left and right round first: the right key comes in as -1
    MusicPop.move(-1, 0); out.push(foc()); MusicPop.move(0, 1); MusicPop.move(1, 0); out.push(foc()); MusicPop.move(0, -1); MusicPop.move(0, -1); MusicPop.move(-1, 0); out.push(q(".mp-now").textContent);
    MusicPop.close(); await rest(300); return out;
  });
  same(r, [true, true, true, "next", "repeat", "1:22"], "right to left: the pop-up is turned round, the player's buttons and the progress are not, and the keys go the way they point");

  r = await page.evaluate(() => {   // Latin and Hebrew songs in both kinds of page
    const bad = [];
    for (const dir of ["ltr", "rtl"]) for (const layout of ["wide", "tall", "compact"]) for (const w of ["Short song", "שיר קצר"]) {
      document.documentElement.dir = dir;
      start({ layout }, { title: w, artist: w, up_next_title: w });
      const side = (n) => { const g = document.createRange(); g.selectNodeContents(n); const b = g.getBoundingClientRect(), k = n.getBoundingClientRect(); return dir === "rtl" ? k.right - b.right : b.left - k.left; };
      for (const c of [".mp-app", ".mp-title", ".mp-artist", ".mp-next"]) if (Math.abs(side(q(c))) > 2) bad.push([dir, layout, w, c, Math.round(side(q(c)))].join(" "));
    }
    document.documentElement.dir = "ltr"; return bad;
  });
  same(r, [], "the words line up with the page's side, whatever language the song is in");

  // ---- old WebViews, and off ----
  r = await page.evaluate(() => {
    start({}); const w = () => ["previous", "play_pause", "next", "shuffle", "repeat"].map((a) => q("#mp-" + a).getBoundingClientRect().left).join();
    const a = w(); document.documentElement.classList.add("no-flex-gap", "old-engine"); const b = w(); document.documentElement.classList.remove("no-flex-gap", "old-engine");
    MusicPop.warm(true); MusicPop.open(RECT); MusicPop.off();
    const out = [a === b, !!document.getElementById("music-pop"), MusicPop.isOpen()];
    MusicPop.song(song()); MusicPop.open(RECT); MusicPop.move(1, 0); MusicPop.press(); MusicPop.warm(true); MusicPop.photoChanged(); MusicPop.close();
    out.push(MusicPop.isOpen()); return out;
  });
  same(r, [true, false, false, false], "no flex gap is needed; off() takes it out of the page and the rest then does nothing");
  await page.waitForTimeout(700);
  ok(await page.evaluate(() => timers.size === 0), "off(): no timer left");
  // the wiring's own rule: no gap in the style sheet at all, and nothing slow
  const css = fs.readFileSync(path.join(ROOT, "tv-home/web/music-pop.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  ok(!/\bgap:|backdrop-filter|[^-]filter:|\binset:/.test(css), "no gap, filter or inset in music-pop.css");
  await page.close();

  // ---- what it costs, on a processor 6 times slower ----
  page = await open();
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Performance.enable");
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 6 });
  await page.evaluate(async () => { photo = "/tv-home/web/backgrounds/albury-storm.jpg"; start({}, { title: LONG, state: "paused" }, "pingpong"); MusicPop.warm(true); await quiet(); await rest(1500); });
  const metrics = async () => Object.fromEntries((await cdp.send("Performance.getMetrics")).metrics.map((m) => [m.name, m.value]));
  const js = [], cost = { LayoutCount: 0, RecalcStyleDuration: 0 };
  for (let i = 0; i < 8; i++) {
    const m0 = await metrics();
    js.push(await page.evaluate(async () => { const t = performance.now(); MusicPop.open(RECT); const ms = performance.now() - t; for (let n = 0; n < 3; n++) await new Promise(requestAnimationFrame); return ms; }));
    const m1 = await metrics();
    for (const k in cost) cost[k] += m1[k] - m0[k];
    await page.evaluate(async () => { await rest(200); MusicPop.close(); await rest(350); });
  }
  await page.evaluate(async () => { MusicPop.open(RECT); await rest(300); });
  const m3 = await metrics();
  await page.evaluate(async () => { for (const [x, y] of [[1, 0], [-1, 0], [-1, 0], [1, 0], [0, 1], [1, 0], [0, -1], [0, -1], [0, 1]]) { MusicPop.move(x, y); await rest(130); } });
  const moves = (await metrics()).LayoutCount - m3.LayoutCount;
  js.sort((x, y) => x - y);
  console.log("open(), processor 6x slower, 8 times: median " + js[4].toFixed(2) + " ms, worst " + js[7].toFixed(2) + " ms; its first 3 frames: " + cost.LayoutCount + " layouts, " + (cost.RecalcStyleDuration * 125).toFixed(2) + " ms of style");
  ok(js[4] < 6, "open() takes under 6 ms on a processor 6 times slower (" + js[4].toFixed(2) + ")");
  ok(moves === 0, "moving about lays nothing out (" + moves + " layouts for 9 moves)");
  ok(cost.LayoutCount === 0, "opening lays nothing out (" + cost.LayoutCount + ")");
  ok(errors.length === 0, "no page errors (" + errors.join(" | ").slice(0, 300) + ")");
} finally {
  await browser.close();
  server.close();
}
console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
