// Lane L (28 Nov 2026): Couch Original faster on slow TVs, looking the same. In a real browser at 1920x1080 (the TV
// home in its ?mock preview, Couch Original and the stock Night home):
//  - frost.js draws the dock's glass once, and the Keep watching cards' too (owner approved 28 Nov 2026) and the live blur is off, and the drawn
//    glass matches the live glass pixel by pixel (to within a few levels at the rounded corners);
//  - the glint on the focused tile slides by a transform and gives the same pixels as the old background move;
//  - the live blur comes back while a scene fades, under Lighter home, and is never used in the Classic look.
// Needs Playwright (Chromium). Without it the test says so and passes:
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_frost_browser.mjs
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert";
import { fileURLToPath } from "node:url";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) {
  try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright-core").chromium; }
  catch (e2) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }
}
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".ttf": "font/ttf" };
const server = http.createServer((req, res) => {
  const p = path.normalize(decodeURIComponent(req.url.split("?")[0])).replace(/^(\.\.[/\\])+/, "");
  const f = path.join(ROOT, p);
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const BASE = "http://127.0.0.1:" + server.address().port + "/tv-home/web/index.html";
const Q = "mock=1&people=2&quick=sleep,look,input&wx=24,2&place=Bellingen";
const COUCH_ORIGINAL = { v: 1, home: { dock: "classic" }, elements: { clock: { at: "scene", behind: true } } };
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; console.log("ok", m); };

const browser = await chromium.launch(Object.assign({ args: ["--force-color-profile=srgb", "--disable-gpu"] }, process.env.COUCHTV_CHANNEL ? { channel: process.env.COUCHTV_CHANNEL } : {}));
const errors = [];

async function open(design, query, cards) {
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.clock.setFixedTime(new Date("2026-11-28T19:42:00"));
  await page.goto(BASE + "?mock=1&reset=1");
  await page.evaluate((d) => { localStorage.clear(); if (d) localStorage.setItem("tvdesigner.design", JSON.stringify(d)); }, design);
  await page.goto(BASE + "?" + Q + (design ? "&design=local" : "") + "&" + query);
  await page.waitForFunction(() => document.querySelector("#grid .app"), null, { timeout: 30000 });
  return { ctx, page };
}
// pixels of one box, and how two such shots differ
const shot = (page, box) => page.screenshot({ clip: box, animations: "allow" });
async function differ(page, a, b) {
  return page.evaluate(async ([a, b]) => {
    const load = (s) => new Promise((r) => { const i = new Image(); i.onload = () => r(i); i.src = "data:image/png;base64," + s; });
    const [x, y] = await Promise.all([load(a), load(b)]);
    const px = (i) => { const c = document.createElement("canvas"); c.width = i.width; c.height = i.height; const g = c.getContext("2d"); g.drawImage(i, 0, 0); return g.getImageData(0, 0, i.width, i.height).data; };
    const p = px(x), q = px(y);
    let sum = 0, over8 = 0, max = 0;
    for (let i = 0; i < p.length; i += 4) {
      const d = Math.max(Math.abs(p[i] - q[i]), Math.abs(p[i + 1] - q[i + 1]), Math.abs(p[i + 2] - q[i + 2]));
      sum += d; if (d > 8) over8++; if (d > max) max = d;
    }
    const n = p.length / 4;
    return { mean: sum / n, over8: over8 / n, max };
  }, [a.toString("base64"), b.toString("base64")]);
}
const pauseAll = (page, at) => page.evaluate((at) => document.getAnimations().forEach((a) => { a.pause(); a.currentTime = at; }), at);

for (const [label, design, cards] of [["Couch Original", COUCH_ORIGINAL, true], ["the stock Night home", null, true]]) {
  const { ctx, page } = await open(design, "scene=night", cards);
  await page.waitForFunction(() => document.documentElement.classList.contains("frost"), null, { timeout: 20000 });
  ok(true, label + ": the glass is drawn once (html.frost)");
  // The home starts on the first Keep watching card now (start_focus), and a focused card has its own ring and look. The drawn and live glass are
  // compared with focus up on the people, as the home started when this test was written, so every card is the plain one.
  await page.keyboard.press("ArrowUp"); await page.waitForTimeout(800);
  const st = await page.evaluate(() => ({ grid: document.getElementById("grid").classList.contains("fz"), bf: getComputedStyle(document.getElementById("grid")).backdropFilter,
    cards: [...document.querySelectorAll("#shelf .ncard")].map((c) => c.classList.contains("fz")),
    box: (() => { const r = document.getElementById("grid").getBoundingClientRect(); return { x: r.left, y: r.top, width: r.width, height: r.height }; })(),
    kw: (() => { const r = document.getElementById("shelf").getBoundingClientRect(); return { x: r.left, y: r.top, width: Math.min(r.width, 1800), height: r.height }; })() }));
  ok(st.grid && st.bf === "none", label + ": the dock shows the drawn glass, with no live blur");
  if (cards) ok(st.cards.length > 0 && st.cards.every(Boolean), label + ": so do the Keep watching cards");
  else ok(st.cards.length > 0 && !st.cards.some(Boolean), label + ": the Keep watching cards keep the live blur");
  await pauseAll(page, 1500);
  const drawnDock = await shot(page, st.box), drawnKw = await shot(page, st.kw);
  await page.evaluate(() => window.CouchFrost.off());
  await page.waitForTimeout(100);
  ok(await page.evaluate(() => getComputedStyle(document.getElementById("grid")).backdropFilter !== "none"), label + ": off() brings the live blur back");
  const liveDock = await shot(page, st.box), liveKw = await shot(page, st.kw);
  for (const [what, a, b] of [["dock", drawnDock, liveDock], ["Keep watching", drawnKw, liveKw]]) {
    const d = await differ(page, a, b);
    console.log("  " + label + ", " + what + ": mean " + d.mean.toFixed(3) + ", over 8 levels " + (d.over8 * 100).toFixed(3) + "%, max " + d.max);
    ok(d.mean < 1 && d.over8 < 0.002, label + ": the " + what + " looks the same drawn as live (under 1 level of 255 on average, under 0.2% of pixels over 8 levels)");
  }
  await ctx.close();
}

// the glint: the same pixels as the old background-position move, at several moments of its 6 s sweep
{
  const { ctx, page } = await open(COUCH_ORIGINAL, "scene=night");
  await page.waitForTimeout(1500);
  await page.keyboard.press("ArrowRight"); await page.waitForTimeout(400); await page.keyboard.press("ArrowLeft"); await page.waitForTimeout(600);
  const box = await page.evaluate(() => { const r = document.querySelector(".tile.focus").getBoundingClientRect(); return { x: r.left + 3, y: r.top + 3, width: r.width - 6, height: r.height - 6 }; });
  const an = await page.evaluate(() => { const f = document.querySelector(".tile.focus .face"); return f ? getComputedStyle(f, "::after").animationName + " " + f.parentElement.className + " | face " + getComputedStyle(f).animationName + " | html " + document.documentElement.className + " | mm " + matchMedia("(prefers-reduced-motion: reduce)").matches : "no focus"; });
  ok(/^glint-slide /.test(an), "the focused tile's glint slides by a transform (" + an + ")");
  for (const at of [0, 1500, 3000, 4500]) {
    await page.evaluate(() => document.getElementById("old-glint") && document.getElementById("old-glint").remove());
    await pauseAll(page, at);
    const now = await shot(page, box);
    await page.evaluate(() => { const s = document.createElement("style"); s.id = "old-glint"; s.textContent = "html:not(.zz):not(.old-engine) .face::after{right:0;width:auto;background-size:250% 100%;background-position:100% 0;transform:none} html:not(.zz):not(.old-engine) .tile.focus .face::after{animation-name:glint}"; document.head.appendChild(s); });
    await pauseAll(page, at);
    const old = await shot(page, box);
    const d = await differ(page, now, old);
    ok(d.max <= 12 && d.mean < 1, "glint at " + at + " ms: the same pixels as before (mean " + d.mean.toFixed(3) + ", max " + d.max + " levels of 255)");
  }
  // a scene starting to fade: the live blur at once
  await page.waitForFunction(() => document.documentElement.classList.contains("frost"), null, { timeout: 20000 });
  await page.evaluate(() => { const s = [...document.querySelectorAll("#scenes .scene")]; const on = s.find((e) => e.classList.contains("on")); const next = s.find((e) => e !== on); on.classList.remove("on"); next.classList.add("on"); });
  await page.waitForTimeout(50);
  ok(await page.evaluate(() => !document.documentElement.classList.contains("frost")), "a scene fading in: the live blur");
  // Lighter home: no blur at all, so nothing drawn
  await page.evaluate(() => document.documentElement.classList.add("lighter"));
  await page.waitForTimeout(2500);
  ok(await page.evaluate(() => !document.documentElement.classList.contains("frost")), "Lighter home: nothing drawn");
  // (nor does the row write the page's class list then: other parts of the home watch it)
  const wrote = await page.evaluate(() => new Promise((r) => { let n = 0; const o = new MutationObserver((l) => { n += l.length; }); o.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    const el = document.getElementById("shelf"), was = el.style.transform; el.style.transform = "translateX(-10px)"; setTimeout(() => { el.style.transform = was; o.disconnect(); r(n); }, 100); }));
  ok(wrote === 0, "Lighter home: the row moving writes nothing on the page's class list (" + wrote + ")");
  await ctx.close();
}
// Keep watching sliding along (28 Dec 2026): the drawn glass stays on the whole way with nothing drawn again, and on its way
// it looks as the live blur makes it. Before, each slide brought the live blur back for the dock and every card.
{
  const { ctx, page } = await open(null, "scene=night&keep=8");
  await page.waitForFunction(() => document.documentElement.classList.contains("frost"), null, { timeout: 20000 });
  for (let i = 0; i < 2; i++) { await page.keyboard.press("ArrowRight"); await page.waitForTimeout(250); }
  await page.evaluate(() => { window.__live = 0; window.__draws = window.CouchFrost.draws(); (function f() { if (!document.documentElement.classList.contains("frost")) window.__live++; requestAnimationFrame(f); })(); });
  for (const k of ["ArrowRight", "ArrowRight", "ArrowRight", "ArrowLeft", "ArrowLeft"]) { await page.keyboard.press(k); await page.waitForTimeout(160); }
  await page.waitForTimeout(900);
  const s = await page.evaluate(() => ({ live: window.__live, draws: window.CouchFrost.draws() - window.__draws, at: document.getElementById("shelf").style.transform, go: document.documentElement.classList.contains("fz-go") }));
  ok(/^translateX\(-[1-9]/.test(s.at), "the row did slide (" + s.at + ")");
  ok(s.live === 0 && s.draws === 0, "the row sliding: the drawn glass on every frame, nothing drawn again (" + s.live + " frames with the live blur, " + s.draws + " drawings)");
  ok(!s.go, "at rest each card shows its own place's picture");
  // a press while the glass is being drawn: that drawing has the cards where they were, so it is dropped. Whenever the drawn glass is up
  // and the row is on its way, the cards show the strip
  await page.evaluate(() => { const el = document.getElementById("shelf"), root = document.documentElement.classList; window.__stale = 0;
    const x = (t) => { const m = /-?[\d.]+(?=px\))|(?<=1, 0, 0, 1, )-?[\d.]+/.exec(t); return m ? +m[0] : 0; };
    window.__going = () => Math.abs(x(el.style.transform) - x(getComputedStyle(el).transform)) > 0.5;
    (function f() { if (root.contains("frost") && !root.contains("fz-go") && window.__going()) window.__stale++; requestAnimationFrame(f); })(); });
  for (const k of ["ArrowRight", "ArrowRight", "ArrowRight", "ArrowLeft", "ArrowLeft", "ArrowLeft", "ArrowLeft"]) { await page.evaluate(() => { window.CouchFrost.draw(); }); await page.keyboard.press(k); await page.waitForTimeout(700); }
  await page.waitForFunction(() => document.documentElement.classList.contains("frost"), null, { timeout: 5000 });
  const stale = await page.evaluate(() => window.__stale);
  ok(stale === 0, "a press while the glass is being drawn: no picture from where the cards were (" + stale + " frames)");
  // presses before the row has come to rest, three at once, and from the last card round to the first: the drawn glass stays up, and
  // the strip is where the screen is in every plain card in view, one just coming in too
  await page.waitForTimeout(700);
  await page.evaluate(() => { const root = document.documentElement.classList; window.__off = { n: 0, max: 0 }; window.__live = 0; window.__draws = window.CouchFrost.draws();
    (function f() { const go = root.contains("fz-go"); if (root.contains("frost") && (go || window.__going())) document.querySelectorAll("#shelf .ncard").forEach((c) => { const r = c.getBoundingClientRect(), s = c.querySelector(".fzs");
      if (r.right <= 0 || r.left >= innerWidth || getComputedStyle(c).transform !== "none") return;
      window.__off.n++; window.__off.max = Math.max(window.__off.max, s && go ? Math.abs(s.getBoundingClientRect().left) : 9999); }); requestAnimationFrame(f); })(); });
  for (const gap of [150, 60]) for (const k of ["ArrowRight", "ArrowLeft"]) for (let i = 0; i < 10; i++) { await page.keyboard.press(k); await page.waitForTimeout(gap); }
  await page.waitForTimeout(700);
  for (const k of ["ArrowRight", "ArrowLeft"]) { await Promise.all([k, k, k].map((x) => page.keyboard.press(x))); await page.waitForTimeout(700); }   // three at once
  await page.waitForTimeout(700);
  const away = await page.evaluate(() => Object.assign({ live: window.__live, draws: window.CouchFrost.draws() - window.__draws }, window.__off));
  ok(away.live === 0 && away.draws === 0, "quick presses: the drawn glass on every frame, nothing drawn again (" + away.live + " frames with the live blur, " + away.draws + " drawings)");
  ok(away.n > 100 && away.max <= 1, "quick presses: the strip holds still on the screen in every card, on every frame (" + away.n + " looked at, at most " + away.max.toFixed(1) + " px away)");
  // the glass dropped and the row on its way, as when a new scene comes in: drawn once the row is there, not before
  await page.evaluate(() => window.CouchFrost.off());
  await page.keyboard.press("ArrowRight");
  const early = await page.evaluate(() => { const n = window.CouchFrost.draws(), going = window.__going(); window.CouchFrost.draw(); return { going, drawn: window.CouchFrost.draws() - n }; });
  ok(early.going && early.drawn === 0, "the row on its way: nothing drawn before it is there (" + JSON.stringify(early) + ")");
  await page.waitForFunction(() => document.documentElement.classList.contains("frost") && !window.__going(), null, { timeout: 5000 });
  await page.keyboard.press("ArrowLeft"); await page.waitForTimeout(900);
  // the glass alone, of the cards that are not growing or shrinking, stopped at a few moments. The same
  // animations are set each time: one that is over drops out of getAnimations().
  await page.evaluate(() => { const c = document.createElement("style"); c.textContent = "#shelf .ncard > *:not(.fzw){visibility:hidden!important}"; document.head.appendChild(c); });
  await page.keyboard.press("ArrowRight");
  await page.evaluate(() => { window.__an = document.getAnimations(); window.__an.forEach((a) => a.pause()); });
  const stop = (at) => page.evaluate((at) => {
    window.__an.forEach((a) => { a.currentTime = at; });
    return [...document.querySelectorAll("#shelf .ncard")].filter((c) => getComputedStyle(c).transform === "none").map((c) => c.getBoundingClientRect())
      .filter((r) => r.left >= 0 && r.right <= innerWidth).map((r) => ({ x: Math.ceil(r.left), y: Math.ceil(r.top), width: Math.floor(r.width) - 1, height: Math.floor(r.height) - 1 }));
  }, at);
  const seen = [];
  for (const at of [40, 80, 120, 200]) for (const box of await stop(at)) seen.push({ at, box, drawn: await shot(page, box) });
  ok(seen.length >= 4, "a plain card in view at each moment (" + seen.length + ")");
  await stop(100); await page.waitForTimeout(900);
  ok(await page.evaluate(() => document.documentElement.classList.contains("fz-go")), "a box too slow to be there in time: the strip stays until the row is there");
  await page.evaluate(() => document.documentElement.classList.remove("frost"));
  await page.waitForTimeout(80);
  for (const { at, box, drawn } of seen) {
    await stop(at);
    const d = await differ(page, drawn, await shot(page, box));
    ok(d.mean < 2.5 && d.over8 < 0.03, "the row " + at + " ms on its way: the glass as the live blur makes it (mean " + d.mean.toFixed(2) + ", over 8 levels " + (d.over8 * 100).toFixed(2) + "%)");
  }
  await page.evaluate(() => { document.documentElement.classList.add("frost"); window.__an.forEach((a) => a.finish()); });
  await page.waitForFunction(() => document.documentElement.classList.contains("frost") && !document.documentElement.classList.contains("fz-go"), null, { timeout: 5000 });
  // the row there: from the strip to each card's own picture is less of a change than from the live blur to it, as it was before
  const row = await page.evaluate(() => { const r = document.getElementById("shelf").getBoundingClientRect(); return { x: 0, y: r.top, width: innerWidth, height: r.height }; });
  const own = await shot(page, row);
  await page.evaluate(() => document.documentElement.classList.add("fz-go")); await page.waitForTimeout(80);
  const strip = await differ(page, await shot(page, row), own);
  await page.evaluate(() => document.documentElement.classList.remove("frost", "fz-go")); await page.waitForTimeout(80);
  const live = await differ(page, await shot(page, row), own);
  ok(strip.mean < 1.5 && strip.mean <= live.mean && strip.over8 <= live.over8, "the row there: from the strip to the cards' own pictures (mean " + strip.mean.toFixed(2) + ", over 8 levels " + (strip.over8 * 100).toFixed(2) + "%), less of a change than from the live blur (" + live.mean.toFixed(2) + ", " + (live.over8 * 100).toFixed(2) + "%)");
  await ctx.close();
}
{
  const { ctx, page } = await open(null, "theme=classic");
  await page.waitForTimeout(3000);
  ok(await page.evaluate(() => !document.documentElement.classList.contains("frost") && !document.querySelector(".fz")), "the Classic look: nothing drawn");
  await ctx.close();
}
ok(errors.length === 0, "no page errors" + (errors.length ? ": " + errors.slice(0, 3).join(" | ") : ""));
await browser.close();
server.close();
console.log("frost browser tests passed (" + n + " checks)");
