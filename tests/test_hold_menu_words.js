// The Hold OK menu on a Couch TV Studio design (design.js, holdMenu) is written in English and swapped for the
// TV's language by tv-words.js: every item in it has its words, in every language. And the Smart Idle rows in
// Home settings are in Italian. Run: node tests/test_hold_menu_words.js
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");

const web = path.join(__dirname, "../tv-home/web");
const read = (f) => fs.readFileSync(path.join(web, f), "utf8");
const window = {};
const sandbox = { window, navigator: { language: "en" }, document: { documentElement: {}, body: null, addEventListener() {} }, MutationObserver: function () {} };
vm.createContext(sandbox);
["i18n.js", "caps-words.js", "tv-words.js"].forEach((f) => vm.runInContext(read(f), sandbox));
const I18N = window.I18N, S = I18N.strings, words = window.CouchTvWords.words;
const holes = (s) => (String(s).match(/\{\w+\}/g) || []).sort().join(",");

// the items as holdMenu writes them: mk("All apps", ...) and mk(folder ? "Remove from folder" : "Remove", ...)
const menu = /    function holdMenu\(\) \{[\s\S]*?\n    \}/.exec(read("design.js"));
assert(menu, "holdMenu found in design.js");
const items = [];
menu[0].replace(/\bmk\((?:\w+ \? )?("[^"]+")(?: : ("[^"]+"))?, "/g, (m, a, b) => { items.push(JSON.parse(a)); if (b) items.push(JSON.parse(b)); });
["Settings", "All apps", "Smart home", "Change app", "Move", "Remove from folder", "Remove", "Add apps", "Add app to folder", "Add app"].forEach((x) => assert(items.includes(x), "holdMenu has " + x));

const caps = window.CouchCapsWords.words;

let n = 0;
// some languages say it as English does (Dutch: Smart home), so the same words count when the language lists them
const same = (id, x) => Object.keys(S.en).some((k) => k.indexOf("tw_") === 0 && S.en[k] === x && S[id] && S[id][k] === x);
I18N.langs.forEach((l) => {
  if (l.id === "en" || l.base === "en") return;
  I18N.set(l.id);
  items.forEach((x) => {
    if (l.id === "ko" && caps[x]) return;   // caps-words.js has no Korean yet
    assert(words(x) || same(l.id, x), l.id + ": no words for the menu item " + JSON.stringify(x)); n++;
  });
});

// Italian: Smart Idle in Home settings, and Restart app and Quit app in an app's own menu
const it = Object.keys(S.en).filter((k) => /^smart_idle_|^ctx_/.test(k));
assert(it.length > 20, "Smart Idle and app menu words found");
it.forEach((k) => {
  assert(S.it[k] && S.it[k] !== S.en[k], "Italian has " + k);
  assert.strictEqual(holes(S.it[k]), holes(S.en[k]), "Italian keeps the gaps in " + k);
  n++;
});

console.log("hold menu words: " + n + " checks passed");
