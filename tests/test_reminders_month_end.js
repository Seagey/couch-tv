// Saying or typing "on the 30th" on 31 January (or "on the 29th" on 30 or 31 January in a common
// year) moved forward one month to February and rolled over into March 1 or March 2 instead of
// picking the next month that actually has that day.
// Run: node tests/test_reminders_month_end.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SRC = fs.readFileSync(path.join(__dirname, "..", "tv-home", "web", "reminders.js"), "utf8");
const two = (x) => ("0" + x).slice(-2);
const win = {};
vm.runInNewContext(SRC, { window: win, document: {}, navigator: { language: "en-AU" }, Date });

function readOn(y, mo, d, words) {
  const p = win.Reminders.parse(words, new Date(y, mo - 1, d, 9)), dt = p.day;
  return p.text + " | " + dt.getFullYear() + "/" + two(dt.getMonth() + 1) + "/" + two(dt.getDate()) + (p.time ? " " + two(p.time.h) + ":" + two(p.time.m) : "");
}

let n = 0;
const same = (y, mo, d, words, want) => {
  assert.strictEqual(readOn(y, mo, d, words), want, words + " on " + y + "/" + two(mo) + "/" + two(d));
  n++;
};

// 31 January: February has no 30th, so the next 30th is 30 March (both common and leap years)
same(2027, 1, 31, "Pay rent on the 30th", "Pay rent | 2027/03/30");
same(2027, 1, 31, "Pay rent on the 30th at 9 am", "Pay rent | 2027/03/30 09:00");
same(2028, 1, 31, "Pay rent on the 30th", "Pay rent | 2028/03/30");

// 30 and 31 January in a common year: February has 28 days, so the next 29th is 29 March
same(2027, 1, 30, "Pay rent on the 29th", "Pay rent | 2027/03/29");
same(2027, 1, 31, "Pay rent on the 29th", "Pay rent | 2027/03/29");

// 30 and 31 January in a leap year (2028): February has a 29th, so it stays 29 February
same(2028, 1, 30, "Pay rent on the 29th", "Pay rent | 2028/02/29");
same(2028, 1, 31, "Pay rent on the 29th", "Pay rent | 2028/02/29");

// existing behaviour preserved: same day, short months, year rollover, and invalid ordinal
same(2027, 1, 30, "Pay rent on the 30th", "Pay rent | 2027/01/30");
same(2027, 1, 31, "Pay rent on the 31st", "Pay rent | 2027/01/31");
same(2027, 2, 10, "Pay rent on the 31st", "Pay rent | 2027/03/31");
same(2027, 4, 15, "Pay rent on the 31st", "Pay rent | 2027/05/31");
same(2026, 12, 20, "Pay rent on the 15th", "Pay rent | 2027/01/15");
same(2027, 1, 31, "Check the 32nd item", "Check the 32nd item | 2027/01/31");

// every day of 2027 and 2028, every ordinal 1..31: result always falls on that day of the month and is never before today
for (const year of [2027, 2028]) {
  for (let m = 0; m < 12; m++) {
    const days = new Date(year, m + 1, 0).getDate();
    for (let d = 1; d <= days; d++) {
      const base = new Date(year, m, d, 9);
      const base0 = new Date(year, m, d, 0);
      for (const dn of [1, 28, 29, 30, 31]) {
        const suf = dn === 1 || dn === 21 || dn === 31 ? "st" : dn === 2 || dn === 22 ? "nd" : dn === 3 || dn === 23 ? "rd" : "th";
        const p = win.Reminders.parse("Bill on the " + dn + suf, base);
        assert.strictEqual(p.day.getDate(), dn, year + "/" + (m + 1) + "/" + d + " -> the " + dn + suf);
        assert.ok(p.day >= base0, year + "/" + (m + 1) + "/" + d + " -> not before today");
        n++;
      }
    }
  }
}

console.log("ok: " + n + " checks");
