// "Space inside" (Snug, Normal, Airy) per widget: kept in a design's widget opts, dropped when it is Normal or
// not one of the three, left off the kinds that fill their box, and drawn by widgets.js (data-space on the box).
// Run: node tests/test_space_inside.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const web = path.join(__dirname, "../tv-home/web");
const noop = () => {};
const sandbox = {
  location: { search: "", origin: "http://tv" },
  document: { documentElement: { classList: { add: noop, remove: noop, toggle: noop, contains: () => false } }, addEventListener: noop },
  innerWidth: 1920, innerHeight: 1080
};
sandbox.window = sandbox;
sandbox.window.addEventListener = noop;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(web, "design.js"), "utf8"), sandbox);
const CD = sandbox.window.CouchDesign;
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };

const W = CD.wopts();
["clock", "weather", "people", "dock", "aircon", "note", "keep"].forEach((k) => ok(W[k].split(" ").indexOf("space") >= 0, k + " takes Space inside"));
["stack", "photo", "slideshow", "mosaic", "artframe"].forEach((k) => ok((W[k] || "").split(" ").indexOf("space") < 0, k + " fills its box and does not"));

const keep = (kind, v) => {
  const d = CD.sanitize({ v: 1, objects: [{ id: "a", type: "widget", kind, x: 0, y: 0, w: 360, h: 360, opts: { space: v } }] });
  const w = (d && d.objects || [])[0];
  return w && w.opts ? w.opts.space : undefined;
};
ok(keep("clock", "snug") === "snug" && keep("weather", "airy") === "airy", "snug and airy are kept");
ok(keep("clock", "normal") === undefined, "normal is the default and is not kept");
ok(keep("clock", "huge") === undefined && keep("clock", 3) === undefined, "anything else is dropped");
ok(keep("photo", "airy") === undefined, "a photo does not take it");

// the TV draws it: a box with the option says so, and the content is drawn for a smaller (Airy) or bigger (Snug) box
const src = fs.readFileSync(path.join(web, "widgets.js"), "utf8");
ok(/var spc = op\(o\)\.space/.test(src) && /data-space/.test(src), "widgets.js reads opts.space");
console.log("space inside: " + n + " checks passed");
