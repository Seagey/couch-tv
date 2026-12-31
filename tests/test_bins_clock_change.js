// Bin night with Taking turns on: the two bins alternate every week across daylight saving clock
// changes, in both full and tile sizes and in widget settings (app.js wsCur).
// In London (GMT to BST on Sunday 29 March 2026, BST to GMT on Sunday 25 October 2026), dividing
// local midnight by 86400000 lost 1/24 of a day in BST, so Math.floor stayed on the previous week
// in spring (Recycling two weeks in a row) and skipped a week in autumn (Garden two weeks in a row).
// Run: node tests/test_bins_clock_change.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const K = require("./web-widgets-kit");

let n = 0;
const same = (a, b, m) => { assert.strictEqual(a, b, m); n++; };

const T = K.home();
function drawnBin(y, mo, d, opts, size) {
  T.D.set(new Date(y, mo - 1, d, 12).getTime());
  const el = T.W.render({ id: "b", type: "widget", kind: "bins", w: size[0], h: size[1], opts }, {});
  const txt = el.textContent;
  if (txt.includes("Recycling")) return "a";
  if (txt.includes("Garden")) return "b";
  // compact tiles draw lid colours as SVG rect fills (#ffd60a for first bin, #30d158 for second)
  const fills = el.all().map((e) => e.attrs && e.attrs.fill).filter(Boolean);
  if (fills.includes("#ffd60a")) return "a";
  if (fills.includes("#30d158")) return "b";
  return "?";
}

// extract wsCur and binNight from app.js and run them at any date
const appSrc = fs.readFileSync(path.join(__dirname, "..", "tv-home", "web", "app.js"), "utf8").replace(/\r\n/g, "\n");
const wsCurSrc = appSrc.match(/  function wsCur\(w, s\) \{[\s\S]*?\n  \}/);
const binNightSrc = appSrc.match(/  function binNight\(w\) \{[\s\S]*?\n  \}/);
assert.ok(wsCurSrc && binNightSrc, "app.js has wsCur and binNight");

let fixedMs = 0;
function FakeDate(...args) { return args.length ? new Date(...args) : new Date(fixedMs); }
FakeDate.UTC = Date.UTC; FakeDate.now = () => fixedMs;
const appCtx = vm.createContext({
  Date: FakeDate,
  wsOf: () => ({}),
  cleanPlace: (x) => x,
  kept: () => null
});
vm.runInContext(wsCurSrc[0] + "\n" + binNightSrc[0], appCtx);

function settingsThisWeek(y, mo, d, opts) {
  fixedMs = new Date(y, mo - 1, d, 12).getTime();
  return appCtx.wsCur({ key: "b|bins", kind: "bins", opts, settings: [{ key: "weekday" }] }, { key: "thisweek", sets: "anchor", def: "a" });
}

// 1. Europe/London: Thursday bin night (default anchor 0) across both 2026 clock changes
// UK clocks go forward on Sunday 29 March 2026 and back on Sunday 25 October 2026 (gov.uk)
process.env.TZ = "Europe/London";
assert.strictEqual(new Date(2026, 2, 26, 12).getTimezoneOffset(), 0, "London GMT before spring change");
assert.strictEqual(new Date(2026, 3, 2, 12).getTimezoneOffset(), -60, "London BST after spring change");

const thuOpts = { weekday: 4, alt: true };
for (const [label, size] of [["full", [360, 360]], ["wide tile", [460, 160]], ["square tile", [220, 220]]]) {
  same(drawnBin(2026, 3, 26, thuOpts, size), "a", label + ": Thu 26/03/2026 (GMT)");
  same(drawnBin(2026, 4, 2, thuOpts, size), "b", label + ": Thu 02/04/2026 (BST) switches to second bin");
  same(drawnBin(2026, 4, 9, thuOpts, size), "a", label + ": Thu 09/04/2026 (BST) switches back to first bin");

  same(drawnBin(2026, 10, 22, thuOpts, size), "a", label + ": Thu 22/10/2026 (BST)");
  same(drawnBin(2026, 10, 29, thuOpts, size), "b", label + ": Thu 29/10/2026 (GMT) switches to second bin");
  same(drawnBin(2026, 11, 5, thuOpts, size), "a", label + ": Thu 05/11/2026 (GMT) switches back to first bin");
}

// app.js widget settings ("Which bin goes out this week") with anchor = day of Mon 05/01/2026
const monAnchor = Date.UTC(2026, 0, 5) / 86400000;
const monOpts = { weekday: 1, alt: true, anchor: monAnchor };
same(settingsThisWeek(2026, 3, 23, monOpts), "b", "settings: Mon 23/03/2026 (GMT)");
same(settingsThisWeek(2026, 3, 30, monOpts), "a", "settings: Mon 30/03/2026 (BST) alternates");
same(settingsThisWeek(2026, 10, 19, monOpts), "b", "settings: Mon 19/10/2026 (BST)");
same(settingsThisWeek(2026, 10, 26, monOpts), "a", "settings: Mon 26/10/2026 (GMT) alternates");

// 2. Full 52-week sweep in several time zones and anchor styles (including app.js's saved day - 1)
for (const tz of ["Europe/London", "Europe/Dublin", "America/New_York", "Australia/Sydney"]) {
  process.env.TZ = tz;
  for (const [name, anchor] of [["zero", 0], ["day", Date.UTC(2026, 0, 1) / 86400000], ["saved", Date.UTC(2026, 0, 1) / 86400000 - 1]]) {
    let prev = null;
    for (let w = 0; w < 52; w++) {
      const dt = new Date(2026, 0, 1 + w * 7, 12);
      const cur = drawnBin(dt.getFullYear(), dt.getMonth() + 1, dt.getDate(), { weekday: 4, alt: true, anchor }, [360, 360]);
      if (prev !== null) same(cur !== prev, true, tz + " " + name + " week " + w + " alternates");
      same(settingsThisWeek(dt.getFullYear(), dt.getMonth() + 1, dt.getDate(), { weekday: 4, alt: true, anchor }), cur, tz + " " + name + " week " + w + " matches settings");
      prev = cur;
    }
  }
}

// 3. Existing TV anchors saved by wsSets (day - 1 for "a", day - 8 for "b") keep the same bin
for (const tz of ["Europe/London", "America/New_York", "Australia/Sydney"]) {
  process.env.TZ = tz;
  const dayNum = Date.UTC(2026, 2, 26) / 86400000;
  same(drawnBin(2026, 3, 26, { weekday: 4, alt: true, anchor: dayNum - 1 }, [360, 360]), "a", tz + " saved anchor a");
  same(drawnBin(2026, 3, 26, { weekday: 4, alt: true, anchor: dayNum - 8 }, [360, 360]), "b", tz + " saved anchor b");
}

// 4. No saved anchor, Thursday bins, ahead of UTC: same bin as before this change
process.env.TZ = "Australia/Sydney";
for (const d of [1, 8]) {
  const old = Math.floor(new Date(2026, 0, d).getTime() / 86400000 / 7) % 2 === 0 ? "a" : "b";
  same(drawnBin(2026, 1, d, thuOpts, [360, 360]), old, "Sydney keeps its bin on " + d + "/01/2026");
}

console.log("ok: " + n + " checks");
