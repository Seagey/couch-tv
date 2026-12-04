// Home settings, Weather: the rain and snow switch is one pick (Off, Match the real weather, Always snow, Always rain).
// home.ambient_weather is true (the real weather), "snow" or "rain" (all the time) or false (off); older designs only have true and false.
// Run: node tests/test_ambient_always.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const web = path.join(__dirname, "../tv-home/web");
const app = fs.readFileSync(path.join(web, "app.js"), "utf8");
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };

// every language says the three choices
const sb = { window: {}, navigator: { language: "en" }, document: { documentElement: {} } };
vm.runInNewContext(fs.readFileSync(path.join(web, "i18n.js"), "utf8"), sb);
const S = sb.window.I18N.strings;
for (const lang of Object.keys(S)) for (const k of ["wx_ambient_real", "wx_ambient_snow", "wx_ambient_rain"]) {
  ok(typeof S[lang][k] === "string" && S[lang][k].length > 0, lang + " has " + k);
  ok(!/[–—]/.test(S[lang][k]), lang + " " + k + " has no dash");
}
ok(S.en.wx_ambient_real === "Match the real weather" && S.en.wx_ambient_snow === "Always snow" && S.en.wx_ambient_rain === "Always rain", "the English words");

// the settings row: one cycle through Off, real weather, snow, rain
const row = app.match(/\{ kind: "cycle", key: "wx-ambient"[\s\S]*?ambientSync\(\);\s*\} \},/);
ok(row, "the Ambient weather effects row is a cycle");
ok(/!WX_AMBIENT \? true : WX_AMBIENT === true \? "snow" : WX_AMBIENT === "snow" \? "rain" : false/.test(row[0]), "the cycle goes off, real weather, snow, rain, off");
ok(/t\("wx_ambient_snow"\)/.test(row[0]) && /t\("wx_ambient_rain"\)/.test(row[0]) && /t\("wx_ambient_real"\)/.test(row[0]) && /t\("off"\)/.test(row[0]), "each choice has its words");

// the value is read from the saved setting, then the design, and only the four values count
ok(/function wxAmbientOk\(v\) \{ return v === true \|\| v === false \|\| v === "snow" \|\| v === "rain"; \}/.test(app), "only four values are valid");
ok(/WX_AMBIENT = wxAmbientOk\(ST\.ambient_weather\) \? ST\.ambient_weather : wxAmbientOk\(HOME\.ambient_weather\) \? HOME\.ambient_weather : false;/.test(app), "saved setting, then the design, else off");

// the effect: an always on pick needs neither the weather nor a place
ok(/a\.setForce\(wxFixed\(\) \? WX_AMBIENT : null\);/.test(app), "the engine is told the fixed effect");
ok(/a\.setEnabled\(!!WX_AMBIENT && \(WX_SHOW \|\| wxFixed\(\)\) && !LOOP\);/.test(app), "always snow shows even with the weather hidden");
ok(/location: wx \|\| has\(PLACE_USE\) \|\| WX_AMBIENT === true \|\| WX_SUN_GRADE,/.test(app), "no place lookup for an always on effect");

// the old yes means the real weather: run the pure parts the way app.js does
const ok4 = new Function("v", 'return v === true || v === false || v === "snow" || v === "rain"')
const pick = (st, home) => ok4(st) ? st : ok4(home) ? home : false;
ok(pick(undefined, true) === true, "an old design with true means the real weather");
ok(pick(undefined, false) === false && pick(undefined, undefined) === false, "off unless chosen");
ok(pick(undefined, "snow") === "snow" && pick(undefined, "rain") === "rain", "a design can ask for always snow or rain");
ok(pick(false, "snow") === false && pick("rain", true) === "rain", "the person's own pick wins");
ok(pick("hail", "yes") === false, "anything else is off");
console.log(n + " ambient always tests passed.");
