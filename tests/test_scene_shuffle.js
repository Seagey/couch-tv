// Home settings, Look, Shuffle (home.scene_shuffle): off by default, then the Night scenes and the Classic photos
// take turns in a random order, each one once before any comes round again.
// Run: node tests/test_scene_shuffle.js
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");

const web = path.join(__dirname, "../tv-home/web");
const app = fs.readFileSync(path.join(web, "app.js"), "utf8");
let n = 0;
const ok = (v, m) => { assert(v, m); n++; };
const fn = (name) => { const m = new RegExp("\\n  function " + name + "\\([^]*?\\n  \\}\\n").exec(app); assert(m, name + " found in app.js"); return m[0]; };

// the real functions, with the page's own names around them
function home(shuffle, ids) {
  const c = { SHUFFLE: shuffle, SCENES: ids.map((id) => ({ id })), KEEP_PHOTO: false, TUNE: null, zone: "dock", photo: 0, showPhoto() {} };
  c.classicPhotos = () => ids.map((id) => ({ src: id }));
  vm.createContext(c);
  vm.runInContext(fn("shuffleDeck") + fn("nextFrom") + fn("photoKey") + fn("nextPhoto") + "var sceneDeck = shuffleDeck(), photoDeck = shuffleDeck();", c);
  c.turn = (i) => { c.sceneDeck.shown(ids[i]); const next = c.nextFrom(i); assert.strictEqual(c.nextFrom(i), next, "looking twice gives the same scene: the one readied is the one shown"); return next; };
  return c;
}
const five = ["night", "fog", "dawn", "golden", "p-a1"];

// off: the order in Home settings, as before
let h = home(false, five), at = 0, seen = [];
for (let k = 0; k < 7; k++) { at = h.turn(at); seen.push(at); }
ok(seen.join() === "1,2,3,4,0,1,2", "off: the scenes keep their order, " + seen);
seen = []; for (let k = 0; k < 7; k++) { h.nextPhoto(); seen.push(h.photo); }
ok(seen.join() === "1,2,3,4,0,1,2", "off: the photos keep their order, " + seen);

// on: every other one once a round, never the same one twice in a row
function rounds(next, start, what) {
  let now = start; const orders = new Set();
  for (let r = 0; r < 200; r++) {
    const before = now, round = [];
    for (let k = 0; k < five.length - 1; k++) { const to = next(now); assert(to !== now, what + ": the same one twice in a row"); round.push(now = to); }
    assert(new Set(round).size === round.length && !round.includes(before), what + ": one came back early, " + before + " then " + round);
    orders.add(round.join());
  }
  ok(orders.size > 20, what + ": a new order each round, " + orders.size);
}
h = home(true, five);
rounds((i) => h.turn(i), 0, "scenes");
rounds(() => { h.nextPhoto(); return h.photo; }, 0, "photos");

// few of them, and scenes whose photo is gone
h = home(true, ["night"]); ok(h.turn(0) === 0, "one scene stays"); h.nextPhoto(); ok(h.photo === 0, "one photo stays");
h = home(true, ["night", "fog"]); ok(h.turn(0) === 1 && h.turn(1) === 0, "two scenes take turns");
h = home(true, five); h.SCENES[2].lost = true; at = 0;
for (let k = 0; k < 60; k++) { at = h.turn(at); assert(at !== 2, "a lost scene never comes up"); }
n++;
// showScene goes on from a scene that did not load: it has to get to all the others, not back and forth between two
h = home(true, five); h.sceneDeck.shown("night"); const tried = [h.nextFrom(0)];
while (tried.length < 4) tried.push(h.nextFrom(tried[tried.length - 1]));
ok(new Set(tried).size === 4 && !tried.includes(0), "from a picture that did not load on to each of the others, " + tried);

ok(/SHUFFLE = typeof ST\.scene_shuffle === "boolean" \? ST\.scene_shuffle : HOME\.scene_shuffle === true;/.test(app), "off unless chosen");

// its words, in every language
const c = { window: {}, navigator: { language: "en" }, document: { documentElement: {} } };
vm.runInNewContext(fs.readFileSync(path.join(web, "i18n.js"), "utf8"), c);
const S = c.window.I18N.strings;
Object.keys(S).filter((l) => l !== "es-MX").forEach((l) => ["scene_shuffle", "scene_shuffle_sub"].forEach((k) => ok(S[l][k] && (l === "en" || S[l][k] !== S.en[k]), l + " has " + k)));

console.log("scene shuffle: " + n + " checks passed");
