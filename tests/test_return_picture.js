// Home pressed in an app: a picture of the home stands in until the page can be looked at (test_no_flash_on_return.py
// has where it is taken and laid). What the two Android homes ask the page to know when that is, run here on a
// stand-in page, and that the picture is as sharp as the screen. Run: node tests/test_return_picture.js
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

console.log('Running return picture tests...');
const ROOT = path.join(__dirname, '..');
const APPS = {
  'TV home app': 'tv-home/android/app/src/main/java/app/couchtv/launcher/MainActivity.kt',
  'on-TV app': 'on-tv/android/app/src/main/java/dev/couchtv/ontv/HomeActivity.kt',
};
const tick = () => new Promise((r) => setImmediate(r));

// the script as Kotlin puts it together: its string pieces joined, $turn and $pressed filled in
function script(kt, turn, pressed) {
  const m = /private fun pageShown\(turn: Int, pressed: Boolean\) =((?:\s*"[^\n]*"(?: \+)?\n)+)/.exec(kt);
  assert(m, 'pageShown is there');
  return m[1].match(/"[^\n]*"/g).map((s) => s.slice(1, -1)).join('').replace(/\$turn/g, turn).replace(/\$pressed/g, pressed);
}

(async () => {
  for (const [name, file] of Object.entries(APPS)) {
    const kt = fs.readFileSync(path.join(ROOT, file), 'utf8').replace(/\r\n/g, '\n');
    const classes = new Set(['home-wait']), frames = [], asked = [];
    let opacity = '1';
    const img = (id, left, loaded = true) => {
      const i = { id, complete: loaded, naturalWidth: loaded ? 10 : 0, getAttribute: () => id, getBoundingClientRect: () => ({ left, right: left + 300 }) };
      i.decode = () => { asked.push(id); return new Promise((done, fail) => { i.done = done; i.fail = fail; }); };
      return i;
    };
    const photo = img('photo', 0), thumb = img('thumb', 100), late = img('late', 500, false), off = img('off', 2000);
    const scene = { querySelectorAll: () => [photo] };
    const ctx = {
      innerWidth: 1920, requestAnimationFrame: (f) => frames.push(f), getComputedStyle: () => ({ opacity }),
      document: {
        documentElement: { classList: { contains: (c) => classes.has(c), remove: (c) => classes.delete(c) } },
        querySelector: () => scene, querySelectorAll: () => [thumb, late, off],
      },
    };
    ctx.window = ctx;
    vm.createContext(ctx);
    const ask = (turn, pressed = false) => vm.runInContext(script(kt, turn, pressed), ctx);

    assert.strictEqual(ask(1), 0, name + ': a page that is still starting');
    assert.strictEqual(ask(1, true), 0, name + ': not even for a press, there is nothing to see yet');
    classes.delete('home-wait');
    opacity = '0.4';
    assert.strictEqual(ask(1), 0, name + ': the scene still fading in');
    opacity = '1';
    assert.strictEqual(ask(1), 0, name + ': its photos not back yet');
    assert.deepStrictEqual(asked, ['photo', 'thumb'], name + ': the scene\'s photo and the Keep watching pictures in view, none that is not loaded or off the screen');
    photo.done(); await tick();
    assert.strictEqual(ask(1), 0, name + ': a Keep watching picture not back yet');
    assert.strictEqual(ask(1, true), 1, name + ': a press does not wait for pictures');
    thumb.fail(); await tick();   // a picture that cannot be decoded holds nothing up
    frames.shift()(); frames.shift()();
    assert.strictEqual(ask(1), 1, name + ': all back and drawn');
    assert.strictEqual(asked.length, 2, name + ': asked for once a return');
    assert.strictEqual(ask(2), 0, name + ': the next return looks again');

    // as sharp as the screen: full HD from 1.3 GB of memory up (a Chromecast with Google TV has 1.5 or 2 GB)
    const size = /copySize\(memoryMb: Int, screenWide: Int\): Pair<Int, Boolean> =\s*minOf\(if \(memoryMb in 1\.\.(\d+)\) (\d+) else (\d+), screenWide\) to \(memoryMb in 1\.\.(\d+)\)/.exec(kt);
    assert(size, name + ': copySize is there');
    assert.deepStrictEqual(size.slice(1).map(Number), [1300, 1280, 1920, 2100], name + ': how sharp the picture is');
    assert(/val \(wide, low\) = copySize\(/.test(kt), name + ': and the picture uses it');
    assert(/ACTION_DOWN && \(!\w+\.isSystem \|\| \w+\.keyCode == KeyEvent\.KEYCODE_BACK\)\) coverPressed = true/.test(kt), name + ': a press is noticed, volume and media keys are not');
  }
  console.log('Return picture tests passed.');
})();
