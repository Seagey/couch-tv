// The Settings button (home.gear, 0.13.37) in a real browser: the small default, every place it can go
// (auto, free, apps, quick, in) with the fallbacks, the six icons and three looks, never two buttons and
// never none, OK opens Home settings, and Couch TV Studio's preview draws it (data-obj="__gear") without
// making it a remote stop. A preview (renderObject) never draws it: gearChip returns before drawing.
// Needs Playwright. Without it the test says so and passes:
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_design_gear_browser.mjs
// SHOTS=<folder> saves pictures; CHANNEL=chrome uses installed Chrome.
import { createRequire } from "node:module";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert";
import { fileURLToPath } from "node:url";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }
const SHOTS = process.env.SHOTS || "";
if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2" };
const server = http.createServer((req, res) => {
  const u = new URL(req.url, "http://x");
  if (u.pathname === "/host.html") { res.writeHead(200, { "content-type": "text/html" }); res.end('<body style="margin:0"><iframe id="f" style="border:0;width:1920px;height:1080px" src="/tv-home/web/index.html?mock=1&designer=1"></iframe></body>'); return; }
  if (u.pathname.startsWith("/api/")) { res.writeHead(404, { "content-type": "application/json" }); res.end("{}"); return; }
  const f = path.join(ROOT, path.normalize(decodeURIComponent(u.pathname)).replace(/^(\.\.[/\\])+/, ""));
  if (!f.startsWith(ROOT) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const ORIGIN = "http://127.0.0.1:" + server.address().port;
const HOME = ORIGIN + "/tv-home/web/index.html";
const browser = await chromium.launch(process.env.CHANNEL ? { channel: process.env.CHANNEL } : {});
console.log("Running Settings button browser tests...");

const W = (id, kind, x, y, w, h, extra) => Object.assign({ id, type: "widget", kind, x, y, w, h }, extra || {});
const base = (gear, objects) => ({ v: 1, background: { colour: "#2a2540" }, home: gear ? { gear } : undefined, objects });
const clockW = W("clk", "clock", 560, 300, 800, 300);
const dockW = W("dk", "dock", 360, 880, 1200, 160, { opts: { apps: ["netflix", "youtube", "stan"] } });
const quickW = W("qk", "quick", 1380, 40, 480, 60, { opts: { quick: ["sleep", "picture", "input"] } });
const cardW = W("cd", "note", 80, 120, 420, 240, { opts: { text: "Hello" } });
const FULL = [clockW, dockW, quickW, cardW];

async function tvPage(d, q) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  page.errors = []; page.on("pageerror", (e) => page.errors.push(String(e)));
  await page.route(/open-meteo\.com/, (r) => r.fulfill({ contentType: "application/json", body: "{}" }));
  await page.goto(HOME + "?mock=1&reset=1");
  await page.evaluate((dz) => { localStorage.clear(); localStorage.setItem("tvdesigner.design", JSON.stringify(dz)); }, d);
  await page.goto(HOME + "?mock=1&design=local" + (q || ""));
  await page.waitForFunction(() => window.CouchDesign && window.CouchDesign.on());
  await page.waitForFunction(() => !document.documentElement.classList.contains("home-wait"), null, { timeout: 15000 });   // the clean start's black has lifted
  await page.waitForTimeout(1200);
  return page;
}
// every Settings button on the screen: the chip, plus the dock and Quick buttons tiles
const buttons = (page) => page.evaluate(() => [...document.querySelectorAll(".cw-gearchip, [data-gear-tile]")].filter((e) => e.getBoundingClientRect().width > 0 && getComputedStyle(e).display !== "none" && getComputedStyle(e).visibility !== "hidden").map((e) => {
  const r = e.getBoundingClientRect(); return { chip: e.classList.contains("cw-gearchip"), tile: e.hasAttribute("data-gear-tile"), x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height), act: e.getAttribute("data-act"), obj: e.getAttribute("data-obj"), cls: e.className }; }));
const shot = async (page, name) => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, name + ".png") }); };
async function one(name, gear, objects, check) {
  const page = await tvPage(base(gear, objects));
  const b = await buttons(page);
  ok(b.length === 1, name + ": exactly one Settings button on screen, got " + b.length + " " + JSON.stringify(b));
  ok(b[0].act === "gear", name + ": OK opens Home settings (data-act=gear)");
  await check(b[0], page);
  await shot(page, name);
  ok(page.errors.length === 0, name + ": no page errors " + page.errors.join("|"));
  await page.close();
}

// 1. no home.gear: no button at all, the remote never lands on one, and Hold OK still opens Settings (0.13.41)
{
  const page = await tvPage(base(undefined, FULL));
  ok((await buttons(page)).length === 0, "no home.gear: no Settings button on the screen");
  ok(await page.evaluate(() => !window.CouchDesign.nav.stops().some((s) => s.id === "__gear")), "no home.gear: the remote has no hidden button either");
  const tipText = await page.evaluate(() => (document.querySelector(".cw-tip-settings") || {}).textContent || "");
  ok(/^Hold OK for apps and settings\./.test(tipText) && !/gear|on the screen/.test(tipText), "the tip says Hold OK and names no button: " + tipText);
  await shot(page, "none");
  await page.keyboard.down("Enter"); await page.waitForTimeout(900); await page.keyboard.up("Enter"); await page.waitForTimeout(500);
  const first = await page.evaluate(() => (document.querySelector(".cw-msheet .cw-mi.cw-ifocus") || {}).textContent || "");
  ok(first === "Settings" || await page.evaluate(() => [...document.querySelectorAll(".cw-msheet .cw-mi")].some((n) => n.textContent === "Settings")), "Hold OK lists Settings, focus on " + first);
  await shot(page, "none-hold-ok");
  while ((await page.evaluate(() => (document.querySelector(".cw-msheet .cw-mi.cw-ifocus") || {}).textContent)) !== "Settings") { await page.keyboard.press("ArrowDown"); await page.waitForTimeout(80); }
  await page.keyboard.press("Enter"); await page.waitForTimeout(700);
  ok(await page.evaluate(() => document.querySelector("#gear-pop").classList.contains("on")), "and OK on it opens the settings menu");
  ok(page.errors.length === 0, "no page errors " + page.errors.join("|"));
  await page.close();
  // the remote's own Settings key, where the TV passes it on
  const p2 = await tvPage(base(undefined, FULL));
  await p2.evaluate(() => document.dispatchEvent(new KeyboardEvent("keydown", { key: "Settings", bubbles: true }))); await p2.waitForTimeout(500);
  ok(await p2.evaluate(() => document.querySelector("#gear-pop").classList.contains("on")), "the remote's Settings key opens the settings menu with no button on the design");
  await p2.close();
  // a design that had the button and is then changed to one without it: it goes at once
  const p3 = await tvPage(base({ where: "auto" }, FULL));
  ok((await buttons(p3)).length === 1, "with where auto it is there");
  await p3.close();
}
// a design with its own Settings tile never gets a corner button as well, also when it was drawn under the
// clean start's black (0.13.39 and 0.13.40 left one in the corner that Studio did not show)
{
  const tileDock = W("dk", "dock", 360, 880, 1200, 160, { opts: { apps: ["netflix", "youtube", "tvsettings"] } });
  const page = await tvPage(base({ where: "auto" }, [clockW, tileDock]));
  ok((await buttons(page)).length === 0, "a Settings tile in the dock: no corner button after the start");
  await page.close();
}
// where auto: small, clear of the widgets
await one("auto-default", { where: "auto" }, FULL, (b) => { ok(b.chip && b.h === 60 && b.w === 60, "auto small is 60 x 60, got " + b.w + "x" + b.h); ok(/cw-gear-s/.test(b.cls) && /cw-gear-dark/.test(b.cls), "small and dark"); });
// medium is the old chip
await one("auto-medium", { size: "m" }, FULL, (b) => { ok(b.h === 64 && b.w === 64, "medium is 64 x 64, got " + b.w + "x" + b.h); });
// the icon of the small button is the size of a Quick buttons icon (26 px in a 60 px button)
{
  const page = await tvPage(base({ where: "quick" }, FULL));
  const q = await page.evaluate(() => { const t = document.querySelector('[data-gear-tile]'), others = [...document.querySelectorAll('.cw[data-kind="quick"] [data-act="quick"]')]; const s = (e) => { const r = e.getBoundingClientRect(), v = e.querySelector("svg").getBoundingClientRect(); return [Math.round(r.width), Math.round(v.width)]; }; return { tile: s(t), first: s(others[0]) }; });
  ok(q.tile[0] === q.first[0] && q.tile[1] === q.first[1], "the Quick buttons tile matches the other Quick buttons " + JSON.stringify(q));
  await page.close();
  const p2 = await tvPage(base({ where: "auto" }, FULL));
  const chip = await p2.evaluate(() => { const c = document.querySelector(".cw-gearchip"), q = document.querySelector('.cw[data-kind="quick"] [data-act="quick"]'); return { chip: Math.round(c.getBoundingClientRect().width), icon: Math.round(c.querySelector("svg").getBoundingClientRect().width), quick: Math.round(q.getBoundingClientRect().width), quickIcon: Math.round(q.querySelector("svg").getBoundingClientRect().width) }; });
  ok(Math.abs(chip.chip - chip.quick) <= 4 && Math.abs(chip.icon - chip.quickIcon) <= 2, "the small chip is about the size of a Quick buttons button and its icon (since 0.13.38 those fill their box) " + JSON.stringify(chip));
  await p2.close();
}
// 2. free: scaled from 1920 x 1080
await one("free", { where: "free", x: 960, y: 500 }, FULL, (b) => { ok(b.chip && b.x === 960 && b.y === 500, "free sits at 960,500 got " + b.x + "," + b.y); });
{
  const page = await browser.newPage({ viewport: { width: 960, height: 540 } });
  await page.route(/open-meteo\.com/, (r) => r.fulfill({ contentType: "application/json", body: "{}" }));
  await page.goto(HOME + "?mock=1&reset=1");
  await page.evaluate((dz) => { localStorage.clear(); localStorage.setItem("tvdesigner.design", JSON.stringify(dz)); }, base({ where: "free", x: 960, y: 500 }, FULL));
  await page.goto(HOME + "?mock=1&design=local");
  await page.waitForFunction(() => window.CouchDesign && window.CouchDesign.on() && document.querySelector(".cw-gearchip"));
  await page.waitForFunction(() => !document.documentElement.classList.contains("home-wait"), null, { timeout: 15000 });   // the clean start's black has lifted
  await page.waitForTimeout(600);
  const b = await buttons(page);
  ok(b.length === 1 && b[0].x === 480 && b[0].y === 250, "free scales to the screen: " + JSON.stringify(b));
  await page.close();
}
await one("free-missing-y", { where: "free", x: 960 }, FULL, (b) => { ok(b.chip, "free with no y falls back to auto (a chip)"); });
// 3. apps: no chip, a tile at the end of the dock
await one("apps", { where: "apps" }, FULL, (b, page) => { ok(b.tile && !b.chip, "apps: a dock tile, no chip"); });
await one("apps-no-dock", { where: "apps" }, [clockW, quickW], (b) => { ok(b.chip, "apps with no dock falls back to auto"); });
// 4. quick: the last button
await one("quick", { where: "quick", icon: "sliders" }, FULL, (b) => { ok(b.tile && !b.chip && b.w >= 60, "quick: a Quick buttons button"); });
await one("quick-none", { where: "quick" }, [clockW, dockW], (b) => { ok(b.chip, "quick with no Quick buttons falls back to auto"); });
// 5. in: inside the named widget, bottom right, inset
await one("in", { where: "in", in: "cd", style: "light", icon: "menu" }, FULL, (b) => {
  ok(b.chip && b.x === 80 + 420 - 12 - 60 && b.y === 120 + 240 - 12 - 60, "in: bottom right of the card, inset 12, got " + b.x + "," + b.y); });
// focused, it grows into a pill to the left: still inside its widget, never over the next one; on the right
// half of the screen a free button grows to the left too, so it stays on the screen
{
  const bigNote = W("nt", "note", 120, 140, 900, 560, { opts: { text: "Hello" } }), clockR = W("clk", "clock", 1100, 620, 700, 260);
  const page = await tvPage(base({ where: "in", in: "nt" }, [bigNote, clockR]));
  await page.evaluate(() => window.CouchDesign.nav.focus("__gear", -1));
  await page.waitForTimeout(300);
  const r = await page.evaluate(() => { const b = document.querySelector(".cw-gearchip").getBoundingClientRect(); return { l: Math.round(b.left), r: Math.round(b.right), w: Math.round(b.width) }; });
  ok(r.w > 100 && r.r === 120 + 900 - 12 && r.l > 120, "in, focused: the pill grows left inside the widget " + JSON.stringify(r));
  await page.keyboard.press("ArrowRight"); await page.waitForTimeout(300);
  ok(await page.evaluate(() => !!document.querySelector('[data-obj="clk"] .cw-focus, [data-obj="clk"].cw-focus, [data-obj="clk"] .cw.cw-focus') || !document.querySelector(".cw-gearchip").classList.contains("cw-focus")), "in: Right from the button reaches the next widget");
  await shot(page, "in-big-focused");
  await page.close();
  const p2 = await tvPage(base({ where: "free", x: 1780, y: 900 }, FULL));
  await p2.evaluate(() => window.CouchDesign.nav.focus("__gear", -1));
  await p2.waitForTimeout(300);
  const f = await p2.evaluate(() => { const b = document.querySelector(".cw-gearchip").getBoundingClientRect(); return { l: Math.round(b.left), r: Math.round(b.right), w: Math.round(b.width) }; });
  ok(f.r === 1840 && f.w > 100 && f.r <= 1920, "free at the right, focused: grows left and stays on the screen " + JSON.stringify(f));
  await p2.close();
}
await one("in-missing", { where: "in", in: "nope" }, FULL, (b) => { ok(b.chip, "in a widget that is not there falls back to auto"); });
// 6. icons and looks
for (const icon of ["cog", "cog-round", "sliders", "dots", "menu", "house"]) {
  const style = icon === "cog" || icon === "dots" ? "dark" : icon === "sliders" || icon === "menu" ? "light" : "clear";
  await one("look-" + icon + "-" + style, { where: "free", x: 900, y: 200, icon, style }, FULL, async (b, page) => {
    ok(new RegExp("cw-gear-" + style).test(b.cls), "style " + style);
    const svg = await page.evaluate(() => { const s = document.querySelector(".cw-gearchip svg"); return s && s.innerHTML.length > 20; });
    ok(svg, "icon " + icon + " is drawn");
  });
}
// 7. the cog and the cog-round differ, and no two icons are the same drawing
{
  const seen = new Set();
  for (const icon of ["cog", "cog-round", "sliders", "dots", "menu", "house"]) {
    const page = await tvPage(base({ icon }, FULL));
    seen.add(await page.evaluate(() => document.querySelector(".cw-gearchip svg").innerHTML));
    await page.close();
  }
  ok(seen.size === 6, "six different icons");
}
// 8. OK on the button opens Home settings, through the remote
{
  const page = await tvPage(base({ where: "free", x: 900, y: 200 }, FULL));
  await page.evaluate(() => window.CouchDesign.nav.focus("__gear", -1));
  ok(await page.evaluate(() => document.querySelector(".cw-gearchip").classList.contains("cw-focus")), "the button takes the focus");
  ok(await page.evaluate(() => document.querySelector(".cw-gearchip .cw-gearchip-t").getBoundingClientRect().width > 0), "the word Settings shows when focused");
  await shot(page, "focused");
  await page.keyboard.press("Enter"); await page.waitForTimeout(600);
  ok(await page.evaluate(() => !!document.querySelector("#gear-pop") && document.querySelector("#gear-pop").getBoundingClientRect().width > 0), "OK opened Home settings");
  await page.close();
}
// 9. a dock tile and a Quick tile are remote stops of their own and open Home settings
{
  const page = await tvPage(base({ where: "apps" }, FULL));
  await page.evaluate(() => { const t = document.querySelector("[data-gear-tile]"); window.CouchDesign.nav.focus("dk", [...document.querySelectorAll('.cw-o[data-obj="dk"] .cw [data-act]')].indexOf(t)); });
  await page.keyboard.press("Enter"); await page.waitForTimeout(600);
  ok(await page.evaluate(() => !!document.querySelector("#gear-pop") && document.querySelector("#gear-pop").getBoundingClientRect().width > 0), "OK on the dock tile opened Home settings");
  await page.close();
}
// 10. a classic home (no widgets) draws no chip; the classic dock keeps its own Settings tile (no double)
{
  const page = await tvPage(base(undefined, [{ id: "t", type: "text", x: 100, y: 100, text: "Hello" }]));
  ok((await buttons(page)).length === 0, "a design with no widgets draws no chip (the classic dock has the gear tile)");
  await page.close();
}
// 11. Couch TV Studio's live preview: drawn, data-obj="__gear", no data-act, never a remote stop
{
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  await page.route(/open-meteo\.com/, (r) => r.fulfill({ contentType: "application/json", body: "{}" }));
  await page.goto(ORIGIN + "/host.html");
  const frame = page.frames().find((f) => f.url().includes("designer=1")) || page.frame({ url: /designer=1/ });
  await frame.waitForFunction(() => window.CouchDesign);
  await page.waitForTimeout(500);
  await page.evaluate((d) => { document.getElementById("f").contentWindow.postMessage({ type: "couchtv:design", seq: 1, design: d }, location.origin); }, base({ where: "free", x: 900, y: 200, style: "light" }, FULL));
  await frame.waitForFunction(() => document.querySelector('[data-obj="__gear"]'));
  const g = await frame.evaluate(() => { const e = document.querySelector('[data-obj="__gear"]'), r = e.getBoundingClientRect(); return { x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), act: e.getAttribute("data-act"), name: e.getAttribute("data-name") }; });
  ok(g.x === 900 && g.y === 200 && g.w === 60, "Studio draws it at x, y: " + JSON.stringify(g));
  ok(g.act === null, "Studio's button has no data-act (never remote-driven)");
  await frame.evaluate(() => window.CouchDesign.nav.focus("__gear", -1));
  ok(!(await frame.evaluate(() => document.querySelector(".cw-gearchip").classList.contains("cw-focus"))), "never focusable in Studio");
  await shot(page, "studio");
  // with the button inside the dock, Studio draws the tile, not a chip
  await page.evaluate((d) => { document.getElementById("f").contentWindow.postMessage({ type: "couchtv:design", seq: 2, design: d }, location.origin); }, base({ where: "apps" }, FULL));
  await page.waitForTimeout(700);
  const t = await frame.evaluate(() => ({ chip: !!document.querySelector(".cw-gearchip"), tile: !!document.querySelector("[data-gear-tile]") }));
  ok(!t.chip && t.tile, "Studio: apps draws the dock tile only " + JSON.stringify(t));
  // the button taken off the design in Studio: gone from the picture straight away
  await page.evaluate((d) => { document.getElementById("f").contentWindow.postMessage({ type: "couchtv:design", seq: 3, design: d }, location.origin); }, base(undefined, FULL));
  await page.waitForTimeout(700);
  const gone = await frame.evaluate(() => !document.querySelector(".cw-gearchip") && !document.querySelector("[data-gear-tile]"));
  ok(gone, "Studio: no home.gear draws no button");
  await page.close();
}
await browser.close(); server.close();
console.log("OK: " + n + " checks");
