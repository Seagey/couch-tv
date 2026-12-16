const fs = require('fs');
const path = require('path');
const assert = require('assert');

// #290: home.text_scale (clamped 1..1.3, default 1) sets --text-scale on :root
const appJs = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.js'), 'utf8');
const appCss = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.css'), 'utf8');

assert(appCss.includes('calc(100vw / 120 * var(--text-scale, 1))'), 'app.css uses --text-scale in root font-size');

const match = appJs.match(/var rawScale = ([^;]+);\s*var TEXT_SCALE = ([^;]+);/);
assert(match, 'TEXT_SCALE calculation found in app.js');

function evalScale(stVal, homeVal) {
  const ST = { text_scale: stVal };
  const HOME = { text_scale: homeVal };
  const rawScale = eval(match[1]);
  return eval(match[2]);
}

assert.strictEqual(evalScale(undefined, undefined), 1, 'default is 1');
assert.strictEqual(evalScale(undefined, 1.15), 1.15, 'reads HOME.text_scale');
assert.strictEqual(evalScale(1.2, 1.1), 1.2, 'ST.text_scale overrides HOME.text_scale');
assert.strictEqual(evalScale(0.5, undefined), 1, 'clamps below 1 to 1');
assert.strictEqual(evalScale(2.0, undefined), 1.3, 'clamps above 1.3 to 1.3');
assert.strictEqual(evalScale('bad', undefined), 1, 'invalid value falls back to 1');

console.log('test_text_scale.js passed.');
