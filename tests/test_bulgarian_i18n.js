const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

console.log('Running Bulgarian i18n tests...');

const src = fs.readFileSync(path.join(__dirname, '../tv-home/web/i18n.js'), 'utf8').replace(/\r\n/g, '\n');
function loadTv(language) {
  const sandbox = { window: {}, navigator: { language }, document: { documentElement: {} } };
  vm.runInNewContext(src, sandbox);
  return { I18N: sandbox.window.I18N, html: sandbox.document.documentElement };
}

const tv = loadTv('bg-BG');
const I18N = tv.I18N;
const S = I18N.strings;
assert(S.bg, 'the TV home has a Bulgarian (bg) block');
assert(I18N.langs.some((lang) => lang.id === 'bg' && lang.name === 'Български'), 'bg is in LANGS as Български');

const holes = (text) => (text.match(/\{\w+\}/g) || []).slice().sort().join(',');
Object.keys(S.en).filter((key) => !/^(err|note)_/.test(key)).forEach((key) => {
  assert(key in S.bg, `S.bg is missing ${key}`);
});
Object.keys(S.bg).forEach((key) => {
  assert(key in S.en, `S.bg has ${key}, which English does not`);
  assert.strictEqual(typeof S.bg[key], 'string', `${key} is a plain string`);
  assert.strictEqual(holes(S.bg[key]), holes(S.en[key]), `placeholders differ for ${key}: "${S.bg[key]}"`);
  assert(!/"[^"]*"/.test(S.bg[key]), `${key} uses English "quotes"; use „…“`);
  const words = S.en[key].replace(/\{\w+\}/g, '');
  if (/[a-z]{4,}/i.test(words) && words.length > 12) {
    assert(/[а-яА-Я]/.test(S.bg[key]), `${key} looks untranslated: "${S.bg[key]}"`);
  }
});

assert.strictEqual(I18N.device(), 'bg', 'bg-BG picks Bulgarian');
assert.strictEqual(loadTv('bg').I18N.device(), 'bg', 'bare bg picks Bulgarian');

I18N.set('bg');
assert.strictEqual(I18N.lang(), 'bg');
assert.strictEqual(tv.html.lang, 'bg-BG');
assert.strictEqual(tv.html.dir, 'ltr');
assert.strictEqual(I18N.clock(), '24h');
assert.strictEqual(I18N.country(), 'BG');
assert.strictEqual(I18N.locale(), 'bg-BG');
assert.strictEqual(I18N.t('kids_ep', { s: 2, e: 4 }), 'Сезон 2, епизод 4');
assert.strictEqual(I18N.t('loc_none', { q: 'Пловдив' }), 'Няма резултати за „Пловдив“.');

console.log('Bulgarian i18n tests passed.');
