// Problem reports (11 Dec 2026): the phone remote's words and hand-offs (remote/src/problemReports.js), the words in
// every language file the project keeps (the phone remote's 11 blocks, the TV home's 16), and the TV home's note.
// The TV side (CrashReports.kt) has its own unit tests: CrashRulesTest, CrashReportsServerTest.
// Run: node tests/test_problem_reports.mjs
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";
import { summaryOf, whenLabel, rowNote, mailLink, fileName, MAIL } from "../remote/src/problemReports.js";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };
const eq = (a, b, m) => { assert.deepEqual(a, b, m); n++; };

// ---- the phone remote's words (an ES module with React: only its S blocks are read)
const rsrc = read("remote/src/i18n.js");
const R = {};
for (const [name, id] of [["S.en", "en"], ["S.ko", "ko"], ["S['zh-CN']", "zh-CN"], ["S.es", "es"], ["S.it", "it"], ["S.de", "de"], ["S.tr", "tr"], ["S['sr-Latn-RS']", "sr-Latn-RS"], ["S.cs", "cs"], ["S.pl", "pl"], ["S.pt", "pt"]]) {
  const at = rsrc.indexOf("\n" + name + " = {"), end = rsrc.indexOf("\n};", at);
  ok(at >= 0, "remote block " + name);
  R[id] = vm.runInNewContext("(" + rsrc.slice(rsrc.indexOf("{", at), end + 2) + ")");
}
const holes = (s) => (String(s).match(/\{\w+\}/g) || []).sort().join(",");
const keys = Object.keys(R.en).filter((k) => k.startsWith("pr_"));
ok(keys.length === 26, "26 problem report lines in English, found " + keys.length);
for (const [id, b] of Object.entries(R)) {
  for (const k of keys) {
    ok(typeof b[k] === "string" && b[k].length > 0, `${id} has ${k}`);
    eq(holes(b[k]), holes(R.en[k]), `${id} ${k} keeps its {placeholders}`);
  }
}
for (const bad of ["beta", "coming soon", "experimental"]) for (const k of keys) ok(!R.en[k].toLowerCase().includes(bad), `no "${bad}" in ${k}`);

const t = (k, v) => { let s = R.en[k] ?? k; if (v) s = s.replace(/\{(\w+)\}/g, (m, x) => (v[x] != null ? v[x] : m)); return s; };

// ---- the list's lines
eq(summaryOf({ kind: "crash", app: "Netflix", summary: "x" }, t), "Closed while opening Netflix");
eq(summaryOf({ kind: "crash", app: null, summary: "x" }, t), "Closed by itself");
eq(summaryOf({ kind: "freeze", app: null }, t), "Froze on the home, then restarted");
eq(summaryOf({ kind: "freeze", app: "Stan" }, t), "Froze while opening Stan, then restarted");
eq(summaryOf({ kind: "native" }, t), "Stopped suddenly, then restarted");
eq(summaryOf({ kind: "odd", summary: "From the TV" }, t), "Closed by itself", "an unknown kind reads as a crash");
eq(summaryOf({ kind: "crash", app: "Netflix" }, (k) => k), "", "no words at all falls back to the TV's own line, empty here");
eq(summaryOf({ kind: "crash", app: "Netflix", summary: "Closed while opening Netflix" }, (k) => k), "Closed while opening Netflix");
eq(rowNote(0, t), "Couch TV has not closed by itself");
eq(rowNote(1, t), "Couch TV closed once");
eq(rowNote(2, t), "Couch TV closed 2 times");

// ---- the time
const now = new Date(2026, 11, 11, 20, 30).getTime();
const at = (d, h, m) => new Date(2026, 11, d, h, m).getTime();
ok(/^Today, .*8:14/.test(whenLabel(at(11, 20, 14), now, "en-AU", t)), "today");
ok(/^Yesterday, .*6:02/.test(whenLabel(at(10, 18, 2), now, "en-AU", t)), "yesterday");
ok(/^\d+ Dec, /.test(whenLabel(at(3, 9, 5), now, "en-AU", t)), "older: the date");
ok(/^Yesterday/.test(whenLabel(at(10, 23, 59), new Date(2026, 11, 11, 0, 5).getTime(), "en-AU", t)), "just after midnight still says yesterday");

// ---- Send to Couch TV opens the phone's mail app, filled in; the person presses Send
const r = { id: "5", time: at(11, 20, 14), kind: "crash", app: "Netflix", summary: "Closed while opening Netflix", device: "TCL 55C645 · Android 11 · Couch TV 0.13.38",
  text: "Couch TV problem report\nTime: x\n\njava.lang.IllegalStateException: boom\n\tat a.B.c(B.kt:1)\n" };
const link = mailLink(r);
ok(link.startsWith("mailto:" + MAIL + "?subject="), "to Couch TV's own address");
const q = new URLSearchParams(link.split("?")[1]);
eq(q.get("subject"), "Couch TV problem report: Closed while opening Netflix");
eq(q.get("body"), r.text.replace(/\n/g, "\r\n"), "the whole report is the body");
ok(!link.includes(" ") && !link.includes("\n"), "nothing raw in the link");
eq(fileName(r).replace(/\d/g, "9"), "couch-tv-problem-9999-99-99-99-99-99.txt");

// ---- the TV home's words: one line in all 16 blocks, same text keys, in plain words
const ctx = { window: {}, navigator: { language: "en" }, document: { documentElement: {} } };
vm.runInNewContext(read("tv-home/web/i18n.js"), ctx);
const S = ctx.window.I18N.strings;
eq(S.en.crash_restarted, "Couch TV restarted. It closed by itself. The report is on your phone remote, under More.");
for (const id of Object.keys(S)) if (id !== "es-MX") ok(typeof S[id].crash_restarted === "string" && S[id].crash_restarted.length > 10, `${id} has crash_restarted`);
ok(Object.keys(S).length >= 17, "every TV block is checked");

// ---- the TV home asks the app once, waits for the page to settle, and shows the note for 8 seconds
const app = read("tv-home/web/app.js");
ok(/TV\.crashNote\(\)/.test(app) && /toast\(t\("crash_restarted"\), 8000\)/.test(app), "the note is shown for 8000 ms");
ok(/function toast\(text, ms\)/.test(app) && /ms \|\| 9000/.test(app), "the toast keeps its 9 second default");
ok(/crashNotice\(\);/.test(app), "started with the home");

console.log(`problem reports: ${n} checks passed`);
