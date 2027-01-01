// "Birthday on 29 February" was set for today in a year without that day, and for 1 March the year after
// one that had it. The next 29 February is meant. A day that no year has (31 April) stays in the words.
// Run: node tests/test_reminders_leap_day.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SRC = fs.readFileSync(path.join(__dirname, "..", "tv-home", "web", "reminders.js"), "utf8");
const win = {};
vm.runInNewContext(SRC, { window: win, document: {}, navigator: { language: "en-GB" }, Date });
const two = (x) => ("0" + x).slice(-2);
let n = 0;
// said at this moment: the words kept, the day and the time
function same(y, mo, d, h, words, want) {
  const p = win.Reminders.parse(words, new Date(y, mo - 1, d, h)), dt = p.day;
  const got = p.text + " | " + dt.getFullYear() + "/" + two(dt.getMonth() + 1) + "/" + two(dt.getDate()) + (p.time ? " " + two(p.time.h) + ":" + two(p.time.m) : "");
  assert.strictEqual(got, want, words);
  n++;
}

for (const said of ["29 February", "February 29", "the 29th of February", "29 Feb", "29/2"]) {
  same(2027, 1, 1, 10, "Birthday on " + said, "Birthday | 2028/02/29");
  same(2028, 2, 29, 10, "Birthday on " + said, "Birthday | 2028/02/29");
  same(2028, 3, 5, 10, "Birthday on " + said, "Birthday | 2032/02/29");
}
same(2096, 3, 1, 10, "Birthday on 29 February", "Birthday | 2104/02/29");   // 2100 is no leap year
same(2027, 1, 1, 10, "Party on 31 April at 9 am", "Party on 31 April | 2027/01/02 09:00");
// as before
same(2027, 1, 1, 10, "Party on 30 April", "Party | 2027/04/30");
same(2027, 5, 1, 10, "Party on 30 April", "Party | 2028/04/30");
same(2027, 4, 30, 10, "Party on April 30", "Party | 2027/04/30");
console.log("ok: " + n + " checks");
