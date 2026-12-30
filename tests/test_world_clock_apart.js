// What World clocks says under each city when it is opened: how far its clock is from this TV's. The date
// counts (Los Angeles is 19 hours behind Sydney, not 5 ahead) and so do half hours (Adelaide is not at the
// "Same time as here" on a TV in Sydney).
// Run: node tests/test_world_clock_apart.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const K = require("./web-widgets-kit");

const T = K.home(Date.UTC(2026, 11, 30, 3)), sb = T.sb, doc = sb.document;
if (!doc.body) doc.body = doc.createElement("div");
if (!doc.documentElement) doc.documentElement = doc.createElement("html");
if (!doc.addEventListener) doc.addEventListener = () => {};
if (!doc.querySelector) doc.querySelector = () => null;
Object.getPrototypeOf(doc.createElement("div")).getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 400 });
vm.runInContext(fs.readFileSync(path.join(__dirname, "../tv-home/web/widget-detail.js"), "utf8"), sb, { filename: "widget-detail.js" });

// the line under one city's time, on a TV in `tv` at that moment
function says(tv, city, at) {
  process.env.TZ = tv;
  T.D.set(at);
  const from = doc.createElement("div");
  from.setAttribute("data-arg", "world"); from.__o = { id: "w", kind: "worldclock", opts: { cities: [city] } }; doc.body.appendChild(from);
  sb.window.CouchDetail.open(from, { demo: false, data: {} }, {});
  const found = /[ap]m(Same time as here|\d+ .*?(?:ahead|behind))/.exec(doc.body.textContent);
  sb.window.CouchDetail.close(true); doc.body.removeChild(from);
  return found && found[1];
}
let n = 0;

// the offsets of the IANA time zone database: at noon and at midnight in Sydney, in December and in July
const DEC = [Date.UTC(2026, 11, 30, 1), Date.UTC(2026, 11, 30, 13)], JUL = [Date.UTC(2026, 6, 15, 2), Date.UTC(2026, 6, 15, 14)];
for (const [tv, city, when, want] of [
  // half the world away, often on another date
  ["Australia/Sydney", "America/Los_Angeles", DEC, "19 hours behind"],
  ["Australia/Sydney", "America/New_York", DEC, "16 hours behind"],
  ["Australia/Sydney", "America/New_York", JUL, "14 hours behind"],
  ["America/Los_Angeles", "Australia/Sydney", DEC, "19 hours ahead"],
  ["America/New_York", "Asia/Tokyo", DEC, "14 hours ahead"],
  ["Pacific/Auckland", "Pacific/Honolulu", DEC, "23 hours behind"],
  // half hours and quarters
  ["Australia/Sydney", "Australia/Adelaide", DEC, "30 min behind"],
  ["Australia/Sydney", "Asia/Kolkata", DEC, "5 hours 30 min behind"],
  ["Europe/London", "Asia/Kolkata", DEC, "5 hours 30 min ahead"],
  ["Europe/London", "Asia/Kathmandu", DEC, "5 hours 45 min ahead"],
  // as before
  ["Australia/Sydney", "Australia/Melbourne", DEC, "Same time as here"],
  ["Australia/Sydney", "Australia/Brisbane", DEC, "1 hour behind"],
  ["Australia/Sydney", "Europe/London", DEC, "11 hours behind"],
  ["Australia/Sydney", "Pacific/Auckland", DEC, "2 hours ahead"],
  ["Europe/London", "America/New_York", JUL, "5 hours behind"]
]) for (const at of when) { assert.strictEqual(says(tv, city, at), want, city + " on a TV in " + tv); n++; }

console.log("ok: " + n + " checks");
