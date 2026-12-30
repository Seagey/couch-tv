const fs = require('fs');
const path = require('path');
const assert = require('assert');

// #402: waveform-on should not be set when a Studio design (cd-on) is active,
// even if SPOTIFY.waveform is true, so .amb-wave does not animate invisibly.
const appJs = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.js'), 'utf8');
const match = appJs.match(/var showWave = ([^;]+);/);
assert(match, 'showWave assignment found in app.js');
const toggle = appJs.match(/classList\.toggle\("waveform-on", ([^;]+)\);/);
assert(toggle, 'waveform-on toggle found in app.js');
const seen = appJs.match(/  function waveformSeen\(\) \{[\s\S]*?\n  \}/);
assert(seen, 'waveformSeen found in app.js');

function evalShowWave(on, playing, waveform, cdOn) {
  const SPOTIFY = { waveform };
  const document = {
    documentElement: {
      classList: {
        contains: (cls) => cls === 'cd-on' && cdOn,
      },
    },
  };
  // what the page hands to the toggle: showWave, and waveformSeen(), which knows about the design
  return eval('(function () {' + seen[0] + '\nvar showWave = ' + match[1] + ';\nreturn ' + toggle[1] + ';\n})()');
}

assert.strictEqual(evalShowWave(true, true, true, false), true, 'normal home with waveform=true shows waveform');
assert.strictEqual(evalShowWave(true, true, false, false), false, 'normal home with waveform=false hides waveform');
assert.strictEqual(evalShowWave(true, false, true, false), false, 'paused playback hides waveform');
assert.strictEqual(evalShowWave(true, true, true, true), false, 'Studio design (cd-on) hides waveform even when SPOTIFY.waveform=true');
assert.strictEqual(evalShowWave(true, true, undefined, true), false, 'Studio design (cd-on) hides waveform when SPOTIFY.waveform=undefined');

console.log('test_waveform_cd_on.js passed.');
