// Lighter home holds the music animations still: the equaliser, the waveform and the beats on the full screen player.
// Running for as long as a song played, they had a slow TV drawing every frame at idle (anthonyg72).
const fs = require('fs');
const path = require('path');
const assert = require('assert');

console.log('Running Lighter home music animation tests...');
const css = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.css'), 'utf8');
assert(/^html\.lighter \.amb-wave span, html\.lighter \.np-eq\.playing i \{ animation: none !important; height: 55%; transform: none; \}/m.test(css), 'the waveform and the equaliser are still');
assert(/^html\.lighter \.ambient-wave span, html\.old-engine \.ambient-wave span \{ animation: none !important;/m.test(css), 'the beats on the full screen player are still');
// the full look keeps moving
assert(/^\.amb-wave span \{[^}]*animation: ambWave [^;]*infinite/m.test(css), 'the full look still moves the waveform');
assert(/^\.np-eq\.playing i:nth-child\(1\) \{ animation: npEq1 [^;]*infinite/m.test(css), 'and the equaliser');
console.log('Lighter home music animation tests passed.');
