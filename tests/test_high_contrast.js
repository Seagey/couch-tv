const fs = require('fs');
const path = require('path');
const assert = require('assert');

// #290: home.high_contrast (default false) toggles html.high-contrast to boost text contrast and scrims
const appJs = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.js'), 'utf8');
const appCss = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.css'), 'utf8');

assert(appCss.includes('html.high-contrast {'), 'app.css defines html.high-contrast variables');
assert(appCss.includes('--text-2: #ffffff;'), 'html.high-contrast raises --text-2 to pure white');
assert(appCss.includes('html.high-contrast .scrim {'), 'app.css darkens .scrim in high-contrast mode');
assert(appJs.includes('classList.toggle("high-contrast", HIGH_CONTRAST)'), 'app.js toggles high-contrast class on <html>');

const match = appJs.match(/var HIGH_CONTRAST = ([^;]+);/);
assert(match, 'HIGH_CONTRAST calculation found in app.js');

function evalHC(stVal, homeVal) {
  const ST = { high_contrast: stVal };
  const HOME = { high_contrast: homeVal };
  return eval(match[1]);
}

assert.strictEqual(evalHC(undefined, undefined), false, 'default is false');
assert.strictEqual(evalHC(undefined, true), true, 'reads HOME.high_contrast true');
assert.strictEqual(evalHC(false, true), false, 'ST.high_contrast false overrides HOME true');
assert.strictEqual(evalHC(true, false), true, 'ST.high_contrast true overrides HOME false');

console.log('test_high_contrast.js passed.');
