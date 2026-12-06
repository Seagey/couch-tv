// Seasonal Christmas theme (home.christmas_look): off by default, toggle under Look,
// OLED Cinema / Loop / Lighter home / Studio background safeguards, gentle snow in AmbientWeather,
// and all 17 i18n languages.
// Run: node tests/test_christmas_look.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const web = path.join(__dirname, "../tv-home/web");
const app = fs.readFileSync(path.join(web, "app.js"), "utf8");
const css = fs.readFileSync(path.join(web, "app.css"), "utf8");
const html = fs.readFileSync(path.join(web, "index.html"), "utf8");
const mock = fs.readFileSync(path.join(web, "mock.js"), "utf8");
const share = fs.readFileSync(path.join(web, "share-home.js"), "utf8");

let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };

// 1. i18n: all 17 languages have the three keys without en/em-dashes
const sb = { window: {}, navigator: { language: "en" }, document: { documentElement: {} } };
vm.runInNewContext(fs.readFileSync(path.join(web, "i18n.js"), "utf8"), sb);
const langs = sb.window.I18N.langs.map((l) => l.id);
const S = sb.window.I18N.strings;
ok(langs.length === 17, "17 TV languages");
for (const lang of langs) {
  for (const k of ["christmas_look", "christmas_look_sub", "christmas_greet"]) {
    ok(typeof S[lang][k] === "string" && S[lang][k].length > 0, lang + " has " + k);
    ok(!/[\u2013\u2014]/.test(S[lang][k]), lang + " " + k + " has no en/em dash");
  }
}
ok(S.en.christmas_look === "Christmas theme" && S.en.christmas_greet === "Merry Christmas", "English wording");

// 2. HTML + CSS hooks: off unless html.theme-christmas, and suppressed in OLED / Loop / Lighter
ok(html.includes('id="christmas-glow"') && html.includes('id="christmas-garland"') && html.includes('id="christmas-greet"'), "HTML containers exist");
ok(/\.christmas-glow,\s*\.christmas-garland,\s*\.christmas-greet\s*\{\s*display:\s*none;\s*\}/.test(css), "Christmas elements are hidden by default");
ok(/html\.theme-christmas:not\(\.theme-oled\):not\(\.theme-loop\)/.test(css), "CSS excludes OLED Cinema and Loop");
ok(/html\.lighter\.theme-christmas/.test(css) && /@media \(prefers-reduced-motion: reduce\)/.test(css), "CSS disables animations/blur in Lighter home and reduced motion");

// 3. app.js: off by default, toggle under lookRows, gated in OLED / Loop / Studio background
ok(/var THEME = "night", NIGHT = true, OLED = false, LOOP = false, CHRISTMAS = false/.test(app), "CHRISTMAS starts false");
ok(/CHRISTMAS = typeof ST\.christmas_look === "boolean" \? ST\.christmas_look : HOME\.christmas_look === true;/.test(app), "readConfig defaults christmas_look to false");
ok(/key: "christmas-look"/.test(app) && /ST\.christmas_look = CHRISTMAS;/.test(app), "Look toggle saves ST.christmas_look");
ok(/"christmas-look": "lookPick"/.test(app), "ROW_RULE hides christmas-look when a Studio design owns the background");
ok(/var active = !!\(CHRISTMAS && !OLED && !LOOP && !christmasDesignBg\(\)\);/.test(app), "applyChristmasLook stays off in OLED, Loop, and Studio backgrounds");
ok(/christmas_look: CHRISTMAS/.test(app) && /"christmas_look"/.test(share), "homeSnapshot and share-home carry christmas_look");
ok(/if \(arg\("xmas"\) \|\| arg\("christmas"\)\)/.test(mock), "mock.js supports ?xmas=1 preview");

// 4. AmbientWeather.setChristmas: gentle snow when enabled, off by default, yields to explicit weather & Lighter home
const ops = [];
const classes = new Set();
const awSandbox = {
  window: {},
  location: { search: "" },
  requestAnimationFrame: () => 1,
  cancelAnimationFrame: () => {},
  Date, Math, setTimeout, clearTimeout
};
awSandbox.window = awSandbox;
vm.createContext(awSandbox);
vm.runInContext(fs.readFileSync(path.join(web, "ambient-weather.js"), "utf8"), awSandbox);
const AW = awSandbox.AmbientWeather;
AW.init(
  { width: 0, height: 0, getContext: () => ({ clearRect() {}, beginPath() {}, moveTo() {}, lineTo() {}, arc() { ops.push("arc"); }, ellipse() {}, stroke() {}, fill() {}, fillRect() {}, createRadialGradient: () => ({ addColorStop() {} }) }) },
  { style: { backgroundImage: "", opacity: "" }, classList: { add: (...xs) => xs.forEach((x) => classes.add(x)), remove: (...xs) => xs.forEach((x) => classes.delete(x)), contains: (x) => classes.has(x) } }
);
ok(AW.getType() === "clear", "AmbientWeather starts clear");
AW.setChristmas(true);
ok(AW.getType() === "snow", "Christmas theme turns on gentle snow even with ambient_weather off");
ok(!classes.has("wx-snow-tint"), "Christmas snow does not add the cold blue weather tint");
AW.setLighter(true);
AW.setLighter(false);
AW.setEnabled(true);
AW.setWeather({ code: 61, temp: 16 }, null);
ok(AW.getType() === "rain" && classes.has("wx-rain-tint"), "Explicit real rain takes priority over Christmas snow");
AW.setWeather({ code: 0, temp: 22 }, null);
ok(AW.getType() === "snow" && !classes.has("wx-snow-tint"), "Clear sky falls back to gentle Christmas snow");
AW.setChristmas(false);
ok(AW.getType() === "clear", "Turning Christmas off returns to clear");

console.log(n + " Christmas look tests passed.");
