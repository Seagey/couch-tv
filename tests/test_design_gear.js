// The Settings button (design.js home.gear, 0.13.37): the design file's home.gear is cleaned (bad keys
// dropped, never an error), every `where` has its fallback to "auto", the sizes follow Quick buttons,
// auto's free-corner search follows the size, and the dock or Quick buttons tile stands in for the chip.
// Run: node tests/test_design_gear.js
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
const eq = (a, b, m) => { assert.deepStrictEqual(a === undefined ? undefined : JSON.parse(JSON.stringify(a)), b, m); n++; };
console.log("Running design gear tests...");

const clean = (g) => { const d = CD.sanitize({ v: 1, home: { gear: g } }); return d.home && d.home.gear; };
// 1. sanitize: strict enums and numbers, anything invalid dropped
eq(clean({ where: "free", x: 400, y: 300, size: "m", icon: "sliders", style: "light" }), { where: "free", x: 400, y: 300, size: "m", icon: "sliders", style: "light" }, "a full valid gear is kept");
eq(clean({ where: "in", in: "clockbox" }), { where: "in", in: "clockbox" }, "in keeps a short id");
eq(clean({ where: "apps" }), { where: "apps" }, "apps");
eq(clean({ where: "quick", icon: "house", style: "clear" }), { where: "quick", icon: "house", style: "clear" }, "quick");
for (const icon of ["cog", "cog-round", "sliders", "dots", "menu", "house"]) eq(clean({ icon }), { icon }, "icon " + icon);
for (const style of ["dark", "light", "clear"]) eq(clean({ style }), { style }, "style " + style);
eq(clean({ where: "everywhere", size: "xl", icon: "skull", style: "neon" }), undefined, "bad enums are all dropped");
eq(clean({ where: "free", x: -50, y: 99999 }), { where: "free", x: 0, y: 1080 }, "numbers clamp to 0..1920 and 0..1080");
eq(clean({ x: 5000 }), { x: 1920 }, "x clamps to 1920");
eq(clean({ x: "400", y: null }), undefined, "numbers as text or null are dropped");
eq(clean({ in: "has space" }), undefined, "in must be a short id");
eq(clean({ in: "a".repeat(41) }), undefined, "in too long");
eq(clean({ in: "<script>" }), undefined, "in with markup");
eq(clean({ in: "__proto__" }), undefined, "in poison");
eq(clean({ in: 7 }), undefined, "in not a string");
for (const bad of ["x", 5, true, [], null, [1, 2]]) eq(clean(bad), undefined, "gear that is not an object: " + JSON.stringify(bad));
eq(clean({ where: "auto", junk: 1, size: "s" }), { where: "auto", size: "s" }, "unknown keys dropped");
ok(CD.sanitize({ v: 1 }).home === undefined, "no gear, no home");
ok(CD.sanitize({ v: 1, home: { gear: { where: "x" } } }).home === undefined, "an all-bad gear leaves no home");

// 2. the plan: each where, and its fallback to auto
const W = (id, kind, extra) => Object.assign({ id, type: "widget", kind, x: 0, y: 0, w: 400, h: 200 }, extra || {});
const plan = (gear, objects) => CD.gearPlan({ v: 1, home: { gear }, objects });
const objs = [W("d1", "dock"), W("q1", "quick"), W("c1", "clock")];
let p = plan(undefined, objs);
eq(p.where, "none", "no gear: no button, it is never added by itself (0.13.42)");
p = plan({ where: "auto" }, objs);
eq([p.where, p.size, p.icon, p.style], ["auto", "s", "cog", "dark"], "where auto alone: small, cog, dark, in a free corner");
eq(clean({ where: "auto" }), { where: "auto" }, "where auto alone is kept: it is how a design asks for the button");
eq(plan({ where: "nonsense" }, objs).where, "none", "a gear with nothing valid in it is no gear");
p = plan({ where: "free", x: 400, y: 300 }, objs); eq([p.where, p.x, p.y], ["free", 400, 300], "free at x, y");
eq(plan({ where: "free", x: 400 }, objs).where, "auto", "free with no y falls back to auto");
eq(plan({ where: "free" }, objs).where, "auto", "free with no x, y falls back to auto");
p = plan({ where: "apps" }, objs); eq([p.where, p.id], ["apps", "d1"], "apps names the dock");
eq(plan({ where: "apps" }, [W("c1", "clock")]).where, "auto", "apps with no dock falls back to auto");
eq(plan({ where: "apps" }, [W("d1", "dock", { hidden: true })]).where, "auto", "apps with a hidden dock falls back to auto");
eq(plan({ where: "apps" }, undefined).where, "auto", "apps with no widgets at all falls back to auto");
p = plan({ where: "quick" }, objs); eq([p.where, p.id], ["quick", "q1"], "quick names the Quick buttons");
eq(plan({ where: "quick" }, [W("d1", "dock")]).where, "auto", "quick with no Quick buttons falls back to auto");
p = plan({ where: "in", in: "c1" }, objs); eq([p.where, p.id], ["in", "c1"], "in names a widget");
eq(plan({ where: "in", in: "gone" }, objs).where, "auto", "in a widget that is not there falls back to auto");
eq(plan({ where: "in" }, objs).where, "auto", "in with no id falls back to auto");
eq(plan({ where: "in", in: "c1" }, [W("c1", "clock", { hidden: true })]).where, "auto", "in a hidden widget falls back to auto");
p = plan({ where: "in", in: "t1" }, [{ id: "t1", type: "text", x: 0, y: 0 }]); eq(p.where, "auto", "in something that is not a widget falls back to auto");
p = plan({ size: "m", icon: "dots", style: "clear" }, objs); eq([p.size, p.icon, p.style], ["m", "dots", "clear"], "look keys come through");
// old designs: nothing about gear, so no button
eq(plan(undefined, []).where, "none", "an old design has no button");

// 3. sizes: s is a Quick buttons button (60 px, icon 0.44 of it), m is the old chip (64 px, 40 px icon)
const SZ = CD.gearSizes();
eq([SZ.s.box, SZ.s.icon], [60, 26], "s = Quick buttons size");
eq([SZ.m.box, SZ.m.icon], [64, 40], "m = the old chip");
ok(Math.round(SZ.s.box * 0.44) === SZ.s.icon, "s icon is 0.44 of the button, as in Quick buttons");

// 4. auto's free-corner search follows the size: a corner that fits s may not fit m
const boxes = [{ l: 1500, t: 0, r: 1920, b: 70 }];   // a bar across the top right, 70 tall
let sp = CD.gearSpot(boxes, 1920, 1080, SZ.s.w, SZ.s.box);
ok(sp && !(sp.y < 80 && sp.x + SZ.s.w > 1490), "s finds a clear spot beside a bar");
sp = CD.gearSpot([{ l: 0, t: 0, r: 1920, b: 1080 }].map(b => ({ l: 0, t: 0, r: 1920, b: 1080 })), 1920, 1080, SZ.s.w, SZ.s.box);
ok(sp === null, "no clear spot on a full screen is null (the chip hides until reached)");
// everything below y = 80 is taken: only the strip along the top is left, 8 px in. s (60 px) fits it with the
// 10 px of air round a widget, m (64 px) does not
const taken = [{ l: 0, t: 80, r: 1920, b: 1080 }];
ok(CD.gearSpot(taken, 1920, 1080, SZ.s.w, SZ.s.box) !== null, "s fits a strip m does not");
ok(CD.gearSpot(taken, 1920, 1080, SZ.m.w, SZ.m.box) === null, "m does not fit it");

console.log("OK: " + n + " checks");
