// The TV's Settings words (the phone card, the new left list, More and the music card rows) are in every
// language the TV speaks, never English in a German home (28 Nov 2026). es-MX only lists what Mexico says
// differently and falls back to es; en-GB has no words of its own and falls back to en.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

console.log('Running Settings words i18n tests...');
const src = fs.readFileSync(path.join(__dirname, '../tv-home/web/i18n.js'), 'utf8');
const sandbox = { window: {}, navigator: { language: 'en' }, document: { documentElement: {} } };
vm.runInNewContext(src, sandbox);
const I18N = sandbox.window.I18N, S = I18N.strings;
const word = (l, k) => { const own = (S[l.id] || {})[k]; return own != null ? own : (l.base && S[l.base][k]); };

const KEYS = ['set_title', 'set_phone', 'set_phone_sub', 'set_phone2_head', 'set_phone2_sub', 'set_phone2_sub_nocode', 'sec_phone', 'sec_picture',
  'sec_remote', 'sec_thistv', 'sec_more', 'sec_help', 'set_more_hint', 'sec_music',
  'spotify_card_style', 'spotify_mini_align', 'spotify_heading_np', 'np_shuffle', 'np_repeat_one', 'music_sleep_set',
  'audio_output', 'audio_out_wired'];
const holes = (s) => (String(s).match(/\{\w+\}/g) || []).sort().join(',');
I18N.langs.forEach(function (l) {
  if (l.id === 'en') return;
  I18N.set(l.id);
  KEYS.forEach(function (k) {
    const own = word(l, k);
    assert(own != null, l.id + ' is missing ' + k);
    assert.strictEqual(holes(own), holes(S.en[k]), l.id + ' placeholders differ for ' + k);
    assert(!/[–—]/.test(own), l.id + ' ' + k + ' has a long dash');
  });
});
// the left list names come from the words, not English typed into app.js
const app = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.js'), 'utf8');
assert(!/"Picture and sound"|"Remote and buttons"|"\(Updates, help, reset\)"/.test(app), 'app.js still has the English list names');
assert(/t\("set_more_hint"\)/.test(app), 'the More hint is translated');
// no phone link, no code drawn: the Set up from your phone row says where to go, never "scan the code"
(function () {
  const m = /function setupPhoneRows\(\) \{[\s\S]*?\n  \}/.exec(app);
  assert(m, 'setupPhoneRows found');
  assert(/noCode\s*=\s*!phoneLinkFn\(\)/.test(m[0]), 'setupPhoneRows tests phoneLinkFn() like phoneQr');
  assert(/t\(noCode \? "set_phone2_sub_nocode" : "set_phone2_sub"\)/.test(m[0]), 'no phone link uses set_phone2_sub_nocode');
  I18N.langs.forEach(function (l) {
    const own = word(l, 'set_phone2_sub_nocode');
    assert(own, l.id + ' has set_phone2_sub_nocode');
    assert(/couchtv\.[a-z.]+\/account/.test(own), l.id + ' nocode names the account page');
    assert(!/Scan|扫描/i.test(own), l.id + ' nocode text never says scan');
  });
})();
I18N.set('de');
assert.strictEqual(I18N.t('sec_picture'), 'Bild und Ton');
// Designs sits under More since 0.13.16: no step anywhere on the TV says the old way there
const old = /Home settings, Designs/;
['app.js', 'widgets.js', 'design.js', 'widget-caps.js', 'caps-words.js', 'widget-lines.js', 'designer-gate.js', 'index.html'].forEach(function (f) {
  assert(!old.test(fs.readFileSync(path.join(__dirname, '../tv-home/web', f), 'utf8')), f + ' still says Home settings, Designs');
});
Object.keys(S.en).forEach(function (k) { assert(!old.test(S.en[k]), k + ' still says Home settings, Designs'); });
console.log('Settings words i18n tests passed.');
