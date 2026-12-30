// A weather or sun widget with a town of its own on the far side of the world: day is when it is day there. The
// sun was worked out for this TV's date, so from 6:45 in the evening until midnight in London, a bright morning
// in Sydney was drawn as night.
// Sunrise and sunset from Open-Meteo, 30 December 2026 (https://api.open-meteo.com/v1/forecast?latitude=-33.87
// &longitude=151.21&daily=sunrise,sunset&timezone=Australia/Sydney). Run: node tests/test_far_town_day.js
const assert = require("assert");
const K = require("./web-widgets-kit");

const TOWNS = [
  { name: "Sydney", lat: -33.87, lon: 151.21, timezone: "Australia/Sydney", rise: "2026-12-29T18:45Z", set: "2026-12-30T09:08Z" },
  { name: "Los Angeles", lat: 34.05, lon: -118.24, timezone: "America/Los_Angeles", rise: "2026-12-30T14:58Z", set: "2026-12-31T00:53Z" }
];
const H = 3600000;
let n = 0;
const wrong = [];
for (const tz of ["Europe/London", "America/Los_Angeles", "Australia/Sydney"]) {
  process.env.TZ = tz;
  for (const t of TOWNS) {
    const rise = Date.parse(t.rise), set = Date.parse(t.set), town = { name: t.name, lat: t.lat, lon: t.lon, timezone: t.timezone };
    // every half hour from three hours before sunrise until three hours after sunset
    for (let at = rise - 3 * H; at < set + 3 * H; at += H / 2) {
      if (Math.min(Math.abs(at - rise), Math.abs(at - set)) < 5 * 60000) continue;   // the short method is good to a few minutes
      const day = at > rise && at < set, W = K.home(at).W, o = (kind) => ({ id: "w", type: "widget", kind, w: 460, h: 460 });
      const env = { wset: { w: { town } }, data: { wxAt: { [t.lat.toFixed(2) + "," + t.lon.toFixed(2)]: { temp: 24, code: 0, is_day: day } } } };
      const dot = (kind) => W.render(o(kind), env).all().some((e) => e.tagName === "CIRCLE" && /^1[34]$/.test(e.getAttribute("r")));   // the sun on its line
      const got = [W.kit.weather(env, Object.assign(o("weather"), { __tv: { town } })).is_day, dot("sun"), dot("solar")];
      n += 3;
      if (got.some((x) => x !== day)) wrong.push(tz + ", " + t.name + " " + new Date(at).toISOString() + ": " + got.join(" "));
    }
  }
}
assert.deepStrictEqual(wrong, [], wrong.length + " half hours are day when it is night there, or night when it is day");
console.log("ok: " + n + " checks");
