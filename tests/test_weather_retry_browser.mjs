// The home's weather reading (option A: straight from Open-Meteo) recovers from a failed request and is not asked for
// again on every return to the home. A failed first request (the TV woke before its Wi-Fi) used to leave the date
// line without weather until the 30 minute timer, and every Home press asked Open-Meteo again.
// This checks the home in its ?mock preview in a real browser, with Open-Meteo answered by the test, never the internet.
// Needs Playwright (Chromium). Without it the test says so and passes:
//   COUCHTV_PLAYWRIGHT=<a folder whose node_modules has playwright> node tests/test_weather_retry_browser.mjs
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

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".jpg": "image/jpeg",
  ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2" };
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
const READING = { current: { time: "2027-01-02T10:00", temperature_2m: 17.2, weather_code: 3, is_day: 1 } };

const browser = await chromium.launch();
// the home with Open-Meteo answered here: down (aborted) until net.up is set, then one cloudy 17 degree reading
async function home(net) {
  const page = await browser.newPage({ viewport: { width: 960, height: 540 } });
  page.errors = [];
  page.on("pageerror", (e) => page.errors.push(String(e)));
  await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => {
    if (!/open-meteo\.com\/v1\/forecast/.test(route.request().url())) return route.abort();
    net.asked++;
    if (!net.up) return route.abort("internetdisconnected");
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(READING) });
  });
  await page.clock.install();
  await page.goto(BASE + "?mock=1&reset=1");
  await page.evaluate(() => localStorage.clear());
  await page.goto(BASE + "?mock=1&offline=1&wxlive=1&look=night&scenes=golden&people=0");
  await page.waitForFunction(() => window.tv && document.getElementById("date") && document.getElementById("date").textContent.length > 0);
  await page.waitForTimeout(1500);
  return page;
}
const shows = (page) => page.evaluate(() => /17°/.test(document.getElementById("date").textContent));
async function trips(page, k) { for (let i = 0; i < k; i++) { await page.evaluate(() => { tv.pause(); tv.resume(); }); await page.waitForTimeout(100); } await page.waitForTimeout(500); }

try {
  // 1. Down at start: asked again 15 s later, without waiting for the 30 minute timer
  let net = { asked: 0, up: false };
  let page = await home(net);
  ok(net.asked >= 1 && !(await shows(page)), "the first reading failed and the date line has no weather (asked " + net.asked + ")");
  net.up = true;
  const before = net.asked;
  await page.clock.fastForward(16000);
  await page.waitForTimeout(800);
  ok(net.asked > before, "a failed reading is asked for again within 16 s (" + before + " then " + net.asked + ")");
  ok(await shows(page), "the date line shows the weather once the network answers");

  // 2. Fresh reading: returns to the home ask nothing more
  const got = net.asked;
  await trips(page, 5);
  ok(net.asked === got, "5 returns to the home within 10 minutes ask Open-Meteo nothing more (" + got + " then " + net.asked + ")");
  ok(await shows(page), "the weather still shows after those returns");

  // 3. An old reading: the next return asks again
  await page.clock.fastForward("11:00");
  await page.waitForTimeout(300);
  const old = net.asked;
  await trips(page, 1);
  ok(net.asked === old + 1, "a return 11 minutes after the last reading asks once (" + old + " then " + net.asked + ")");
  ok(page.errors.length === 0, "no page errors: " + page.errors.join("; "));
  await page.close();

  // 4. Down at start, then the network comes back: asked at once, before the 15 s retry
  net = { asked: 0, up: false };
  page = await home(net);
  net.up = true;
  const down = net.asked;
  await page.evaluate(() => window.dispatchEvent(new Event("online")));
  await page.waitForTimeout(800);
  ok(net.asked === down + 1 && (await shows(page)), "the network coming back asks at once (" + down + " then " + net.asked + ")");

  // 5. Down for good: the retries slow down (15 s, 1 min, then every 5 min), one at a time
  net.up = false;
  await page.evaluate(() => window.dispatchEvent(new Event("online")));   // a reading is fine now: this asks nothing
  await page.waitForTimeout(300);
  ok(net.asked === down + 1, "the network coming back asks nothing when the last reading was good");
  await page.close();

  net = { asked: 0, up: false };
  page = await home(net);
  const start = net.asked;
  await page.clock.fastForward(16000); await page.waitForTimeout(300);
  await page.clock.fastForward(61000); await page.waitForTimeout(300);
  const two = net.asked - start;
  await page.clock.fastForward(50000); await page.waitForTimeout(300);
  ok(two === 2 && net.asked - start === 2, "two retries in the first 77 s, then none for the next 50 s (" + two + ", " + (net.asked - start) + ")");
  await page.clock.fastForward(300000); await page.waitForTimeout(300);
  ok(net.asked - start === 3, "the third retry comes 5 minutes after the second (" + (net.asked - start) + ")");
  ok(page.errors.length === 0, "no page errors: " + page.errors.join("; "));
  await page.close();
  console.log("OK " + n + " checks");
} finally {
  await browser.close();
  server.close();
}
