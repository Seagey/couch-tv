// lg/app/old-chrome.js gives Chrome 38 (webOS 3.x) what the TV home uses and it lacks, and leaves a
// newer browser alone. Also: no name twice in app.js's ICONS, which Chrome 38 refuses in strict mode
// ("Duplicate data property in object literal"), so nothing of app.js runs.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

const src = fs.readFileSync(path.join(__dirname, '../lg/app/old-chrome.js'), 'utf8');

function browser(old) {
  const sent = [];
  class Node { get parentNode() { return this.parent || null; } }
  class Element extends Node {
    constructor(cls, parent) { super(); this.cls = cls; this.parent = parent; this.nodeType = 1; }
    webkitMatchesSelector(s) { return s === '.' + this.cls; }
  }
  class KeyboardEvent { constructor(type, init) { this.type = type; this.keyCode = (init || {}).keyCode || 0; } }
  class XMLHttpRequest {
    open(method, url) { this.method = method; this.url = url; }
    setRequestHeader() {}
    getResponseHeader() { return 'application/json'; }
    send() {
      sent.push(this.method + ' ' + this.url);
      this.status = 200; this.responseURL = this.url;
      this.response = new TextEncoder().encode('{"temp":"15°"}').buffer;
      setImmediate(() => this.onload());
    }
  }
  const ctx = { Node, Element, KeyboardEvent, XMLHttpRequest, TextDecoder, Uint8Array, ArrayBuffer, Promise, sent,
    document: { contains: () => true, createElement: () => ({ href: '' }) } };
  ctx.window = ctx;
  vm.createContext(ctx);
  if (old) vm.runInContext('delete Object.assign; delete Array.prototype.fill;', ctx);
  else ctx.fetch = () => 'native';
  return ctx;
}

(async () => {
  const c = browser(true);
  vm.runInContext(src, c);
  assert.strictEqual(vm.runInContext('JSON.stringify(Object.assign({ a: 1 }, null, { b: 2 }))', c), '{"a":1,"b":2}');
  assert.strictEqual(vm.runInContext('new Array(2).fill(false).join()', c), 'false,false');
  const dock = new c.Element('dock'), tile = new c.Element('tile', dock);
  assert.strictEqual(tile.closest('.dock'), dock);
  assert.strictEqual(tile.closest('.other'), null);
  assert.strictEqual(tile.isConnected, true);
  assert.strictEqual(new c.KeyboardEvent('keydown', { keyCode: 39 }).key, 'ArrowRight');
  assert.strictEqual(new c.KeyboardEvent('keydown', { key: 'Escape' }).key, 'Escape');   // webos.js sends Back as this
  const r = await c.fetch('https://example.com/weather');
  assert.ok(r.ok);
  assert.strictEqual((await r.json()).temp, '15°');
  assert.deepStrictEqual(c.sent, ['GET https://example.com/weather']);

  const n = browser(false), assign = vm.runInContext('Object.assign', n);
  vm.runInContext(src, n);
  assert.strictEqual(n.fetch(), 'native');
  assert.strictEqual(vm.runInContext('Object.assign', n), assign);

  const app = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.js'), 'utf8');
  const icons = app.slice(app.indexOf('var ICONS = {'));
  const names = icons.slice(0, icons.indexOf('\n  };')).match(/^ {4}[\w-]+(?=: ')/gm).map((s) => s.trim());
  assert.ok(names.length > 20);
  assert.deepStrictEqual(names.filter((k, i) => names.indexOf(k) !== i), []);
  console.log('LG old Chrome tests passed.');
})().catch((e) => { console.error(e); process.exit(1); });
