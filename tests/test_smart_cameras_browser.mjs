// The cameras on the Smart home screen (smarthome.js), on the real TV page with the pretend Home Assistant
// in mock.js (?mock=1&ha=1, two made-up cameras that draw their own stills; no real camera anywhere):
//  - the screen has a Cameras row after the scenes, each camera's still shows and is asked again every 2 seconds;
//  - down reaches the cameras, OK shows one on the whole screen, left and right go to the next, Back goes back;
//  - closing the screen stops asking for stills; ?ha=scenes (no cameras) has no Cameras row;
//  - cameras alone (no rooms, no scenes) still give the Smart home tile.
// Needs Playwright (Chromium); without it the test says so and passes:
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_smart_cameras_browser.mjs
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
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };

console.log("Running Smart home camera tests...");
const browser = await chromium.launch();
async function page(q) {
  const pg = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  pg.errors = [];
  pg.on("pageerror", (e) => pg.errors.push(String(e)));
  await pg.goto(BASE + "?mock=1&offline=1&" + q);
  await pg.waitForFunction(() => window.smartHome && window.TVHA);
  await pg.waitForTimeout(600);
  // count every still the screen asks for
  await pg.evaluate(() => {
    window.__stills = 0;
    var real = window.TVHA.request;
    window.TVHA.request = function (id, action, entity, value) { if (action === "still") window.__stills++; return real.apply(this, arguments); };
  });
  return pg;
}
const state = (pg) => pg.evaluate(() => ({
  heads: [].map.call(document.querySelectorAll("#smart .sh-head"), (e) => e.textContent),
  cams: [].map.call(document.querySelectorAll("#smart .sh-cam b"), (e) => e.textContent),
  pics: document.querySelectorAll("#smart .sh-cam img[data-cam]").length,
  focus: (document.querySelector("#smart .sh-cam.focus b") || {}).textContent || "",
  big: (document.querySelector("#smart .sh-big b") || {}).textContent || "",
  bigPic: !!document.querySelector("#smart .sh-big img[data-cam]"),
  open: window.smartHome.isOpen()
}));

// 1. the Cameras row, its stills, and the whole screen picture
{
  const pg = await page("ha=1");
  ok(await pg.evaluate(() => window.smartHome.available()), "the tile shows");
  await pg.evaluate(() => window.smartHome.open());
  await pg.waitForTimeout(2600);
  let s = await state(pg);
  ok(s.heads.indexOf("Cameras") === s.heads.length - 1, "Cameras is the last row: " + s.heads.join(", "));
  ok(s.cams.join("|") === "Backyard|Driveway", "both cameras listed: " + s.cams.join("|"));
  ok(s.pics === 2, "both stills drawn: " + s.pics);
  const first = await pg.evaluate(() => window.__stills);
  ok(first >= 2, "stills asked: " + first);
  await pg.waitForTimeout(2300);
  const again = await pg.evaluate(() => window.__stills);
  ok(again >= first + 2, "asked again within 2 seconds: " + first + " then " + again);
  // the img is updated in place, not the whole screen
  ok(await pg.evaluate(() => { var a = document.querySelector("#smart .sh-cam img"); a.__mark = 1; return new Promise((r) => setTimeout(() => r(document.querySelector("#smart .sh-cam img").__mark === 1), 2300)); }), "a new still keeps the same picture element");
  // down until the cameras have the focus
  for (let i = 0; i < 6 && !(await state(pg)).focus; i++) { await pg.evaluate(() => window.smartHome.move(0, 1)); await pg.waitForTimeout(80); }
  s = await state(pg);
  ok(s.focus === "Backyard", "down reaches the first camera: " + s.focus);
  ok(await pg.evaluate(() => { var r = document.querySelector("#smart .sh-cam.focus").getBoundingClientRect(); return r.top >= 0 && r.bottom <= 1080; }), "the focused camera is on the screen");
  await pg.evaluate(() => window.smartHome.move(1, 0));
  ok((await state(pg)).focus === "Driveway", "right moves along the cameras");
  await pg.evaluate(() => window.smartHome.move(-1, 0));
  await pg.evaluate(() => window.smartHome.ok());
  await pg.waitForTimeout(400);
  s = await state(pg);
  ok(s.big === "Backyard" && s.bigPic, "OK shows the camera on the whole screen: " + JSON.stringify(s));
  ok(s.cams.length === 0, "the grid is not drawn behind it");
  await pg.evaluate(() => window.smartHome.move(1, 0));
  await pg.waitForTimeout(300);
  ok((await state(pg)).big === "Driveway", "right goes to the next camera");
  await pg.evaluate(() => window.smartHome.move(1, 0));
  ok((await state(pg)).big === "Backyard", "and round to the first");
  await pg.evaluate(() => window.smartHome.ok());
  ok((await state(pg)).big === "Backyard", "OK on the whole screen picture does nothing");
  ok(await pg.evaluate(() => window.smartHome.back()) === true, "Back is taken by the whole screen picture");
  s = await state(pg);
  ok(!s.big && s.cams.length === 2 && s.open, "and goes back to the grid, still open");
  ok(await pg.evaluate(() => window.smartHome.back()) === false, "Back on the grid is left to close the screen");
  // the real Back key path in app.js asks back() first
  ok(fs.readFileSync(path.join(ROOT, "tv-home/web/app.js"), "utf8").includes('if (zone === "smart") { if (window.smartHome.back && window.smartHome.back()) return; closeSmart();'), "app.js asks back() before closing");
  // closed: nothing more is asked
  await pg.evaluate(() => window.smartHome.close());
  await pg.waitForTimeout(600);
  const shut = await pg.evaluate(() => window.__stills);
  await pg.waitForTimeout(4500);
  ok(await pg.evaluate(() => window.__stills) === shut, "closed: no more stills");
  ok(pg.errors.length === 0, "no page errors: " + pg.errors.join("; "));
  await pg.close();
}

// 2. no cameras: no Cameras row, and no stills asked
{
  const pg = await page("ha=scenes");
  await pg.evaluate(() => window.smartHome.open());
  await pg.waitForTimeout(2500);
  const s = await state(pg);
  ok(s.heads.indexOf("Cameras") < 0 && s.cams.length === 0, "no Cameras row without cameras: " + s.heads.join(", "));
  ok(await pg.evaluate(() => window.__stills) === 0, "no stills asked");
  ok(pg.errors.length === 0, "no page errors: " + pg.errors.join("; "));
  await pg.close();
}

// 3. cameras alone give the tile and a screen
{
  const pg = await page("ha=1");
  await pg.evaluate(() => {
    var real = window.TVHA.info;
    window.TVHA.info = function () { var o = JSON.parse(real()); o.climate = []; o.scenes = []; return JSON.stringify(o); };
    window.smartHome.reload();
  });
  ok(await pg.evaluate(() => window.smartHome.available()), "cameras alone give the Smart home tile");
  await pg.evaluate(() => window.smartHome.open());
  await pg.waitForTimeout(2600);
  const s = await state(pg);
  ok(s.heads.join("|") === "Cameras" && s.focus === "Backyard", "only the cameras, the first in focus: " + JSON.stringify(s));
  await pg.evaluate(() => window.smartHome.ok());
  ok((await state(pg)).big === "Backyard", "OK opens it");
  await pg.evaluate(() => { window.smartHome.back(); window.smartHome.close(); });
  ok(pg.errors.length === 0, "no page errors: " + pg.errors.join("; "));
  await pg.close();
}

// 4. every language has the new words
{
  const src = fs.readFileSync(path.join(ROOT, "tv-home/web/i18n.js"), "utf8");
  for (const k of ["sh_cameras", "sh_cam_wait", "sh_cam_none", "sh_cam_hint"]) {
    const count = (src.match(new RegExp("\\b" + k + ": ", "g")) || []).length;
    ok(count === (src.match(/\bsh_scenes: /g) || []).length, k + " is in every language that has sh_scenes: " + count);
  }
}

await browser.close();
server.close();
console.log("Smart home camera tests passed (" + n + " checks).");
