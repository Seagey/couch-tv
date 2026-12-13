// Editor fixes (9 Dec 2026): "Space inside" (opts.space) is gone, and the new keys are kept.
//  - opts.space is no longer kept and widgets.js no longer reads it
//  - clock: look (tall, plain, glass), date (false, short, long), ampm; dock and app: icon 48 to 200
//  - a Settings tile (tvsettings in quick or apps, or a TV settings widget) is seen by gearPlan
//  - a widget's own opacity is kept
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
["clock", "weather", "dock", "note"].forEach((k) => ok((W[k] || "").split(" ").indexOf("space") < 0, k + " no longer takes space"));
["look", "date", "ampm", "scene"].forEach((k) => ok(W.clock.split(" ").indexOf(k) >= 0, "clock takes " + k));
["dock", "app"].forEach((k) => ok(W[k].split(" ").indexOf("icon") >= 0, k + " takes icon"));

const widget = (kind, opts, extra) => {
  const d = CD.sanitize({ v: 1, objects: [Object.assign({ id: "a", type: "widget", kind, x: 0, y: 0, w: 360, h: 360, opts }, extra || {})] });
  return (d && d.objects || [])[0];
};
const keep = (kind, key, v) => { const w = widget(kind, { [key]: v }); return w && w.opts ? w.opts[key] : undefined; };
ok(keep("clock", "space", "snug") === undefined && keep("weather", "space", "airy") === undefined, "opts.space is dropped");
ok(keep("clock", "look", "tall") === "tall" && keep("clock", "look", "glass") === "glass" && keep("clock", "look", "plain") === "plain", "clock looks kept");
ok(keep("clock", "look", "wide") === undefined, "an unknown look is dropped");
ok(keep("clock", "date", "short") === "short" && keep("clock", "date", "long") === "long" && keep("clock", "date", false) === false && keep("clock", "date", true) === true, "clock date kept");
ok(keep("clock", "date", "weird") === undefined, "an unknown date is dropped");
ok(keep("dock", "icon", 150) === 150 && keep("dock", "icon", 10) === 48 && keep("dock", "icon", 900) === 200, "dock icon is 48 to 200");
ok(keep("countdown", "icon", "cake") === "cake", "a countdown's icon is still a word");
ok(widget("clock", {}, { opacity: 0.5 }).opacity === 0.5, "widget opacity kept");

// the Settings button: a Settings tile stands for it
const plan = (objs) => CD.gearPlan({ v: 1, objects: objs });
const w = (id, kind, opts, extra) => Object.assign({ id, type: "widget", kind, x: 0, y: 0, w: 360, h: 160, opts }, extra || {});
ok(plan([w("a", "clock", {})]).tile === false, "no tile: the corner chip stays");
ok(plan([w("a", "quick", { quick: ["sleep", "tvsettings"] })]).tile === true, "tvsettings in Quick buttons");
ok(plan([w("a", "dock", { apps: ["netflix", "tvsettings"] })]).tile === true, "tvsettings in a dock");
ok(plan([w("a", "tvsettings", {})]).tile === true, "a TV settings widget");
ok(plan([w("a", "tvsettings", {}, { hidden: true })]).tile === false, "a hidden one does not count");

// the TV draws it
const src = fs.readFileSync(path.join(web, "widgets.js"), "utf8");
ok(!/op\(o\)\.space/.test(src) && !/data-space/.test(src), "widgets.js no longer reads opts.space");
ok(/R\.clock = /.test(src) && /R\.tallclock = /.test(src) && /look/.test(src), "one clock with a look");
console.log("space inside and editor fixes: " + n + " checks passed");
