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
ok(/!!WX_AMBIENT && \(WX_SHOW \|\| wxFixed\(\)\) && !ambientBlocked\(\)/.test(app), "always snow shows even with the weather hidden");
ok(/location: wx \|\| has\(PLACE_USE\) \|\| WX_AMBIENT === true \|\| WX_SUN_GRADE,/.test(app), "no place lookup for an always on effect");

// the old yes means the real weather: run the pure parts the way app.js does
const ok4 = new Function("v", 'return v === true || v === false || v === "snow" || v === "rain"')
const pick = (st, home) => ok4(st) ? st : ok4(home) ? home : false;
ok(pick(undefined, true) === true, "an old design with true means the real weather");
ok(pick(undefined, false) === false && pick(undefined, undefined) === false, "off unless chosen");
ok(pick(undefined, "snow") === "snow" && pick(undefined, "rain") === "rain", "a design can ask for always snow or rain");
ok(pick(false, "snow") === false && pick("rain", true) === "rain", "the person's own pick wins");
ok(pick("hail", "yes") === false, "anything else is off");
// rain and snow stop under the black overlays and the OLED look
ok(/function ambientBlocked\(\) \{ return LOOP \|\| OLED \|\| idleAmbientActive \|\| screenOffActive; \}/.test(app), "ambientBlocked covers Loop, OLED, the ambient clock and Screen off");
ok(/var wxOn = !!WX_AMBIENT && \(WX_SHOW \|\| wxFixed\(\)\) && !ambientBlocked\(\);\s*a\.setEnabled\(wxOn\);/.test(app), "ambientSync enables the effect only when not blocked");
ok(/\(\(wxOn\) \|\| WX_SUN_GRADE\)/.test(app), "the weather layers follow the same switch");
const fnBody = (name) => { const i = app.indexOf("function " + name + "("); let d = 0, j = app.indexOf("{", i); const st = j; for (; j < app.length; j++) { if (app[j] === "{") d++; else if (app[j] === "}" && --d === 0) break; } return app.slice(st, j); };
ok(/ambientSync\(\)/.test(fnBody("setIdleAmbient")), "the ambient clock coming and going re-reads the effect");
ok(/ambientSync\(\)/.test(fnBody("toggleScreenOff")), "Screen off coming and going re-reads the effect");
const blocked = (LOOP, OLED, idle, off) => LOOP || OLED || idle || off;
const on = (v, show, b) => !!v && (show || v === "snow" || v === "rain") && !b;
for (const v of [true, "snow", "rain"]) {
  ok(on(v, true, blocked(false, false, false, false)), v + " shows normally");
  ok(!on(v, true, blocked(false, false, true, false)), v + " stops under the ambient clock");
  ok(!on(v, true, blocked(false, false, false, true)), v + " stops with Screen off");
  ok(!on(v, true, blocked(false, true, false, false)), v + " stops in the OLED look");
}
ok(on("snow", false, false) && !on(true, false, false), "always snow shows with the weather hidden, true does not");

// the row says why when the effect is off here
ok(/sub: LIGHTER \? t\("wx_ambient_off_lighter"\) : OLD_ENGINE \? t\("wx_ambient_off_engine"\) : OLED \|\| LOOP \? t\("wx_ambient_off_look"\) : t\("wx_ambient_sub"\)/.test(app), "the row names the real reason: Lighter home, an old engine, or the look");
// the sub line, run as app.js picks it
const why = (LIGHTER, OLD_ENGINE, OLED, LOOP) => LIGHTER ? "wx_ambient_off_lighter" : OLD_ENGINE ? "wx_ambient_off_engine" : OLED || LOOP ? "wx_ambient_off_look" : "wx_ambient_sub";
ok(why(false, true, false, false) === "wx_ambient_off_engine", "an old WebView with Lighter home off says the old engine, not Lighter home");
ok(why(true, true, false, false) === "wx_ambient_off_lighter" && why(true, false, false, false) === "wx_ambient_off_lighter", "Lighter home on says Lighter home");
ok(why(false, false, true, false) === "wx_ambient_off_look" && why(false, false, false, true) === "wx_ambient_off_look" && why(false, false, false, false) === "wx_ambient_sub", "the look, and the plain line when nothing blocks it");
for (const lang of Object.keys(S)) ok(typeof S[lang].wx_ambient_off_engine === "string" && S[lang].wx_ambient_off_engine.length > 0 && !/[\u2013\u2014]/.test(S[lang].wx_ambient_off_engine), lang + " has wx_ambient_off_engine");
// the Weather section stays visible with any rain and snow pick, always snow included
ok(/weather: wx \|\| !!WX_AMBIENT \|\| WX_SUN_GRADE,/.test(app), "the Weather section shows for any rain and snow pick");
const weatherShown = (wx, amb, sun) => wx || !!amb || sun;
ok(weatherShown(false, "snow", false) && weatherShown(false, "rain", false) && weatherShown(false, true, false) && !weatherShown(false, false, false), "Always snow keeps the Weather section visible, off does not");
for (const lang of Object.keys(S)) for (const k of ["wx_ambient_off_lighter", "wx_ambient_off_look"]) {
  ok(typeof S[lang][k] === "string" && S[lang][k].length > 0 && !/[\u2013\u2014]/.test(S[lang][k]), lang + " has " + k);
}
for (const lang of Object.keys(S)) if (lang !== "en" && lang !== "de") ok(S[lang].wx_ambient_off_lighter.toLowerCase().indexOf(S[lang].lighter.toLowerCase()) >= 0, lang + " names Lighter home the way its own settings do");
ok(/vereinfacht/i.test(S.de.lighter) && /vereinfacht/i.test(S.de.wx_ambient_off_lighter), "de names the simpler home in both places, with the adjective declined");
console.log(n + " ambient always tests passed.");
