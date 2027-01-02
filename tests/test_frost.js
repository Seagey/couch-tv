// frost.js (lane L, 28 Nov 2026): the Night glass drawn once per scene. What it reads from the page, and when it
// must leave the live blur alone. The pixels themselves are checked in test_frost_browser.mjs.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

console.log('Running frost tests...');
const src = fs.readFileSync(path.join(__dirname, '../tv-home/web/frost.js'), 'utf8');
function load(classes, ua) {
  const list = new Set(classes);
  const root = { classList: { contains: (k) => list.has(k), add: (k) => list.add(k), remove: (k) => list.delete(k) }, className: classes.join(' ') };
  const win = {};
  const doc = { readyState: 'complete', documentElement: root, body: { className: '' }, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [] };
  win.window = win; win.document = doc;
  vm.runInNewContext(src, Object.assign(win, { setTimeout, clearTimeout, getComputedStyle: () => ({}), navigator: { userAgent: ua || "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 Chrome/140.0.0.0 Safari/537.36" } }));
  return { F: win.CouchFrost, list };
}
const { F } = load(['theme-night']);
const G = (s) => Array.from(F.parseGlass(s));

// the glass it can draw: a blur, with or without a saturation, in px as getComputedStyle writes it
assert.deepStrictEqual(G('blur(28px) saturate(1.7)'), [28, 1.7]);
assert.deepStrictEqual(G('blur(14px) saturate(1.7)'), [14, 1.7], 'a TV laid out at 960 px wide has a 14 px blur');
assert.deepStrictEqual(G('blur(12px)'), [12, 1]);
for (const s of ['none', '', 'blur(28px) brightness(1.1)', 'saturate(1.7) blur(28px)', 'blur(1.75rem)']) assert.strictEqual(F.parseGlass(s), null, s + ' is left live');

// the scrim and the scenes' shades: vertical gradients of colour stops, nothing else
function fakeCtx() {
  const stops = [];
  return { stops, createLinearGradient: (x0, y0, x1, y1) => { assert.deepStrictEqual([x0, y0, x1], [0, 0, 0], 'top to bottom'); return { addColorStop: (o, c) => stops.push([o, c]) }; }, fillRect() {} };
}
let c = fakeCtx();
assert.ok(F.vgrad(c, 'linear-gradient(rgba(0, 0, 0, 0) 60%, rgba(0, 0, 0, 0.5) 100%)', 100, 50));
assert.deepStrictEqual(c.stops, [[0.6, 'rgba(0, 0, 0, 0)'], [1, 'rgba(0, 0, 0, 0.5)']], 'the Night scrim');
c = fakeCtx();
assert.ok(F.vgrad(c, 'linear-gradient(rgba(0, 12, 24, 0.42) 0%, rgba(0, 12, 24, 0.12) 40%, rgba(0, 0, 0, 0) 52%, rgba(0, 20, 40, 0.5) 100%)', 100, 50), 'the waterline shade');
assert.strictEqual(c.stops.length, 4);
c = fakeCtx();
assert.ok(F.vgrad(c, 'linear-gradient(rgb(1, 2, 3), rgba(4, 5, 6, 0.5))', 10, 10), 'stops without places are spread evenly');
assert.deepStrictEqual(c.stops.map((s) => s[0]), [0, 1]);
assert.ok(F.vgrad(fakeCtx(), 'none', 1, 1), 'no shade is fine');
for (const s of ['linear-gradient(90deg, red, blue)', 'radial-gradient(red, blue)', 'url("x.png")',
  'linear-gradient(rgba(0, 0, 0, 0.5) 0%, rgba(0, 0, 0, 0) 26%), linear-gradient(rgba(0, 0, 0, 0) 32%, rgba(0, 0, 0, 0.86) 100%)']) {
  assert.strictEqual(F.vgrad(fakeCtx(), s, 1, 1), false, s + ' is not drawn here');
}

// the row's own sideways move, as app.js writes it and as computed; anything else is not read
assert.strictEqual(F.shiftOf("translateX(-542px)"), -542);
assert.strictEqual(F.shiftOf("matrix(1, 0, 0, 1, -270.5, 0)"), -270.5, "part of the way");
for (const s of ["", "none", "translateX(0px)"]) assert.strictEqual(F.shiftOf(s), 0, "'" + s + "' is at rest");
for (const s of ["matrix(1.05, 0, 0, 1.05, -10, 0)", "matrix(1, 0, 0, 1, -10, 4)", "translateX(-50%)"]) assert.strictEqual(F.shiftOf(s), null, s + ": the live blur");
// the places cards rest in: only for a row of like cards, evenly spaced (either way: right to left too)
const cards = (n, step, w, over) => Array.from({ length: n }, (_, i) => Object.assign({ tint: "rgba(30, 20, 28, 0.32)", r: { left: 80 + i * step, top: 700, width: w, height: 127 } }, over && over(i)));
const placed = F.rowOf(cards(5, 542, 520));
assert.deepStrictEqual([placed.left, placed.step, placed.top, placed.width, placed.height], [80, 542, 700, 520, 127]);
assert.strictEqual(F.rowOf(cards(5, -542, 520)).step, -542, "right to left");
assert.strictEqual(F.rowOf(cards(1, 542, 520)), null, "one card never slides");
assert.strictEqual(F.rowOf(cards(3, 400, 520)), null, "cards over each other");
assert.strictEqual(F.rowOf(cards(3, 542, 520, (i) => i === 2 ? { r: { left: 80 + 2 * 542, top: 700, width: 600, height: 127 } } : {})), null, "one wider card");
assert.strictEqual(F.rowOf(cards(3, 542, 520, (i) => i === 1 ? { tint: "red" } : {})), null, "one card of another colour");

// where it stays off: the live blur is kept
for (const k of ['lighter', 'glass', 'old-engine', 'depth-zoom', 'has-video', 'np-sync-colors', 'theme-loop', 'amb-fx']) {
  assert.strictEqual(load(['theme-night', k]).F.allowed(), false, k + ' keeps the live blur');
}
assert.strictEqual(load(['theme-classic']).F.allowed(), false, 'only the Night look');
assert.strictEqual(load(['theme-night', 'cd', 'settled']).F.allowed(), true, 'Couch Original (a design) and the focus settling');

// how the browser fills in past a panel's edges: mirrored from Chrome 129, the edge pixels repeated before; unknown: live blur
assert.strictEqual(F.edgeMode("Mozilla/5.0 (Linux; Android 12; wv) AppleWebKit/537.36 Version/4.0 Chrome/91.0.4472.114 Mobile Safari/537.36"), "clamp", "WebView 91 (the low end emulator) repeats the edge");
assert.strictEqual(F.edgeMode("Chrome/128.0.0.0"), "clamp");
assert.strictEqual(F.edgeMode("Chrome/129.0.0.0"), "mirror");
assert.strictEqual(F.edgeMode("Mozilla/5.0 HeadlessChrome/131.0.0.0 Safari/537.36"), "mirror", "headless Chrome in the tests");
assert.strictEqual(F.edgeMode("Mozilla/5.0 (Web0S; Linux/SmartTV) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/87.0.4280.88 Safari/537.36 WebAppManager"), "clamp", "webOS");
assert.strictEqual(F.edgeMode("Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 Version/17.0 Safari/605.1.15"), null);
assert.strictEqual(load(["theme-night"], "Mozilla/5.0 Safari/605.1.15").F.allowed(), false, "no Chrome version: the live blur");

// Back from an app: nothing is drawn again when nothing moved, and a card that came, went or moved takes the picture
// of the place it stands in. The whole file runs on a stand-in page: a dock, a row of cards and a scene
{
  const observers = [], timers = [], listeners = {};
  let urls = 0, shelf, tall = 127;
  const classes = (...names) => { const l = new Set(names); return { contains: (k) => l.has(k), add: (k) => l.add(k), remove: (k) => l.delete(k) }; };
  const box = (cls, at) => {
    const props = {}, e = { classList: classes(...cls.split(' ')), className: cls, isConnected: true, parentNode: null, kids: [], offsetWidth: 520, offsetHeight: 127, style: { transform: '', setProperty: (k, v) => { props[k] = v; } }, prop: (k) => props[k],
      getBoundingClientRect: () => Object.assign({ right: 0 }, at(e)), setAttribute() {}, querySelectorAll: () => [], querySelector: () => null,
      appendChild: (c) => { c.parentNode = e; e.kids.push(c); return c; }, removeChild: (c) => { e.kids = e.kids.filter((x) => x !== c); c.parentNode = null; } };
    Object.defineProperty(e, 'firstChild', { get: () => e.kids[0] });
    return e;
  };
  const card = (name) => Object.assign(box('ncard', (e) => ({ left: 80 + shelf.cards.indexOf(e) * 542, top: 700, width: 520, height: tall })), { name });
  const grid = box('grid', () => ({ left: 120, top: 880, width: 1680, height: 150 })), scene = Object.assign(box('scene on', () => ({})), { children: [] });
  const scenes = { querySelector: () => scene };
  shelf = { style: { transform: '' }, cards: [], getAnimations: () => [] };
  shelf.cards = ['a', 'b', 'c'].map(card);
  const picture = () => ({ getContext: () => new Proxy({ filter: 'none' }, { get: (t, k) => (k === 'filter' ? t.filter : () => ({ addColorStop() {} })), set: () => true, has: () => true }), toBlob: (f) => f({}) });
  const root = { classList: classes('theme-night'), className: 'theme-night' };
  const doc = { readyState: 'complete', documentElement: root, body: { className: '' }, hidden: false, addEventListener: (k, f) => { listeners[k] = f; },
    createElement: (t) => (t === 'canvas' ? picture() : box('', () => ({}))), getElementById: (id) => ({ scenes, shelf }[id] || null),
    querySelector: (q) => (q === '#scenes .scene.on' ? scene : null), querySelectorAll: (q) => (q.startsWith('#grid') ? [grid].concat(shelf.cards) : []) };
  const win = { document: doc, innerWidth: 1920, innerHeight: 1080, addEventListener() {}, navigator: { userAgent: 'Chrome/140.0.0.0' }, clearTimeout: (i) => { timers[i - 1] = null; },
    setTimeout: (f) => timers.push(f), URL: { createObjectURL: () => 'blob:' + ++urls, revokeObjectURL() {} }, MutationObserver: function (f) { this.observe = (on) => observers.push({ on, f }); },
    getComputedStyle: () => ({ backdropFilter: 'blur(28px) saturate(1.7)', backgroundColor: 'rgba(30, 20, 28, 0.32)', transform: 'none', opacity: '1' }) };
  win.window = win;
  vm.runInNewContext(src, win);
  const run = () => { while (timers.some(Boolean)) { const i = timers.findIndex(Boolean), f = timers[i]; timers[i] = null; f(); } };
  const frosted = () => root.classList.contains('frost'), pictures = () => shelf.cards.map((c) => c.prop('--fz')), draws = () => win.CouchFrost.draws();
  const changed = () => observers.filter((o) => o.on === shelf).forEach((o) => o.f([{ type: 'childList', target: shelf, addedNodes: [card('x')], removedNodes: [] }]));
  const back = () => { listeners.visibilitychange(); run(); };
  run();
  assert.ok(frosted() && draws() === 1 && new Set(pictures()).size === 3, 'drawn once, a picture for each place');
  const places = pictures();

  back();
  assert.ok(frosted() && draws() === 1, 'back in view with nothing moved: nothing drawn again');

  const d = card('d');
  shelf.cards = [shelf.cards[2], shelf.cards[0], d];   // the last one goes first, one went, one came
  changed();
  assert.ok(frosted(), 'other cards in the same places: the drawn glass stays up');
  assert.deepStrictEqual(pictures(), places, 'each has the picture of the place it stands in now');
  assert.ok(d.classList.contains('fz') && d.prop('--ft') === 'rgba(30, 20, 28, 0.32)', 'the new one too, under the same tint');
  run(); back();
  assert.strictEqual(draws(), 1, 'and nothing was drawn again');

  tall = 143;   // a first progress bar makes the cards taller
  changed();
  assert.ok(!frosted(), 'cards of another size: the live blur');
  run();
  assert.ok(frosted() && draws() === 2, 'until their own pictures are drawn');

  tall = 127;   // moved while the home was out of sight, with nothing to tell of it
  back();
  assert.strictEqual(draws(), 3, 'back in view with a card that moved: drawn again');
}

// wiring: loaded after app.js, and the rule that shows the picture under the tint
const html = fs.readFileSync(path.join(__dirname, '../tv-home/web/index.html'), 'utf8');
assert.ok(html.indexOf('<script src="frost.js"></script>') > html.indexOf('<script src="app.js"></script>'), 'frost.js is loaded after app.js');
const css = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.css'), 'utf8');
assert.ok(/html\.frost\.theme-night \.fz \{[^}]*backdrop-filter: none;[^}]*background-image: linear-gradient\(var\(--ft\), var\(--ft\)\), var\(--fz\)/.test(css), 'the tint over the drawn glass, no live blur');
assert.ok(/^\.theme-night \.people, \.theme-night \.qbtn, \.theme-night \.grid, \.theme-night \.ncard \{\n  background: rgba\(30, 20, 28, 0\.32\); -webkit-backdrop-filter: blur\(1\.75rem\) saturate\(170%\)/m.test(css), 'the live glass itself is unchanged');
console.log('Frost tests passed.');
