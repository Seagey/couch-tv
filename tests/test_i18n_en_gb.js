const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(
  path.join(__dirname, "..", "tv-home", "web", "i18n.js"),
  "utf8"
);

const sandbox = {
  window: {},
  document: { documentElement: { lang: "", dir: "" } },
  navigator: { language: "en-AU", languages: ["en-AU"] },
  localStorage: { getItem: () => null, setItem: () => {} },
  console,
};
vm.createContext(sandbox);
vm.runInContext(src, sandbox);

const I18N = sandbox.window.I18N;
assert.ok(I18N, "I18N global must be exposed");

const en = I18N.langs.find((l) => l.id === "en");
assert.ok(en, "default en language must remain");
assert.strictEqual(en.locale, "en-AU", "default en locale must stay en-AU");

const enGB = I18N.langs.find((l) => l.id === "en-GB");
assert.ok(enGB, "en-GB language entry must exist");
assert.strictEqual(enGB.locale, "en-GB");
assert.strictEqual(enGB.base, "en");
assert.strictEqual(enGB.clock, "24h");
assert.strictEqual(enGB.country, "GB");

I18N.set("en-GB");
assert.strictEqual(sandbox.document.documentElement.lang, "en-GB");
assert.strictEqual(I18N.t("welcome_title"), "Welcome to Couch TV");

console.log("test_i18n_en_gb.js passed.");
