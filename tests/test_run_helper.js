// Home settings, This TV, Running: with no home computer but a computer with Couch TV Setup looking after the TV
// (settings global couchtv_helper_seen fresh, read by the app as TV.helperSeen()), the row says that computer opens Couch TV.
// Run: node tests/test_run_helper.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const root = path.join(__dirname, "..");
const web = path.join(root, "tv-home/web");
const app = fs.readFileSync(path.join(web, "app.js"), "utf8");
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };

const sb = { window: {}, navigator: { language: "en" }, document: { documentElement: {} } };
vm.runInNewContext(fs.readFileSync(path.join(web, "i18n.js"), "utf8"), sb);
const S = sb.window.I18N.strings;
ok(S.en.run_helper === "A computer with Couch TV Setup opens it when the TV comes on", "the English words");
for (const lang of Object.keys(S)) {
  ok(typeof S[lang].run_helper === "string" && S[lang].run_helper.length > 0, lang + " has run_helper");
  ok(!/[–—]/.test(S[lang].run_helper), lang + " has no dash");
  ok(S[lang].run_helper.indexOf("Couch TV Setup") >= 0, lang + " names Couch TV Setup");
}

// both Running rows (This TV and About) use runWord, nothing else decides it
ok(!/var run = ALONE \|\| ON_TV/.test(app.replace(/function runWord\(\) \{[\s\S]*?\n  \}/, "")), "only runWord picks the Running words");
ok((app.match(/var run = runWord\(\);/g) || []).length === 2, "This TV and About both ask runWord");

// run the real runWord with a pretend page
const m = app.match(/function runWord\(\) \{[\s\S]*?\n  \}/);
ok(m, "runWord is in app.js");
const word = (ALONE, ON_TV, OFFLINE, data, TV) => new Function("ALONE", "ON_TV", "OFFLINE", "data", "TV", m[0] + "; return runWord();")(ALONE, ON_TV, OFFLINE, data, TV);
const fresh = { helperSeen: () => true }, stale = { helperSeen: () => false };
ok(word(false, true, false, {}, fresh) === "run_helper", "on-TV app with a fresh Helper");
ok(word(true, false, false, {}, fresh) === "run_helper", "TV home app on its own with a fresh Helper");
ok(word(false, true, false, {}, stale) === "run_alone", "no Helper seen: on its own");
ok(word(false, true, false, {}, {}) === "run_alone", "an older app with no helperSeen: on its own");
ok(word(false, true, false, {}, null) === "run_alone", "no TV object: on its own");
ok(word(false, true, false, {}, { helperSeen: () => { throw new Error("x"); } }) === "run_alone", "a failing read is on its own");
ok(word(false, false, false, { bridge: true }, fresh) === "run_bridge", "a home computer still says so");
ok(word(false, false, true, {}, fresh) === "run_off", "home computer off still says so");
ok(word(false, false, false, { bridge: false }, fresh) === "run_quiet", "home computer not answering still says so");

// both apps hand the page the answer from the same setting
for (const f of ["tv-home/android/app/src/main/java/app/couchtv/launcher/MainActivity.kt", "on-tv/android/app/src/main/java/dev/couchtv/ontv/HomeActivity.kt"]) {
  const k = fs.readFileSync(path.join(root, f), "utf8");
  ok(/fun helperSeen\(\): Boolean = runCatching \{ WakeReturn\.helperFresh\(/.test(k.replace(/\n\s+/g, " ")), f + " answers helperSeen from WakeReturn.helperFresh");
  // with the TV's own switch (Open Couch TV when the TV comes on) Off nothing opens Couch TV, so the row must not say a computer does
  ok(/fun helperSeen\(\): Boolean = runCatching \{ WakeReturn\.helperFresh\(this@\w+\) && WakeReturn\.enabled\(this@\w+\) \}\.getOrDefault\(false\)/.test(k.replace(/\n\s+/g, " ")), f + " says it only while the TV's own switch is On");
}
console.log(n + " run helper tests passed.");
