// Arabic-Indic digits (home.digits: "arab" / "latin") tests (#325):
// - off by default (even in Arabic)
// - converts clock, date, temperature, and widget numbers without rewriting app names/passwords
// - carried by design.home, share-home, and every i18n language
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");

console.log("Running Arabic-Indic digits tests (#325)...");

const ROOT = path.join(__dirname, "..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");

// 1. i18n.js: default off, Arabic locale keeps nu-latn, dg() behaviour, all languages translated
const i18nCtx = { window: {}, navigator: { language: "en" }, document: { documentElement: {} } };
vm.runInNewContext(read("tv-home/web/i18n.js"), i18nCtx);
const I18N = i18nCtx.window.I18N;

assert.strictEqual(I18N.useDigits(), false, "digits off by default");
I18N.set("ar");
assert(I18N.locale().indexOf("nu-latn") >= 0, "Arabic locale keeps nu-latn");
assert.strictEqual(I18N.useDigits(), false, "switching to Arabic does not turn Arabic-Indic digits on");
assert.strictEqual(I18N.digits("4:49"), "4:49", "off: digits unchanged");

I18N.set("en");
I18N.setDigits(true);
assert.strictEqual(I18N.useDigits(), true);
assert.strictEqual(I18N.digits("4:49"), "٤:٤٩");
assert.strictEqual(I18N.digits("0123456789"), "٠١٢٣٤٥٦٧٨٩");
assert.strictEqual(I18N.digits("4:49pm"), "٤:٤٩pm");
assert.strictEqual(I18N.digits("7:53am"), "٧:٥٣am");
assert.strictEqual(I18N.digits("Monday 16 November · Sydney · 17°"), "Monday ١٦ November · Sydney · ١٧°");
assert.strictEqual(I18N.digits("9Now"), "9Now");
assert.strictEqual(I18N.digits("7Plus"), "7Plus");
assert.strictEqual(I18N.digits("WPA2"), "WPA2");
assert.strictEqual(I18N.digits("abc123"), "abc123");

// a language that only names its base (en-GB) has no words of its own
I18N.langs.forEach((l) => {
  const S = I18N.strings, own = S[l.id] || {};
  ["digits", "digits_latin", "digits_arab"].forEach((k) => {
    const val = own[k] != null ? own[k] : (l.base && S[l.base][k]);
    assert(val != null && val.length > 0, l.id + " missing " + k);
    assert(!/[–—]/.test(val), l.id + " " + k + " has a long dash");
  });
});

// 2. design.js: HOME_KEYS & sanitize carry digits: "arab" / "latin" and drop invalid values
const dzCtx = {
  window: { I18N, addEventListener() {}, parent: {} },
  location: { search: "?designer=1" },
  document: { documentElement: { classList: { toggle() {}, add() {}, remove() {} } }, getElementById: () => null },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  navigator: { language: "en" }
};
vm.runInNewContext(read("tv-home/web/design.js"), dzCtx);
const CD = dzCtx.window.CouchDesign;
const merged = CD.home({}, { v: 1, home: { digits: "arab" } });
assert.strictEqual(merged.digits, "arab", "design.home carries digits: arab");
const cleanedBad = CD.sanitize ? CD.sanitize({ v: 1, home: { digits: "bogus" } }) : null;
if (cleanedBad) assert.strictEqual((cleanedBad.home || {}).digits, undefined, "invalid digits dropped");

// 3. share-home.js: snapshot carries digits
const shCtx = { window: {} };
vm.runInNewContext(read("tv-home/web/share-home.js"), shCtx);
const shared = shCtx.window.CouchShare.build({ scenes: ["night"], builtIn: ["night"], digits: "arab" });
assert.strictEqual(shared.home.digits, "arab", "share-home preserves digits");
const sharedBad = shCtx.window.CouchShare.build({ scenes: ["night"], builtIn: ["night"], digits: "bogus" });
assert.strictEqual(sharedBad.home.digits, undefined, "share-home drops invalid digits");

// 4. widgets.js: converts widget text nodes when digits on, leaves Latin when off
function mkEl(tag) {
  const el = {
    nodeType: 1,
    tagName: tag.toUpperCase(),
    childNodes: [],
    style: { setProperty() {} },
    attributes: {},
    classList: {
      _s: new Set(),
      add(c) { String(c).split(/\s+/).filter(Boolean).forEach((x) => this._s.add(x)); },
      remove(c) { this._s.delete(c); },
      contains(c) { return this._s.has(c); },
      toggle(c, on) { if (on === undefined) on = !this._s.has(c); on ? this._s.add(c) : this._s.delete(c); return on; }
    },
    setAttribute(k, v) { this.attributes[k] = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, k) ? this.attributes[k] : null; },
    hasAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, k); },
    removeAttribute(k) { delete this.attributes[k]; },
    get firstChild() { return this.childNodes[0] || null; },
    get lastChild() { return this.childNodes[this.childNodes.length - 1] || null; },
    cloneNode(deep) { const c = mkEl(this.tagName); c.attributes = Object.assign({}, this.attributes); if (deep) this.childNodes.forEach((k) => c.appendChild(k.nodeType === 3 ? { nodeType: 3, nodeValue: k.nodeValue } : k.cloneNode(true))); return c; },
    appendChild(c) { if (c) { c.parentNode = this; this.childNodes.push(c); } return c; },
    insertBefore(c, ref) { const i = this.childNodes.indexOf(ref); if (i >= 0) this.childNodes.splice(i, 0, c); else this.childNodes.push(c); c.parentNode = this; return c; },
    removeChild(c) { const i = this.childNodes.indexOf(c); if (i >= 0) this.childNodes.splice(i, 1); return c; },
    querySelectorAll() { return []; },
    querySelector() { return null; },
    set innerHTML(v) { this.childNodes = v ? [{ nodeType: 3, nodeValue: String(v), parentNode: this }] : []; },
    get innerHTML() { return this.textContent; },
    set textContent(v) { this.childNodes = v ? [{ nodeType: 3, nodeValue: String(v), parentNode: this }] : []; },
    get textContent() { return this.childNodes.map((c) => c.nodeType === 3 ? c.nodeValue : c.textContent).join(""); }
  };
  return el;
}
const wDoc = {
  documentElement: { contains: () => false },
  createElement: mkEl,
  createElementNS: (_ns, t) => mkEl(t),
  createTextNode: (s) => ({ nodeType: 3, nodeValue: String(s) })
};
const wWin = { I18N, setInterval: () => 1, clearInterval() {} };
wWin.window = wWin;
vm.runInNewContext(read("tv-home/web/widgets.js"), { window: wWin, document: wDoc, setInterval: () => 1, clearInterval() {} });
const CW = wWin.CouchWidgets;

I18N.setDigits(false);
const latinClock = CW.render({ id: "c1", kind: "clock", w: 360, h: 200 }, { data: {}, clock24: true });
assert(/[0-9]/.test(latinClock.textContent) && !/[٠-٩]/.test(latinClock.textContent), "default clock uses Latin digits");

I18N.setDigits(true);
const arabClock = CW.render({ id: "c2", kind: "clock", w: 360, h: 200 }, { data: {}, clock24: true });
assert(/[٠-٩]/.test(arabClock.textContent) && !/[0-9]/.test(arabClock.textContent), "arab clock uses Arabic-Indic digits: " + arabClock.textContent);

const arabDate = CW.render({ id: "d1", kind: "date", w: 560, h: 100 }, { data: {} });
assert(/[٠-٩]/.test(arabDate.textContent) && !/[0-9]/.test(arabDate.textContent), "arab date widget uses Arabic-Indic digits: " + arabDate.textContent);

const arabWx = CW.render({ id: "w1", kind: "weather", w: 360, h: 360 }, { demo: true, data: {} });
assert(/[٠-٩]/.test(arabWx.textContent) && !/[0-9]/.test(arabWx.textContent), "arab weather widget uses Arabic-Indic digits: " + arabWx.textContent);

// guest Wi-Fi: the name and password stay as typed
const wifi = CW.render({ id: "wf", kind: "wifi", w: 900, h: 400 }, { demo: false, data: { home: { wifi: { ssid: "home-5", pass: "summer-2024", sec: "WPA" } } } });
const wifiDemo = CW.render({ id: "wf2", kind: "wifi", w: 150, h: 150 }, { demo: true, data: {} });
assert(wifiDemo.__asis === true && wifi.__asis === true, "wifi widget is left as typed");
assert(wifi.textContent.indexOf("summer-2024") >= 0, "wifi password unchanged: " + wifi.textContent);

console.log("Arabic-Indic digits tests passed.");
