// Reminders: said into the remote's mic (Android's own speech screen, MainActivity.listen) or typed
// into the panel's own text box (the TV's keyboard, or Type on the phone remote), then checked on a small
// calendar: the date, the time (or all day). Typing is always offered: a TV whose speech screen hears
// nothing still gets its reminders in (#407). window.prompt is no help on the TV: the home's WebView has
// no prompt dialog, so it answers null at once.
// Kept on this TV only (app.js keep/kept). The next few show at the top right of the Night home, and
// one that is due pops up while the home is on screen, with Done and Snooze.
//
// app.js hands over the keys while zone is "remind" (open, paint, move, ok, back) and calls tick()
// with the clock. Everything here is English for now.
(function () {
  "use strict";
  var KEY = "tvhome.reminders", MAX = 60, SNOOZE_MIN = 10, ALL_DAY_H = 9;
  var MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  var MON3 = MONTHS.map(function (m) { return m.slice(0, 3).toLowerCase(); });
  var DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
  var ctx = null, list = [], st = null, msg = "";

  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function day0(d) { var x = new Date(d.getTime()); x.setHours(0, 0, 0, 0); return x; }
  function addDays(d, n) { var x = new Date(d.getTime()); x.setDate(x.getDate() + n); return x; }
  function sameDay(a, b) { return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate(); }

  // ---------------- what was said: the reminder, its day and its time ----------------
  var NUM = { a: 1, an: 1, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10,
    eleven: 11, twelve: 12, fifteen: 15, twenty: 20, thirty: 30, forty: 40, "forty-five": 45, fifty: 50, half: 0.5 };
  var WD = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
  var MONTH_RE = "(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)";
  function monthIndex(w) { return MON3.indexOf(w.slice(0, 3)); }
  function ordinal(n) { return parseInt(n, 10); }

  // "half past seven" and "quarter to 8" as 7:30 and 7:45, "in 1.5 hours" and "in an hour and a half" as 90 minutes
  function halves(s) {
    var words = "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve";
    return s.replace(new RegExp("\\b(?:a )?(half|quarter) (past|after|to) (\\d{1,2}|" + words + ")(?![\\d:.]*\\d)\\b", "g"), function (all, part, side, w) {
      var h = NUM[w] || parseInt(w, 10);
      if (h > 23 || (side === "to" && part === "half")) return all;
      if (side === "to") return (h === 0 ? 23 : h === 1 ? 12 : h - 1) + ":45";
      return h + (part === "half" ? ":30" : ":15");
    }).replace(/\bin (\d+)\.5 (?:hours?|hrs?)\b/g, function (all, h) { return "in " + (h * 60 + 30) + " minutes"; })
      .replace(new RegExp("\\bin (an?|\\d+|" + words + ") (?:hours? and a half|and a half hours?)\\b", "g"), function (all, w) { return "in " + ((NUM[w] || +w) * 60 + 30) + " minutes"; });
  }

  function parse(text, base) {
    base = base || new Date();
    var s = " " + halves(String(text || "").toLowerCase().replace(/[,!?]/g, " ")).replace(/(\d)\.(\d)/g, "$1:$2").replace(/\./g, " ").replace(/\s+/g, " ") + " ";
    var day = null, time = null, night = false, m;   // night: "tonight", "tomorrow night", "Friday night"
    var cut = function (re) { s = s.replace(re, " "); };

    // "in 20 minutes", "in an hour", "in 3 days", "in half an hour"
    m = s.match(/ in (\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|forty-five|fifty|half) ?(?:an )?(minute|minutes|min|mins|hour|hours|hr|hrs|day|days|week|weeks) /);
    if (m) {
      var n = /^\d+$/.test(m[1]) ? parseInt(m[1], 10) : NUM[m[1]];
      var u = m[2].charAt(0), at = new Date(base.getTime());
      if (u === "m") at = new Date(base.getTime() + n * 60000);
      else if (u === "h") at = new Date(base.getTime() + n * 3600000);
      else if (u === "d") at = addDays(base, n);
      else at = addDays(base, n * 7);
      day = day0(at);
      if (u === "m" || u === "h") time = { h: at.getHours(), m: at.getMinutes() };
      cut(m[0]);
    }
    // "the day after tomorrow", "tomorrow", "tomorrow night", "today", "tonight", "next week"
    if (!day && / day after tomorrow /.test(s)) { day = day0(addDays(base, 2)); cut(/ (the )?day after tomorrow /); }
    if (!day && (m = s.match(/ tomorrow (night )?/))) { day = day0(addDays(base, 1)); night = !!m[1]; cut(m[0]); }
    if (!day && / today /.test(s)) { day = day0(base); cut(/ today /); }
    if (/ tonight /.test(s)) { if (!day) day = day0(base); night = !time; cut(/ tonight /); }
    if (!day && / next week /.test(s)) { day = day0(addDays(base, 7)); cut(/ next week /); }
    // "on Friday", "next Friday", "this Friday", "Friday night"
    if (!day && (m = s.match(/ (?:on |next |this |coming )?(sunday|monday|tuesday|wednesday|thursday|friday|saturday) (night )?/))) {
      var want = WD.indexOf(m[1]), ahead = (want - base.getDay() + 7) % 7 || 7;   // the next one, never today
      day = day0(addDays(base, ahead));
      night = night || !!m[2];
      cut(m[0]);
    }
    if (night && !time) time = { h: 20, m: 0, soft: true };
    // "November 20", "Nov 20th", "20th of November", "20 November"
    if (!day && (m = s.match(new RegExp(" (?:on )?" + MONTH_RE + " (?:the )?(\\d{1,2})(?:st|nd|rd|th)? ")))) {
      day = monthDay(base, monthIndex(m[1]), ordinal(m[2]));
      if (day) cut(m[0]);
    } else if (!day && (m = s.match(new RegExp(" (?:on )?(?:the )?(\\d{1,2})(?:st|nd|rd|th)? (?:of )?" + MONTH_RE + " ")))) {
      day = monthDay(base, monthIndex(m[2]), ordinal(m[1]));
      if (day) cut(m[0]);
    }
    // "on the 20th"
    if (!day && (m = s.match(/ (?:on )?the (\d{1,2})(?:st|nd|rd|th) /))) {
      var dn = ordinal(m[1]);
      if (dn >= 1 && dn <= 31) {
        var mo = base.getMonth(), c = new Date(base.getFullYear(), mo, dn);
        while (c.getDate() !== dn || day0(c) < day0(base)) c = new Date(base.getFullYear(), ++mo, dn);
        day = day0(c);
        cut(m[0]);
      }
    }
    // "20/11", or "11/20" where the month is written first
    if (!day && (m = s.match(/ (?:on )?(\d{1,2})\/(\d{1,2}) /))) { day = slashDay(base, parseInt(m[1], 10), parseInt(m[2], 10)); if (day) cut(m[0]); }

    // times: "at 6:30 pm", "6 p m", "at 18:30", "at 6", noon, midnight, parts of the day
    // a bare hour from 1 to 6 almost always means the evening; not "at 05:00", and not "tonight at 1", past midnight
    var bareHour = function (h, mi, said) {
      var sure = h === 0 || (night ? h < 5 : said.charAt(0) === "0"), up = !sure && h <= 6;
      return { h: up ? h + 12 : h, m: mi, bare: !sure, up: up };
    };
    if (!time || time.soft) {
      if ((m = s.match(/ (?:at |by |around )?(\d{1,2})(?::(\d{2}))? ?(a ?m|p ?m|o'?clock) /))) {
        var h = parseInt(m[1], 10), mi = m[2] ? parseInt(m[2], 10) : 0, ap = m[3].replace(/ /g, "");
        if (ap === "pm" && h < 12) h += 12;
        if (ap === "am" && h === 12) h = 0;
        if (h < 24 && mi < 60) { time = /o'?clock/.test(ap) ? bareHour(h, mi, m[1]) : { h: h, m: mi }; cut(m[0]); }
      } else if ((m = s.match(/ (?:at |by |around )(\d{1,2})(?::(\d{2}))? /)) || (m = s.match(/ (\d{1,2}):(\d{2}) /))) {
        var h2 = parseInt(m[1], 10), m2 = m[2] ? parseInt(m[2], 10) : 0;
        if (h2 < 24 && m2 < 60) { time = bareHour(h2, m2, m[1]); cut(m[0]); }
      } else if (/ (?:at )?noon /.test(s)) { time = { h: 12, m: 0 }; cut(/ (?:at )?noon /); }
      else if (/ (?:at )?midnight /.test(s)) { time = { h: 23, m: 59 }; cut(/ (?:at )?midnight /); }
    }
    var parts = [[/ (?:in the |this )?morning /, 9], [/ (?:in the |this )?afternoon /, 15], [/ (?:in the |this )?evening /, 18], [/ at night /, 21]];
    parts.forEach(function (p) {
      if (p[0].test(s)) {
        if (!time || time.soft) time = { h: p[1], m: 0 };
        else if (p[1] >= 15 && time.h < 12) time.h += 12;   // "at 7 in the evening"
        else if (p[1] === 9 && time.up) time.h -= 12;   // "at 5 in the morning"
        time.bare = false;
        cut(p[0]);
      }
    });
    if (time) delete time.soft;
    // "tonight at 8" is 8 in the evening, "tonight at 12" the midnight that ends it
    var nowMin = base.getHours() * 60 + base.getMinutes();
    if (time && time.bare && night && time.h <= 12) time.h = time.h === 12 ? 0 : time.h + 12;
    // "at 7" or "today at 7" said at 3 pm: 7 tonight, not 7 in a morning that has gone (or tomorrow's)
    else if (time && time.bare && time.h < 12 && (!day || sameDay(day, base)) && time.h * 60 + time.m <= nowMin && (time.h + 12) * 60 + time.m > nowMin) time.h += 12;
    if (time) { delete time.bare; delete time.up; }
    // "tonight at 1 am" is after midnight: the next day's date, unless that is still to come today
    if (time && night && time.h < 5 && (!sameDay(day, base) || time.h * 60 + time.m <= nowMin)) day = addDays(day, 1);

    if (!day) {
      day = day0(base);
      if (time && (time.h * 60 + time.m) <= base.getHours() * 60 + base.getMinutes()) day = addDays(day, 1);
    }
    var what = s.replace(/^ *(?:hey google |ok google )?(?:please )?(?:set |add |make |create )?(?:a |me a )?(?:reminder|remind me|remind us|reminders?)(?: for me| for us)?(?: to| that| about| for)? /, " ")
      .replace(/^ *(?:don'?t forget|remember)(?: to)? /, " ")
      .replace(/ (?:on|at|by|for|in|the)\s*$/g, " ")
      .replace(/\s+/g, " ").trim();
    // the words keep the capitals they were said with ("Mom", "Netflix"), matched back from the original
    var orig = {};
    String(text || "").replace(/[,!?.]/g, " ").split(/\s+/).forEach(function (w) { if (w && w !== w.toLowerCase()) orig[w.toLowerCase()] = w; });
    what = what.split(" ").map(function (w) { return orig[w] || w; }).join(" ");
    what = what ? what.charAt(0).toUpperCase() + what.slice(1) : "Reminder";
    return { text: what.slice(0, 80), day: day, time: time };
  }
  // "7/12" is 7 December, or 12 July on a TV set to the United States (its own language writes 20 November as 11/20);
  // a number over 12 can only be the day
  function slashDay(base, a, b) {
    var us = false;
    try { us = !!navigator.language && /^11/.test(new Date(2026, 10, 20).toLocaleDateString(navigator.language, { day: "numeric", month: "numeric" })); } catch (e) {}
    return (us && a <= 12) || b > 12 ? monthDay(base, a - 1, b) : monthDay(base, b - 1, a);
  }
  function monthDay(base, mo, dn) {
    if (mo < 0 || mo > 11 || !(dn >= 1 && dn <= 31)) return null;
    // 29 February is up to eight years away; a day no year has (31 April) is no date
    for (var y = base.getFullYear(), end = y + 8; y <= end; y++) {
      var c = new Date(y, mo, dn);
      if (c.getMonth() === mo && day0(c) >= day0(base)) return day0(c);
    }
    return null;
  }

  // ---------------- keeping them ----------------
  function valid(r) { return r && typeof r.text === "string" && typeof r.at === "number" && isFinite(r.at); }
  function load() { var v = ctx.kept(KEY); list = Array.isArray(v) ? v.filter(valid) : []; }
  function save() {
    // done ones go a day after they were done; at most MAX kept
    var cut = Date.now() - 86400000;
    list = list.filter(function (r) { return !r.done || (r.doneAt || 0) > cut; }).slice(-MAX);
    ctx.keep(KEY, list);
  }
  function upcoming() {
    return list.filter(function (r) { return !r.done; }).sort(function (a, b) { return a.at - b.at; });
  }
  function atOf(day, time) {
    var d = new Date(day.getTime());
    if (time) d.setHours(time.h, time.m, 0, 0); else d.setHours(ALL_DAY_H, 0, 0, 0);
    return d.getTime();
  }

  // ---------------- words for a time ----------------
  function clockText(d) {
    var h = d.getHours(), m = d.getMinutes(), mm = (m < 10 ? "0" : "") + m;
    if (ctx.clock24()) return (h < 10 ? "0" : "") + h + ":" + mm;
    return (h % 12 || 12) + ":" + mm + (h < 12 ? " AM" : " PM");
  }
  function whenText(r, short) {
    var d = new Date(r.at), today = day0(new Date()), dd = day0(d), label;
    if (sameDay(dd, today)) label = "Today";
    else if (sameDay(dd, addDays(today, 1))) label = "Tomorrow";
    else if (dd > today && dd < addDays(today, 7)) label = DAYS[d.getDay()];
    else label = (short ? DAYS[d.getDay()].slice(0, 3) + " " : DAYS[d.getDay()] + " ") + d.getDate() + " " + (short ? MONTHS[d.getMonth()].slice(0, 3) : MONTHS[d.getMonth()]);
    return r.allDay ? label : label + ", " + clockText(d);
  }

  // ---------------- the top right list on the home ----------------
  function renderChips() {
    var box = $("rem-chips");
    if (!box) return;
    var now = Date.now(), up = upcoming().slice(0, 3);
    box.innerHTML = up.map(function (r) {
      var due = r.at <= now;
      return '<div class="rem-chip' + (due ? " due" : "") + '"><span class="rem-dot"></span><span class="rem-t"><b>' + esc(r.text) +
        '</b><i>' + esc(whenText(r, true)) + (r.who ? " · " + esc(r.who) : "") + "</i></span></div>";
    }).join("");
    box.classList.toggle("on", up.length > 0);
  }

  // ---------------- the panel (zone "remind") ----------------
  // st.view: "list" (New reminder, then the ones kept), "edit" (the calendar card), "due" (one that is due)
  function panel() { return $("rem-panel"); }
  // The list's first rows: New reminder (say it), when the TV has a speech screen, then Type a reminder.
  function heads() { return st && st.canListen ? 2 : 1; }
  function open() {
    load();
    st = { view: "list", i: 0, act: -1, ai: 0, canListen: !!ctx.canListen(), typing: null };
    msg = "";
    panel().classList.add("on");
    paint();
  }
  function close() {
    blurTyping();
    st = null;
    panel().classList.remove("on");
    renderChips();
    ctx.done();
  }

  function listen() {
    if (st && st.listening) return;   // ignore duplicate trigger while speech screen is open (#407)
    msg = "";
    var ok = false;
    if (ctx.canListen()) {
      st.listening = true;
      paint();
      ok = ctx.listen("Say your reminder, like “Call Mom tomorrow at 6 pm”");
    }
    if (!ok) { st.listening = false; startTyping(); }   // no speech screen after all: type it instead
  }

  // ---------------- typing it ----------------
  // One text box in the panel, marked focus (app.js sends a home with nothing focused back to the apps).
  // OK on it brings up the TV's keyboard (the WebView does that on OK in a
  // text box); OK with words in it reads them the same way as spoken ones; Back or up and down leave it.
  // Changing a reminder starts from what was said, so its day and time read the same way again.
  function startTyping() {
    msg = "";
    st.listening = false;
    st.typing = { value: st.view === "edit" && st.edit ? st.edit.said || st.edit.text : "" };
    paint();
  }
  function typingBox() { return $("rem-input"); }
  function blurTyping() { var inp = typingBox(); if (inp) try { inp.blur(); } catch (e) {} }
  function stopTyping() {
    if (!st || !st.typing) return;
    blurTyping();
    st.typing = null;
    paint();
  }
  // keys while the box is open: true when they are the box's
  function typingKey(e) {
    if (!st || !st.typing) return false;
    var inp = typingBox();
    if (!inp || document.activeElement !== inp) { stopTyping(); return false; }   // the box lost the keys
    if (e.key === "Enter" || e.keyCode === 13) {
      // nothing new typed: this OK is the remote asking for the TV's keyboard, so it is left to do that
      if (!inp.value.trim() || inp.value.trim() === String(st.typing.value || "").trim()) return true;
      e.preventDefault();
      var v = inp.value;
      blurTyping();
      st.typing = null;
      heard(v);
      return true;
    }
    if (e.key === "Escape" || e.key === "Esc" || e.key === "GoBack" || e.key === "BrowserBack") { e.preventDefault(); stopTyping(); return true; }
    var up = e.key === "ArrowUp" || e.keyCode === 38, down = e.key === "ArrowDown" || e.keyCode === 40;
    if (up || down) { e.preventDefault(); stopTyping(); move(0, up ? -1 : 1); return true; }
    return true;   // everything else is typing (Backspace deletes here, it does not go back)
  }
  // words from the phone remote's Type: into the box at the cursor. False: no box open.
  function typeIn(s) {
    if (!st || !st.typing || typeof s !== "string") return false;
    var inp = typingBox();
    if (!inp) return false;
    var at = typeof inp.selectionStart === "number" ? inp.selectionStart : inp.value.length, end = typeof inp.selectionEnd === "number" ? inp.selectionEnd : at;
    inp.value = (inp.value.slice(0, at) + s.replace(/[\r\n]+/g, " ") + inp.value.slice(end)).slice(0, 200);
    try { inp.focus(); inp.setSelectionRange(at + s.length, at + s.length); } catch (e) {}
    return true;
  }
  function heard(text) {
    if (!st) return;
    st.listening = false;
    if (!text || !String(text).trim()) {
      msg = st.canListen ? "Didn’t catch that. Press OK to try again, or type it instead." : "Nothing typed. Press OK to try again.";
      if (st.view !== "edit") st.view = "list";
      paint();
      return;
    }
    var p = parse(text, new Date()), keepId = st.view === "edit" && st.edit ? st.edit.id : null;
    st.view = "edit";
    st.edit = { id: keepId, text: p.text, said: String(text), day: p.day, time: p.time || { h: 18, m: 0 }, allDay: !p.time };
    st.row = 4; st.btn = 0; st.wbtn = 0;   // straight to Save: most of the time it heard it right
    msg = "";
    paint();
  }

  function editFrom(r) {
    var d = new Date(r.at);
    st.view = "edit";
    st.edit = { id: r.id, text: r.text, said: r.said || r.text, day: day0(d), time: { h: d.getHours(), m: d.getMinutes() }, allDay: !!r.allDay };
    st.row = 2; st.btn = 0; st.wbtn = 0;
  }
  function saveEdit() {
    var e = st.edit, at = atOf(e.day, e.allDay ? null : e.time);
    var r = e.id ? list.filter(function (x) { return x.id === e.id; })[0] : null;
    if (!r) { r = { id: "r" + Date.now().toString(36) + Math.floor(Math.random() * 1e4).toString(36), who: ctx.who() }; list.push(r); }
    r.text = e.text; r.said = e.said; r.at = at; r.allDay = e.allDay; r.done = false; r.alerted = at <= Date.now() - 60000;
    save();
    ctx.toast("Reminder saved: " + e.text + ", " + whenText(r));
    st.view = "list"; st.i = heads() + upcoming().indexOf(r); st.act = -1;
    paint();
  }

  // rows of the calendar card: 0 what (Say it again / Type it), 1 month, 2 day, 3 time, 4 Save / Cancel
  function move(dx, dy) {
    if (!st) return;
    if (st.typing) stopTyping();
    if (st.view === "list") {
      var n = heads() + upcoming().length;
      if (st.act >= 0) { if (dx) st.ai = Math.max(0, Math.min(2, st.ai + dx)); else if (dy) { st.act = -1; st.i = Math.max(0, Math.min(n - 1, st.i + dy)); } }
      else if (dy) st.i = Math.max(0, Math.min(n - 1, st.i + dy));
    } else if (st.view === "edit") {
      var e = st.edit;
      if (dy) st.row = Math.max(0, Math.min(4, st.row + dy));
      else if (dx) {
        if (st.row === 0) { if (st.canListen) st.wbtn = Math.max(0, Math.min(1, (st.wbtn || 0) + dx)); }
        else if (st.row === 1) { var nd = new Date(e.day.getFullYear(), e.day.getMonth() + dx, 1), last = new Date(nd.getFullYear(), nd.getMonth() + 1, 0).getDate(); nd.setDate(Math.min(e.day.getDate(), last)); e.day = clampDay(nd); }
        else if (st.row === 2) e.day = clampDay(addDays(e.day, dx));
        else if (st.row === 3) {
          if (e.allDay) { e.allDay = false; }
          else { var t = e.time.h * 60 + e.time.m; t = Math.round(t / 15) * 15 + dx * 15; t = (t + 1440) % 1440; e.time = { h: Math.floor(t / 60), m: t % 60 }; }
        }
        else if (st.row === 4) st.btn = Math.max(0, Math.min(1, st.btn + dx));
      }
    } else if (st.view === "due") {
      if (dx) st.btn = Math.max(0, Math.min(1, st.btn + dx));
    }
    paint();
  }
  function clampDay(d) { var t = day0(new Date()); return d < t ? t : d; }

  function ok() {
    if (!st) return;
    if (st.typing) { var inp = typingBox(); if (inp) try { inp.focus(); } catch (e) {} return; }
    if (st.view === "list") {
      if (st.i < heads()) { if (st.canListen && st.i === 0) listen(); else startTyping(); return; }
      var r = upcoming()[st.i - heads()];
      if (!r) return;
      if (st.act < 0) { st.act = st.i; st.ai = 0; paint(); return; }
      if (st.ai === 0) { r.done = true; r.doneAt = Date.now(); save(); ctx.toast("Done: " + r.text); }
      else if (st.ai === 1) { editFrom(r); paint(); return; }
      else { list = list.filter(function (x) { return x !== r; }); save(); ctx.toast("Deleted: " + r.text); }
      st.act = -1; st.i = Math.max(0, Math.min(heads() - 1 + upcoming().length, st.i));
      paint();
    } else if (st.view === "edit") {
      if (st.row === 0) { if (st.canListen && !st.wbtn) listen(); else startTyping(); }
      else if (st.row === 3) { st.edit.allDay = !st.edit.allDay; paint(); }
      else if (st.row === 4) { if (st.btn === 0) saveEdit(); else { st.view = "list"; st.act = -1; paint(); } }
      else { st.row = 4; st.btn = 0; paint(); }
    } else if (st.view === "due") {
      var d = list.filter(function (x) { return x.id === st.due; })[0];
      if (d) {
        if (st.btn === 0) { d.done = true; d.doneAt = Date.now(); }
        else { d.at = Date.now() + SNOOZE_MIN * 60000; d.alerted = false; ctx.toast("Snoozed for " + SNOOZE_MIN + " minutes"); }
        save();
      }
      close();
    }
  }
  function back() {
    if (!st) return;
    if (st.typing) { stopTyping(); return; }
    if (st.view === "list" && st.act >= 0) { st.act = -1; paint(); return; }
    if (st.view === "edit") { st.view = "list"; st.act = -1; msg = ""; paint(); return; }
    if (st.view === "due") { st.btn = 1; ok(); return; }   // Back on a due reminder snoozes it
    close();
  }

  function calendarHTML(e) {
    var first = new Date(e.day.getFullYear(), e.day.getMonth(), 1), today = day0(new Date());
    var lead = first.getDay(), days = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate(), out = "";
    out += DAYS.map(function (d) { return '<span class="rem-dow">' + d.charAt(0) + "</span>"; }).join("");
    for (var k = 0; k < lead; k++) out += "<span></span>";
    for (var dn = 1; dn <= days; dn++) {
      var cd = new Date(first.getFullYear(), first.getMonth(), dn), cls = "rem-d";
      if (sameDay(cd, e.day)) cls += " sel";
      if (sameDay(cd, today)) cls += " today";
      if (cd < today) cls += " past";
      out += '<span class="' + cls + '">' + dn + "</span>";
    }
    return '<div class="rem-cal">' + out + "</div>";
  }

  function paint() {
    renderChips();
    var box = panel();
    if (!st || !box) return;
    var h = "", old = typingBox(), was = st.typing && old ? old.value : null;
    if (st.typing && was != null) st.typing.now = was;   // a repaint while typing keeps what is in the box
    var typeBox = st.typing ? '<div class="rem-type focus"><label class="rem-type-label" for="rem-input">Type your reminder, like “Call Mom tomorrow at 6 pm”</label>' +
      '<input id="rem-input" type="text" maxlength="200" autocomplete="off" autocapitalize="sentences" enterkeyhint="done"></div>' : "";
    if (st.view === "list") {
      var up = upcoming();
      h += '<h2 class="rem-h">Reminders</h2>';
      if (st.canListen) {
        h += '<div class="rem-row rem-new' + (st.i === 0 && st.act < 0 && !st.typing ? " focus" : "") + '"><span class="rem-mic">' + MIC + '</span><span><b>New reminder</b><i>' +
          (st.listening ? "Listening… speak into your remote" : "Press OK, then hold the mic button on your remote and speak") + "</i></span></div>";
      }
      var ti = heads() - 1;
      h += '<div class="rem-row rem-new' + (st.i === ti && st.act < 0 && !st.typing ? " focus" : "") + '"><span class="rem-mic">' + KEYS + '</span><span><b>' +
        (st.canListen ? "Type a reminder" : "New reminder") + "</b><i>Press OK and type it with the TV’s keyboard or your phone</i></span></div>";
      h += typeBox;
      if (!up.length) h += '<p class="rem-empty">No reminders yet. Try “Pay the electricity bill on the 20th”.</p>';
      up.forEach(function (r, k) {
        var i = k + heads(), due = r.at <= Date.now();
        h += '<div class="rem-row' + (st.i === i && st.act < 0 ? " focus" : "") + (due ? " due" : "") + '"><span class="rem-dot"></span><span><b>' + esc(r.text) + "</b><i>" +
          esc(whenText(r)) + (r.who ? " · added by " + esc(r.who) : "") + "</i></span></div>";
        if (st.act === i) {
          h += '<div class="rem-acts">' + ["Done", "Change date", "Delete"].map(function (a, j) {
            return '<span class="rem-btn' + (st.ai === j ? " focus" : "") + '">' + a + "</span>";
          }).join("") + "</div>";
        }
      });
    } else if (st.view === "edit") {
      var e = st.edit, mo = MONTHS[e.day.getMonth()] + " " + e.day.getFullYear();
      var tt = e.allDay ? "All day" : clockText(new Date(2000, 0, 1, e.time.h, e.time.m));
      var row = function (n, inner, extra) { return '<div class="rem-erow' + (st.row === n && !st.typing ? " focus" : "") + (extra || "") + '">' + inner + "</div>"; };
      h += '<h2 class="rem-h">Check your reminder</h2>';
      var again = st.canListen ? '<span class="rem-acts rem-again">' + ["Say it again", "Type it"].map(function (a, j) {
        return '<span class="rem-btn' + (st.row === 0 && (st.wbtn || 0) === j && !st.typing ? " focus" : "") + '">' + a + "</span>";
      }).join("") + "</span>" : "<i>OK to type it again</i>";
      h += row(0, '<span class="rem-lbl">Reminder</span><span class="rem-val"><b>' + esc(e.text) + "</b>" + again + "</span>");
      h += typeBox;
      h += row(1, '<span class="rem-lbl">Month</span><span class="rem-val rem-arrows"><span class="rem-a">‹</span>' + esc(mo) + '<span class="rem-a">›</span></span>');
      h += row(2, '<span class="rem-lbl">Day</span><span class="rem-val">' + esc(DAYS[e.day.getDay()] + " " + e.day.getDate() + " " + MONTHS[e.day.getMonth()]) + "</span>" + calendarHTML(e), " rem-dayrow");
      h += row(3, '<span class="rem-lbl">Time</span><span class="rem-val rem-arrows"><span class="rem-a">‹</span>' + esc(tt) + '<span class="rem-a">›</span><i>OK: all day or a time</i></span>');
      h += '<div class="rem-acts rem-save">' + ["Save", "Cancel"].map(function (a, j) {
        return '<span class="rem-btn' + (st.row === 4 && st.btn === j ? " focus" : "") + (j === 0 ? " primary" : "") + '">' + a + "</span>";
      }).join("") + "</div>";
      if (e.said && e.said.toLowerCase() !== e.text.toLowerCase()) h += '<p class="rem-heard">Heard: “' + esc(e.said) + "”</p>";
    } else if (st.view === "due") {
      var d = list.filter(function (x) { return x.id === st.due; })[0];
      h += '<div class="rem-bell">' + BELL + '</div><h2 class="rem-h">' + esc(d ? d.text : "Reminder") + "</h2>";
      h += '<p class="rem-when">' + esc(d ? whenText(d) + (d.who ? " · from " + d.who : "") : "") + "</p>";
      h += '<div class="rem-acts rem-save">' + ["Done", "Snooze " + SNOOZE_MIN + " min"].map(function (a, j) {
        return '<span class="rem-btn' + (st.btn === j ? " focus" : "") + (j === 0 ? " primary" : "") + '">' + esc(a) + "</span>";
      }).join("") + "</div>";
    }
    if (msg) h += '<p class="rem-msg">' + esc(msg) + "</p>";
    h += '<p class="rem-hint">' + (st.typing ? "Type, then OK. Back to cancel" : st.view === "edit" ? "Up and down to move, left and right to change, Back to cancel" : st.view === "due" ? "Back snoozes it" : "OK on a reminder: done, change the date or delete. Back to close") + "</p>";
    box.className = "rem-panel on rem-" + st.view;
    box.innerHTML = h;
    var inp = typingBox();
    if (inp && st.typing) {
      inp.value = st.typing.now != null ? st.typing.now : st.typing.value || "";
      try { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); } catch (e) {}
    }
  }

  // ---------------- due ones ----------------
  // Called with the clock (every 15 s). A due reminder pops up only while the home is on screen and
  // nothing else is open; otherwise it waits, glowing in the list, until the home is back.
  function tick() {
    if (!ctx) return;
    load();
    renderChips();
    if (st || !ctx.canAlert()) return;
    var now = Date.now(), due = upcoming().filter(function (r) { return r.at <= now && !r.alerted; })[0];
    if (!due) return;
    due.alerted = true;
    save();
    st = { view: "due", due: due.id, btn: 0 };
    ctx.takeKeys();
    panel().classList.add("on");
    paint();
  }

  var MIC = '<svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21M8.5 21h7"/></svg>';
  var KEYS = '<svg viewBox="0 0 24 24"><rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6 9.5h.01M9.5 9.5h.01M13 9.5h.01M16.5 9.5h.01M6.5 14.5h11"/></svg>';
  var BELL = '<svg viewBox="0 0 24 24"><path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/></svg>';

  window.Reminders = {
    init: function (c) { ctx = c; load(); renderChips(); },
    open: open, close: close, paint: paint, move: move, ok: ok, back: back, tick: tick,
    heard: heard, isOpen: function () { return !!st; },
    typingKey: typingKey, typeIn: typeIn, isTyping: function () { return !!(st && st.typing); },
    parse: parse   // for tests
  };
})();
