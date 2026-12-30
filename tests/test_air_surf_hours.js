// Air quality and Surf for a town in another time zone: "the next 12 hours" start at the hour it is there. They
// started at this TV's own hour, so on a TV in London the first bar for Sydney, "Now", was one in the morning.
// Open-Meteo's answers for Sydney and Bondi, saved on 30 December 2026 at 01:02 UTC, noon there.
// Run: node tests/test_air_surf_hours.js   (it sets TZ itself)
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { fixedDate } = require("./fake-dom");

const app = fs.readFileSync(path.join(__dirname, "../tv-home/web/app.js"), "utf8").replace(/\r\n/g, "\n");
const part = (re) => { const m = app.match(re); assert(m, "app.js has " + re); return m[0]; };
const src = [part(/^  function wxNowAt\(.*$/m), part(/^  function wxAt\(.*$/m), part(/^  function airFor\(p\) \{[\s\S]*?^  \}/m), part(/^  function surfFor\(p\) \{[\s\S]*?^  \}/m), "({ airFor: airFor, surfFor: surfFor })"].join("\n");

const time = Array.from({ length: 48 }, (_, i) => "2026-12-" + (i < 24 ? "30" : "31") + "T" + ("0" + i % 24).slice(-2) + ":00");
const EU = [25, 24, 28, 30, 31, 31, 30, 29, 29, 35, 50, 61, 57, 43, 41, 40, 37, 37, 38, 39, 40, 40, 40, 38, 37, 35, 34, 34, 34, 34, 35, 36, 41, 41, 42, 41, 40, 38, 37, 36, 37, 36, 37, 37, 35, 36, 34, 29];
const US = [63, 61, 60, 59, 58, 57, 56, 55, 54, 54, 53, 53, 53, 53, 53, 53, 53, 53, 53, 53, 53, 54, 54, 55, 55, 56, 57, 57, 57, 57, 57, 57, 58, 58, 59, 59, 60, 60, 60, 60, 60, 60, 59, 59, 59, 59, 59, 59];
const WAVE = [0.82, 0.82, 0.8, 0.8, 0.82, 0.82, 0.82, 0.8, 0.8, 0.78, 0.74, 0.72, 0.74, 0.76, 0.78, 0.86, 0.96, 1.04, 1.08, 1.12, 1.16, 1.16, 1.18, 1.18, 1.2, 1.2, 1.22, 1.2, 1.2, 1.18, 1.16, 1.12, 1.1, 1.06, 1.02, 0.98, 0.96, 0.94, 0.92, 0.9, 0.9, 0.88, 0.86, 0.84, 0.82, 0.82, 0.8, 0.8];
const answer = (url) => /air-quality/.test(url) ? { current: { time: "2026-12-30T12:00", european_aqi: 57, us_aqi: 53 }, hourly: { time, european_aqi: EU, us_aqi: US } }
  : /marine/.test(url) ? { current: { time: "2026-12-30T12:15", wave_height: 0.74, wave_period: 6.1, wave_direction: 82 }, hourly: { time, wave_height: WAVE } }
    : { current: { time: "2026-12-30T12:15", wind_speed_10m: 14, wind_direction_10m: 60 } };

(async () => {
  let n = 0;
  // the TV at home in Sydney, then the same moment on TVs behind it, on the day before, and ahead of it
  for (const tz of ["Australia/Sydney", "Europe/London", "America/Los_Angeles", "Pacific/Auckland"]) {
    process.env.TZ = tz;
    const D = fixedDate(Date);
    D.set(Date.UTC(2026, 11, 30, 1, 2));
    const box = vm.runInNewContext(src, { Date: D, fetch: (url) => Promise.resolve({ json: () => Promise.resolve(answer(url)) }) });
    const p = { lat: -33.87, lon: 151.21, timezone: "Australia/Sydney" }, air = await box.airFor(p), surf = await box.surfFor(p);
    const same = (a, b, m) => { assert.deepStrictEqual(JSON.parse(JSON.stringify(a)), b, "a TV in " + tz + ": " + m); n++; };
    same(air.hourly, EU.slice(12, 24), "the air from noon in Sydney");
    same(air.usHourly, US.slice(12, 24), "and on the American scale");
    same(surf.hourly, WAVE.slice(12, 24), "the swell from noon in Sydney");
    same([air.hourly[0], surf.hourly[0]], [air.aqi, surf.wave], "the first hour is the reading beside it");
  }
  console.log("ok: " + n + " checks");
})().catch((e) => { console.error(e); process.exit(1); });
