// Reminders can be typed (#407): the panel's own text box, not window.prompt (the TV home's WebView has
// no prompt dialog, so a TV whose speech screen hears nothing could add no reminder at all).
//  - no speech screen: one row, New reminder, and OK opens the box
//  - a speech screen: New reminder (say it) and Type a reminder; on the check card, Say it again / Type it
//  - OK with nothing new typed leaves the box open (that OK raises the TV's keyboard)
//  - OK with words reads them like spoken ones; Back closes only the box; the phone's Type lands in it
//  - the box is marked focus, so app.js never sends a home with nothing focused back to the apps
// Run: node tests/test_reminders_typing.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SRC = fs.readFileSync(path.join(__dirname, "..", "tv-home", "web", "reminders.js"), "utf8");
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };

function setup(canListen) {
  const doc = { activeElement: null };
  const els = {};
  const makeInput = () => {
    const inp = { id: "rem-input", value: "", isConnected: true, selectionStart: 0, selectionEnd: 0,
      focus() { doc.activeElement = inp; }, blur() { if (doc.activeElement === inp) doc.activeElement = null; },
      setSelectionRange(a, b) { inp.selectionStart = a; inp.selectionEnd = b; } };
    return inp;
  };
  const panel = { _html: "", className: "", classList: { add() {}, remove() {}, toggle() {} } };
  Object.defineProperty(panel, "innerHTML", {
    get() { return panel._html; },
    set(h) {
      panel._html = h;
      if (els["rem-input"]) els["rem-input"].isConnected = false;
      els["rem-input"] = /id="rem-input"/.test(h) ? makeInput() : null;
      if (doc.activeElement && !doc.activeElement.isConnected) doc.activeElement = null;
    }
  });
  els["rem-panel"] = panel;
  els["rem-chips"] = { innerHTML: "", classList: { toggle() {} } };
  doc.getElementById = (id) => els[id] || null;
  const said = [], toasts = [], kept = {};
  const win = {};
  const ctx = vm.createContext({ window: win, document: doc, Date, Math, JSON, String, Array, RegExp, isFinite, parseInt, Object });
  vm.runInContext(SRC, ctx);
  const R = win.Reminders;
  R.init({ keep: (k, v) => { kept[k] = v; }, kept: (k) => kept[k], toast: (t) => toasts.push(t), who: () => "Sam",
    clock24: () => false, canListen: () => canListen, listen: (p) => { said.push(p); return canListen; },
    canAlert: () => false, takeKeys() {}, done() {} });
  R.open();
  const key = (k) => { const e = { key: k, keyCode: k === "Enter" ? 13 : 0, prevented: false, preventDefault() { e.prevented = true; } }; return R.typingKey(e) ? e : null; };
  const html = () => panel._html;
  const focusedText = () => { const m = html().match(/class="rem-row[^"]*focus[^"]*"><span class="rem-mic">.*?<b>([^<]*)<\/b>/); return m && m[1]; };
  return { R, doc, els, said, toasts, key, html, focusedText, input: () => els["rem-input"] };
}

// ---- no speech screen ----
{
  const t = setup(false);
  ok(/New reminder/.test(t.html()) && !/Type a reminder/.test(t.html()), "no speech screen: one row, New reminder");
  ok(/type it with the TV/.test(t.html()), "the row says it is typed");
  t.R.ok();
  ok(t.input() && t.doc.activeElement === t.input(), "OK opens the box and puts the keys in it");
  ok(/class="rem-type focus"/.test(t.html()), "the box is marked focus, so app.js keeps the reminders zone");
  ok(t.said.length === 0, "no speech screen is asked for");
  const e1 = t.key("Enter");
  ok(e1 && !e1.prevented && t.R.isTyping(), "OK with nothing typed is left to raise the keyboard");
  ok(t.R.typeIn("Call Mom tomorrow at 6 pm") === true && t.input().value === "Call Mom tomorrow at 6 pm", "the phone's Type lands in the box");
  const e2 = t.key("Enter");
  ok(e2 && e2.prevented && !t.R.isTyping(), "OK with words closes the box");
  ok(/Check your reminder/.test(t.html()) && /<b>Call Mom<\/b>/.test(t.html()), "the words are read like spoken ones");
  ok(/OK to type it again/.test(t.html()), "the check card offers typing again");
  ok(t.R.typeIn("x") === false, "no box open: the phone's Type says so");
  t.R.ok();   // Save
  ok(t.toasts.some((s) => /Reminder saved: Call Mom, Tomorrow, 6:00 PM/.test(s)), "saved for tomorrow at 6 pm");
}

// ---- a speech screen ----
{
  const t = setup(true);
  ok(t.focusedText() === "New reminder" && /Type a reminder/.test(t.html()), "speech screen: New reminder (say it), then Type a reminder");
  t.R.move(0, 1);
  ok(t.focusedText() === "Type a reminder", "down to Type a reminder");
  t.R.ok();
  ok(t.R.isTyping() && t.said.length === 0, "Type a reminder opens the box, not the speech screen");
  t.R.back();
  ok(!t.R.isTyping() && t.R.isOpen() && !t.input(), "Back closes only the box");
  t.R.ok();
  t.input().value = "Pay the bill on the 20th";
  t.key("Enter");
  ok(/<b>Pay the bill<\/b>/.test(t.html()) && /Say it again/.test(t.html()) && /Type it/.test(t.html()), "the check card: Say it again and Type it");
  for (let i = 0; i < 4; i++) t.R.move(0, -1);
  t.R.move(1, 0);
  t.R.ok();
  ok(t.R.isTyping() && t.input().value === "Pay the bill on the 20th", "Type it starts from what was said");
  ok(!/class="rem-erow focus"/.test(t.html()), "while typing, the row above is not shown as focused too");
  t.key("ArrowUp");
  ok(!t.R.isTyping(), "up leaves the box");
  t.R.move(-1, 0);
  t.R.ok();
  ok(t.said.length === 1, "Say it again asks the speech screen");
  t.R.heard(null);
  ok(/or type it instead/.test(t.html()), "nothing heard: typing is offered");
}

console.log("ok: " + n + " checks");
