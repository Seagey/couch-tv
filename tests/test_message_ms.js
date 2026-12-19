const fs = require('fs');
const path = require('path');
const assert = require('assert');

// #290: home.message_ms (clamped 4000..30000, 0 = built-in defaults for note and toast)
const appJs = fs.readFileSync(path.join(__dirname, '../tv-home/web/app.js'), 'utf8');

assert(appJs.includes('var MSG_MS = 0;'), 'MSG_MS declared with default 0');
assert(appJs.includes('MSG_MS || 6000'), 'note() uses MSG_MS with 6000 ms fallback');
assert(appJs.includes('MSG_MS || 9000'), 'toast() uses MSG_MS with 9000 ms fallback');

const match = appJs.match(/var rawMsg = ([^;]+);\s*MSG_MS = ([^;]+);/);
assert(match, 'MSG_MS calculation found in app.js');

function evalMsg(stVal, homeVal) {
  const ST = { message_ms: stVal };
  const HOME = { message_ms: homeVal };
  const rawMsg = eval(match[1]);
  return eval(match[2]);
}

assert.strictEqual(evalMsg(undefined, undefined), 0, 'default is 0 (built-in durations)');
assert.strictEqual(evalMsg(undefined, 12000), 12000, 'reads HOME.message_ms');
assert.strictEqual(evalMsg(15000, 12000), 15000, 'ST.message_ms overrides HOME.message_ms');
assert.strictEqual(evalMsg(1000, undefined), 4000, 'clamps below 4000 to 4000');
assert.strictEqual(evalMsg(60000, undefined), 30000, 'clamps above 30000 to 30000');
assert.strictEqual(evalMsg('bad', undefined), 0, 'invalid value falls back to 0');

console.log('test_message_ms.js passed.');
