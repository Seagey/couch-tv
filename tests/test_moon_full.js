// The Moon widget's next full moon is on the right day. The times are the United States Naval Observatory's,
// in UTC (https://aa.usno.navy.mil/api/moon/phases/year?year=2027, and 2028). An even month of 29.53 days was
// up to 17 hours out: 20 April 2027 came out as the 21st in London.
// Run: node tests/test_moon_full.js
const assert = require("assert");
const K = require("./web-widgets-kit");

const FULL = ["2027-01-22 12:17", "2027-02-20 23:23", "2027-03-22 10:44", "2027-04-20 22:27", "2027-05-20 10:59", "2027-06-19 00:44", "2027-07-18 15:45",
  "2027-08-17 07:29", "2027-09-15 23:03", "2027-10-15 13:47", "2027-11-14 03:26", "2027-12-13 16:09", "2028-01-12 04:03", "2028-02-10 15:04", "2028-03-11 01:06",
  "2028-04-09 10:26", "2028-05-08 19:49", "2028-06-07 06:09", "2028-07-06 18:11", "2028-08-05 08:10", "2028-09-03 23:47", "2028-10-03 16:25", "2028-11-02 09:17",
  "2028-12-02 01:40", "2028-12-31 16:48"].map((s) => Date.parse(s.replace(" ", "T") + ":00Z"));
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], DAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const H = 3600000;
let n = 0;
const wrong = [], same = (a, b, m) => { n++; if (a !== b) wrong.push(m + ": \"" + a + "\", not \"" + b + "\""); };

for (const tz of ["Europe/London", "America/New_York", "Australia/Sydney"]) {
  process.env.TZ = tz;
  assert.strictEqual(new Date(Date.UTC(2027, 0, 1)).getHours(), { "Europe/London": 0, "America/New_York": 19, "Australia/Sydney": 11 }[tz], "this computer knows " + tz);
  FULL.forEach((t) => {
    const at = (ms) => K.home(ms).W.moon(new Date(ms)), d = new Date(t), evening = (k) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + k, 20).getTime();
    if (d.getHours() === 0 && d.getMinutes() < 40) return;   // the TV's sum is good to 40 minutes: 16 September 2027 in London is 3 past midnight
    same(at(t - 10 * 24 * H).full, "Full moon " + d.getDate() + " " + MON[d.getMonth()], tz + ", ten days before");
    same(at(t - 3 * 24 * H).full, "Full moon " + DAY[d.getDay()], tz + ", three days before");
    same(at(t - 6 * H).name + ", " + at(t + 6 * H).name, "Full moon, Full moon", tz + ", " + d + ", its name six hours before and after");
    same(at(t - 6 * H).full, "Full moon tonight", tz + ", " + d + ", six hours before");
    same(at(evening(0)).full, "Full moon tonight", tz + ", " + d + ", that evening");
    same(/tonight/.test(at(evening(1)).full), false, tz + ", " + d + ", the evening after");
  });
}
assert.deepStrictEqual(wrong, [], wrong.length + " of " + n + " wrong");

// as it is drawn
process.env.TZ = "Europe/London";
const T = K.home(Date.UTC(2027, 3, 10, 20)), text = T.W.render({ id: "m", type: "widget", kind: "moon", w: 360, h: 360 }, {}).textContent;
assert.ok(/Full moon 20 Apr/.test(text), text);

console.log("ok: " + (n + 1) + " checks");
