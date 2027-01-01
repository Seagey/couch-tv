const fs = require('fs');
const path = require('path');
const assert = require('assert');
const vm = require('vm');

console.log('Running Private DNS tests...');
const web = path.join(__dirname, '../tv-home/web');
const appJs = fs.readFileSync(path.join(web, 'app.js'), 'utf8');
const i18n = fs.readFileSync(path.join(web, 'i18n.js'), 'utf8');

// 1. The choice stays on the TV: never in the settings the bridge keeps (ST), never from config.json, never sent at start.
// Most bridges have no pairing key, so any device on the network could otherwise set the TV's DNS.
for (const bad of ['ST.private_dns', 'HOME.private_dns', 'PRIVATE_DNS']) assert(!appJs.includes(bad), bad + ' is not in app.js');
assert.strictEqual((appJs.match(/setPrivateDns\(/g) || []).length, 2, 'the app is asked only from the row and the typed server');
assert(appJs.includes('rows = rows.concat(privateDnsRows());'), 'the rows sit under This TV');

// 2. Every language has every word
const keys = ['private_dns', 'private_dns_sub', 'private_dns_host', 'private_dns_host_type', 'private_dns_none', 'private_dns_checking',
  'private_dns_on', 'private_dns_offed', 'private_dns_failed', 'private_dns_back', 'private_dns_bad'];
const langs = (i18n.match(/^\s*S(?:\.[a-z]+|\["[A-Za-z-]+"\]) *= *\{/gm) || []).length;
for (const k of keys) {
  const n = (i18n.match(new RegExp('^\\s*' + k + ':', 'gm')) || []).length;
  assert.strictEqual(n, langs, k + ' is in every language (' + n + ' of ' + langs + ')');
}

// 3. The page code itself, against a stand-in for the app (TVOS)
const start = appJs.indexOf('  // ---- Private DNS (PrivateDns.kt) ----');
const end = appJs.indexOf('  function setVideoUrl(u) {');
assert(start > 0 && end > start, 'Private DNS block found');
function page(appState) {
  const calls = [];
  const ctx = {
    TV: {
      privateDns: () => appState === null ? '' : JSON.stringify(appState),
      setPrivateDns: (v) => { calls.push(v); return /\s/.test(v) ? 'bad' : 'checking'; },
    },
    ST: {}, SET: { msg: '' }, zone: 'home', PRIVATE_DNS: '', saved: 0, typing: null,
    t: (k, o) => k + (o && o.host ? ':' + o.host : ''),
    saveSettings() { ctx.saved++; }, renderSettings() {},
    startTyping(spec) { ctx.typing = spec; },
    setTimeout: (f) => { f(); return 1; }, clearTimeout() {}, setInterval: (f) => { ctx.tick = f; return 1; }, clearInterval() {},
    calls,
  };
  vm.createContext(ctx);
  vm.runInContext(appJs.slice(start, end) + '\nthis.rows = privateDnsRows; this.ask = privateDnsAsk; this.typed = setPrivateDnsHost;', ctx);
  return ctx;
}

// no grant from a computer: no rows
assert.strictEqual(page(null).rows().length, 0, 'without the grant there is no row');   // an array from the page's own context

// nothing chosen: the row shows what the TV has, by name
let p = page({ host: 'p2.freedns.controld.com', state: 'idle' });
let rows = p.rows();
assert.strictEqual(rows[0].key, 'private-dns');
assert.strictEqual(rows[0].value, 'Control D', 'a known server shows by name');
assert.strictEqual(rows[1].sub, 'private_dns_none', 'no typed server yet');

// OK on the row: the next choice goes to the app, and nothing of it to the settings the bridge keeps
rows[0].act();
assert.deepStrictEqual(Array.from(p.calls), ['off'], 'after Control D comes Off');
p.rows()[0].act();
assert.deepStrictEqual(Array.from(p.calls), ['off', 'adguard'], 'while the check runs the row goes on from the choice being checked');
assert.deepStrictEqual(Object.keys(p.ST), [], 'nothing in ST');
assert.strictEqual(p.saved, 0, 'no settings saved');

// the row shows what the TV uses: a server set with adb shows too
p = page({ host: 'dns.example.com', state: 'idle' });
assert.strictEqual(p.rows()[0].value, 'dns.example.com');

// the last server typed on this TV (kept by the app) stays one of the choices after Control D
p = page({ host: 'p2.freedns.controld.com', own: 'abc123.dns.nextdns.io', state: 'idle' });
rows = p.rows();
assert.strictEqual(rows[1].sub, 'abc123.dns.nextdns.io');
rows[0].act(); p.rows()[0].act(); p.rows()[0].act();
assert.deepStrictEqual(Array.from(p.calls), ['abc123.dns.nextdns.io', 'off', 'adguard'], 'Control D, then the typed server, then Off');

// a server set some other way (adb) shows as its hostname and stays one of the choices
p = page({ host: 'abc123.dns.nextdns.io', state: 'idle' });
rows = p.rows();
assert.strictEqual(rows[0].value, 'abc123.dns.nextdns.io');
assert.strictEqual(rows[1].sub, 'abc123.dns.nextdns.io');
rows[0].act();
assert.deepStrictEqual(Array.from(p.calls), ['off'], 'after the typed server comes Off again');

// typing a server: the app says whether it is a hostname
p = page({ host: '', state: 'idle' });
p.rows()[1].act();
assert(p.typing && p.typing.url, 'the hostname box types like a link (no capitals)');
p.typed('not a host');
assert.strictEqual(p.SET.msg, 'private_dns_bad');
p.typed(' TLS://ABC123.dns.nextdns.io:853/ ');
assert.strictEqual(p.calls[p.calls.length - 1], ' TLS://ABC123.dns.nextdns.io:853/ '.trim(), 'the app gets the typed name (it cleans it)');
assert.strictEqual(p.rows()[0].value, 'abc123.dns.nextdns.io', 'the row shows the cleaned name while it is checked');
assert.deepStrictEqual(Object.keys(p.ST), [], 'a typed server is not put in ST either');

// nothing chosen anywhere: nothing goes to the app
p = page({ host: '', state: 'idle' });
p.ask('', 0);
assert.strictEqual(p.calls.length, 0);

// 4. The wait for a check's outcome (one tick a second)
// a pick waits for the check before it, so two in a row take about a minute: no "did not answer" at 40 s
let live = { host: '', state: 'idle' };
p = page(live);
p.ask('adguard', 0);
live.state = 'checking';
for (let i = 0; i < 60; i++) p.tick();
assert.strictEqual(p.SET.msg, 'private_dns_checking:AdGuard', 'still checking after 60 s');
live.state = 'on'; live.state_host = 'dns.adguard-dns.com';
p.tick();
assert.strictEqual(p.SET.msg, 'private_dns_on:AdGuard', 'the outcome shows when the app has it');

// a check dropped for a pick the TV already had: the app says idle, and the message goes with no "did not answer"
live = { host: '', state: 'idle' };
p = page(live);
p.ask('adguard', 0);
live.state = 'checking';
p.tick();
live.state = 'idle';
p.tick();
assert.strictEqual(p.SET.msg, '', 'a dropped check ends quietly');

// an app that never answers still ends the wait
live = { host: '', state: 'idle' };
p = page(live);
p.ask('adguard', 0);
live.state = 'checking';
for (let i = 0; i < 91; i++) p.tick();
assert.strictEqual(p.SET.msg, 'private_dns_failed:AdGuard', 'no answer in 90 s shows as failed');

// 5. The typed server (a profile name can name its account) and the saved old setting stay out of backups
const xml = path.join(__dirname, '../tv-home/android/app/src/main/res/xml');
const extraction = fs.readFileSync(path.join(xml, 'data_extraction_rules.xml'), 'utf8');
const backup = fs.readFileSync(path.join(xml, 'backup_rules.xml'), 'utf8');
assert.strictEqual((extraction.match(/<exclude domain="sharedpref" path="private_dns\.xml" \/>/g) || []).length, 2, 'not in a cloud backup or a device transfer');
assert.strictEqual((backup.match(/<exclude domain="sharedpref" path="private_dns\.xml" \/>/g) || []).length, 1, 'not in an Android 11 backup');

console.log('Private DNS tests passed.');
