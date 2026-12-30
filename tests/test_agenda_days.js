// The Agenda in the week the clocks change: each event under its own day, on the widget and in what opens
// from it. A day then has 23 or 25 hours: counting 24 of them put Monday's all day events under Sunday, and
// tomorrow's under Today on the day itself.
// Run: node tests/test_agenda_days.js
process.env.TZ = "Europe/London";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const K = require("./web-widgets-kit");
const A = require("../tv-home/web/athome.js");

let n = 0;
const same = (a, b, m) => { assert.deepStrictEqual(a, b, m); n++; };
const has = (text, want, m) => { assert.ok(text.includes(want), m + ": \"" + want + "\" in \"" + text + "\""); n++; };

const ics = ["BEGIN:VCALENDAR"].concat(...[
  ["Bin day", "DTSTART;VALUE=DATE:20270329"],                                  // the clocks go forward on Sunday 28 March 2027:
  ["Birthday", "DTSTART;VALUE=DATE:20270330"],                                 // the Monday and the Tuesday after
  ["Fireworks", "DTSTART:20261025T233000Z", "DTEND:20261025T235000Z"],         // they go back on Sunday 25 October 2026: that
  ["Holiday", "DTSTART;VALUE=DATE:20261026"]                                   // Sunday's last hour, and the Monday after
].map((e, i) => ["BEGIN:VEVENT", "UID:" + i, "SUMMARY:" + e[0]].concat(e.slice(1), "END:VEVENT")), "END:VCALENDAR").join("\r\n");
const events = A.parseIcs(ics, new Date(2026, 9, 1).getTime(), new Date(2027, 4, 1).getTime());
same(events.length, 4, "the calendar");

// a TV at 9 in the morning of that day
function tv(y, m, d) {
  const T = K.home(new Date(y, m, d, 9).getTime()), sb = T.sb, doc = sb.document;
  const env = { demo: false, clock24: true, data: { home: { cal: { set: true, events } } } };
  if (!doc.body) doc.body = doc.createElement("div");
  if (!doc.documentElement) doc.documentElement = doc.createElement("html");
  if (!doc.addEventListener) doc.addEventListener = () => {};
  if (!doc.querySelector) doc.querySelector = () => null;
  Object.getPrototypeOf(doc.createElement("div")).getBoundingClientRect = () => ({ left: 0, top: 0, width: 400, height: 400 });
  vm.runInContext(fs.readFileSync(path.join(__dirname, "../tv-home/web/widget-detail.js"), "utf8"), sb, { filename: "widget-detail.js" });
  const from = doc.createElement("div");
  from.setAttribute("data-arg", "calendar"); from.__o = { id: "a", kind: "agenda" }; doc.body.appendChild(from);
  sb.window.CouchDetail.open(from, env, {});
  return {
    days: [0, 1, 2, 3, 4, 5, 6].map((k) => T.W.kit.evDay(events, k, env).map((x) => x.title).join(", ")),
    widget: (days) => T.W.render({ id: "a", type: "widget", kind: "agenda", size: "large", w: 760, h: 760, opts: { days } }, env).textContent,
    opened: doc.body.textContent
  };
}

// Thursday 25 March 2027, three days before they go forward
let t = tv(2027, 2, 25);
same(t.days, ["", "", "", "", "Bin day", "Birthday", ""], "each event under its own day");
has(t.widget("week"), "Bin dayMon All dayBirthdayTue All day", "This week");
has(t.opened, "Mon 29Bin dayTue 30Birthday", "opened");

// the Sunday they go forward, 23 hours long: Monday's event is tomorrow's
t = tv(2027, 2, 28);
same(t.days.slice(0, 3), ["", "Bin day", "Birthday"], "a day of 23 hours");
has(t.widget("today"), "Nothing on today", "Today");
has(t.opened, "Nothing on today.", "opened");

// the Sunday they go back, 25 hours long: its last hour is still that Sunday
t = tv(2026, 9, 25);
same(t.days.slice(0, 2), ["Fireworks", "Holiday"], "a day of 25 hours");
has(t.widget("today"), "Fireworks23:30", "Today");
has(t.opened, "This weekMon 26Holiday", "opened");
assert.ok(!t.opened.includes("Fireworks 23:30"), "opened: Sunday's last hour is not under Monday");

console.log("ok: " + n + " checks");
