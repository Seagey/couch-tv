// A date typed or said with a slash in a reminder. "Dentist 20/11" was saved for today (20 was read as a month
// and dropped), and "Dentist 7/12" for 12 July. The day comes first, as the TV home writes its dates, except
// on a TV whose own language puts the month first (the United States).
// Run: node tests/test_reminders_dates.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SRC = fs.readFileSync(path.join(__dirname, "..", "tv-home", "web", "reminders.js"), "utf8");
// what the reminder is, on Wednesday 18 November 2026 at 9 am, on a TV in that language
const NOW = new Date(2026, 10, 18, 9), two = (x) => ("0" + x).slice(-2);
function read(words, language) {
  const win = {};
  vm.runInNewContext(SRC, { window: win, document: {}, navigator: { language }, Date });
  const p = win.Reminders.parse(words, NOW), d = p.day;
  return p.text + " | " + d.getFullYear() + "-" + two(d.getMonth() + 1) + "-" + two(d.getDate()) + (p.time ? " " + two(p.time.h) + ":" + two(p.time.m) : "");
}
let n = 0;
const same = (words, language, want) => { assert.strictEqual(read(words, language), want, words + " (" + language + ")"); n++; };

for (const language of ["en-AU", "en-GB", "en-NZ", "de-DE"]) {
  same("Dentist 20/11", language, "Dentist | 2026-11-20");
  same("Dentist on 20/11 at 3 pm", language, "Dentist | 2026-11-20 15:00");
  same("Dentist 7/12", language, "Dentist | 2026-12-07");
  same("Pay the rent 1/2", language, "Pay the rent | 2027-02-01");
  same("Dentist 11/20", language, "Dentist | 2026-11-20");   // there is no month 20
}
same("Dentist 11/20", "en-US", "Dentist | 2026-11-20");
same("Dentist 12/7", "en-US", "Dentist | 2026-12-07");
same("Dentist 1/2 at 3 pm", "en-US", "Dentist | 2027-01-02 15:00");
same("Dentist 20/11", "en-US", "Dentist | 2026-11-20");
same("Dentist 7/12", undefined, read("Dentist 7/12", "en-AU"));
// no date at all: the words are kept, so the check card shows them
same("Buy a 40/60 blend", "en-AU", "Buy a 40/60 blend | 2026-11-18");
same("Dentist 20 November", "en-AU", "Dentist | 2026-11-20");

console.log("ok: " + n + " checks");
