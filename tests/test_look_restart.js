// A Look switch (or a settings change) starts the page again. The settings it just saved go to the
// bridge before the reload, in one go, and the page that comes back skips the asks the old one made
// seconds ago. First written by Matthew Lau for #255; the launcher half of that PR is covered on
// main by WakeRules.reachableWithin, so only the page half is here.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

console.log('Running Look restart tests...');
const app = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.js'), 'utf8').replace(/\r\n/g, '\n');

function extractFunction(name) {
  const match = app.match(new RegExp(`^  function ${name}\\([^)]*\\) \\{[\\s\\S]*?^  \\}`, 'm'));
  assert(match, `app.js defines ${name}()`);
  return match[0];
}

// 1. restart() flushes after the live settings menu's save, and leaves the mark the next page reads
const restart = extractFunction('restart');
assert(restart.indexOf('flushSettings();') > restart.indexOf('tuneSave();'), 'restart flushes after the live menu saves');
assert(restart.indexOf('flushSettings();') < restart.indexOf('location.reload()'), 'and before reloading');
assert(/sessionStorage\.setItem\("tvhome\.restarted"/.test(restart), 'restart marks the page for the one that follows');
assert(/function restartHome\(\) \{\n    flushSettings\(\);/.test(app), 'the launcher-driven restart flushes too');
assert(/var hello = OFFLINE \|\| JUST_RESTARTED \? Promise\.resolve\(\)/.test(app), 'the restarted page does not ask who is watching again');
assert(/if \(JUST_RESTARTED\) setTimeout\(refreshQuick, 3000\); else refreshQuick\(\);/.test(app), 'the quick buttons come back a moment later, not never');
assert(/if \(JUST_RESTARTED && !STANDALONE\) setTimeout\(refreshMusic, 1500\); else refreshMusic\(\);/.test(app), 'so does the music card');
assert(/pushTimer = setTimeout\(function \(\) \{ pushTimer = null; pushSettings\(rec\); \}, 400\);/.test(app), 'a push that went clears its timer');

// 2. flushSettings: one keepalive request with the key and the SEEN the push would carry, only when a push is pending
function flushBox(over) {
  const calls = [];
  const store = { 'tvhome.settings': { s: { look: 'oled' }, updated: 1, pending: true } };
  const sb = Object.assign({
    pushTimer: 7, clearTimeout: () => {}, kept: (k) => store[k], keep: (k, v) => { store[k] = v; },
    OFFLINE: false, data: { bridge: true }, MOCK: false, PREVIEW: false, API: 'http://bridge:5400', KEY: 'secret-key', TV_ID: 'living-room',
    SEEN: '2027-01-02T10:00:00', ST_KEY: 'tvhome.settings', JSON, Date,
    fetch: (u, o) => { calls.push({ u, o }); return Promise.resolve({ ok: true }); },
    XMLHttpRequest: function () { throw new Error('a blocking request would freeze the home'); },
  }, over || {});
  vm.runInNewContext(`${extractFunction('flushSettings')}\nthis.flush = flushSettings;`, sb);
  return { sb, calls, store };
}
let b = flushBox();
b.sb.flush();
assert.strictEqual(b.calls.length, 1, 'one request');
assert.strictEqual(b.calls[0].u, 'http://bridge:5400/api/settings');
assert.strictEqual(b.calls[0].o.method, 'POST');
assert.strictEqual(b.calls[0].o.keepalive, true, 'the request outlives the reload');
assert.strictEqual(b.calls[0].o.headers.Authorization, 'Bearer secret-key', 'the pairing key goes in the header');
assert.deepStrictEqual(JSON.parse(b.calls[0].o.body), { settings: { look: 'oled' }, seen: '2027-01-02T10:00:00', tv: 'living-room' },
  'the body is the one pushSettings sends, SEEN included, so the server keeps a newer phone change');
assert.strictEqual(b.store['tvhome.settings'].pending, true, 'the record stays pending until the next page sees it landed');
assert(b.store['tvhome.settings'].flushed > 0, 'and remembers when it was flushed');
assert.strictEqual(b.sb.pushTimer, null, 'the waiting push is cancelled');
b = flushBox({ SEEN: '' }); b.sb.flush();
assert.strictEqual(JSON.parse(b.calls[0].o.body).seen, 'none', 'no copy on the server when this TV last looked: "none", as pushSettings');
b = flushBox({ SEEN: null }); b.sb.flush();
assert(!('seen' in JSON.parse(b.calls[0].o.body)), 'not looked yet: no seen, as pushSettings');
b = flushBox(); b.store['tvhome.settings'].pending = false; b.sb.flush();
assert.strictEqual(b.calls.length, 0, 'nothing to flush without a pending push');
b = flushBox({ OFFLINE: true }); b.sb.flush();
assert.strictEqual(b.calls.length, 0, 'nothing goes anywhere without a bridge');
b = flushBox({ PREVIEW: true }); b.sb.flush();
assert.strictEqual(b.calls.length, 0, 'a preview never changes the bridge');
b = flushBox({ fetch: undefined }); b.sb.flush();
assert.strictEqual(b.calls.length, 0, 'no fetch: no flush, the next page pushes as before');

// 3. the next page's syncSettings: a flush that landed is not sent again; anything else is pushed as before
function syncBox(rec, remote) {
  const store = { 'tvhome.settings': rec };
  const sb = {
    kept: (k) => store[k], keep: (k, v) => { store[k] = v; }, ST_KEY: 'tvhome.settings', ST: rec ? rec.s : {}, SEEN: null,
    TUNE: null, BRIDGE_PHONE: false, pushTimer: null, clearTimeout: () => {}, Date, JSON, Object, Array,
    pushed: 0, taken: 0,
    api: () => Promise.resolve({ settings: remote, updated: '2027-01-02T10:00:05' }),
  };
  vm.runInNewContext(`${extractFunction('canon')}\n${extractFunction('syncSettings')}
    function pushSettings() { pushed++; return null; }
    function takeServerSettings() { taken++; }
    function tuneSave() {}
    this.sync = syncSettings;`, sb);
  return { sb, store };
}
(async () => {
  let s = syncBox({ s: { look: 'oled' }, updated: 1, pending: true, flushed: Date.now() - 2000 }, { look: 'oled' });
  await s.sb.sync();
  assert.strictEqual(s.sb.pushed, 0, 'the flush landed: no second push');
  assert.strictEqual(s.store['tvhome.settings'].pending, false, 'and the record is no longer pending');
  assert.strictEqual(s.sb.SEEN, '2027-01-02T10:00:05', 'SEEN follows the server');

  s = syncBox({ s: { look: 'oled' }, updated: 1, pending: true, flushed: Date.now() - 2000 }, { look: 'night' });
  await s.sb.sync();
  assert.strictEqual(s.sb.pushed, 1, 'the server has something else: pushed as before');

  s = syncBox({ s: { look: 'oled' }, updated: 1, pending: true, flushed: Date.now() - 60000 }, { look: 'oled' });
  await s.sb.sync();
  assert.strictEqual(s.sb.pushed, 1, 'a flush a minute old proves nothing: pushed as before');

  s = syncBox({ s: { look: 'oled' }, updated: 1, pending: true }, { look: 'oled' });
  await s.sb.sync();
  assert.strictEqual(s.sb.pushed, 1, 'never flushed: pushed as before');

  // 4. JUST_RESTARTED: true once, within 10 s of the mark
  const decl = app.match(/^  var JUST_RESTARTED = \(function \(\) \{[\s\S]*?^  \}\)\(\);/m);
  assert(decl, 'app.js declares JUST_RESTARTED');
  function marked(at) {
    const ss = {}; if (at !== undefined) ss['tvhome.restarted'] = String(at);
    const sb = { Date, parseInt, String, sessionStorage: { getItem: (k) => (k in ss ? ss[k] : null), removeItem: (k) => { delete ss[k]; } } };
    vm.runInNewContext(`${decl[0]}\nthis.v = JUST_RESTARTED;`, sb);
    return { v: sb.v, left: 'tvhome.restarted' in ss };
  }
  assert.strictEqual(marked(Date.now() - 3000).v, true, 'a restart 3 s ago');
  assert.strictEqual(marked(Date.now() - 3000).left, false, 'the mark is read once');
  assert.strictEqual(marked(Date.now() - 20000).v, false, 'a mark 20 s old is not this restart');
  assert.strictEqual(marked().v, false, 'no mark: a plain start');
  console.log('Look restart tests passed.');
})().catch((e) => { console.error(e); process.exit(1); });
