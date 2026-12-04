// The phone remote, in a real browser at a phone's size, against the built remote and a pretend bridge:
//   - "design_store": "" in config.json: the TV sheet has no Send a design and no couch-tv Studio link,
//     while Type on the TV and Scene stay. Without it, Send a design shows as before.
//   - the household's own cards (/api/custom-cards) that open an app show under "Ideas for tonight"
//     on Watch, and a tap sends /api/launch with the card's app (and contentTarget when set) for the
//     TV this phone drives. A TV whose app list says that app is not installed shows no row for it.
// Needs Playwright and a built remote. REMOTE_DIST=<a built remote/dist>; without it the remote is built
// here with vite when remote/node_modules has it, else the test says so and passes.
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_remote_shortcuts_browser.mjs
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import http from "node:http";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = process.env.COUCHTV_ROOT || path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
let chromium;
try { chromium = createRequire(path.join(process.env.COUCHTV_PLAYWRIGHT || process.cwd(), "package.json"))("playwright").chromium; }
catch (e) { console.log("SKIP: Playwright is not installed (set COUCHTV_PLAYWRIGHT to a folder that has it)"); process.exit(0); }
let DIST = process.env.REMOTE_DIST;
if (!DIST) {
  const vite = path.join(ROOT, "remote", "node_modules", "vite", "bin", "vite.js");
  if (!fs.existsSync(vite)) { console.log("SKIP: no built remote (set REMOTE_DIST) and no vite in remote/node_modules"); process.exit(0); }
  DIST = fs.mkdtempSync(path.join(os.tmpdir(), "couchtv-remote-"));
  execFileSync(process.execPath, [vite, "build", path.join(ROOT, "remote"), "--outDir", DIST, "--emptyOutDir", "--logLevel", "error"], { stdio: "inherit" });
}

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".png": "image/png", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json" };
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(req.url.split("?")[0]);
  if (p === "/" || !path.extname(p)) p = "/index.html";
  const f = path.join(DIST, path.normalize(p).replace(/^(\.\.[/\\])+/, ""));
  if (!f.startsWith(DIST) || !fs.existsSync(f)) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": TYPES[path.extname(f)] || "application/octet-stream" });
  fs.createReadStream(f).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const BASE = "http://127.0.0.1:" + server.address().port + "/";

let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) { passed++; return; } fails.push(m); console.log("FAIL " + m); };

const CARDS = [
  { title: "Fantus", subtitle: "DRTV", app: "lg.dk.dr.drtv.webos2",
    contentTarget: "https://www.dr.dk/drtv/serie/fantus-og-maskinerne_278022" },
  { title: "Paw Patrol", subtitle: "SkyShowtime", app: "lg.com.skyshowtime.tv" },
  { title: "Solar today", value: "18.4 kWh" },   // display only: no app, no link, so no shortcut
];

const browser = await chromium.launch();
async function remote(config, tvId = "tv2") {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true });
  const errors = []; page.on("pageerror", (e) => errors.push(String(e))); page.errors = errors;
  const sent = [];
  const tvs = [{ id: "lounge", name: "Stue", kind: "lg", paired: true }, { id: "tv2", name: "Soveværelse", kind: "lg", paired: true }];
  await page.route("**/api/**", async (r) => {
    const u = new URL(r.request().url()), p = u.pathname, m = r.request().method();
    const json = (o, s) => r.fulfill({ status: s || 200, contentType: "application/json", body: JSON.stringify(o) });
    if (m === "POST") { let b = {}; try { b = JSON.parse(r.request().postData() || "{}"); } catch (e) {} sent.push([p, b]); }
    if (p === "/api/events") return r.fulfill({ status: 200, contentType: "text/event-stream", body: "" });
    if (p === "/api/tvs") return json({ ok: true, tvs, default: "lounge" });
    if (p === "/api/config") return json({ ok: true, people: [], tvs, default_tv: "lounge", home: {}, ...config });
    if (p === "/api/custom-cards") return json({ ok: true, cards: CARDS });
    if (p === "/api/now") return json({ ok: true, tv_connected: true, power: "on", app: { id: "home", name: "Couch TV" } });
    if (p === "/api/apps") {
      const tv = u.searchParams.get("tv") || "lounge";
      return json({ ok: true, apps: [
        { id: "lg-skyshowtime", name: "SkyShowtime", package: "lg.com.skyshowtime.tv", installed: tv === "tv2" },
        { id: "drtv", name: "DRTV", package: "lg.dk.dr.drtv.webos2", installed: true },
      ] });
    }
    if (p === "/api/screens") return json({ ok: true, screens: [] });
    if (p === "/api/settings") return json({ ok: true, settings: {} });
    if (p === "/api/launch") return json({ ok: true, app: { name: "SkyShowtime" } });
    return json({ ok: true, items: [], picks: [], continue: [] });
  });
  await page.goto(BASE);
  await page.evaluate((id) => { localStorage.setItem("tv.who", "both"); localStorage.setItem("tv.tv", id); }, tvId);
  await page.goto(BASE);
  await page.waitForTimeout(1200);
  page.sent = sent;
  return page;
}
const openSheet = async (page) => { await page.click("button[aria-label='More controls']"); await page.waitForTimeout(500); };

try {
  {
    const page = await remote({ design_store: "" });
    await openSheet(page);
    ok(await page.locator(".design-send").count() === 0, "design_store \"\": no Send a design part");
    ok(await page.locator("a", { hasText: "couch-tv Studio" }).count() === 0, "and no couch-tv Studio link");
    ok(await page.getByRole("button", { name: "Next scene" }).count() === 1, "Scene stays");
    ok(await page.getByPlaceholder("For a search box on the TV").count() >= 1, "Type on the TV stays");
    await page.keyboard.press("Escape");
    await page.waitForTimeout(400);

    const ideas = page.locator("h3", { hasText: "Ideas for tonight" });
    ok(await ideas.count() === 1, "Ideas for tonight section");
    const short = page.locator(".row-btn.shortcut");
    ok(await short.count() === 2, "two idea cards with an installed app (" + await short.count() + ")");
    ok(/Paw Patrol/.test(await short.nth(1).textContent()) && /SkyShowtime/.test(await short.nth(1).textContent()), "Paw Patrol / SkyShowtime");
    await short.nth(1).evaluate((b) => b.click());
    await page.waitForTimeout(400);
    const launch = page.sent.filter((s) => s[0] === "/api/launch").pop();
    ok(launch && launch[1].app === "lg.com.skyshowtime.tv" && launch[1].tv === "tv2",
      "a tap opens SkyShowtime on the TV this phone drives (" + JSON.stringify(launch) + ")");
    await short.nth(0).evaluate((b) => b.click());
    await page.waitForTimeout(400);
    const fantus = page.sent.filter((s) => s[0] === "/api/launch" && s[1].app === "lg.dk.dr.drtv.webos2").pop();
    ok(fantus && fantus[1].contentTarget && /fantus-og-maskinerne/.test(fantus[1].contentTarget),
      "Fantus tap sends contentTarget (" + JSON.stringify(fantus) + ")");
    ok(page.errors.length === 0, "no page errors (" + page.errors.join(" | ") + ")");
    await page.close();
  }
  {
    const page = await remote({ design_store: "" }, "lounge");
    const short = page.locator(".row-btn.shortcut");
    ok(await short.count() === 1, "lounge without SkyShowtime: Fantus only (" + await short.count() + ")");
    ok(/Fantus/.test(await short.textContent()), "Fantus still shows when DRTV is installed");
    await page.close();
  }
  {
    const page = await remote({});
    await openSheet(page);
    ok(await page.locator(".design-send").count() === 1, "no design_store setting: Send a design shows as before");
    await page.close();
  }
} finally {
  await browser.close();
  server.close();
}
if (fails.length) { console.log(fails.length + " checks FAILED"); process.exit(1); }
console.log("ok: remote shortcuts tests passed (" + passed + " checks)");
