const fs = require('fs');
const path = require('path');
const assert = require('assert');

// #290: every role="menuitem" in app.js should expose aria-selected="true"/"false"
const appJs = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.js'), 'utf8');
const lines = appJs.split('\n');
const menuItemLines = lines.filter((line) => line.includes('role="menuitem"'));

assert(menuItemLines.length === 5, `expected 5 menuitem templates, found ${menuItemLines.length}`);
for (const line of menuItemLines) {
  assert(line.includes('aria-selected="'), `menuitem missing aria-selected: ${line.trim()}`);
}

console.log('test_menu_aria_selected.js passed.');
