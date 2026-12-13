// away.js: on the Android home the WebView stays "visible" to Chromium while an app is in front (so it keeps what it
// has drawn), and the page is told it is away instead. document.hidden, document.visibilityState and the
// visibilitychange event must follow couchAway() exactly as they followed the WebView, and change nothing where
// couchAway is never called.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

console.log('Running home away tests...');
const src = fs.readFileSync(path.join(__dirname, '../tv-home/web/away.js'), 'utf8');

function page(realHidden) {
  const events = [];
  function Document() {}
  Object.defineProperty(Document.prototype, 'hidden', { configurable: true, get() { return realHidden.v; } });
  Object.defineProperty(Document.prototype, 'visibilityState', { configurable: true, get() { return realHidden.v ? 'hidden' : 'visible'; } });
  Document.prototype.dispatchEvent = function (e) { events.push({ type: e.type, hidden: this.hidden, state: this.visibilityState }); };
  const document = new Document();
  class Event { constructor(type) { this.type = type; } }
  const window = {};
  vm.runInNewContext(src, { window, document, Document, Event, Object });
  return { window, document, events };
}

// nothing calls couchAway: the page sees the WebView's own state, untouched
let real = { v: false };
let p = page(real);
assert.strictEqual(p.document.hidden, false);
real.v = true;
assert.strictEqual(p.document.hidden, true, 'the WebView\'s own hidden state still shows through');
assert.strictEqual(p.document.visibilityState, 'hidden');

// an app in front, then the home back
real = { v: false };
p = page(real);
p.window.couchAway(true);
assert.strictEqual(p.document.hidden, true, 'away: hidden');
assert.strictEqual(p.document.visibilityState, 'hidden');
assert.deepStrictEqual(p.events, [{ type: 'visibilitychange', hidden: true, state: 'hidden' }], 'one visibilitychange, as the page goes hidden');
p.window.couchAway(true);
assert.strictEqual(p.events.length, 1, 'told twice: no second event');
p.window.couchAway(false);
assert.strictEqual(p.document.hidden, false, 'back: visible');
assert.deepStrictEqual(p.events[1], { type: 'visibilitychange', hidden: false, state: 'visible' }, 'one visibilitychange, as the page comes back');

// the WebView hidden on its own as well (a page reloaded behind an app): no event when nothing changes for the page
real = { v: true };
p = page(real);
p.window.couchAway(true);
assert.strictEqual(p.events.length, 0, 'already hidden: no event');
p.window.couchAway(false);
assert.strictEqual(p.document.hidden, true, 'still hidden while the WebView is');
assert.strictEqual(p.events.length, 0);

// loaded first, before every script that reads document.hidden
const html = fs.readFileSync(path.join(__dirname, '../tv-home/web/index.html'), 'utf8');
const scripts = [...html.matchAll(/<script src="([^"]+)"/g)].map((m) => m[1]);
assert.strictEqual(scripts[0], 'away.js', 'away.js is the first script');

// the launcher, with the aerial clips on: the WebView is never told its window went away, and the page is told on
// pause, resume and a load behind an app. With the clips off, the WebView is told and paused as before.
const kt = fs.readFileSync(path.join(__dirname, '../tv-home/android/app/src/main/java/app/couchtv/launcher/MainActivity.kt'), 'utf8');
assert(/class HomeWebView[\s\S]*?onWindowVisibilityChanged\(visibility: Int\) \{ super\.onWindowVisibilityChanged\(if \(aerials\) View\.VISIBLE else visibility\) \}/.test(kt), 'HomeWebView keeps its window visible to Chromium, only with the clips on');
const pause = kt.slice(kt.indexOf('override fun onPause()'), kt.indexOf('private fun wakeContentReady'));
assert(/aerials == true\) \{ web\?\.pauseTimers\(\); js\("window\.couchAway && couchAway\(true\)"\) \}\s*else \{ web\?\.onPause\(\); web\?\.pauseTimers\(\) \}/.test(pause), 'onPause tells the page with the clips on, pauses the WebView with them off');
assert(/makeWebView\(\): WebView = HomeWebView\(this\)/.test(kt), 'the home uses HomeWebView');
assert(/couchAway\(false\)/.test(kt.slice(kt.indexOf('override fun onResume()'), kt.indexOf('override fun onPause()'))), 'onResume tells the page it is back');
assert(/if \(!resumed && \(view as\? HomeWebView\)\?\.aerials == true\) js\("window\.couchAway && couchAway\(true\)"\)/.test(kt), 'a page loaded behind an app is told it is away, with the clips on');

console.log('home away tests passed');
