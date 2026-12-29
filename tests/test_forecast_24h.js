// A home on the 24 hour clock tells the forecast's times that way too: "13:00", not "1pm", and "Rain from
// 13:20", not "Rain from 1:20". The clocks, the Agenda and the preview in Couch TV Studio already did; the
// Hourly, Rain soon, UV and Sun widgets and the full forecast did not. A 12 hour home reads as before.
// Run: node tests/test_forecast_24h.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { fakeDocument, fixedDate } = require("./fake-dom");

const D = fixedDate(Date);
const box = { document: fakeDocument(), Date: D, setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {}, console };
box.window = box;
vm.createContext(box);
vm.runInContext(fs.readFileSync(path.join(__dirname, "../tv-home/web/widgets.js"), "utf8"), box);
const W = box.window.CouchWidgets, kit = W.kit;
let n = 0;
const same = (a, b, m) => { assert.deepStrictEqual(JSON.parse(JSON.stringify(a)), b, m); n++; };

// 11:20 in the morning on 18 June: rain in two hours, UV 3 or more from 11 to 16, the sun up from 4:47 to 21:22
const pad = (x) => ("0" + x).slice(-2), DAY = "2026-06-18";
D.set(new D(2026, 5, 18, 11, 20));
const UV = { 11: 4, 12: 5, 13: 6, 14: 6, 15: 5, 16: 3 };
const weather = { temp: 19, code: 3, is_day: true,
  hourly: Array.from({ length: 12 }, (_, i) => ({ time: DAY + "T" + pad(11 + i) + ":00", temp: 19, code: i === 2 ? 61 : 3, uv: UV[11 + i] || 0 })),
  daily: [{ date: DAY, code: 61, hi: 22, lo: 12, sunrise: DAY + "T04:47", sunset: DAY + "T21:22" }],
  rain15: [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0] };
const env = (clock24, more) => ({ demo: false, clock24, data: Object.assign({ weather }, more) });

const h24 = kit.weather(env(true)), h12 = kit.weather(env(false));
same(h24.hourly.slice(0, 4).map((h) => h[0]), ["Now", "12:00", "13:00", "14:00"], "24 hour: the Hourly widget");
same(h12.hourly.slice(0, 4).map((h) => h[0]), ["Now", "12pm", "1pm", "2pm"], "12 hour: as before");
same(h24.hours.slice(9).map((h) => h.t), ["20:00", "21:00", "22:00"], "24 hour: the next 24 hours in the full forecast");
same(h12.hours.slice(9).map((h) => h.t), ["8pm", "9pm", "10pm"]);
same([h24.days[0].rise, h24.days[0].set, h24.sunrise, h24.sunset], ["04:47", "21:22", "04:47", "21:22"], "24 hour: sunrise and sunset");
same([h12.days[0].rise, h12.days[0].set, h12.sunrise, h12.sunset], ["4:47", "9:22", "4:47", "9:22"]);
same([h24.rainFrom, h12.rainFrom], ["13:20", "1:20"], "when the rain comes");
same([kit.uvLine(h24), kit.uvLine(h12)], ["Sun protection until 16:00", "Sun protection until 4:00pm"], "the UV");

// the sun, worked out from the town's place (Sydney, whatever zone this computer is in)
const sydney = { name: "Sydney", lat: -33.87, lon: 151.21, timezone: "Australia/Sydney" };
const sun = (kind, h, clock24) => W.render({ id: "s", type: "widget", kind, size: "small", w: 460, h },
  Object.assign(env(clock24), { wset: { s: { town: sydney } } })).textContent;
for (const kind of ["sun", "solar"]) for (const h of [460, 140]) {
  const a = sun(kind, h, true), b = sun(kind, h, false);
  same(/06:5\d/.test(a) && /16:5\d/.test(a) && !/\d[ap]m/.test(a), true, "24 hour: " + kind + ": " + a);
  same(/[^0-9]6:5\dam/.test(b) && /[^0-9]4:5\dpm/.test(b), true, "12 hour, as before: " + kind + ": " + b);
}

// and as it is drawn
const draw = (kind, clock24) => W.render({ id: "x", type: "widget", kind, size: "wide", w: 900, h: 460 }, env(clock24)).textContent;
same(/13:00/.test(draw("hourly", true)) && !/\d[ap]m/.test(draw("hourly", true)), true, "the Hourly widget on a 24 hour home has no am or pm: " + draw("hourly", true));
same(/Rain from 13:20/.test(draw("rain", true)), true, "Rain soon: " + draw("rain", true));

console.log("ok: " + n + " checks");
