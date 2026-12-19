const fs = require('fs');
const path = require('path');
const assert = require('assert');
const vm = require('vm');

// #260: normSmartIdle warns instead of silently clamping unsupported idle minute values
const appJs = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.js'), 'utf8');
const start = appJs.indexOf('var SMART_IDLE_HOME_STEPS =');
const end = appJs.indexOf('  // Home settings made on this TV');
assert(start > 0 && end > start, 'normSmartIdle block found');

const warnings = [];
const sandbox = { console: { warn: (msg) => warnings.push(msg) } };
vm.runInNewContext(appJs.slice(start, end) + '\nthis.normSmartIdle = normSmartIdle;', sandbox);

const r1 = sandbox.normSmartIdle({ enabled: true, home_idle_minutes: 2, paused_idle_minutes: 7 });
assert.strictEqual(r1.home_idle_minutes, 15, 'unsupported home_idle_minutes falls back to 15');
assert.strictEqual(r1.paused_idle_minutes, 30, 'unsupported paused_idle_minutes falls back to 30');
assert.strictEqual(warnings.length, 2, 'logs warning for both clamped values');
assert(warnings[0].includes('home_idle_minutes=2') && warnings[0].includes('using 15'), 'home warning shows requested and used values');
assert(warnings[1].includes('paused_idle_minutes=7') && warnings[1].includes('using 30'), 'paused warning shows requested and used values');

warnings.length = 0;
const r2 = sandbox.normSmartIdle({ enabled: true, home_idle_minutes: 10, paused_idle_minutes: 45 });
assert.strictEqual(r2.home_idle_minutes, 10, 'valid home_idle_minutes preserved');
assert.strictEqual(r2.paused_idle_minutes, 45, 'valid paused_idle_minutes preserved');
assert.strictEqual(warnings.length, 0, 'no warning for valid values');

warnings.length = 0;
sandbox.normSmartIdle({});
assert.strictEqual(warnings.length, 0, 'no warning when omitted');

console.log('test_smart_idle_warn.js passed.');
