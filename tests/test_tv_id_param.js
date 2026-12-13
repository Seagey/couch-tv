// tv id from the page URL (?tv=...): ids with digits (tv2) must survive.
// The old /[?&]tv=([a-z-]+)/ read "tv=tv2" as "tv", so every bridge call 400'd.
const fs = require("fs");
const path = require("path");
const assert = require("assert");

console.log("Running tv id URL param tests...");

const ROOT = path.join(__dirname, "..");
const FILES = [
  "tv-home/web/app.js",
  "tv-home/web/ask.js",
  "tv-home/web/vega.js",
  "titan/index.html",
  "lg/app/webos.js",
  "samsung/app/tizen.js",
];

const CASES = [
  ["?tv=tv2", "tv2"],
  ["?tv=lounge", "lounge"],
  ["?lang=en&tv=tv2&x=1", "tv2"],
  ["?tv=living-room-3", "living-room-3"],
  ["?foo=1", ""],
];

FILES.forEach((rel) => {
  const src = fs.readFileSync(path.join(ROOT, rel), "utf8");
  const m = src.match(/\.match\((\/\[\?&\]tv=\(.*?\)\/)\)/);
  assert(m, rel + ": tv id parser not found");
  const re = eval(m[1]);
  CASES.forEach(([q, want]) => {
    const got = (q.match(re) || [])[1] || "";
    assert.strictEqual(got, want, rel + ": " + q + " -> " + JSON.stringify(got));
  });
  assert(!src.includes("tv=([a-z-]+)"), rel + ": digit-less tv id regex still present");
});

console.log("OK: tv id param parsed with digits in " + FILES.length + " files");
