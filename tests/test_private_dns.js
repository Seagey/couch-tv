const fs = require('fs');
const path = require('path');
const assert = require('assert');
const vm = require('vm');

console.log('Running Private DNS tests...');
const web = path.join(__dirname, '../tv-home/web');
const appJs = fs.readFileSync(path.join(web, 'app.js'), 'utf8');
const i18n = fs.readFileSync(path.join(web, 'i18n.js'), 'utf8');

// 1. Read from Home settings, else home.private_dns, and handed to the app at every start
assert(appJs.includes('PRIVATE_DNS = typeof ST.private_dns === "string" ? ST.private_dns : typeof HOME.private_dns === "string" ? HOME.private_dns : "";'),
  'Home settings win over config.json, and nothing chosen is ""');
assert(appJs.includes('privateDnsAsk(PRIVATE_DNS, 0);'), 'the choice goes to the app when the home starts');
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
    setTimeout: (f) => { f(); return 1; }, clearTimeout() {}, setInterval: () => 1, clearInterval() {},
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

// OK on the row: the next choice, saved, then sent to the app
rows[0].act();
assert.strictEqual(p.ST.private_dns, 'off', 'after Control D comes Off');
assert.deepStrictEqual(Array.from(p.calls), ['off']);
assert.strictEqual(p.saved, 1);
p.rows()[0].act();
assert.strictEqual(p.ST.private_dns, 'adguard', 'while the check runs the row goes on from the choice being checked');

// the row shows what the TV uses, not only what was picked: a server set with adb since shows too
p = page({ host: 'dns.example.com', state: 'idle' });
p.ST.private_dns = 'adguard';
assert.strictEqual(p.rows()[0].value, 'dns.example.com');

// a server set some other way (adb) shows as its hostname and stays one of the choices
p = page({ host: 'abc123.dns.nextdns.io', state: 'idle' });
rows = p.rows();
assert.strictEqual(rows[0].value, 'abc123.dns.nextdns.io');
assert.strictEqual(rows[1].sub, 'abc123.dns.nextdns.io');
rows[0].act();
assert.strictEqual(p.ST.private_dns, 'off', 'after the typed server comes Off again');

// typing a server: the app says whether it is a hostname
p = page({ host: '', state: 'idle' });
p.rows()[1].act();
assert(p.typing && p.typing.url, 'the hostname box types like a link (no capitals)');
p.typed('not a host');
assert.strictEqual(p.SET.msg, 'private_dns_bad');
assert.strictEqual(p.ST.private_dns, undefined, 'a bad name is not saved');
p.typed(' TLS://ABC123.dns.nextdns.io:853/ ');
assert.strictEqual(p.ST.private_dns, 'abc123.dns.nextdns.io', 'saved cleaned');
assert.strictEqual(p.ST.private_dns_host, 'abc123.dns.nextdns.io');

// nothing chosen anywhere: nothing goes to the app
p = page({ host: '', state: 'idle' });
p.ask('', 0);
assert.strictEqual(p.calls.length, 0);

console.log('Private DNS tests passed.');
