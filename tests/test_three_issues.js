const fs = require('fs');
const path = require('path');
const assert = require('assert');

const root = path.join(__dirname, '..');
const appJs = fs.readFileSync(path.join(root, 'tv-home/web/app.js'), 'utf8');
const indexHtml = fs.readFileSync(path.join(root, 'tv-home/web/index.html'), 'utf8');
const appCss = fs.readFileSync(path.join(root, 'tv-home/web/app.css'), 'utf8');

// #402: waveform-on is suppressed when cd-on is active unless SPOTIFY.waveform === true
assert(
  appJs.includes('!(document.documentElement.classList.contains("cd-on") && SPOTIFY.waveform !== true)'),
  'waveform-on should be suppressed when cd-on is active and waveform is not explicitly true'
);

// #290: a11y-announce live region, .sr-only, announceFocus(), and HOLD_MS clamping
assert(
  indexHtml.includes('id="a11y-announce" class="sr-only" aria-live="polite"'),
  'index.html should include #a11y-announce live region'
);
assert(appCss.includes('.sr-only {'), 'app.css should define .sr-only');
assert(appJs.includes('function announceFocus()'), 'app.js should define announceFocus()');
assert(
  appJs.includes('Math.max(400, Math.min(1500, Math.round(rawHold)))'),
  'app.js should clamp home.hold_ms between 400 and 1500'
);

// #309: real mouse click (e.detail > 0) enables HAS_POINTER
assert(
  appJs.includes('if (!e.detail) return;') && appJs.includes('HAS_POINTER = true;'),
  'app.js should enable HAS_POINTER on real mouse clicks (e.detail > 0)'
);

console.log('All three issue checks passed.');
