// The week number in the Calendar that opens from the Date, Month and Agenda widgets ("Day 4 of the year,
// week 1"): ISO 8601's, as calendars print it where the week starts on Monday; from the week with 1 January
// on a Month widget whose week starts on Sunday, as in the US. The same all day long, Sundays too.
// Run: node tests/test_week_number.js
process.env.TZ = "Europe/Berlin";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const K = require("./web-widgets-kit");

const T = K.home(Date.now()), sb = T.sb, doc = sb.document;
if (!doc.body) doc.body = doc.createElement("div");
if (!doc.documentElement) doc.documentElement = doc.createElement("html");
if (!doc.addEventListener) doc.addEventListener = () => {};
if (!doc.querySelector) doc.querySelector = () => null;
Object.getPrototypeOf(doc.createElement("div")).getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 400 });
vm.runInContext(fs.readFileSync(path.join(__dirname, "../tv-home/web/widget-detail.js"), "utf8"), sb, { filename: "widget-detail.js" });

// what the opened Calendar says at that moment: "4/1" is day 4, week 1
function says(kind, opts, y, m, d, h, mi) {
  T.D.set(new Date(y, m - 1, d, h, mi || 0).getTime());
  const from = doc.createElement("div");
  from.setAttribute("data-arg", "calendar"); from.__o = { id: "c", kind, opts }; doc.body.appendChild(from);
  sb.window.CouchDetail.open(from, { demo: false, data: {} }, {});
  const found = /Day (\d+) of the year, week (\d+)/.exec(doc.body.textContent);
  sb.window.CouchDetail.close(true); doc.body.removeChild(from);
  return found[1] + "/" + found[2];
}
let n = 0;
const same = (a, b, m) => { assert.strictEqual(a, b, m); n++; };

// from Monday: ISO 8601 (Python: datetime.date(y, m, d).isocalendar())
for (const [y, m, d, want] of [
  [2026, 12, 27, "361/52"], [2026, 12, 28, "362/53"],                       // a Sunday, and the Monday after it
  [2027, 1, 1, "1/53"], [2027, 1, 3, "3/53"], [2027, 1, 4, "4/1"],          // a year that starts on a Friday
  [2027, 6, 15, "166/24"], [2024, 12, 29, "364/52"], [2024, 12, 30, "365/1"], [2023, 1, 1, "1/52"]
]) for (const h of [0, 9, 23]) same(says("date", {}, y, m, d, h, 30), want, y + "-" + m + "-" + d + " at " + h + ":30");

// from Sunday, as in the US: week 1 has 1 January in it
for (const [y, m, d, want] of [[2027, 1, 2, "2/1"], [2027, 1, 3, "3/2"], [2026, 12, 26, "360/52"], [2026, 12, 27, "361/53"]])
  for (const h of [0, 23]) same(says("month", { wstart: "sun" }, y, m, d, h, 30), want, "Sunday first, " + y + "-" + m + "-" + d + " at " + h + ":30");

console.log("ok: " + n + " checks");
