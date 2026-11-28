// Issue #330: the fog scene lifts clock seconds above the misty foreground, and a very faint
// glass app icon falls back to the original icon (ClearIcon returns "").
// Run: node tests/test_fog_seconds_and_clearicon.js
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

console.log('Running #330 fog seconds & faint glass icon tests...');

const css = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.css'), 'utf8').replace(/\r\n/g, '\n');
assert(/\.s-fog \.clock-seconds\s*\{\s*vertical-align:\s*0\.72em;\s*\}/.test(css), 'fog scene lifts .clock-seconds above the foreground mist');

const clearSrc = fs.readFileSync(path.join(__dirname, '../tv-home/web/clearicon.js'), 'utf8');
function runClearIcon(rgba, key) {
  const fakeCanvas = {
    width: 192, height: 192,
    getContext() {
      return {
        drawImage() {},
        getImageData() { return { data: new Uint8ClampedArray(rgba) }; },
        createImageData(w, h) { return { data: new Uint8ClampedArray(w * h * 4) }; },
        putImageData() {},
        canvas: fakeCanvas,
      };
    },
    toDataURL() { return 'data:image/png;base64,OK'; },
  };
  const sb = {
    window: {},
    localStorage: { getItem: () => null, setItem: () => {} },
    document: { createElement: () => fakeCanvas },
    Image: function () {
      this.naturalWidth = 192; this.naturalHeight = 192;
      Object.defineProperty(this, 'src', { set() { this.onload(); } });
    },
  };
  sb.window = sb;
  vm.runInNewContext(clearSrc, sb);
  let out = null;
  sb.window.ClearIcon.get(key, (v) => { out = v; });
  return out;
}

function makeIcon(bg, fg, box) {
  const N = 192, rgba = new Uint8ClampedArray(N * N * 4);
  for (let y = 0; y < N; y++) {
    for (let x = 0; x < N; x++) {
      const i = (y * N + x) * 4;
      const inBox = x >= box[0] && x < box[2] && y >= box[1] && y < box[3];
      const c = inBox ? fg : bg;
      rgba[i] = c[0]; rgba[i + 1] = c[1]; rgba[i + 2] = c[2]; rgba[i + 3] = c[3] == null ? 255 : c[3];
    }
  }
  return rgba;
}

// 1. Crisp white glyph on dark blue: produces a glass glyph
assert.strictEqual(
  runClearIcon(makeIcon([12, 32, 90], [255, 255, 255], [56, 56, 136, 136]), 'crisp'),
  'data:image/png;base64,OK',
  'crisp glyph produces a glass icon'
);

// 2. Tiny speck (< 2% inner coverage): falls back to original icon
assert.strictEqual(
  runClearIcon(makeIcon([12, 32, 90], [255, 255, 255], [92, 92, 102, 102]), 'speck'),
  '',
  'tiny speck glyph falls back to original icon'
);

// 3. Very faint / low-alpha translucent shapeCut icon: falls back to original icon
assert.strictEqual(
  runClearIcon(makeIcon([0, 0, 0, 0], [220, 220, 220, 70], [48, 48, 144, 144]), 'faint-shape'),
  '',
  'very faint translucent shape falls back to original icon'
);

console.log('All #330 fog seconds & faint glass icon tests passed.');
