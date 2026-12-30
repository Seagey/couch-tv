// The more wallpapers (SCENE_LIB, more: true) in a real browser:
//  1. a home that never picked them is as it was: the five take turns, also with home.scenes, with an order saved
//     before they came, and with an own scene that has a like-sounding id;
//  2. Home settings, Look lists them with their pictures, off; OK switches one on and it is saved;
//  3. each one shows on the home: its photo and glass (and cut-out) arrive, the clock ends above Keep watching, and
//     the digits stand out from the picture behind them;
//  4. every file they name is in backgrounds/ and in CREDITS.md, and every language has their names.
// Shots go to $SHOTS (default: the system temp folder, couchtv-more-scenes).
// Needs Playwright: COUCHTV_PLAYWRIGHT=<folder with it> node tests/test_more_scenes_browser.mjs
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import assert from "node:assert";
import { fileURLToPath } from "node:url";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), ".."), WEB = path.join(ROOT, "tv-home", "web");
const FIVE = ["night", "golden", "water", "fog", "dawn"];
const src = fs.readFileSync(path.join(WEB, "app.js"), "utf8");
const MORE = [...src.matchAll(/\{ id: "(w-[a-z]+)", photo: "([a-z-]+)", fg: (true|false), glass: true, more: true/g)].map((m) => ({ id: m[1], photo: m[2], fg: m[3] === "true" }));
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; console.log("  ok", m); };
const same = (a, b, m) => { assert.deepStrictEqual(a, b, m); n++; console.log("  ok", m); };

// 4. the files, the credits, the names, the bridge's list
ok(MORE.length >= 6, "at least six more wallpapers (" + MORE.length + ")");
const credits = fs.readFileSync(path.join(WEB, "backgrounds", "CREDITS.md"), "utf8"), words = fs.readFileSync(path.join(WEB, "i18n.js"), "utf8");
const langs = words.match(/^ {4}scene_dawn: /gm).length;
for (const s of MORE) {
  for (const f of [s.photo + ".jpg", s.photo + "-glass.jpg"].concat(s.fg ? [s.photo + "-fg.webp"] : [])) assert.ok(fs.existsSync(path.join(WEB, "backgrounds", f)), f);
  ok(credits.includes("`" + s.photo + ".jpg`"), s.id + ": its files are there and CREDITS.md names it");
  assert.strictEqual(words.match(new RegExp("^ {4}scene_" + s.id.slice(2) + ": ", "gm")).length, langs, s.id + " has a name in every language");
}
const py = fs.readFileSync(path.join(ROOT, "bridge", "config.py"), "utf8").match(/MORE_SCENE_IDS = \[(.*)\]/)[1];
same(JSON.parse("[" + py + "]"), MORE.map((s) => s.id), "bridge/config.py lists the same ones");

let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }
const SHOTS = process.env.SHOTS || path.join(os.tmpdir(), "couchtv-more-scenes");
fs.mkdirSync(SHOTS, { recursive: true });
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".ttf": "font/ttf" };
const server = http.createServer((req, res) => {
  const f = path.join(ROOT, path.normalize(decodeURIComponent(req.url.split("?")[0])).replace(/^(\.\.[/\\])+/, ""));
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html?mock=1&look=night";
const browser = await chromium.launch();

async function home(set, q = "") {
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 } }), p = await ctx.newPage();
  p.errors = [];
  p.on("pageerror", (e) => p.errors.push(String(e)));
  await p.addInitScript((set) => { if (!localStorage.getItem("test.set")) { localStorage.setItem("test.set", "1"); localStorage.setItem("mock:tvhome.settings", JSON.stringify({ s: set, updated: 1 })); } }, set || {});
  await p.goto(BASE + q);
  await p.waitForFunction(() => window.tv && document.querySelector("#scenes .scene.on .gclock .fill"));
  p.photos = () => p.evaluate(() => [...document.querySelectorAll("#scenes .scene")].map((e) => (/\bs-([a-z]+)/.exec(e.className) || [])[1]));
  p.saved = () => p.evaluate(() => JSON.parse(localStorage.getItem("mock:tvhome.settings")).s);
  p.done = async () => { assert.deepStrictEqual(p.errors, [], "no page errors"); await ctx.close(); };
  return p;
}

// 1. homes from before
await Promise.all([
  ["nothing picked", {}, "", FIVE],
  ["home.scenes in config.json", {}, "&scenes=fog,dawn", ["fog", "dawn"]],
  ["an order saved before they came", { scene_order: ["dawn", "night", "golden", "water", "fog"], scenes_off: ["fog"] }, "", ["dawn", "night", "golden", "water"]],
  ["an own scene called aurora", {}, "&scenes=night&myscenes=" + encodeURIComponent('[{"id":"aurora","url":"' + BASE.split("index")[0] + 'backgrounds/scene-fog.jpg"}]'), ["night", "mine"]]
].map(async ([what, set, q, want]) => { const p = await home(set, q); same(await p.photos(), want, what + ": the same scenes as before"); await p.done(); }));

// 2. the picker
{
  const p = await home({});
  const press = async (k, ms = 60) => { await p.keyboard.press(k); await p.waitForTimeout(ms); };
  await p.waitForFunction(() => !document.documentElement.classList.contains("home-wait"));
  await p.evaluate(() => window.tv.settingsKey()); await p.waitForTimeout(200);
  await press("Enter", 300);
  const here = () => p.evaluate(() => !!document.querySelector('#set-rows img[src*="scene-night"]'));
  for (let i = 0; i < 16 && !(await here()); i++) await press("ArrowDown", 120);
  await press("ArrowRight", 120);
  const rows = await p.evaluate(() => [...document.querySelectorAll("#set-rows .srow")].map((r) => ({ text: r.textContent, img: (r.querySelector("img") || {}).src || "" })));
  const mine = MORE.map((s) => rows.find((r) => r.img.endsWith("/" + s.photo + ".jpg")));
  ok(mine.every(Boolean), "all " + MORE.length + " are in Home settings, Look, with their picture: " + mine.map((r) => r && r.text).join(" | "));
  const at = () => p.evaluate(() => ((document.querySelector(".srow.focus img") || {}).src || "").split("/").pop());
  for (let i = 0; i < 60 && (await at()) !== MORE[0].photo + ".jpg"; i++) await press("ArrowDown", 40);
  await p.waitForTimeout(1500);
  await p.screenshot({ path: path.join(SHOTS, "picker.png") });
  await press("Enter", 200);
  const s = await p.saved();
  ok(s.scenes_off.indexOf(MORE[0].id) < 0 && MORE.slice(1).every((x) => s.scenes_off.includes(x.id)) && FIVE.every((x) => !s.scenes_off.includes(x)), "OK switches on that one only");
  await p.done();
}

// 3. each one on the home
for (let i = 0; i < MORE.length; i += 3) await Promise.all(MORE.slice(i, i + 3).map(async (s) => {
  const p = await home({}, "&scenes=" + s.id);
  await p.waitForFunction(() => [...document.querySelectorAll("#scenes .scene.on img")].every((x) => x.complete && x.naturalWidth === 1920));
  await p.waitForTimeout(1800);
  const m = await p.evaluate(() => {
    const on = document.querySelector("#scenes .scene.on"), c = on.querySelector(".gclock .fill").getBoundingClientRect(), size = parseFloat(getComputedStyle(on.querySelector(".gclock")).fontSize);
    const top = on.querySelector(".gclock").getBoundingClientRect().top, kw = document.getElementById("shelf-section").getBoundingClientRect();
    return { n: document.querySelectorAll("#scenes .scene").length, img: on.querySelectorAll("img").length, fill: getComputedStyle(on.querySelector(".fill")).backgroundImage, ink: top + size * 0.92, kw: kw.top, box: [c.left, top, c.width, size * 0.6] };
  });
  ok(m.n === 1 && m.img === (s.fg ? 2 : 1) && m.fill.includes(s.photo + "-glass.jpg"), s.id + ": shows alone, with its photo, glass" + (s.fg ? " and cut-out" : ""));
  ok(m.ink < m.kw, s.id + ": the clock ends above Keep watching (" + Math.round(m.ink) + " < " + Math.round(m.kw) + ")");
  await p.screenshot({ path: path.join(SHOTS, s.id + ".png") });
  // the digits against the same picture without them: the mean contrast ratio over the pixels the digits change
  const clip = { x: m.box[0], y: m.box[1], width: m.box[2], height: m.box[3] };
  const a = (await p.screenshot({ clip })).toString("base64");
  await p.addStyleTag({ content: ".gclock{visibility:hidden!important}" });
  const b = (await p.screenshot({ clip })).toString("base64");
  const ratio = await p.evaluate(async ([a, b]) => {
    const px = async (d) => { const i = new Image(); i.src = "data:image/png;base64," + d; await i.decode(); const c = document.createElement("canvas"); c.width = i.width; c.height = i.height; const x = c.getContext("2d"); x.drawImage(i, 0, 0); return x.getImageData(0, 0, c.width, c.height).data; };
    const lum = (d, k) => [0.2126, 0.7152, 0.0722].reduce((t, w, j) => { const v = d[k + j] / 255; return t + w * (v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)); }, 0);
    const A = await px(a), B = await px(b); let t = 0, n = 0;
    for (let k = 0; k < A.length; k += 4) { if (Math.abs(A[k] - B[k]) + Math.abs(A[k + 1] - B[k + 1]) + Math.abs(A[k + 2] - B[k + 2]) < 24) continue; const x = lum(A, k), y = lum(B, k); t += (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); n++; }
    return n ? t / n : 0;
  }, [a, b]);
  ok(ratio >= (Number(process.env.MIN_RATIO) || 1.7), s.id + ": the digits stand out from the picture (" + ratio.toFixed(2) + ")");
  await p.done();
}));
await browser.close(); server.close();
console.log("All " + n + " checks passed. Shots: " + SHOTS);
