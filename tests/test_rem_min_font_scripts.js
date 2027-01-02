// liquid-edge.js, tune.js and music-pop.js work rem out as app.css sets it (100vw / 120 * --text-scale), as
// app.js remPx does (#636). Android's WebView reports the root's font size as at least its 8 px minimum, so a
// Fire TV page laid out 640 px wide (a 5.3 px rem) read 8 px: the liquid dock's rim, the live settings menu's
// edge and the music pop-up's size came out half as big again.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

console.log('Running rem tests for the page scripts...');
const read = (f) => fs.readFileSync(path.join(__dirname, '../tv-home/web', f), 'utf8').replace(/\r\n/g, '\n');
const near = (a, b, what) => assert(Math.abs(a - b) < 1e-9, `${what}: ${a}, not ${b}`);

// a root that says its font size is 8 px, as that WebView does, with --text-scale as app.js sets it (or not at all)
function page(width, scale) {
  const root = { style: { getPropertyValue: (k) => (k === '--text-scale' && scale !== undefined ? String(scale) : '') } };
  return { root, html: root, document: { documentElement: root }, window: { innerWidth: width, innerHeight: width * 9 / 16 },
    innerWidth: width, innerHeight: width * 9 / 16, getComputedStyle: () => ({ fontSize: '8px' }), parseFloat };
}

for (const f of ['liquid-edge.js', 'tune.js', 'music-pop.js']) {
  const src = read(f);
  assert(!/getComputedStyle\((root|html|document\.documentElement)\)\.fontSize/.test(src), `${f} does not read the root's font size`);
}

// liquid-edge.js and tune.js: rem()
for (const f of ['liquid-edge.js', 'tune.js']) {
  const fn = read(f).match(/^  function rem\(\) \{.*\}$/m);
  assert(fn, `${f} defines rem()`);
  const rem = (width, scale) => { const sb = page(width, scale); vm.runInNewContext(`${fn[0]}\nthis.v = rem();`, sb); return sb.v; };
  near(rem(640), 640 / 120, `${f}: a 640 px page without --text-scale`);
  near(rem(640, 1.25), 640 / 120 * 1.25, `${f}: larger text`);
  near(rem(1920, 1), 16, `${f}: a 1920 px page`);
}

// music-pop.js: the rem place() sizes the pop-up with
{
  const lines = read('music-pop.js').match(/^    var W = window\.innerWidth, H = window\.innerHeight, ts = [^\n]*\n    var rem = [^\n]*$/m);
  assert(lines, 'music-pop.js place() works rem out from the width and --text-scale');
  const rem = (width, scale) => { const sb = page(width, scale); vm.runInNewContext(`${lines[0]}\nthis.v = rem;`, sb); return sb.v; };
  near(rem(640), 640 / 120, 'music-pop.js: a 640 px page without --text-scale');
  near(rem(640, 1.25), 640 / 120 * 1.25, 'music-pop.js: larger text');
  near(rem(1920, 1), 16, 'music-pop.js: a 1920 px page');
}

console.log('rem tests for the page scripts passed.');
