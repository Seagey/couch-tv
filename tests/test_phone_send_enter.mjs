// The phone remote's Send can also press Enter on the TV (follow-up to #409/#410):
//   remote/src/typing.js   who gets the switch, the /api/text body, the switch kept on this phone
//   remote/src/App.jsx     sendText passes enter only when the TV can and the switch is on
//   remote/src/Sheets.jsx  the switch under both Type on the TV boxes (the Type sheet and More)
//   remote/src/i18n.js     the switch's words in every language that has the typing note
// Run: node tests/test_phone_send_enter.mjs
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { ENTER_KEY, canPressEnter, textBody, enterOn } from "../remote/src/typing.js";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const src = (f) => fs.readFileSync(path.join(root, "remote/src", f), "utf8").replace(/\r\n/g, "\n");
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };
const eq = (a, b, m) => { assert.deepEqual(a, b, m); n++; };

// ---- who gets the switch: a bridge Android TV (a Fire TV on Fire OS is one too) ----
ok(canPressEnter("android"), "an Android TV through the bridge");
for (const kind of ["samsung", "lg", "roku", "vidaa", "philips", "vega", "vizio", "panasonic", "tivo", "appletv", undefined, null, ""]) {
  ok(!canPressEnter(kind), `no switch for ${kind}`);
}

// ---- the body: enter only when asked for, so other TVs and old bridges see the same body ----
eq(textBody("bluey"), { text: "bluey" }, "off: the body as before");
eq(textBody("bluey", false), { text: "bluey" });
eq(textBody("bluey", true), { text: "bluey", enter: true }, "on: enter: true");
ok(!("clear" in textBody("bluey", true)), "the phone never asks to clear the field");

// ---- kept on this phone, off until switched on ----
const kept = (v) => (k) => (k === ENTER_KEY ? v : null);
ok(!enterOn(kept(null)), "nothing saved: off");
ok(!enterOn(kept("0")), "switched off");
ok(enterOn(kept("1")), "switched on");
eq(ENTER_KEY, "tv.type_enter");

// ---- wiring ----
const api = src("api.js");
ok(/text: \(text, enter = false\) => call\('POST', '\/api\/text', textBody\(text, enter\)\)/.test(api), "api.text builds its body with textBody");
const app = src("App.jsx");
ok(app.includes("api.text(text, canEnter && typeEnter)"), "sendText asks for Enter only when the TV can and the switch is on");
ok(app.includes("store.set(ENTER_KEY, v ? '1' : '0')"), "the switch is kept on this phone");
eq((app.match(/canEnter=\{canEnter\} enter=\{typeEnter\} onEnter=\{toggleEnter\}/g) || []).length, 2, "both the Type sheet and More get the switch");
const sheets = src("Sheets.jsx");
eq((sheets.match(/<EnterSwitch can=\{canEnter\} on=\{enter\} onToggle=\{onEnter\} \/>/g) || []).length, 2, "the switch under both boxes");
ok(/function EnterSwitch\(\{ can, on, onToggle \}\) \{\n  if \(!can\) return null;/.test(sheets), "no switch where the TV can't press Enter");
ok(/role="switch" aria-checked=\{on\}/.test(sheets), "a real switch for screen readers");
ok(/onPointerDown=\{\(e\) => e\.preventDefault\(\)\} onClick=\{\(\) => \{ tick\(\); onToggle\(\); \}\}/.test(sheets), "a tap keeps the focus in the box (iOS keeps its keyboard)");

// ---- words: every language block that has the typing note has the switch's words, right after it ----
const words = src("i18n.js");
const blocks = words.split(/\nS(?:\.[a-zA-Z]+|\['[^']+'\]) = \{/).slice(1);
ok(blocks.length >= 12, "all the language blocks");
for (const b of blocks) {
  if (!b.includes("\n  type_note:")) continue;
  ok(/\n  type_note: [^\n]+\n  type_then_enter: '[^']+',/.test(b), "type_then_enter right after type_note in every language");
}

console.log(`phone Send + Enter: ${n} checks passed`);
