// Home settings, Remote and buttons, "Show apps not made for TV" (ST.other_apps), in a real browser with
// mock.js standing in for the TV's app list (OtherApps.kt decides it on a TV: OtherAppsTest, AppListCostTest): off
// by default; on, the app is in More apps (never pushed into the dock, no New dot); still on after a restart; off
// gives the same list and saved order back.
// Needs Playwright (Chromium). Without it the test says so and passes:
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_other_apps_browser.mjs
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

const browser = await chromium.launch();
const errors = [];
const INSTALLER = "com.example.installer";
async function home(page) {
  await page.goto(BASE + "?mock=1");
  await page.waitForFunction(() => window.tv && document.getElementById("date") && document.getElementById("date").textContent.length > 0);
  await page.waitForFunction(() => !document.documentElement.classList.contains("home-wait"), null, { timeout: 15000 });
  await page.waitForTimeout(700);
}
const press = async (page, k, ms) => { await page.keyboard.press(k); await page.waitForTimeout(ms || 120); };
const rows = (page) => page.evaluate(() => [...document.querySelectorAll("#set-rows .srow")].map((e) => e.textContent.trim()));
const kept = (page, k) => page.evaluate((key) => JSON.parse(localStorage.getItem("mock:" + key) || "null"), k);
const focus = (page) => page.evaluate(() => (document.querySelector("#set-rows .srow.focus") || {}).textContent || "");

const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
page.on("pageerror", (e) => errors.push(String(e)));
await page.goto(BASE + "?mock=1&reset=1");
await page.evaluate(() => localStorage.clear());
await home(page);

const settings = async () => {
  await page.evaluate(() => window.tv.settingsKey());
  await page.waitForTimeout(250);
  await press(page, "Enter", 500);
  for (let i = 0; i < 6 && !/buttons/.test(await page.textContent("#set-secs .ssec.focus")); i++) await press(page, "ArrowDown");
  await press(page, "ArrowRight");
};
const toSwitch = async (dir) => { for (let i = 0; i < 80 && !/not made for TV/.test(await focus(page)); i++) await press(page, dir, 40); };
const appRows = async () => (await rows(page)).filter((r) => /(On home|More apps|Hidden)$/.test(r));

await settings();
const before = await appRows();
ok(before.length > 10 && !before.some((r) => /App installer/.test(r)), "off by default: the app is not listed");
await toSwitch("ArrowDown");
ok(/Off/.test(await focus(page)), "the switch is there and off: " + await focus(page));

await press(page, "Enter", 400);
ok(/On/.test(await focus(page)), "OK switches it on: " + await focus(page));
await page.waitForTimeout(900);   // the list scrolls smoothly
const at = await page.evaluate(() => { const r = document.querySelector("#set-rows .srow.focus").getBoundingClientRect(); return [r.top, r.bottom]; });
ok(at[0] > 150 && at[1] < 960, "the switch is still on the screen after the list grew " + at);
const on = await appRows();
ok(on.length === before.length + 2 && on.some((r) => /App installer.*More apps/.test(r)), "the app is listed, in More apps");
ok(on.filter((r) => /On home$/.test(r)).join() === before.filter((r) => /On home$/.test(r)).join(), "the dock is as it was");
ok((await kept(page, "tvhome.settings")).s.other_apps === true, "the choice is kept");
await page.screenshot({ path: path.join(process.env.SHOTS || "/tmp", "other-apps-on.png") });

await home(page);   // a restart
ok(!((await kept(page, "tvhome.apps.new")) || []).includes(INSTALLER), "no New dot for it");
await settings();
ok((await appRows()).some((r) => /App installer/.test(r)), "still on after a restart");

// OK on the app moves it (hidden, then home): the saved order now names it
for (let i = 0; i < 80 && !/^App installer(?!s)/.test(await focus(page)); i++) await press(page, "ArrowDown", 40);
await press(page, "Enter", 200); await press(page, "Enter", 400);
ok((await kept(page, "tvhome.order.tv")).packages.includes(INSTALLER), "moved like any other app: it is in the saved order");

await toSwitch("ArrowUp");
await press(page, "Enter", 400);
const off = await appRows();
ok(!off.some((r) => /App installer|System update/.test(r)), "off: not listed");
ok(off.length === before.length, "off: as many apps as before (" + off.length + ")");
ok(!(await kept(page, "tvhome.order.tv")).packages.some((p) => /^com\.example\./.test(p)), "off: out of the saved order too");
ok((await kept(page, "tvhome.settings")).s.other_apps === undefined, "off is kept");

ok(errors.length === 0, "no page errors: " + errors.join("; "));
await browser.close();
server.close();
console.log("Show apps not made for TV browser test passed (" + n + " checks).");
