// A reminder said or typed for the night is set for the night: "tonight at 8" is 8 in the evening, not 8 in
// the morning that has gone. Such a reminder was saved as already past, so it never popped up.
// Run: node tests/test_reminders_tonight.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { fixedDate } = require("./fake-dom");

const SRC = fs.readFileSync(path.join(__dirname, "..", "tv-home", "web", "reminders.js"), "utf8");
let n = 0;
const same = (a, b, m) => { assert.strictEqual(a, b, m); n++; };
const pad = (x) => (x < 10 ? "0" : "") + x;

const D = fixedDate(Date);
const at = (day, h, m) => new Date(2026, 11, day, h, m || 0);   // December 2026; the 29th is a Tuesday
const cls = { add() {}, remove() {}, toggle() {} };
const panel = { innerHTML: "", className: "", classList: cls };
const els = { "rem-panel": panel, "rem-chips": { innerHTML: "", classList: cls } };
const win = {}, kept = {}, toasts = [];
vm.runInNewContext(SRC, { window: win, document: { activeElement: null, getElementById: (id) => els[id] || null }, Date: D });
const R = win.Reminders;
R.init({ keep: (k, v) => { kept[k] = v; }, kept: (k) => kept[k], toast: (t) => toasts.push(t), who: () => "", clock24: () => false,
  canListen: () => false, listen: () => false, canAlert: () => true, takeKeys() {}, done() {} });

// what was said -> "<text> | <day of December> <time>", said at 3 pm on Tuesday 29 December unless `now` is given
const read = (words, now) => {
  const p = R.parse(words, now || at(29, 15));
  return p.text + " | " + p.day.getDate() + " " + (p.time ? pad(p.time.h) + ":" + pad(p.time.m) : "all day");
};

// ---- tonight, with a bare hour ----
same(read("Take out the bins tonight at 8"), "Take out the bins | 29 20:00");
same(read("Call Mom at 10 tonight"), "Call Mom | 29 22:00");
same(read("tonight at 8:30 call Mom"), "Call Mom | 29 20:30");
same(read("Call Mom tonight at 8 o'clock"), "Call Mom | 29 20:00");
same(read("Take out the bins tonight at 8", at(29, 7)), "Take out the bins | 29 20:00", "said in the morning too");
// ---- the night of another day ----
same(read("Watch the game tomorrow night at 8"), "Watch the game | 30 20:00");
same(read("Thursday night at 9 watch the game"), "Watch the game | 31 21:00");
same(read("Pack the bags tomorrow night"), "Pack the bags | 30 20:00", "no hour: the same 8 pm as tonight");
// ---- today, once that hour of the morning has gone ----
same(read("Call Mom today at 8"), "Call Mom | 29 20:00");
same(read("Call Mom at 8 o'clock"), "Call Mom | 29 20:00", "the same as at 8");
same(read("Call Mom today at 8", at(29, 7)), "Call Mom | 29 08:00", "8 is still to come this morning");
// ---- past midnight ----
same(read("Lock the door tonight at 12"), "Lock the door | 30 00:00");
same(read("Lock the door tonight at 1 am"), "Lock the door | 30 01:00");
same(read("Lock the door tonight at 00:30"), "Lock the door | 30 00:30");
same(read("Lock the door tonight at 1 am", at(29, 0, 30)), "Lock the door | 29 01:00", "said after midnight: half an hour away");
same(read("Lock the door tonight in 2 hours", at(29, 23)), "Lock the door | 30 01:00", "a time counted from now stays");
same(read("Lock the door tonight at 1"), "Lock the door | 30 01:00", "1 pm has gone, and is no night");
// ---- an hour that is said in full ----
same(read("Call Mom today at 08:00"), "Call Mom | 29 08:00", "08:00 is the morning");
same(read("Catch the bus at 05:30"), "Catch the bus | 30 05:30");
same(read("Catch the bus at 5 in the morning"), "Catch the bus | 30 05:00");
same(read("Catch the bus tomorrow at 5 o'clock in the morning"), "Catch the bus | 30 05:00");
// ---- as before ----
same(read("Call Mom at 5"), "Call Mom | 29 17:00");
same(read("Call Mom tomorrow at 5 o'clock"), "Call Mom | 30 17:00");
same(read("Call Mom at 5 in the evening"), "Call Mom | 29 17:00");
same(read("Take the pills tonight"), "Take the pills | 29 20:00");
same(read("Call Mom tonight at 10 pm"), "Call Mom | 29 22:00");
same(read("Call Mom tonight at 21:15"), "Call Mom | 29 21:15");
same(read("Call Mom this evening at 8"), "Call Mom | 29 20:00");
same(read("Call Mom at 8"), "Call Mom | 29 20:00");
same(read("Call Mom tomorrow at 8"), "Call Mom | 30 08:00");
same(read("Call Mom tomorrow at 8 o'clock"), "Call Mom | 30 08:00");
same(read("Thursday at 8 put the bins out"), "Put the bins out | 31 08:00");
same(read("Call Mom at 12"), "Call Mom | 30 12:00", "noon has gone: tomorrow's");
same(read("Call Mom today at 7 in the morning", at(29, 9)), "Call Mom | 29 07:00", "the part of the day was said");
same(read("Call Mom at 7 in the evening", at(29, 20)), "Call Mom | 30 19:00", "gone for today: tomorrow evening");
same(read("Movie night on Friday"), "Movie night | 1 all day");

// ---- the whole way: typed at 3 pm, saved, and on the screen at 8 pm ----
D.set(at(29, 15));
R.open();
R.heard("Take out the bins tonight at 8");
R.ok();   // Save
same(toasts.pop(), "Reminder saved: Take out the bins, Today, 8:00 PM");
R.close();
D.set(at(29, 19, 59));
R.tick();
same(R.isOpen(), false, "7:59 pm: not yet");
D.set(at(29, 20));
R.tick();
same(R.isOpen(), true, "8 pm: it pops up");
same(/Take out the bins/.test(panel.innerHTML), true, "with its words");

console.log("ok: " + n + " checks");
