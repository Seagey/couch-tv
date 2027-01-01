// "At half past seven" and "at quarter to 8" lost their time and became all day, "in 1.5 hours" was not
// understood, and "in an hour and a half" came after one hour.
// Run: node tests/test_reminders_halves.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SRC = fs.readFileSync(path.join(__dirname, "..", "tv-home", "web", "reminders.js"), "utf8");
const win = {};
vm.runInNewContext(SRC, { window: win, document: {}, navigator: { language: "en-GB" }, Date });
const two = (x) => ("0" + x).slice(-2);
let n = 0;
// said at this moment: the words kept, the day and the time
function same(y, mo, d, h, words, want) {
  const p = win.Reminders.parse(words, new Date(y, mo - 1, d, h)), dt = p.day;
  const got = p.text + " | " + dt.getFullYear() + "/" + two(dt.getMonth() + 1) + "/" + two(dt.getDate()) + (p.time ? " " + two(p.time.h) + ":" + two(p.time.m) : "");
  assert.strictEqual(got, want, words);
  n++;
}

same(2027, 1, 1, 10, "Watch the match at half past seven", "Watch the match | 2027/01/01 19:30");
same(2027, 1, 1, 10, "Watch the match at half past 7 pm", "Watch the match | 2027/01/01 19:30");
same(2027, 1, 1, 10, "Watch the match at quarter to 8", "Watch the match | 2027/01/01 19:45");
same(2027, 1, 1, 10, "Watch the match at a quarter past six", "Watch the match | 2027/01/01 18:15");
same(2027, 1, 1, 10, "Watch the match at quarter after 6", "Watch the match | 2027/01/01 18:15");
same(2027, 1, 1, 10, "Lunch tomorrow at quarter to one", "Lunch | 2027/01/02 12:45");
same(2027, 1, 1, 22, "Take pills at half past seven tomorrow morning", "Take pills | 2027/01/02 07:30");
same(2027, 1, 1, 10, "Bins out on Friday at half past eight in the evening", "Bins out | 2027/01/08 20:30");
for (const said of ["1.5 hours", "an hour and a half", "one hour and a half", "one and a half hours", "1 and a half hours"])
  same(2027, 1, 1, 10, "Call Mum in " + said, "Call Mum | 2027/01/01 11:30");
same(2027, 1, 1, 10, "Call Mum in two and a half hours", "Call Mum | 2027/01/01 12:30");
// as before
same(2027, 1, 1, 10, "Call Mum in half an hour", "Call Mum | 2027/01/01 10:30");
same(2027, 1, 1, 10, "Call Mum in 2 hours", "Call Mum | 2027/01/01 12:00");
same(2027, 1, 1, 10, "Call Mum at 7.30 pm", "Call Mum | 2027/01/01 19:30");
same(2027, 1, 1, 10, "Buy a half loaf at 6", "Buy a half loaf | 2027/01/01 18:00");
same(2027, 1, 1, 10, "Cut the cake in half at 6", "Cut the cake in half | 2027/01/01 18:00");
console.log("ok: " + n + " checks");
