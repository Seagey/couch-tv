// 3 Dec 2026 TV home fixes: built-in app tiles never borrow another app's logo, no season word in sample
// text, and home.waveform (a design key) switches the Now playing waveform off.
// Run: node tests/test_tvhome_fixes_1203b.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const web = path.join(__dirname, "../tv-home/web");
const read = (f) => fs.readFileSync(path.join(web, f), "utf8");
const app = read("app.js");
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };
console.log("Running TV home fix tests (1 Dec)...");

// 1. built-in tiles: Live TV and App Store draw their own glyph, before any picture
const g = /var BUILTIN_GLYPH = (\{[^}]*\});/.exec(app);
ok(g, "BUILTIN_GLYPH exists");
const glyph = vm.runInNewContext("(" + g[1] + ")");
ok(glyph["com.mediatek.wwtv.tvcenter"] === "livetv" && glyph["com.android.vending"] === "store" && glyph["com.amazon.venezia"] === "store", "the three built-ins");
Object.values(glyph).forEach((k) => ok(new RegExp("\\n    " + k + ": '<svg viewBox=\"0 0 24 24\">").test(app), k + " glyph is in ICONS"));
ok(!/livetv: .*youtube/i.test(app), "no youtube in the glyphs");
["dockHTML", "appHTML"].forEach((fn) => {
  const body = app.slice(app.indexOf("function " + fn + "("), app.indexOf("function " + fn + "(") + 3000);
  const b = body.indexOf("builtinFace(it.package)"), i = body.indexOf("iconUrl(it.package)");
  ok(b > 0 && i > b, fn + ": the built-in glyph comes before the TV's picture");
  ok(/face word/.test(body), fn + ": an app with no picture keeps its name tile");
});
// an app the catalogue has no picture for never resolves to another app's picture
const { CouchApps } = require(path.join(web, "app-catalogue.js"));
["com.mediatek.wwtv.tvcenter", "com.android.vending", "com.amazon.venezia"].forEach((p) => ok(CouchApps.idOf(p) === null, p + " is not mapped to a catalogue app"));

// 2. no season word in the sample text (it said autumn in December, a southern summer)
["widget-detail.js", "ask.js"].forEach((f) => ok(!/autumn/i.test(read(f)), f + ": no autumn"));
ok(/Your new design is on its way/.test(read("widget-detail.js")) && /Your new design is on its way/.test(read("ask.js")), "the sample message has no season");

// 3. home.waveform: a design key
const noop = () => {};
const sb = { location: { search: "", origin: "http://tv" }, document: { documentElement: { classList: { add: noop, remove: noop, toggle: noop, contains: () => false } }, addEventListener: noop }, innerWidth: 1920, innerHeight: 1080 };
sb.window = sb; sb.window.addEventListener = noop;
vm.createContext(sb);
vm.runInContext(read("design.js"), sb);
const CD = sb.window.CouchDesign, plain = (v) => JSON.parse(JSON.stringify(v));
ok(plain(CD.sanitize({ home: { waveform: false } })).home.waveform === false, "waveform false is kept");
ok(plain(CD.sanitize({ home: { waveform: true } })).home.waveform === true, "waveform true is kept");
const none = plain(CD.sanitize({ home: { waveform: "no" } }));
ok(!none.home || none.home.waveform === undefined, "a non boolean waveform is dropped");
ok(plain(CD.sanitize({ home: { glass: "on" } })).home.waveform === undefined, "no key: nothing set, old designs unchanged");
ok(/var HOME_KEYS = \[[^\]]*"waveform"/.test(read("design.js")), "design.home() passes waveform on to the home settings");
ok(/waveform: typeof spRaw\.waveform === "boolean" \? spRaw\.waveform : HOME\.waveform !== false/.test(app), "app.js: the TV's own setting wins, home.waveform is the default, true when absent");

console.log("OK " + n + " checks");
