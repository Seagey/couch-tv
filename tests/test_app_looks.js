// Your own name and icon on an app tile (#320): home.app_looks in config.json and Home settings' app_looks
// (the TV remote's Name and icon, the phone's Arrange apps), in tv-home/web/app.js. Only the input tiles'
// icons; a picture only from config.json and only as a file inside the app; Home settings' entry for an app
// replaces config.json's; the tile is drawn like an input tile; the TV still tells the phone the app's own name.
// Run: node tests/test_app_looks.js
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');
const source = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.js'), 'utf8').replace(/\r\n/g, '\n');

function pull(name) {
  const start = source.indexOf('  function ' + name + '(');
  assert(start >= 0, 'function exists: ' + name);
  const firstLine = source.slice(start, source.indexOf('\n', start)).trimEnd();
  return firstLine.endsWith('}') ? firstLine : source.slice(start, source.indexOf('\n  }', start) + 4);
}
function line(start) {
  const i = source.indexOf(start);
  assert(i >= 0, 'line exists: ' + start);
  return source.slice(i, source.indexOf('\n', i));
}

function setup(home = {}, st = {}) {
  const saved = [];
  const context = {
    HOME: home, ST: st, LOOKS: {}, data: { apps: [] }, SET: {}, ICONS: {}, TV: null,
    t: (k, v) => k + (v && v.name ? ':' + v.name : ''),
    esc: (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
    saveSettings() { saved.push(JSON.parse(JSON.stringify(context.ST))); },
    head: (label) => ({ kind: 'head', label }), info: (key, label) => ({ kind: 'info', key, label }),
    startTyping(spec) { context.typing = spec; }
  };
  vm.createContext(context);
  // the drawn icons, as the home has them
  const icons = source.slice(source.indexOf('  var ICONS = {'), source.indexOf('\n  };\n', source.indexOf('  var ICONS = {')) + 6);
  vm.runInContext(icons, context);
  vm.runInContext(line('  var LOOK_ICONS = '), context);
  vm.runInContext(line('  var LOOK_KEY = '), context);
  for (const name of ['lookImage', 'cleanLook', 'appLooks', 'applyLooks', 'lookFace', 'lookCls', 'inputFace', 'inputArtKey', 'inputArtUrl',
    'canLook', 'lookApp', 'lookOwnName', 'lookRowsFor', 'setAppLook']) vm.runInContext(pull(name), context);
  context.LOOKS = context.appLooks(home.app_looks, st.app_looks);
  return { context, saved };
}

const TIF = 'com.cvte.tv.tiflauncher';
const tif = () => ({ kind: 'app', package: TIF, name: 'TifLauncher' });

// 1. the issue's example from config.json: the tile says PS5 with the ps5 icon, drawn like an input tile
let { context } = setup({ app_looks: { [TIF]: { name: 'PS5', icon: 'ps5' } } });
let apps = context.applyLooks([tif(), { kind: 'app', package: 'com.netflix.ninja', name: 'Netflix' }]);
assert.strictEqual(apps[0].name, 'PS5');
assert.strictEqual(apps[0].ownName, 'TifLauncher');
assert.deepStrictEqual(JSON.parse(JSON.stringify(apps[0].look)), { name: 'PS5', icon: 'ps5' });
assert.strictEqual(apps[1].name, 'Netflix');
assert.strictEqual(apps[1].look, null);
const face = context.lookFace(apps[0]);
assert(face.includes('input-ic ic-ps5'), face);
assert(face.includes(context.ICONS.ps5), 'the PS5 drawing');
assert.strictEqual(context.lookCls(apps[0]), ' input-ic ic-ps5');
assert.strictEqual(context.lookCls(apps[1]), '');
// applying again (the home starts again) keeps the app's own name
context.applyLooks(apps);
assert.strictEqual(apps[0].ownName, 'TifLauncher');
// every icon has its own drawing (cable and pc too, which inputs drew as HDMI before)
for (const ic of context.LOOK_ICONS) assert(context.ICONS[ic], 'drawing for ' + ic);

// 2. a name only: the app keeps its own picture
({ context } = setup({ app_looks: { [TIF]: { name: 'Living room box' } } }));
apps = context.applyLooks([tif()]);
assert.strictEqual(apps[0].name, 'Living room box');
assert.strictEqual(apps[0].look, null);

// 3. a picture: only a file inside the app, never a web address; a failed picture falls back to the icon
({ context } = setup({ app_looks: { [TIF]: { image: 'backgrounds/mine/ps5.png', icon: 'ps5' } } }));
apps = context.applyLooks([tif()]);
const pic = context.lookFace(apps[0]);
assert(pic.includes('src="backgrounds/mine/ps5.png"') && pic.includes('data-err="svg"'), pic);
for (const bad of ['https://example.com/a.png', '//example.com/a.png', '../a.png', 'javascript:alert(1)//.png', 'a.gif', 5]) {
  ({ context } = setup({ app_looks: { [TIF]: { image: bad } } }));
  assert.deepStrictEqual(JSON.parse(JSON.stringify(context.LOOKS[TIF])), {}, String(bad));
}
// ... and never from Home settings (the TV and the phone set names and icons only)
({ context } = setup({}, { app_looks: { [TIF]: { image: 'backgrounds/mine/ps5.png' } } }));
assert.deepStrictEqual(JSON.parse(JSON.stringify(context.LOOKS[TIF])), {});

// 4. only the known icons, tidy names, app ids as keys
({ context } = setup({ app_looks: { 'a.b': { icon: 'PS5', name: '  Play   Station 5  ' }, 'c.d': { icon: '<svg onload=x>' },
  '../x': { name: 'y' }, 'e f': { name: 'y' }, 'g.h': 'PS5', 'i.j': { name: 'x'.repeat(50) } } }));
assert.deepStrictEqual(JSON.parse(JSON.stringify(context.LOOKS)), { 'a.b': { name: 'Play Station 5' }, 'c.d': {}, 'i.j': { name: 'x'.repeat(30) } });
const many = {};
for (let i = 0; i < 100; i++) many['com.app' + i] = { name: 'n' };
({ context } = setup({ app_looks: many }));
assert.strictEqual(Object.keys(context.LOOKS).length, 60);

// 5. Home settings' entry for an app replaces config.json's whole
({ context } = setup({ app_looks: { [TIF]: { name: 'PS5', icon: 'ps5' } } }, { app_looks: { [TIF]: { icon: 'xbox' } } }));
assert.deepStrictEqual(JSON.parse(JSON.stringify(context.LOOKS[TIF])), { icon: 'xbox' });
// an empty one is the app's own look, over config.json's
({ context } = setup({ app_looks: { [TIF]: { name: 'PS5', icon: 'ps5' } } }, { app_looks: { [TIF]: {} } }));
apps = context.applyLooks([tif()]);
assert.strictEqual(apps[0].name, 'TifLauncher');
assert.strictEqual(apps[0].look, null);

// 6. Name and icon with the TV remote (Home settings): rows, typing a name, picking an icon, Reset
let saved;
({ context, saved } = setup());
context.data.apps = context.applyLooks([tif()]);
let rows = context.lookRowsFor(TIF);
assert.deepStrictEqual(Array.from(rows.filter((r) => r.kind === 'choice'), (r) => r.key), ['lk-icon:', 'lk-icon:ps5', 'lk-icon:xbox', 'lk-icon:switch', 'lk-icon:hdmi', 'lk-icon:cable', 'lk-icon:pc']);
assert(rows.find((r) => r.key === 'lk-icon:').checked, "the app's own icon to start with");
assert(!rows.some((r) => r.key === 'lk-reset'), 'nothing to reset yet');
rows.find((r) => r.key === 'lk-name').act();
assert.strictEqual(context.typing.value, 'TifLauncher');
context.typing.submit('  PS5 ');
rows = context.lookRowsFor(TIF);
rows.find((r) => r.key === 'lk-icon:ps5').act();
assert.deepStrictEqual(saved[saved.length - 1].app_looks, { [TIF]: { name: 'PS5', icon: 'ps5' } });
assert.strictEqual(context.data.apps[0].name, 'PS5');
assert(context.data.apps[0].look, 'drawn with the PS5 icon now');
rows = context.lookRowsFor(TIF);
assert(rows.find((r) => r.key === 'lk-icon:ps5').checked);
assert(rows.find((r) => r.key === 'lk-real').label === 'look_real:TifLauncher');
// typing the app's own name back takes the name off; the app's own icon takes the icon off
rows.find((r) => r.key === 'lk-name').act(); context.typing.submit('TifLauncher');
context.lookRowsFor(TIF).find((r) => r.key === 'lk-icon:').act();
assert.strictEqual(context.ST.app_looks, undefined, 'nothing left: the key goes');
// Reset takes the app's entry out, so config.json's look shows again
({ context, saved } = setup({ app_looks: { [TIF]: { name: 'PS5', icon: 'ps5', image: 'backgrounds/mine/ps5.png' } } }));
context.data.apps = context.applyLooks([tif()]);
context.lookRowsFor(TIF).find((r) => r.key === 'lk-icon:xbox').act();
assert.deepStrictEqual(JSON.parse(JSON.stringify(context.ST.app_looks)), { [TIF]: { name: 'PS5', icon: 'xbox' } }, 'a change here has no picture');
context.lookRowsFor(TIF).find((r) => r.key === 'lk-reset').act();
assert.strictEqual(context.ST.app_looks, undefined);
assert.strictEqual(context.LOOKS[TIF].image, 'backgrounds/mine/ps5.png');
// the app's own icon over config.json's stays as an empty entry
context.lookRowsFor(TIF).find((r) => r.key === 'lk-icon:').act();
assert.deepStrictEqual(JSON.parse(JSON.stringify(context.ST.app_looks)), { [TIF]: { name: 'PS5' } });

// 7. which tiles can have a look: apps, not inputs, screens or the home's own tiles
assert(context.canLook(tif()));
assert(context.canLook({ package: 'com.netflix.ninja', name: 'Netflix' }));
for (const it of [{ kind: 'input', package: 'input:HDMI_1' }, { kind: 'screen', package: 'screen:pc' }, { kind: 'gear' }, { kind: 'app', package: 'input:HDMI_1' }])
  assert(!context.canLook(it), JSON.stringify(it));

// 8. wiring: the menu, both tile drawers, the settings read, and the phone gets the app's own name
assert(/act: "look", label: t\("ctx_look"\)/.test(source), 'hold OK offers Name and icon');
assert(/if \(it\.act === "look"\) \{ openLookPage\(a\.package\); return; \}/.test(source));
assert.strictEqual((source.match(/else if \(it\.look\) face = lookFace\(it\);/g) || []).length, 2, 'the dock and the grid draw the look');
assert(/LOOKS = appLooks\(HOME\.app_looks, ST\.app_looks\);/.test(source), 'read with the other Home settings');
assert(/name: it\.ownName \|\| it\.name/.test(source), 'reportApps sends the app\'s own name');

console.log('app looks: ok');
