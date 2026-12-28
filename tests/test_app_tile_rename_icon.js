// Hold OK on a dock app: Rename and Change icon (#320). A TV's own input app shows a plain Android icon and a
// name like "TifLauncher"; the tile can be called "PS5" with the PS5 icon instead. Kept in Home settings
// (ST.app_tiles), so the bridge, the phone's Arrange apps and a reset of the other settings keep it.
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const source = fs.readFileSync(require('path').join(__dirname, '../tv-home/web/app.js'), 'utf8');

function pull(name) {
  const start = source.indexOf('  function ' + name + '(');
  assert(start >= 0, 'function exists: ' + name);
  const firstLine = source.slice(start, source.indexOf('\n', start)).trimEnd();   // a one line function
  return firstLine.endsWith('}') ? firstLine : source.slice(start, source.indexOf('\n  }', start) + 4);
}
function pullVar(name) {
  const start = source.indexOf('  var ' + name + ' = ');
  assert(start >= 0, 'var exists: ' + name);
  return source.slice(start, source.indexOf(';\n', start) + 1);
}

const TIF = { kind: 'app', package: 'com.example.tiflauncher', name: 'TifLauncher' };
const NETFLIX = { kind: 'app', package: 'com.netflix.ninja', name: 'Netflix' };

function setup(ST = {}) {
  const calls = { saved: 0, grid: 0, flash: [], typing: null, opened: 0 };
  const context = {
    ST, TV: null, OFFLINE: false, PREVIEW: false, ON_TV: false, ON_TV_ADB: false, zone: 'grid', hintFlash: '', g: 0, lift: null,
    DOCK_BANNERS: false, newApps: [], data: { bridge: true, apps: [] }, SET: { keyFocus: null, col: 'secs', sec: 0, msg: '' },
    t: (key, vars) => key + (vars && vars.name ? ':' + vars.name : ''),
    flash: text => calls.flash.push(text), tuneCan: () => false,
    saveSettings: () => { calls.saved++; }, renderGrid: () => { calls.grid++; }, paintFocus() {}, renderAppMenu() {}, closeAppMenu() {},
    iconUrl: pkg => 'http://tvos.invalid/icon/' + pkg, isNew: () => false, updReady: () => false,
    openSettings: () => { calls.opened++; context.zone = 'settings'; }, secIndex: id => (id === 'remote' ? 2 : -1),
    startTyping: spec => { calls.typing = spec; }
  };
  vm.createContext(context);
  vm.runInContext('var amI = 0, amItems = [], amApp = null;', context);
  for (const v of ['ICONS', 'APP_ORDER', 'APP_LAST', 'HIDDEN', 'TUCKED', 'TUCKED_NAMES', 'BUILTIN_GLYPH', 'TILE_ICONS', 'TILE_ICON_NAMES']) vm.runInContext(pullVar(v), context);
  for (const name of ['esc', 'cleanName', 'tucked', 'tileOwn', 'withTile', 'setTile', 'tileFace', 'sortApps', 'builtinFace', 'dockHTML', 'dotHTML',
    'openAppMenu', 'bridgeCanStop', 'doAppMenu', 'openIconMenu', 'renameTile']) vm.runInContext(pull(name), context);
  context.data.apps = context.sortApps([TIF, NETFLIX]);
  return { context, calls };
}
const acts = c => Array.from(c.amItems, i => i.act);
const app = (c, pkg) => c.data.apps.filter(a => a.package === pkg)[0];
const choose = (c, pred) => { c.amI = Array.from(c.amItems).findIndex(pred); assert(c.amI >= 0, 'menu item there'); c.doAppMenu(); };

// The menu has Rename and Change icon next to Move and Hide
let s = setup();
s.context.openAppMenu(app(s.context, TIF.package));
assert.deepStrictEqual(acts(s.context).slice(0, 4), ['move', 'hide', 'rename', 'icon']);

// Change icon lists the app's own icon (its picture) first, then the input tiles' drawn icons
choose(s.context, i => i.act === 'icon');
assert.strictEqual(s.context.zone, 'appmenu');
assert.deepStrictEqual(Array.from(s.context.amItems, i => i.icon), ['', 'ps5', 'xbox', 'switch', 'hdmi']);
assert.strictEqual(s.context.amItems[0].img, 'http://tvos.invalid/icon/com.example.tiflauncher');
assert.strictEqual(s.context.amItems[1].glyph, 'ps5');
assert.strictEqual(s.context.amI, 0, 'no icon of your own yet: the app\'s own is picked');

// Picking one keeps it in Home settings and draws it on the tile
choose(s.context, i => i.icon === 'ps5');
assert.deepStrictEqual(JSON.parse(JSON.stringify(s.context.ST.app_tiles)), { 'com.example.tiflauncher': { icon: 'ps5' } });
assert.strictEqual(s.calls.saved, 1);
assert.strictEqual(s.calls.grid, 1);
assert.deepStrictEqual(s.calls.flash, ['saved']);
let tile = s.context.dockHTML(app(s.context, TIF.package));
assert(/class="tile app dock-ic input-ic ic-ps5"/.test(tile), tile);
assert(tile.indexOf(s.context.ICONS.ps5) >= 0, 'the drawn PS5 icon');
assert(tile.indexOf('tvos.invalid/icon') < 0, 'not the app\'s own picture');
// Netflix is untouched
assert(s.context.dockHTML(app(s.context, NETFLIX.package)).indexOf('tvos.invalid/icon/com.netflix.ninja') >= 0);

// Change icon again: the one in use is picked; the app's own icon takes it off again
s.context.openIconMenu(app(s.context, TIF.package));
assert.strictEqual(s.context.amI, 1);
choose(s.context, i => i.icon === '');
assert.strictEqual(s.context.ST.app_tiles, undefined, 'nothing of your own left: the key goes');
assert(!app(s.context, TIF.package).tileIcon);

// Rename opens the typing box people are renamed with, on this app's row in Remote and apps
s = setup();
s.context.openAppMenu(app(s.context, TIF.package));
choose(s.context, i => i.act === 'rename');
assert.strictEqual(s.calls.opened, 1);
assert.strictEqual(s.context.SET.sec, 2);
assert.strictEqual(s.context.SET.col, 'rows');
assert.strictEqual(s.context.SET.keyFocus, 'app:com.example.tiflauncher');
assert.strictEqual(s.calls.typing.label, 'tile_rename_type:TifLauncher');
assert.strictEqual(s.calls.typing.value, 'TifLauncher');
s.calls.typing.submit('  PS5   console\n');
assert.deepStrictEqual(JSON.parse(JSON.stringify(s.context.ST.app_tiles)), { 'com.example.tiflauncher': { name: 'PS5 console' } });
assert.strictEqual(app(s.context, TIF.package).name, 'PS5 console');
assert.strictEqual(app(s.context, TIF.package).appName, 'TifLauncher', 'the app\'s own name is kept');
assert.strictEqual(s.context.SET.msg, 'saved');
// a name and an icon together; renaming again starts from the name in use
s.context.setTile(TIF.package, { icon: 'xbox' });
s.context.renameTile(app(s.context, TIF.package));
assert.strictEqual(s.calls.typing.value, 'PS5 console');
s.calls.typing.submit('PS5');
assert.deepStrictEqual(JSON.parse(JSON.stringify(s.context.ST.app_tiles)), { 'com.example.tiflauncher': { name: 'PS5', icon: 'xbox' } });
// a long name is cut to 40 characters with no space left at the end (the bridge keeps it as it is)
s.calls.typing.submit('a'.repeat(39) + ' b');
assert.strictEqual(s.context.ST.app_tiles['com.example.tiflauncher'].name, 'a'.repeat(39));
// empty, or the app's own name: the app's own name again (the icon stays)
s.calls.typing.submit('');
assert.deepStrictEqual(JSON.parse(JSON.stringify(s.context.ST.app_tiles)), { 'com.example.tiflauncher': { icon: 'xbox' } });
s.calls.typing.submit('Renamed');
s.calls.typing.submit('TifLauncher');
assert.deepStrictEqual(JSON.parse(JSON.stringify(s.context.ST.app_tiles)), { 'com.example.tiflauncher': { icon: 'xbox' } });
tile = s.context.dockHTML(app(s.context, TIF.package));
assert(/<span>TifLauncher<\/span>/.test(tile), tile);

// Settings from the bridge or an older copy: only a known icon and a real name count
s = setup({ app_tiles: { 'com.example.tiflauncher': { name: '   ', icon: 'rocket' }, 'com.netflix.ninja': { name: 'Films', icon: 'hdmi' }, junk: 'x' } });
assert.strictEqual(app(s.context, TIF.package).name, 'TifLauncher');
assert(!app(s.context, TIF.package).tileIcon);
assert.strictEqual(app(s.context, NETFLIX.package).name, 'Films');
assert.strictEqual(app(s.context, NETFLIX.package).tileIcon, 'hdmi');
// sortApps runs again on the same list (after each change): the app's own name stays underneath
s.context.data.apps = s.context.sortApps(s.context.sortApps(s.context.data.apps));
assert.strictEqual(app(s.context, NETFLIX.package).appName, 'Netflix');
assert.strictEqual(app(s.context, NETFLIX.package).name, 'Films');
s = setup({ app_tiles: ['not', 'a', 'map'] });
assert.strictEqual(app(s.context, NETFLIX.package).name, 'Netflix');

// A name you gave never tucks an app behind More apps, nor brings a tucked one out (by the app's own name)
s = setup({ app_tiles: { 'com.example.browser': { name: 'Browser' }, 'com.example.usb': { name: 'Photos' } } });
const tuck = s.context.sortApps([{ kind: 'app', package: 'com.example.browser', name: 'Web' }, { kind: 'app', package: 'com.example.usb', name: 'USB player' }]);
assert.strictEqual(s.context.tucked(tuck[0]), false);
assert.strictEqual(s.context.tucked(tuck[1]), true);

// Reset (Help and reset) keeps the apps' own settings with the hidden apps
const reset = pull('resetSettings');
assert(/apps\.app_tiles = ST\.app_tiles/.test(reset) && /apps\.hidden_apps = ST\.hidden_apps/.test(reset), 'reset keeps hidden_apps and app_tiles');

console.log('app tile rename and icon: ok');
