const fs = require('fs');
const path = require('path');
const assert = require('assert');

// #290 item 4: raise sub-1rem labels (.np-app, .np-up-next, Mac dock bubble) to 1.0625rem (17px at 1080p)
const appCss = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.css'), 'utf8');

assert(!/\.np-app \{[^}]*font-size:\s*0\.9375rem/.test(appCss), '.np-app must not use 0.9375rem');
assert(!/\.np-up-next \{[^}]*font-size:\s*0\.9375rem/.test(appCss), '.np-up-next must not use 0.9375rem');
assert(!/\.app \.label \{[^}]*font-size:\s*0\.95rem/.test(appCss), 'Mac dock label must not use 0.95rem');

assert(/\.np-app \{[^}]*font-size:\s*1\.0625rem/.test(appCss), '.np-app uses 1.0625rem');
assert(/\.np-up-next \{[^}]*font-size:\s*1\.0625rem/.test(appCss), '.np-up-next uses 1.0625rem');
assert(/\.app \.label \{[^}]*font-size:\s*1\.0625rem/.test(appCss), 'Mac dock label uses 1.0625rem');

console.log('test_min_font_size.js passed.');
