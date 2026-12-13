const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

console.log('Running German i18n tests...');

// The TV home (tv-home/web/i18n.js): load it the way the TV does, with a German TV language.
const src = fs.readFileSync(path.join(__dirname, '../tv-home/web/i18n.js'), 'utf8').replace(/\r\n/g, '\n');
function loadTv(language) {
  const sandbox = { window: {}, navigator: { language: language }, document: { documentElement: {} } };
  vm.runInNewContext(src, sandbox);
  return { I18N: sandbox.window.I18N, html: sandbox.document.documentElement };
}

const tv = loadTv('de-DE');
const I18N = tv.I18N;
const S = I18N.strings;
assert(S.de, 'the TV home has a German (de) block');
const deLang = I18N.langs.filter(function (l) { return l.id === 'de'; })[0];
assert(deLang, 'de is in LANGS');
assert.strictEqual(deLang.name, 'Deutsch');
assert.strictEqual(deLang.locale, 'de-DE');
assert.strictEqual(deLang.clock, '24h', 'de says 24 hour');
assert.strictEqual(deLang.country, 'DE', 'de looks for places in Germany first');

// every English word has a German one, with the same {placeholders}
const holes = function (s) { return (s.match(/\{\w+\}/g) || []).slice().sort().join(','); };
Object.keys(S.en).forEach(function (key) {
  assert(key in S.de, `S.de is missing ${key}`);
  assert.strictEqual(typeof S.de[key], 'string', `${key} is a plain string`);
  assert.strictEqual(holes(S.de[key]), holes(S.en[key]), `placeholders differ for ${key}: "${S.de[key]}"`);
});
Object.keys(S.de).forEach(function (key) {
  assert(key in S.en, `S.de has ${key}, which English does not`);
});

// a TV set to German speaks German without Home settings
assert.strictEqual(I18N.device(), 'de', 'de-DE picks de');
assert.strictEqual(loadTv('de').I18N.device(), 'de', 'bare de picks de');
assert.strictEqual(loadTv('de-AT').I18N.device(), 'de', 'de-AT picks de');

I18N.set('de');
assert.strictEqual(I18N.lang(), 'de');
assert.strictEqual(tv.html.lang, 'de-DE');
assert.strictEqual(tv.html.dir, 'ltr');
assert.strictEqual(I18N.clock(), '24h');
assert.strictEqual(I18N.country(), 'DE');
assert.strictEqual(I18N.locale(), 'de-DE');
assert.strictEqual(I18N.t('n_min', { n: 5 }), '5 Min.');
assert.strictEqual(I18N.t('keep_watching'), 'Weiterschauen');
assert.strictEqual(I18N.t('welcome_sub'), 'Wähle das Aussehen deines Startbildschirms. Du kannst es jederzeit in den Startbildschirm-Einstellungen ändern.');

assert.strictEqual(typeof I18N.tBridge, 'function', 'tv-home/web/i18n.js exposes I18N.tBridge');
assert.strictEqual(
  I18N.tBridge('err_app_not_installed', { app: 'Netflix' }, 'Netflix is not installed on the TV'),
  'Netflix ist auf dem Fernseher nicht installiert',
  'tv-home tBridge returns the German translation when lang is de'
);
assert.strictEqual(
  I18N.tBridge(null, null, 'Fallback text'),
  'Fallback text',
  'tv-home tBridge returns fallback when key is null'
);
assert.strictEqual(
  I18N.tBridge('err_unknown_nonexistent_key', null, 'Fallback text'),
  'Fallback text',
  'tv-home tBridge returns fallback when key is unknown'
);
const tvEs = loadTv('es-ES');
tvEs.I18N.set('es');
assert.strictEqual(
  tvEs.I18N.tBridge('err_app_not_installed', { app: 'Netflix' }, 'Netflix is not installed on the TV'),
  'Netflix is not installed on the TV',
  'tv-home tBridge returns fallback (not S.en) when lang does not define key'
);

// The phone remote (remote/src/i18n.js) is an ES module that imports react, so cut the
// S.en and S.de object literals out of the text and evaluate just those.
const rsrc = fs.readFileSync(path.join(__dirname, '../remote/src/i18n.js'), 'utf8').replace(/\r\n/g, '\n');
function literal(name) {
  const m = rsrc.match(new RegExp('^S' + name.replace('.', '\\.') + ' = (\\{[\\s\\S]*?\\n\\});', 'm'));
  assert(m, `the phone remote has an S${name} block`);
  return new Function('return ' + m[1])();
}
const R = { en: literal('.en'), de: literal('.de') };
assert.deepStrictEqual(Object.keys(R.de), Object.keys(R.en), 'the remote S.de has the same keys as S.en, in the same order');
Object.keys(R.en).forEach(function (key) {
  assert.strictEqual(typeof R.de[key], 'string', `remote ${key} is a plain string`);
  assert.strictEqual(holes(R.de[key]), holes(R.en[key]), `remote placeholders differ for ${key}: "${R.de[key]}"`);
});
assert(rsrc.includes("{ id: 'de', name: 'Deutsch', locale: 'de-DE' },\n"), 'the remote LANGS has Deutsch (de-DE)');
// a phone set to German starts in German before it has heard the TV's language
const guessFn = rsrc.match(/function guess\(\) \{[\s\S]*?\n\}/);
assert(guessFn && /\/\^de\/i\.test\(n\)\) return 'de';/.test(guessFn[0]), 'guess() returns de for a German phone');

// tBridge(key, vars, fallback) in remote/src/i18n.js
function loadRemote(language) {
  const cleaned = rsrc
    .replace(/^import .*?;\n/m, 'const useEffect = () => {}, useState = (v) => [v, () => {}];\n')
    .replace(/^export /gm, '');
  const sandbox = {
    navigator: { language },
    document: { documentElement: {} },
    localStorage: { getItem: () => null, setItem: () => {} },
    Set,
  };
  vm.runInNewContext(cleaned + '\nthis.__exports = { t, tBridge, setChoice, locale };', sandbox);
  return sandbox.__exports;
}

const remoteDe = loadRemote('de-DE');
assert.strictEqual(typeof remoteDe.tBridge, 'function', 'remote/src/i18n.js exports tBridge');
assert.strictEqual(remoteDe.locale(), 'de-DE', 'a German phone starts in German');
assert.strictEqual(remoteDe.t('turn_on'), 'Fernseher einschalten');
assert.strictEqual(remoteDe.t('now_on_tv'), 'Jetzt auf dem Fernseher');
assert.strictEqual(remoteDe.t('n_min', { n: 5 }), '5 Min.');
assert.strictEqual(
  remoteDe.tBridge('err_app_not_installed', { app: 'Netflix' }, 'Netflix is not installed on the TV'),
  'Netflix ist auf dem Fernseher nicht installiert',
  'tBridge returns the German translation when lang is de'
);
assert.strictEqual(
  remoteDe.tBridge(null, null, 'Fallback text'),
  'Fallback text',
  'tBridge returns fallback when key is null'
);
assert.strictEqual(
  remoteDe.tBridge(undefined, null, 'Fallback text'),
  'Fallback text',
  'tBridge returns fallback when key is undefined'
);
assert.strictEqual(
  remoteDe.tBridge('err_unknown_nonexistent_key', null, 'Fallback text'),
  'Fallback text',
  'tBridge returns fallback when key is unknown'
);

const remoteEs = loadRemote('es-ES');
assert.strictEqual(
  remoteEs.tBridge('err_app_not_installed', { app: 'Netflix' }, 'Netflix is not installed on the TV'),
  'Netflix is not installed on the TV',
  'tBridge returns fallback (not S.en) when lang does not define key'
);

// Cross-repo parity: every err_*, note_*, ask_* key emitted by bridge/*.py (plus client-side
// error keys from remote/src/api.js) must exist in both S.en and S.de.
const bridgeDir = path.join(__dirname, '../bridge');
const bridgeKeys = new Set([
  'err_bridge_timeout',
  'err_bridge_unreachable',
  'err_tv_not_connected',
  'err_not_found',
  'err_something_wrong',
]);
for (const file of fs.readdirSync(bridgeDir)) {
  if (!file.endsWith('.py') || file.startsWith('test_')) continue;
  const py = fs.readFileSync(path.join(bridgeDir, file), 'utf8');
  const re = /['"]((?:err|note|ask)_[a-z0-9_]+)['"]/g;
  let m;
  while ((m = re.exec(py)) !== null) {
    const k = m[1];
    if (k === 'note_key' || k === 'note_vars' || k === 'error_key' || k === 'error_vars') continue;
    bridgeKeys.add(k);
  }
}
for (const key of Array.from(bridgeKeys).sort()) {
  assert(key in R.en, `remote S.en is missing bridge key ${key}`);
  assert(key in R.de, `remote S.de is missing bridge key ${key}`);
  if (/^(err|note)_/.test(key) && ![
    'err_bridge_timeout',
    'err_bridge_unreachable',
    'err_not_found',
    'err_something_wrong',
  ].includes(key)) {
    assert(key in S.en, `tv-home S.en is missing bridge key ${key}`);
    assert(key in S.de, `tv-home S.de is missing bridge key ${key}`);
  }
}

console.log('German i18n tests passed.');
