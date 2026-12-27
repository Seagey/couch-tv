// Fast i18n consistency check for widget settings translations (tv-home/web/caps-words.js).
// Reuses scripts/caps-words-todo.mjs to verify:
//  1. Every TV/phone pre-launch widget setting label, help text and choice name has an entry in caps-words.js.
//  2. Every entry in caps-words.js has all base languages (es-MX is optional when identical to es).
//  3. Every {placeholder} token in the English key matches across every translation.
// Runs in pure Node with no browser or external dependencies:
//   node tests/test_i18n_completeness.mjs
import assert from "node:assert";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { capsLines, capsTable } from "../scripts/caps-words-todo.mjs";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const WEB = path.join(ROOT, "tv-home", "web");
const BASE_LANGS = ["es", "it", "de", "fr", "tr", "sr-Latn-RS", "pl", "nl", "cs", "he", "ar", "pt", "ro", "bg", "zh-CN"];

const placeholders = (s) => (String(s).match(/\{[a-zA-Z0-9_]+\}/g) || []).sort().join(",");

// 1. Every widget setting line from widget-caps.js must exist in caps-words.js (words or same).
const CAPS = createRequire(import.meta.url)(path.join(WEB, "widget-caps.js"));
const have = capsTable();
const lines = capsLines(CAPS);
const missing = [...lines].filter(([en]) => !have[en]);
assert.strictEqual(
  missing.length,
  0,
  "Missing caps-words.js entries:\n" + missing.map(([en, kinds]) => `  ${JSON.stringify(en)} (${[...kinds].join(", ")})`).join("\n")
);

// 2. Load raw CouchCapsWords to check base language coverage and placeholder parity.
const ctx = { window: {} };
vm.runInNewContext(fs.readFileSync(path.join(WEB, "caps-words.js"), "utf8"), ctx);
const words = ctx.window.CouchCapsWords.words;
const keys = Object.keys(words);
assert.ok(keys.length > 0, "caps-words.js words table must not be empty");

const missingLangs = [];
const badPlaceholders = [];
for (const en of keys) {
  const row = words[en];
  const miss = BASE_LANGS.filter((lang) => typeof row[lang] !== "string" || !row[lang].trim());
  if (miss.length) missingLangs.push(`${JSON.stringify(en)}: missing ${miss.join(", ")}`);
  const enPh = placeholders(en);
  for (const [lang, val] of Object.entries(row)) {
    if (typeof val !== "string") continue;
    const vPh = placeholders(val);
    if (vPh !== enPh) badPlaceholders.push(`${JSON.stringify(en)} [${lang}]: expected {${enPh}}, got {${vPh}}`);
  }
}

assert.strictEqual(missingLangs.length, 0, "Incomplete caps-words.js entries:\n" + missingLangs.slice(0, 20).join("\n"));
assert.strictEqual(badPlaceholders.length, 0, "Placeholder mismatches in caps-words.js:\n" + badPlaceholders.slice(0, 20).join("\n"));

console.log(`i18n completeness passed: ${lines.size} widget setting lines covered, ${keys.length} caps-words entries checked across ${BASE_LANGS.length} base locales.`);
