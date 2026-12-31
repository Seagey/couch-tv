// Home settings hides the home behind it wherever its page is solid, so the browser does not draw it on every
// press (thanks semophoto). Glass without Lighter is see-through, so the photo stays there.
const fs = require('fs');
const path = require('path');
const assert = require('assert');

console.log('Running Home settings hidden home tests...');
const read = (f) => fs.readFileSync(path.join(__dirname, '../tv-home/web', f), 'utf8');
const css = read('app.css'), js = read('app.js');

const rule = css.match(/\nhtml\.setting\.set-solid \.bg,[^{]*\{ visibility: hidden; \}/);
assert(rule, 'the home behind a solid Home settings page is hidden, with visibility so it can still be measured');
for (const el of ['.bg', '.bgvid', '.scenes', '.scrim', '.ambient-lighting', '.weather-canvas', 'header.top', 'main.home', '.mood', '.rem-chips', '.cd-layer']) {
  assert(rule[0].indexOf(`html.setting.set-solid ${el}`) >= 0, `${el} is hidden`);
}
assert(/\nhtml\.setting\.set-solid:not\(\.theme-oled\) \.settings \{ background: #0a080c; \}/.test(css), 'and the page is fully opaque');

// which looks count as solid: the line app.js runs each time it draws Home settings
const line = js.match(/look\.toggle\("set-solid", (.*)\);\n/);
assert(line, 'app.js sets html.set-solid');
const solid = (classes, noBlur) => new Function('look', 'NO_BLUR', 'return ' + line[1])({ contains: (c) => classes.indexOf(c) >= 0 }, !!noBlur);
assert.strictEqual(solid(['glass']), false, 'Glass without Lighter keeps the photo behind the page');
assert.strictEqual(solid([]), true, 'Glass off');
for (const c of ['lighter', 'theme-oled', 'old-engine']) assert.strictEqual(solid(['glass', c]), true, `Glass with ${c}`);
assert.strictEqual(solid(['glass'], true), true, 'Glass where nothing can blur');

// with Lighter on, the two Glass panels have no blur either
assert(/\nhtml\.lighter \*,[^{]*\{ -webkit-backdrop-filter: none !important; backdrop-filter: none !important; \}/.test(css), 'Lighter runs no blur');

// a Settings tile on the hidden home still counts as drawn, so no second Settings button appears
assert(/!ROOT\.classList\.contains\("home-wait"\) && !ROOT\.classList\.contains\("setting"\)/.test(read('design.js')), 'design.js does not read the hiding as the widget\'s own');

// frost.js draws its glass again once settings closes
assert(/var KEYS = \/\^\([^)]*\|setting\)\$\//.test(read('frost.js').replace('theme-\\w+', 'theme')), 'frost.js watches the setting class');

console.log('Home settings hidden home tests passed.');
