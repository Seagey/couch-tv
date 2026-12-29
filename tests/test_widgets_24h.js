// The rest of the widgets on a 24 hour home (the forecast is in test_forecast_24h.js): Commute, Doorbell,
// Energy and the demo weather, and what opens from Timers, World clocks, the Agenda, Doorbell, Energy and
// Commute. "Leave by 07:53", not "Leave by 7:53am". A 12 hour home reads as before.
// Run: node tests/test_widgets_24h.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const K = require("./web-widgets-kit");

const at = (h, m) => new Date(2026, 10, 18, h, m || 0).getTime();   // a Wednesday
const T = K.home(at(16, 5)), sb = T.sb, kit = T.W.kit;
let n = 0;
const same = (a, b, m) => { assert.strictEqual(a, b, m); n++; };
const has = (text, want, m) => { for (const w of [].concat(want)) assert.ok(text.includes(w), m + ": \"" + w + "\" in \"" + text + "\""); n++; };
const TWELVE = /\d ?[ap]m\b/i;

const work = { from: { name: "Riverside" }, to: { name: "Parramatta" }, key: "a;b" };
const energy = { ok: true, name: "Solar", total: 18.4, hours: Array.from({ length: 24 }, (_, i) => (i <= 15 ? (i === 13 ? 3 : 1) : null)) };
const ha = { info: { doorbell: true, energy: true }, bell: { ok: true, name: "Front door", at: at(14, 14) }, energy };
const events = [{ title: "Dentist", start: at(9), end: at(10) }, { title: "Swimming", start: at(17, 30), end: at(18, 30) }];
const env = (clock24, demo) => ({ demo: !!demo, clock24, data: { commute: work, web: { commute: { "a;b": { ok: true, at: at(6), v: { minutes: 27, km: 25.5 } } } }, ha, athome: { events } } });
const draw = (kind, clock24, demo, o) => T.W.render(Object.assign({ id: "x", type: "widget", kind, size: "wide", w: 900, h: 460 }, o), env(clock24, demo)).textContent;

// ---- the widgets ----
const drive = { opts: { arrive_h: 18, arrive_m: 30 } };
has(draw("commute", true, false, drive), ["Leave by 17:53", "18:30"], "Commute");
has(draw("commute", false, false, drive), ["Leave by 5:53pm", "6:30pm"], "Commute, 12 hour");
has(draw("commute", true, false, { w: 260, h: 260, opts: drive.opts }), "17:53", "Commute, small");
has(draw("doorbell", true), "14:14", "Doorbell");
has(draw("doorbell", false), "2:14pm", "Doorbell, 12 hour");
has(draw("energy", true), "00:0006:0012:0018:0000:00", "Energy: the hours under the bars");
has(draw("energy", false), "12am6am12pm6pm12am", "Energy, 12 hour");
for (const kind of ["commute", "doorbell", "energy"]) same(TWELVE.test(draw(kind, true, false, drive)), false, kind + ": no am or pm on a 24 hour home");

// ---- the demo weather, in either order: its samples are shared ----
for (const clock24 of [true, false, true]) {
  const w = kit.weather(env(clock24, true)), s = kit.sunToday(env(clock24, true));
  same([w.rainFrom, w.sunrise, w.sunset, w.uvFrom, w.uvTo].join(" "), clock24 ? "13:20 05:41 19:22 08:50 16:10" : "1:20 5:41 7:22 8:50 4:10", "the demo forecast");
  same([w.days[0].rise, w.days[0].set, w.days[1].rise, w.days[1].set].join(" "), clock24 ? "05:41 19:22 05:40 19:23" : "5:41am 7:22pm 5:40am 7:23pm", "the demo's days");
  same(s.rise + " " + s.set, clock24 ? "05:41 19:22" : "5:41am 7:22pm", "the demo's sun");
}

// ---- what opens from a widget ----
const doc = sb.document;
if (!doc.body) doc.body = doc.createElement("div");
if (!doc.documentElement) doc.documentElement = doc.createElement("html");
if (!doc.addEventListener) doc.addEventListener = () => {};
if (!doc.querySelector) doc.querySelector = () => null;
Object.getPrototypeOf(doc.createElement("div")).getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 400 });
vm.runInContext(fs.readFileSync(path.join(__dirname, "../tv-home/web/widget-detail.js"), "utf8"), sb, { filename: "widget-detail.js" });
const D = sb.window.CouchDetail;
const opened = (name, kind, clock24, demo, o) => {
  const from = doc.createElement("div");
  from.setAttribute("data-arg", name); from.__o = Object.assign({ id: "x", kind }, o); doc.body.appendChild(from);
  D.open(from, env(clock24, demo), {});
  const text = doc.body.textContent;
  D.close(true); doc.body.removeChild(from);
  return text;
};
has(opened("timers", "timer", true), "It's 16:05", "Timers");
has(opened("timers", "timer", false), "It's 4:05pm", "Timers, 12 hour");
has(opened("world", "world", true), "Here it is 16:05", "World clocks");
has(opened("world", "world", true, false, { opts: { format: "12h" } }), "Here it is 4:05pm", "World clocks set to 12 hour: its own setting wins");
has(opened("calendar", "agenda", true, true), ["07:0010:0013:00"], "the Agenda's day");
has(opened("calendar", "agenda", false, true), ["7am10am1pm"], "the Agenda's day, 12 hour");
has(opened("commute", "commute", true, false, drive), ["17:53", "18:30"], "the drive");
has(opened("commute", "commute", false, false, drive), ["5:53pm", "6:30pm"], "the drive, 12 hour");
has(opened("energy", "energy", true), ["Most in the hour from 13:00", "00:0003:0006:00"], "Energy");
has(opened("energy", "energy", false), ["Most in the hour from 1:00pm", "12am3am6am"], "Energy, 12 hour");
has(opened("camera", "doorbell", true, true), "Last ring today, 14:14", "the demo doorbell");
has(opened("camera", "doorbell", false, true), "Last ring today, 2:14pm", "the demo doorbell, 12 hour");

console.log("ok: " + n + " checks");
