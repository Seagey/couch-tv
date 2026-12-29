// Snow on the home's date line (Open-Meteo's codes 71, 73, 75, 77, 85 and 86): the home's own weather had no
// word for it and drew the rain cloud, so a snowy day read "Oslo · -2° · " with nothing after the last dot.
// Every code in Open-Meteo's table has a word and a picture, on the home, its widgets, the bridge and the on-TV
// app (97, a heavy thunderstorm, had none either).
// Run: node tests/test_weather_snow.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8").replace(/\r\n/g, "\n");
const app = read("tv-home/web/app.js");
const part = (re) => { const m = app.match(re); assert(m, "app.js has " + re); return m[0]; };
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };

const box = { window: {}, navigator: { language: "en" }, document: { documentElement: {} } };
vm.runInNewContext(read("tv-home/web/i18n.js"), box);
const I18N = box.window.I18N;
const home = vm.runInNewContext([part(/^  var WX = \{[\s\S]*?^  \};/m), part(/^  function wxIcon\(w\) \{[\s\S]*?^  \}/m),
  part(/^  var WMO_KEY = \{[\s\S]*?\};/m), part(/^  function wxText\(w\) .*$/m), "({ WX: WX, wxIcon: wxIcon, wxText: wxText })"].join("\n"), { t: I18N.t });

// every code in Open-Meteo's table (https://open-meteo.com/en/docs, "WMO Weather interpretation codes")
const SNOW = [71, 73, 75, 77, 85, 86];
const CODES = [0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 97, 99].concat(SNOW);
const server = read("bridge/server.py").match(/^WMO = \{[\s\S]*?\}/m)[0];
const ontv = read("on-tv/android/app/src/main/java/dev/couchtv/ontv/Weather.kt").match(/WMO = mapOf\([\s\S]*?"\)/)[0];
const widgets = read("tv-home/web/widgets.js").match(/^  var WMO = \{[\s\S]*?\}/m)[0];
const word = (src, code, sep) => (src.match(new RegExp("[^0-9]" + code + sep + `"([^"]*)"`)) || [])[1];

for (const code of CODES) {
  ok(home.wxText({ code }), "the home has a word for code " + code);
  ok(/^<svg/.test(home.wxIcon({ code, is_day: true })), "and a picture");
  ok(word(server, code, ": ") === home.wxText({ code }), "the bridge says the same for code " + code);
  ok(word(widgets, code, ": ") === home.wxText({ code }), "the weather widgets say the same for code " + code);
  ok(word(ontv, code, " to ") === home.wxText({ code }), "the on-TV app says the same for code " + code);
}
for (const code of SNOW) {
  ok(home.wxText({ code }) === "Snow", "code " + code + " is snow");
  ok(home.wxIcon({ code }) === home.WX.snow && home.WX.snow !== home.WX.rain, "code " + code + " draws snow, not rain");
}
ok(home.wxIcon({ code: 67 }) === home.WX.rain && home.wxIcon({ code: 80 }) === home.WX.rain && home.wxIcon({ code: 95 }) === home.WX.storm, "rain, showers and storms as before");

const storms = read("tv-home/web/ambient-weather.js").match(/STORM_CODES = \[([^\]]*)\]/)[1].split(",").map(Number);
ok([95, 96, 97, 99].every((c) => storms.includes(c)), "a heavy thunderstorm has the storm effect too");

// in every language of the home, never the English word left over
for (const l of I18N.langs) {
  I18N.set(l.id);
  const said = home.wxText({ code: 73 });
  ok(/^en/.test(l.id) ? said === "Snow" : said && said !== "Snow", "snow in " + l.id + ": " + said);
}
console.log("ok: " + n + " checks");
