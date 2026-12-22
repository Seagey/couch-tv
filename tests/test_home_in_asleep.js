// The black start cover (home-in.js) lifts after 6 s even when the page starts while the TV sleeps: no frames
// come and the photo's decode() never settles. node tests/test_home_in_asleep.js
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm"), assert = require("assert");
const SRC = fs.readFileSync(path.join(__dirname, "../tv-home/web/home-in.js"), "utf8");

function run(awake) {
  let now = 0; const timers = [], cls = new Set(["home-wait"]);
  const img = { complete: true, naturalWidth: 1920, getAttribute: () => "x.jpg", decode: () => ({ then: (ok) => { if (awake) ok(); } }) };
  const setTimeout = (fn, ms) => timers.push({ at: now + ms, fn });
  const ctx = {
    setTimeout, Date: { now: () => now },
    requestAnimationFrame: (fn) => { if (awake) setTimeout(fn, 16); },
    document: {
      documentElement: { classList: { contains: (c) => cls.has(c), add: (c) => cls.add(c), remove: (c) => cls.delete(c) } },
      querySelector: () => img, getElementById: () => ({ querySelector: () => ({}) })
    }
  };
  vm.runInNewContext(SRC, ctx);
  let liftedAt = cls.has("home-wait") ? -1 : 0, fades = 0;
  while (timers.length && now < 20000) {
    timers.sort((a, b) => a.at - b.at);
    const t = timers.shift(); now = t.at; const before = cls.has("home-in"); t.fn();
    if (!before && cls.has("home-in")) fades++;
    if (liftedAt < 0 && !cls.has("home-wait")) liftedAt = now;
  }
  return { liftedAt, fades };
}
const asleep = run(false), awake = run(true);
assert.strictEqual(asleep.liftedAt, 6000, "asleep: the cover must lift at 6 s, got " + asleep.liftedAt);
assert.ok(awake.liftedAt >= 0 && awake.liftedAt < 200, "awake: lifts as soon as the photo is ready, got " + awake.liftedAt);
assert.strictEqual(asleep.fades, 1); assert.strictEqual(awake.fades, 1, "one fade only");

const app = fs.readFileSync(path.join(__dirname, "../tv-home/web/app.js"), "utf8");
const pre = app.slice(app.indexOf("preReadyTimer = setTimeout("), app.indexOf("}, lead);"));
assert.ok(/if \(covered\(\)\) return;/.test(pre), "no next scene is readied while the TV sleeps");
const home = fs.readFileSync(path.join(__dirname, "../on-tv/android/app/src/main/java/dev/couchtv/ontv/HomeActivity.kt"), "utf8");
assert.ok(/override fun onRenderProcessGone[\s\S]*?return true/.test(home), "a lost page process must not end the app");
console.log("test_home_in_asleep.js passed.");
