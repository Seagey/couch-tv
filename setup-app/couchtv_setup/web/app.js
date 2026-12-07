// Couch TV Setup page. Everything that comes from the network or the TV is put on the page with
// textContent, never as HTML.
(function () {
  "use strict";
  var KEY = document.querySelector('meta[name="setup-key"]').content;
  var OS = document.querySelector('meta[name="setup-os"]').content;
  var $ = function (id) { return document.getElementById(id); };
  var NS = "http://www.w3.org/2000/svg";
  var state = { mode: "setup", ip: null, kind: null, facts: null, route: null, weather: null, remote: false,
                look: null, tried: 0, devStep: "dev-classic",
                accountMode: "off", studio: null, features: [], session: [], linked: null, design: null, tvName: "" };

  // Hooks that other pieces plug into. A hook is shown only when the server lists its feature in /api/info
  // ("features"), so a Setup without it simply hides it.
  //   link-tv: the finish screen's "Link it to your account" (HOOKS.linkNow runs it)
  //   tidy:    the finish screen's "Tidy up your TV" (fires the "setup:tidy" event on window)
  var HOOKS = {
    linkNow: function (onProgress) {
      return job("/api/link-tv", {}, onProgress).then(function (r) { return (r && r.account) || {}; });
    }
  };
  function hasFeature(name) { return state.features.indexOf(name) >= 0; }

  // An error from this app's own server: plain words, a code, and the technical part as detail.
  function problem(j) {
    var e = new Error(j.error || "That step did not work. Try it again.");
    e.code = j.code; e.detail = j.detail; e.fix = j.fix;
    return e;
  }

  // The page could not reach Couch TV Setup on this computer at all (the app was closed).
  var LOST = "This page lost touch with Couch TV Setup on this computer. Open the app again, then start over.";

  function api(path, body) {
    return fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Setup-Key": KEY },
      body: JSON.stringify(body || {})
    }).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok) throw problem(j);
        return j;
      }, function (x) { var e = new Error(LOST); e.code = "lost_app"; e.detail = String(x); throw e; });
    }, function (x) { var e = new Error(LOST); e.code = "lost_app"; e.detail = String(x); throw e; });
  }

  // A slow step runs as a job; this asks how it is going until it is done.
  function job(path, body, onProgress) {
    return api(path, body).then(function () {
      return new Promise(function (resolve, reject) {
        (function tick() {
          api("/api/job").then(function (j) {
            if (onProgress) onProgress(j.progress || 0, j.message || "", j);
            if (j.running) return setTimeout(tick, 700);
            if (j.error) return reject(problem(j));
            resolve(j.result);
          }, reject);
        })();
      });
    });
  }

  // ---- screens, the top bar and Back ----

  // The screens in the order the person walked them. Back goes to the one before, skipping screens that
  // only make sense while something is running (the Allow wait, the progress screen, the blocked screen).
  var nav = [], current = null, flow = 0;
  var TRANSIENT = { allow: 1, work: 1, blocked: 1, closed: 1, poweron: 1 };
  var STAGE = { poweron: 2, whatdone: 2, "ask-ai": 2, done: 2, extras: 2, "helper-on": 2, connect: 2, "connect-done": 2 };   // tidy counts as part of Set up your TV
  var NO_STEPS = { closed: 1, undo: 1, undone: 1, done: 1 };
  var workKind = "setup";

  function show(step, opts) {
    document.querySelectorAll("section").forEach(function (s) { s.hidden = s.dataset.step !== step; });
    $("error").hidden = true;
    $("opened").hidden = true;
    current = step;
    if (!(opts && opts.back)) {
      // coming back to a screen already walked cuts the way back to it (a screen that is only shown while something
      // runs is never cut to: it is skipped by Back anyway)
      var at = TRANSIENT[step] ? -1 : nav.lastIndexOf(step);
      if (at >= 0) nav.length = at + 1; else nav.push(step);
    }
    chrome(step);
    if (step === "done") refreshHome();
    if (step === "done" || step === "find") wakeLost();
    if (step === "poweron" && state.powerOpen !== true) { state.powerOpen = true; openPower(); }
    window.scrollTo(0, 0);
    var h = document.querySelector('section[data-step="' + step + '"] h1');
    if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); }
  }

  // A TV that turned this computer's key down: one plain line (the helper cannot ask again without the person)
  function wakeLost() {
    api("/api/helper/state").then(function (h) {
      var names = (h && h.wake_lost) || [];
      var off = (h && h.watch_off) || [];
      var line = names.length ? (names.length === 1 ? names[0] + ": " : names.join(", ") + ": ") +
        "Press Find the TV, then allow this computer on the TV." : "";
      if (off.length) line += (line ? " " : "") + (off.length === 1 ? off[0] + ": " : off.join(", ") + ": ") +
        "The TV keeps switching Couch TV's Home button watch off. Open Couch TV on the TV once, or press Fix it for me on the TV.";
      document.querySelectorAll(".wake-lost").forEach(function (p) { p.textContent = line; p.hidden = !line; });
    }, function () {});
  }

  function chrome(step) {
    var locked = step === "work";
    var back = $("back");
    back.disabled = locked || step === "welcome" || step === "closed";
    back.hidden = step === "done";   // the home is where Back leads to, so it has none there
    if ($("studio-top")) $("studio-top").hidden = step === "done" || !state.studio;
    if ($("acct-menu")) { $("acct-menu").hidden = true; $("acct-top").setAttribute("aria-expanded", "false"); }
    // Setup has stopped: nothing left to sign out of or close (0.13.15 gate polish)
    if ($("close-top")) $("close-top").hidden = step === "closed";
    if (step === "closed" && $("acct-top")) { $("acct-top").hidden = true; }
    back.classList.toggle("locked", locked);
    $("back-note").hidden = !locked;
    if (locked) text("back-note", workKind === "setup" ? "Back is off while Couch TV installs." : "Back is off while this runs.");
    var bar = $("steps");
    bar.hidden = state.accountMode === "off" || state.mode === "undo" || !!NO_STEPS[step];
    var stage = STAGE[step] || 1;
    for (var i = 0; i < 3; i++) {
      var s = $("st-" + i), n = s.querySelector(".n");
      var done = i < stage && (i > 0 || !!state.account);
      s.className = "s" + (done ? " done" : "") + (i === stage ? " on1" : "");
      n.textContent = "";
      if (done) n.appendChild(icon("check")); else n.textContent = String(i + 1);
    }
  }

  function goBack() {
    if ($("back").disabled) return;
    clearCompatibility();
    var cur = nav.pop();
    while (nav.length && TRANSIENT[nav[nav.length - 1]]) nav.pop();
    var prev = nav[nav.length - 1];
    if (!prev) { nav.push(cur); return; }
    flow += 1;                      // an answer still on its way for the screen we leave is ignored
    clearInterval(countdown);
    if (cur === "find") { clearTimeout(poll); poll = null; }
    if (cur === "link") clearInterval(lkTimer);
    show(prev, { back: true });
    if (prev === "link") paintLink();
    if (prev === "find") lookAgain();
  }
  $("back").addEventListener("click", goBack);
  $("plan-back").addEventListener("click", goBack);

  function icon(id, cls) {
    var s = document.createElementNS(NS, "svg");
    s.setAttribute("aria-hidden", "true");
    if (cls) s.setAttribute("class", cls);
    var u = document.createElementNS(NS, "use");
    u.setAttribute("href", "#" + id);
    s.appendChild(u);
    return s;
  }

  // Plain words on the page; the technical part only behind Details. This computer blocking the app
  // from the home network gets its own screen with Look again.
  function fail(e) {
    if (e && e.code === "local_network_blocked") {
      text("blocked-text", e.message);
      show("blocked");
      return;
    }
    text("error-text", (e && e.message) || "That step did not work. Try it again.");
    text("error-detail", (e && e.detail) || "");
    $("error-more").hidden = !(e && e.detail);
    // the TV went to sleep or moved address: one press looks for it again, by its name
    $("error-find").hidden = !(e && { lost: 1, no_tv: 1, timeout: 1 }[e.code]);
    $("error").hidden = false;
  }
  $("error-find").addEventListener("click", function () { $("error").hidden = true; scan(); });

  function text(id, t) { $(id).textContent = t; }

  document.querySelectorAll("[data-os]").forEach(function (el) { el.hidden = el.dataset.os !== OS; });
  document.querySelectorAll("[data-go]").forEach(function (b) {
    b.addEventListener("click", function () { if (b.dataset.go === "find") return scan(); show(b.dataset.go); });
  });
  setInterval(function () { api("/api/ping").catch(function () {}); }, 20000);

  // Enter in a box does what its button does
  function enter(id, btn) {
    $(id).addEventListener("keydown", function (ev) { if (ev.key === "Enter") { ev.preventDefault(); $(btn).click(); } });
  }

  // ---- opening a website page: always say so, with Open again and Copy link (mockup 10) ----
  var openedUrl = "";
  function openSite(url, already) {
    if (!url) return;
    openedUrl = url;
    if (!already) { try { window.open(url, "_blank", "noopener"); } catch (e) {} }
    text("opened-url", url);
    $("opened").hidden = false;
    $("opened-h").focus({ preventScroll: true });
  }
  $("opened-again").addEventListener("click", function () { try { window.open(openedUrl, "_blank", "noopener"); } catch (e) {} });
  $("opened-copy").addEventListener("click", function () {
    var done = function () { text("opened-copy", "Copied"); setTimeout(function () { text("opened-copy", "Copy link"); }, 1500); };
    try { navigator.clipboard.writeText(openedUrl).then(done, function () {}); } catch (e) {}
  });
  $("opened-close").addEventListener("click", function () { $("opened").hidden = true; });
  // a link to a page on the website: open it the same way (the address still works as a plain link too)
  ["studio-cta", "closed-editor", "cd-editor", "studio-top"].forEach(function (id) {
    var a = $(id);
    if (a) a.addEventListener("click", function (ev) { if (a.href && a.getAttribute("href") !== "#") { ev.preventDefault(); openSite(a.href); } });
  });
  // (i) next to a short line shows the detail
  document.querySelectorAll("[data-info]").forEach(function (b) {
    b.addEventListener("click", function () { var t = $(b.dataset.info); t.hidden = !t.hidden; b.setAttribute("aria-expanded", String(!t.hidden)); });
  });
  var HELP_URL = "https://couchtv.joshuaseage.com/help/";
  function editorUrl() { return state.studio ? state.studio + "/design/" : ""; }

  // ---- the Setup home: the TV card says if Couch TV is up to date; Update shows only when a newer or required version exists ----
  var homeAt = 0;
  function paintHome(h) {
    var upd = $("update-go");
    upd.hidden = !(h && h.update);
    upd.disabled = false; upd.textContent = "Update";
    text("tv-status", (h && h.line) || "");
    $("tv-status").className = h && h.update ? "warnline" : "okline";
    if (h && h.name && !state.finishName) text("tv-name", h.name);
  }
  function refreshHome() {
    if (!state.facts) { paintHome(null); return; }
    var mine = ++homeAt;
    job("/api/home").then(function (h) { if (mine === homeAt) paintHome(h); }, function () {});
  }
  $("update-go").addEventListener("click", function () {
    var b = $("update-go");
    b.disabled = true; b.textContent = "Updating...";
    job("/api/update", {}, function (f, m) { if (m) text("tv-status", m + "..."); }).then(function () { refreshHome(); }, function (e) { b.disabled = false; b.textContent = "Update"; fail(e); });
  });
  $("help-go").addEventListener("click", function () { openSite(HELP_URL); });
  $("undo-home").addEventListener("click", function () { $("more-menu").open = false; state.mode = "undo"; undoStart(); });

  // Take Couch TV off a TV: the TVs this computer already set up first (no network scan), then the scan if the person asks.
  function undoStart() {
    api("/api/known-tvs").then(function (r) {
      var tvs = (r && r.tvs) || [];
      if (!tvs.length) return scan();
      clearTimeout(poll); poll = null;
      show("find");
      text("find-status", "TVs this computer has set up. Choose one, or look on your Wi-Fi.");
      var box = $("found"); box.textContent = "";
      openRow = null; rows = {};
      $("find-help").hidden = true; $("find-watch").hidden = true; $("guide").hidden = true;
      tvs.forEach(function (t) {
        var card = document.createElement("div"); card.className = "card tvc";
        var h = document.createElement("h3"); h.textContent = t.name; card.appendChild(h);
        var small = document.createElement("p"); small.className = "small note"; small.textContent = "Address " + t.ip; card.appendChild(small);
        var b = document.createElement("button"); b.type = "button"; b.className = "btn go"; b.textContent = "Choose this TV";
        b.addEventListener("click", function () { pick(t.ip, null); });
        card.appendChild(b);
        box.appendChild(card);
      });
    }, scan);
  }
  $("connect-all-go").addEventListener("click", function () { if (window.CouchConnect) window.CouchConnect.open("done"); });
  // a press on an item in More closes the menu
  $("more-menu").addEventListener("click", function (ev) { if (ev.target.closest && ev.target.closest(".tool")) $("more-menu").open = false; });
  // ---- the helper turns itself on once a TV is linked or Connect everything is pressed (never before) ----
  var HELPER_ON = "Couch TV helper is on, so your TV gets your designs straight away.";
  function helperLine(t) { document.querySelectorAll(".helperline").forEach(function (p) { p.querySelector(".hl-text").textContent = t; p.hidden = !t; }); }
  function helperToggle(on) { text("helper-toggle-text", on ? "Turn off the helper" : "Turn on the helper"); state.helperOn = !!on; }
  function autoHelper() {
    return api("/api/helper/auto").then(function (r) {
      if (r && r.on) { helperLine(r.move_first ? "Couch TV helper is on for now. " + r.move_first : HELPER_ON); helperToggle(true); }
      else if (r && r.declined) helperToggle(false);
    }, function () {});
  }
  $("helper-toggle").addEventListener("click", function () {
    var turnOff = state.helperOn !== false;
    api(turnOff ? "/api/helper/off" : "/api/helper/on", turnOff ? {} : { autostart: true }).then(function (h) {
      helperToggle(h.mode === "helper");
      helperLine(h.mode === "helper" ? HELPER_ON : "");
    }, fail);
  });
  window.CouchApp = { autoHelper: autoHelper, openSite: openSite, editorUrl: editorUrl, home: function () { show("done"); }, setClose: null };

  // ---- find ----

  // The list finds TVs by itself and keeps looking while it is on screen, so a TV turns Ready on its own
  // once its switch is on (the person never comes back to press Next).
  var poll = null, openRow = null, rows = {}, detailsOpen = {};
  var PILL = { ready: ["Ready", "ok"], code: ["Type the code", "warn"], pair: ["One step on the TV", "warn"],
               "switch": ["One step on the TV", "warn"], other: ["Needs the Helper", "dim"] };

  function onFind() { return !document.querySelector('[data-step="find"]').hidden; }

  function scan() {
    show("find");
    text("find-status", "Looking on your Wi-Fi…");
    $("found").textContent = "";
    $("find-help").hidden = true;
    $("find-watch").hidden = true;
    $("guide").hidden = true;
    openRow = null; rows = {};
    lookAgain();
  }

  // The next look: after ms, while the list is still on screen. An error or a busy answer never ends the
  // looking for good (only the app being closed, or the blocked screen, does).
  function lookSoon(ms) {
    clearTimeout(poll);
    poll = setTimeout(function () { if (onFind()) lookAgain(); }, ms);
  }

  function lookAgain() {
    clearTimeout(poll);
    var early = false;
    job("/api/scan", null, function (pr, msg, j) {
      // the TVs' own announcements arrive before the knocking is done: show them once, at once
      if (early || !j || !j.partial || !(j.partial.tvs || []).length) return;
      if (!onFind() || state.mode !== "setup" && state.mode !== "undo") return;
      early = true;
      drawRows(j.partial.tvs);
    }).then(function (r) {
      if (!onFind() || state.mode !== "setup" && state.mode !== "undo") return;
      $("error").hidden = true;
      drawRows(r.tvs || [], r.asleep || []);
      lookSoon(6000);
    }, function (e) {
      if (!onFind()) return;
      if (e && e.code === "busy") return lookSoon(1500);   // another step is finishing: look again soon, say nothing
      fail(e);
      $("find-help").hidden = false;
      if (e && e.code === "lost_app") return;              // the app was closed: nothing to look again with
      lookSoon(10000);
    });
  }

  function stopLooking(then) {
    clearTimeout(poll); poll = null;
    // a scan may still be running: wait for it, so the next step is not told "still busy"
    (function wait() {
      api("/api/job").then(function (j) { if (j.running) return setTimeout(wait, 400); then(); }, then);
    })();
  }

  var HELPER_NAMES = { samsung: "Samsung", lg: "LG", roku: "Roku", vidaa: "VIDAA", panasonic: "Panasonic", philips: "Philips", vizio: "VIZIO", tivo: "TiVo OS" };
  // What the helper really does for each kind of TV, and the one thing that kind needs from the person once.
  var OFF_APP = "Couch TV stays on the TV. Open it from the app row. The phone remote comes back when this computer is on.";
  var OFF_BROWSER = "With this computer off, Couch TV does not open by itself. Open it from the TV's own browser. The phone remote comes back when this computer is on.";
  var COMMON = ["Runs the phone remote and \"put on Bluey\"", "Brings weather, people and Keep watching"];
  var HELPER_LINES = {
    samsung: { off: OFF_APP, lead: "It opens Couch TV and runs your phone remote.", list: ["Opens Couch TV when the TV comes on"].concat(COMMON) },
    lg: { off: OFF_APP, lead: "It opens Couch TV and runs your phone remote.", list: ["Opens Couch TV when the TV comes on"].concat(COMMON) },
    roku: { off: OFF_APP, lead: "It opens Couch TV and runs your phone remote.", list: ["Opens Couch TV when the TV comes on"].concat(COMMON) },
    vidaa: { off: OFF_BROWSER, lead: "It opens Couch TV in the TV's own browser and runs your phone remote.",
             list: ["Opens Couch TV in the TV's browser when the TV comes on. Nothing is installed on the TV"].concat(COMMON),
             once: "A newer VIDAA TV needs a certificate from your own VIDAA app, saved once. The PIN box below is for pairing." },
    panasonic: { off: OFF_BROWSER, lead: "It opens Couch TV in the TV's own browser and runs your phone remote.",
                 list: ["Opens Couch TV in the TV's browser when the TV comes on. Nothing is installed on the TV"].concat(COMMON) },
    tivo: { off: OFF_BROWSER, lead: "It opens Couch TV in the TV's own browser and runs your phone remote.",
            list: ["Opens Couch TV in the TV's browser from a Speed Dial tile. Nothing is installed on the TV"].concat(COMMON),
            once: "Add the Speed Dial tile once on the TV (docs/TIVO.md on GitHub)." },
    philips: { off: "With this computer off the phone remote stops. The phone remote comes back when this computer is on.", lead: "It runs your phone remote.",
               list: ["Runs the phone remote and \"put on Bluey\"", "Couch TV's own home needs a Titan app on a Titan OS TV, so it does not open by itself there. An older Philips (Saphi) opens it in the TV's browser"],
               once: "Save the TV's key once, then type the PIN the TV shows (docs/PHILIPS-TITAN.md on GitHub)." },
    vizio: { off: "With this computer off the phone remote stops. It comes back when this computer is on.", lead: "It runs your phone remote.",
             list: ["Runs the phone remote: power, volume, inputs and opening apps", "The phone remote works. Couch TV's own home on a VIZIO is run by hand from the guide on GitHub (docs/VIZIO.md)"],
             once: "The TV shows a PIN once. Type it here." }
  };
  function paintHelperTv(kind) {
    var d = HELPER_LINES[kind] || HELPER_LINES.samsung, ul = $("helper-tv-list");
    text("helper-tv-lead", d.lead);
    ul.textContent = "";
    d.list.forEach(function (l) { var li = document.createElement("li"); li.textContent = l; ul.appendChild(li); });
    text("helper-tv-once", d.once || ""); $("helper-tv-once").hidden = !d.once;
    text("helper-tv-off", d.off || OFF_APP);
  }
  var PIN_KINDS = { vidaa: 1, panasonic: 1, philips: 1, vizio: 1 };   // these TVs show a PIN to type back
  function helperKind(t) {
    return t.helper_kind || ({ Tizen: "samsung", webOS: "lg", "Roku OS": "roku", VIDAA: "vidaa" })[t.other] || null;
  }

  function pillEl(label, cls) {
    var pill = document.createElement("span");
    pill.className = "pill " + cls;
    if (cls === "ok") { var tk = document.createElement("span"); tk.className = "tick-icon sm"; tk.appendChild(icon("check")); pill.appendChild(tk); }
    else if (cls === "warn") { var d = document.createElement("span"); d.className = "dot"; pill.appendChild(d); }
    pill.appendChild(document.createTextNode(label));
    return pill;
  }

  // A TV set up from this computer before that the scan cannot see: by its own name, what to do, and a retry.
  // The scan finds it by name when it wakes, even on a new address, and this card goes by itself.
  function drawAsleep(list, found) {
    var box = $("found");
    list.forEach(function (a) {
      var card = document.createElement("div");
      card.className = "card tvc asleep";
      var mini = document.createElement("div"); mini.className = "tvmini";
      var tv = document.createElement("div"); tv.className = "tv stand";
      var scr = document.createElement("div"); scr.className = "scr off";
      tv.appendChild(scr); mini.appendChild(tv); card.appendChild(mini);
      var h = document.createElement("h3"); h.textContent = a.label; card.appendChild(h);
      var st = document.createElement("div"); st.className = "state"; st.appendChild(pillEl("Asleep or off", "warn")); card.appendChild(st);
      var ol = document.createElement("ol"); ol.className = "small note howto";
      ["Turn it on with the TV remote.", "Wait until you see its home screen.", "Check it is on the same Wi-Fi as this computer."]
        .forEach(function (s) { var li = document.createElement("li"); li.textContent = s; ol.appendChild(li); });
      card.appendChild(ol);
      var b = document.createElement("button"); b.type = "button"; b.className = "btn ghost";
      b.textContent = "Look again";
      b.addEventListener("click", function () { b.disabled = true; b.textContent = "Looking…"; lookAgain(); });
      card.appendChild(b);
      box.appendChild(card);
    });
    if (list.length && !found) {
      $("find-help").hidden = true;
      text("find-status", list.length === 1 ? list[0].label + " is not on the Wi-Fi right now." : "Your TVs are not on the Wi-Fi right now.");
      $("find-watch").hidden = false;
    }
  }

  function drawRows(tvs, asleep) {
    var box = $("found");
    var before = rows; rows = {};
    box.textContent = "";
    var usable = tvs.filter(function (t) { return t.android || t.status === "other"; });
    text("find-status", usable.length === 0 ? "No TV found." : usable.length === 1 ? "This one is on your Wi-Fi right now." : "These are on your Wi-Fi right now.");
    $("find-help").hidden = usable.length > 0;
    $("find-watch").hidden = !usable.length;
    usable.forEach(function (t) {
      rows[t.ip] = t;
      var card = document.createElement("div");
      card.className = "card tvc" + (openRow === t.ip ? " open" : "");
      // the TV, drawn small, with its own name on the screen
      var mini = document.createElement("div"); mini.className = "tvmini";
      var tv = document.createElement("div"); tv.className = "tv stand";
      var scr = document.createElement("div"); scr.className = "scr";
      var nm = document.createElement("span"); nm.textContent = t.label;
      scr.appendChild(nm); tv.appendChild(scr); mini.appendChild(tv); card.appendChild(mini);
      var h = document.createElement("h3"); h.textContent = t.label; card.appendChild(h);
      var kind = helperKind(t);
      var p = t.stale ? ["Looking for it again", "warn"] : t.status === "other" && kind ? ["Needs the Helper", "dim"] : (PILL[t.status] || PILL["switch"]);
      var state_ = document.createElement("div"); state_.className = "state"; state_.appendChild(pillEl(p[0], p[1])); card.appendChild(state_);
      // every card has the same rows (picture, name, state, note, button, details) so buttons line up across a row
      var note = document.createElement("p"); note.className = "small note";
      card.appendChild(note);
      if (t.status === "other") {
        note.textContent = kind ? "" : "Couch TV goes on this TV with a Google TV box plugged in, or through the guide on GitHub.";
        if (kind) {
          var hb = document.createElement("button"); hb.type = "button"; hb.className = "btn ghost";
          hb.textContent = "Set up the helper";
          hb.addEventListener("click", function () { state.helperTv = { ip: t.ip, kind: kind, name: t.label }; text("helper-tv-title", "Your " + HELPER_NAMES[kind] + " TV needs the helper."); paintHelperTv(kind); show("helper-tv"); });
          card.appendChild(hb);
        } else {
          var ga = document.createElement("a"); ga.className = "btn ghost"; ga.target = "_blank"; ga.rel = "noopener";
          ga.href = "https://github.com/Seagey/couch-tv#will-it-work-on-my-tv"; ga.textContent = "Open the guide";
          card.appendChild(ga);
        }
      } else {
        var go = document.createElement("button"); go.type = "button";
        var undo = state.mode === "undo";
        // a TV a scan missed, or one whose debugging did not answer the check, is never offered as ready
        var sure = !t.stale && !t.adb_unconfirmed;
        var runs = sure && (t.status === "ready" || t.status === "code");
        go.className = "btn " + (runs ? "go" : "ghost");
        go.textContent = t.stale ? "Looking for it again…" : undo ? (runs && t.status === "ready" ? "Choose this TV" : runs ? "Type the code" : "Show me how") :
          runs && t.status === "ready" ? "Set up this TV" : runs ? "Type the code" : "Show me how";
        if (t.stale) go.disabled = true;
        go.addEventListener("click", function () { rowAction(t.ip); });
        card.appendChild(go);
      }
      // Details: what the TV said it is, and where it is
      var det = document.createElement("button"); det.type = "button"; det.className = "det";
      det.setAttribute("aria-expanded", detailsOpen[t.ip] ? "true" : "false");
      det.appendChild(icon("chev")); det.firstChild.setAttribute("viewBox", "0 0 12 12");
      det.appendChild(document.createTextNode("Details"));
      var more = document.createElement("div"); more.className = "detail"; more.hidden = !detailsOpen[t.ip];
      if (t.model) { more.appendChild(document.createTextNode("Reported as ")); var mb = document.createElement("b"); mb.textContent = t.model; more.appendChild(mb); more.appendChild(document.createElement("br")); }
      more.appendChild(document.createTextNode("Address " + t.ip));
      det.addEventListener("click", function () {
        detailsOpen[t.ip] = !detailsOpen[t.ip];
        det.setAttribute("aria-expanded", detailsOpen[t.ip] ? "true" : "false");
        more.hidden = !detailsOpen[t.ip];
      });
      var wrap = document.createElement("div"); wrap.className = "detwrap";
      wrap.appendChild(det); wrap.appendChild(more);
      card.appendChild(wrap);
      box.appendChild(card);
    });
    drawAsleep(asleep || [], usable.length);
    // the TV whose steps are open just became ready, or its pairing screen just opened
    if (openRow && rows[openRow] && before[openRow] && rows[openRow].status !== before[openRow].status) openGuide(rows[openRow]);
  }

  function rowAction(ip) {
    var t = rows[ip];
    if (!t || t.stale) return;
    if ((t.status === "ready" || t.status === "code") && !t.adb_unconfirmed) return setUpRow(t);
    openGuide(t);
  }

  function setUpRow(t) {
    state.ip = t.ip; state.look = t; state.tried = 0;
    state.kind = (t.known && t.known.kind) || state.kind || "google";
    if (state.mode === "undo" && !t.adb_5555 && !t.wireless_debugging) return pick(t.ip, t);
    stopLooking(function () {
      if (t.adb_5555) return allow();
      if (t.status === "code") {
        startPair();
        if (t.pairing_port) { $("pair-port").value = t.pairing_port; text("pair-status", "Found the pairing screen. Type the 6 numbers and press Pair."); }
        return;
      }
      // Wireless debugging, paired with this computer before: straight in, no code
      text("find-status", "Connecting to " + t.label + "…");
      var ok = guard();
      job("/api/connect-tls", { ip: t.ip, port: t.wireless_debugging }).then(function (r) { if (ok()) connected(r); }, function (e) {
        if (!ok()) return;
        fail(e); show("find"); lookAgain();
      });
    });
  }

  // An answer that arrives after the person pressed Back or started something else is ignored.
  function guard() { var s = ++flow; return function () { return s === flow; }; }

  // The few steps on the TV for this TV's Android version, as little TV screens.
  function openGuide(t, extra) {
    openRow = t.ip;
    document.querySelectorAll(".tvc").forEach(function (r) { r.classList.remove("open"); });
    var body = { row: t };
    if (extra) Object.keys(extra).forEach(function (k) { body[k] = extra[k]; });
    api("/api/guide", body).then(function (g) {
      state.guide = { ip: t.ip, route: g.route, extra: extra || {} };
      text("guide-title", t.label + ": " + (g.route === "ready" ? "ready to set up" : "the steps on the TV"));
      var box = $("guide-steps"); box.textContent = "";
      g.steps.forEach(function (s, i) {
        var shot = document.createElement("div"); shot.className = "shot";
        var scr = document.createElement("div"); scr.className = "screen";
        var path = document.createElement("div"); path.className = "path"; path.textContent = s.path.join("  ›  ");
        scr.appendChild(path);
        var lit = document.createElement("div"); lit.className = "item lit"; lit.textContent = s.pick;
        var other = document.createElement("div"); other.className = "item"; other.textContent = "…";
        scr.appendChild(other); scr.appendChild(lit);
        var words = document.createElement("div");
        var h = document.createElement("h3"); h.textContent = (i + 1) + ". " + s.title;
        var ol = document.createElement("ul");
        s.lines.forEach(function (l) { var li = document.createElement("li"); li.textContent = l; ol.appendChild(li); });
        words.appendChild(h); words.appendChild(ol);
        shot.appendChild(scr); shot.appendChild(words);
        box.appendChild(shot);
      });
      $("guide-which").hidden = g.route !== "choose";
      $("guide-fire").hidden = g.route === "fire" || g.route === "ready";
      var next = $("guide-next");
      next.hidden = g.route === "choose";
      next.textContent = g.route === "pair" ? "I see the code" : g.route === "ready" ? "Set up" : "Done, connect";
      var first = !$("guide").hidden;
      $("guide").hidden = false;
      if (!first) $("guide").scrollIntoView({ block: "nearest" });
    }, fail);
  }

  document.querySelectorAll("[data-which]").forEach(function (b) {
    b.addEventListener("click", function () {
      var t = rows[openRow] || state.look; if (t) openGuide(t, { wireless: b.dataset.which === "wireless" });
    });
  });
  $("guide-fire").addEventListener("click", function () {
    var t = rows[openRow]; if (t) { state.kind = "fire"; openGuide(t, { kind: "fire" }); }
  });
  $("guide-next").addEventListener("click", function () {
    var t = rows[openRow]; if (!t) return;
    var g = state.guide || {};
    state.ip = t.ip; state.look = t; state.tried = 0;
    if (g.route === "ready") return setUpRow(t);
    if (g.route === "pair") {
      return stopLooking(function () {
        startPair();
        if (t.pairing_port) $("pair-port").value = t.pairing_port;
      });
    }
    state.kind = g.route === "fire" ? "fire" : (t.known && t.known.kind) || "google";
    stopLooking(allow);
  });

  // What kind of TV it most likely is, from what we already know: a TV this app connected to before, then
  // what it announces. Google TV and Android TV announce themselves; a Fire TV only has ADB on 5555.
  function guessKind(seen, r) {
    var known = (seen && seen.known) || r.known;
    if (known && known.kind) return known.kind;
    var named = (seen && (seen.name || seen.wireless_debugging)) || r.android_remote;
    if (named) return "google";
    if (r.kind === "silent") return "fire";      // nothing answers at all: a Fire TV before ADB debugging is on
    return null;                                 // ADB alone does not tell a Fire TV from a Google TV: ask, never claim
  }

  function pick(ip, seen) {
    state.ip = ip;
    api("/api/look", { ip: ip }).then(function (r) {
      state.look = r;
      if (r.kind === "samsung" || r.kind === "lg" || r.kind === "roku") {
        var names = { samsung: "Samsung", lg: "LG", roku: "Roku" };
        text("stop-title", "A " + names[r.kind] + " uses the Couch TV Helper");
        text("stop-text", "Couch TV goes on a " + names[r.kind] + " through a computer at home that stays on. The helper, a small part of this app, " +
          "opens Couch TV each time the TV is switched on. Go back to the list of TVs, pick it, and press Set up the helper.");
        text("stop-more", "Or plug a Google TV box (for example the Google TV Streamer) into the TV's HDMI: this app can set that up, and it gets everything.");
        return show("stop");
      }
      var guess = guessKind(seen, r);
      if (state.mode === "undo") return undoShortcut(ip, seen, r, guess);
      return askKind(r, guess);
    }, fail);
  }

  // Undo on a TV this computer is already allowed on: no need to ask what it is again.
  function undoShortcut(ip, seen, r, guess) {
    api("/api/info").then(function (i) {
      if (i.connected && i.ip === ip && i.facts) return connected({ facts: i.facts, route: i.route });
      if (r.adb_5555) { state.kind = guess || "google"; return allow(); }
      askKind(r, guess);
    }, function () { askKind(r, guess); });
  }

  function askKind(r, guess) {
    {
      text("kind-line", guess === "fire" ? "It looks like a Fire TV." : r.kind === "android" && r.adb_5555 && !guess ?
        "It answers over ADB, so it is an Android based TV. Pick which kind." : r.kind === "android" ? "It looks like an Android based TV." :
        "It is not answering. That is normal for a Fire TV before ADB debugging is on. Pick what it is.");
      document.querySelectorAll("[data-kind]").forEach(function (b) { b.classList.toggle("guess", b.dataset.kind === guess); });
      show("kind");
      document.querySelectorAll("[data-kind]").forEach(function (b) { if (b.dataset.kind === guess) b.focus(); });
    }
  }

  $("ip-go").addEventListener("click", function () { stopLooking(function () { pick($("ip").value.trim(), null); }); });
  enter("ip", "ip-go");
  $("rescan").addEventListener("click", scan);
  $("nohere-go").addEventListener("click", function () { stopLooking(function () { show("nohere"); }); });
  $("nohere-look").addEventListener("click", scan);

  document.querySelectorAll("[data-kind]").forEach(function (b) {
    b.addEventListener("click", function () {
      state.kind = b.dataset.kind;
      state.tried = 0;
      var look = state.look || {};
      // Already answering on the network debugging port: no steps needed, straight to the Allow question.
      if (state.kind !== "fire" && look.adb_5555) {
        if (state.kind === "android") classicSteps("android");
        return allow();
      }
      if (state.kind === "google") return startGoogle();
      classicSteps(state.kind);
    });
  });

  function classicSteps(which) {
    $("howto-android").hidden = which !== "android";
    $("howto-usb").hidden = which !== "usb";
    $("howto-fire").hidden = which !== "fire";
    $("fire-note").hidden = which !== "fire";
    text("classic-title", which === "fire" ? "Switch on ADB debugging" : "Switch on USB debugging");
    show("dev-classic");
  }

  // What this TV showed before anything was switched on decides which way in it needs.
  var ROUTE_WORDS = {
    pair: "This TV has Wireless debugging, so you will type a 6 number code from the TV. First, Developer options.",
    usb: "This TV runs Android 11, so it has no Wireless debugging: you will switch on USB debugging, and the TV asks to allow this computer. No cable is needed. First, Developer options.",
    unknown: "Google TVs on Android 12 or newer have Wireless debugging. Google TVs on Android 11 only have USB debugging, and that works too, with no cable. Switch on Developer options, then pick what your TV shows."
  };

  function startGoogle() {
    var route = (state.look && state.look.route) || "unknown";
    text("route-line", ROUTE_WORDS[route] || ROUTE_WORDS.unknown);
    show("dev-google");
  }

  document.querySelectorAll("[data-dev]").forEach(function (b) {
    b.addEventListener("click", function () {
      if (b.dataset.dev === "wireless") return startPair();
      classicSteps("usb");
    });
  });

  // ---- Google TV: pairing code ----

  var portTimer = null;
  function startPair() {
    show("dev-google-pair");
    $("code").value = "";
    $("pair-port").value = "";
    text("pair-status", "");
    clearInterval(portTimer);
    portTimer = setInterval(function () {
      if ($("pair-port").value || document.querySelector('[data-step="dev-google-pair"]').hidden) return;
      api("/api/pairing-port", { ip: state.ip }).then(function (r) {
        if (r.port && !$("pair-port").value) {
          $("pair-port").value = r.port;
          text("pair-status", "Found the pairing screen. Type the 6 numbers and press Pair.");
        }
      }, function () {});
    }, 3000);
  }

  $("pair-go").addEventListener("click", function () {
    var code = $("code").value.replace(/\D/g, ""), port = $("pair-port").value.replace(/\D/g, "");
    if (code.length !== 6) return fail(new Error("The code is the 6 numbers under Wi-Fi pairing code on the TV."));
    if (!port) return fail(new Error("Type the port too: the numbers after the colon under IP address & Port."));
    text("pair-status", "Pairing…");
    var ok = guard();
    job("/api/pair", { ip: state.ip, code: code, port: Number(port) }, function (f, m) { if (m && ok()) text("pair-status", m + "…"); })
      .then(function (r) {
        if (!ok()) return;
        clearInterval(portTimer);
        if (r.need_port) return show("tls-port");
        connected(r);
      }, function (e) { if (!ok()) return; text("pair-status", ""); fail(e); });
  });
  enter("code", "pair-go"); enter("pair-port", "pair-go");

  $("tls-go").addEventListener("click", function () {
    text("tls-status", "Connecting…");
    var ok = guard();
    job("/api/connect-tls", { ip: state.ip, port: Number($("tls-port").value.replace(/\D/g, "")) })
      .then(function (r) { if (ok()) connected(r); }, function (e) { if (!ok()) return; text("tls-status", ""); fail(e); });
  });
  enter("tls-port", "tls-go");

  // ---- Android TV and Fire TV: the Allow prompt ----

  $("connect-go").addEventListener("click", function () { state.tried = 0; allow(); });
  $("allow-retry").addEventListener("click", allow);
  document.querySelectorAll(".fix-try").forEach(function (b) { b.addEventListener("click", allow); });
  $("fix-again").addEventListener("click", function () { state.tried = 0; allow(); });
  $("blocked-again").addEventListener("click", scan);

  // The fix screens and the phone route name Fire TV's menus on a Fire TV, the Android menus otherwise.
  function tvKindWords() {
    var fire = state.kind === "fire";
    document.querySelectorAll("[data-tvkind]").forEach(function (el) { el.hidden = (el.dataset.tvkind === "fire") !== fire; });
  }

  // One try: a short, honest wait with the seconds counting down. If the TV does not let this computer
  // in, the server names the next fix to show; after the last one comes the phone route, never a dead end.
  var countdown = null;
  function allow() {
    var wait = state.tried ? 30 : 45;
    var ok = guard();
    show("allow");
    $("allow-retry").hidden = true;
    var left = wait;
    var say = function () {
      text("allow-status", "Tick Always allow from this computer, then press Allow on the TV, not Cancel. Waiting " + left + " more seconds…");
    };
    say();
    clearInterval(countdown);
    countdown = setInterval(function () { if (left > 1) { left -= 1; say(); } }, 1000);
    // an earlier try that was left with Back may still be running: wait for it first
    stopLooking(function () {
      if (!ok()) return;
      job("/api/connect", { ip: state.ip, kind: state.kind, tried: state.tried, wait: wait }).then(function (r) {
        if (!ok()) return;
        clearInterval(countdown);
        connected(r);
      }, function (e) {
        if (!ok()) return;
        clearInterval(countdown);
        if (e.fix) {
          state.tried += 1;
          tvKindWords();
          return show(e.fix);
        }
        if (e.code === "local_network_blocked") return fail(e);
        text("allow-status", "");
        $("allow-retry").hidden = false;
        fail(e);
      });
    });
  }

  // ---- connected: the plan, or the undo plan ----

  function tvName() { return $("tv-room").value.trim() || state.tvName || "this TV"; }
  function syncName() { text("plan-name", tvName()); }
  $("tv-room").addEventListener("input", syncName);
  enter("tv-room", "setup-go");

  function connected(r) {
    clearCompatibility();
    state.facts = r.facts; state.route = r.route;
    var f = r.facts;
    if (!f.supported) {
      text("stop-title", "This TV is too old");
      text("stop-text", "This app needs Android 7.1 or newer, and this TV has Android " + f.android + ". A Google TV box plugged into the TV can run Couch TV.");
      text("stop-more", "On Android 6 (for example the Xiaomi Mi TV 4A), Couch TV is set up from a computer with the guide on GitHub. Nothing was changed on the TV.");
      return show("stop");
    }
    if (state.mode === "undo") return undoPlan();
    if (state.afterConnect === "watch" && window.CouchLive) { state.afterConnect = ""; return window.CouchLive.open("live-watch"); }
    state.ontvTakes = !!(f.ontv_home && f.ontv_home.takes_home);
    $("ontv-row").hidden = !state.ontvTakes;
    text("device-line", "Connected to your " + f.name + " (" + (f.fire ? "Fire OS " + (f.fire_os || "") : "Android " + f.android) + "). We will put Couch TV on it and make it the home screen.");
    $("tcl-note").hidden = !f.tcl;
    var t = rows[state.ip];
    state.tvName = (t && t.known && t.known.room) || (t && t.label) || f.name || "";
    $("tv-room").value = state.tvName;
    syncName();
    planAccount();
    refreshPlan();
    if (needsLink()) { paintLink(); show("link"); return; }
    show("plan");
  }

  function planAccount() {
    if (state.account) {
      $("plan-account").textContent = signedInWords(state.account.name || state.account.email) + ". " + (state.account.trusted
        ? "Couch TV gets your home details" + (state.account.design ? " and \"" + state.account.design + "\"" : "") + " as it goes on."
        : "Couch TV gets " + (state.account.design ? "\"" + state.account.design + "\"" : "your design") + " as it goes on. Your people, photos and town stay off until you tick Send my home details on the website.");
    }
    $("plan-account").hidden = !state.account;
  }

  // ---- link this TV to the account, no codes: the website asks "Is this your TV?" and Setup moves on ----
  // Shown after the TV is connected and before the plan, only when this Setup links accounts, nobody is signed in yet,
  // and the person has not skipped it for this TV. Skipping is allowed; it says what the TV shows until it is linked.
  var lkTimer = null;
  function needsLink() {
    return state.accountMode !== "off" && hasFeature("link-tv") && !state.account && state.linkSkipIp !== state.ip;
  }
  function paintLink() {
    clearInterval(lkTimer);
    var on = !!state.account;
    text("lk-name", tvName());
    $("lk-go").hidden = on; $("lk-go").disabled = false; $("lk-skip-row").hidden = on;
    $("lk-wait").hidden = true; $("lk-status").hidden = true; $("lk-code-row").hidden = true;
    $("lk-next").hidden = !on; $("lk-done").hidden = !on;
    if (on) text("lk-done", signedInWords(state.account.name || state.account.email) + (state.account.trusted
      ? ". Your designs, people, photos and town arrive on this TV as it is set up."
      : ". Your design arrives on this TV as it is set up. Your people, photos and town stay off until you tick Send my home details on the website."));
  }
  // Starts the website's "Is this your TV?" for this computer and waits for the Yes. done(account) when it comes;
  // failed(message) when it ran out or could not start. Nothing is typed or copied.
  function browserLink(done, failed, onCode) {
    api("/api/device/start", { silent: true, tv_name: tvName() }).then(function (d) {
      var a = $("lk-open"); a.href = d.open;
      if ($("lk-code")) { text("lk-code", d.user_code); $("lk-code-row").hidden = false; }
      if (onCode) onCode(d.user_code);
      openSite(d.open);
      clearInterval(lkTimer);
      lkTimer = setInterval(function () {
        api("/api/device/poll").then(function (r) {
          if (r.account) { clearInterval(lkTimer); signedIn(r.account); done(r.account); }
          else if (r.ask) { clearInterval(lkTimer); ask(r.ask, null); }
        }, function (e) {
          clearInterval(lkTimer);
          // 401 expired: the person pressed No on the website, or the 10 minutes ran out
          failed(e && e.code === "expired" ? "Not linked. The request was ended or ran out." : (e && e.message) || "That did not work. Try again.");
        });
      }, Math.max(2, d.interval || 3) * 1000);
    }, function (e) { failed((e && e.message) || "That did not work. Try again."); });
  }
  $("lk-go").addEventListener("click", function () {
    $("lk-go").disabled = true; $("lk-status").hidden = true; $("lk-wait").hidden = false;
    browserLink(function () {
      $("lk-wait").hidden = true;
      planAccount(); refreshPlan();
      if (current === "link") toPlan();
    }, function (m) {
      $("lk-wait").hidden = true; $("lk-code-row").hidden = true; $("lk-go").disabled = false;
      text("lk-status", m + " Press Link this TV to try again."); $("lk-status").hidden = false;
    });
  });
  $("lk-skip").addEventListener("click", function () {
    clearInterval(lkTimer);
    state.linkSkipIp = state.ip;
    refreshPlan(); toPlan();
  });
  $("lk-next").addEventListener("click", function () { planAccount(); refreshPlan(); toPlan(); });
  // the link screen is a one way door: Back from the plan goes to the TV list, not to it again
  function toPlan() {
    var i = nav.lastIndexOf("link");
    if (i >= 0) nav.splice(i, 1);
    show("plan");
  }

  function refreshPlan() {
    api("/api/plan", { ambient_off: $("ambient").checked, ontv_home_off: $("ontv-off").checked }).then(function (p) {
      var ul = $("plan-list"); ul.textContent = "";
      p.items.forEach(function (t) { var li = document.createElement("li"); li.textContent = t; ul.appendChild(li); });
      // S7: only when this computer has a Home Assistant for this TV and the TV already has Couch TV
      $("ha-row").hidden = !(p.smart_choice && p.smart_choice.ask);
    }, fail);
  }
  $("ambient").addEventListener("change", refreshPlan);
  $("ontv-off").addEventListener("change", refreshPlan);

  // What to say after a check: Couch TV in front or not, the Home button watch running or not, and
  // any other launcher whose own Home override would fight it.
  function homeWords(r) {
    var w = [];
    if (r.watch_bound === false) {
      w.push(state.facts && state.facts.fire ?
        "The Home button watch is switched on, but Fire TV has not started it. Fire TV sometimes needs one restart for that: " +
        "Settings, My Fire TV, Restart. When the TV is back on its home, press Check the TV again." :
        "The Home button watch is switched on, but the TV has not started it. Restart the TV once. If Home still opens " +
        "the TV's own home after that, open this app again and set it up again.");
    } else if (!r.ok && r.other_front === "ontv") {
      w.push("Couch TV's other app (the on-TV app) was in front, not the TV's own home. It still has Home switched on: " +
        "open it and press Stop being the home screen, or run Setup again and let it switch that off.");
    } else if (!r.ok) {
      w.push("The TV's own home was in front when this looked. Press Home on the remote once more.");
    }
    if (r.warning) w.push(r.warning);
    return w.join(" ");
  }

  // ---- progress ----

  // The steps the person sees, in the order the setup really runs them. The server reports one number
  // (0 to 1) and a line of words; this turns them into which step is busy.
  var MILES = [
    { id: "found", t: "Found your TV" },
    { id: "allowed", t: "Allowed on the TV" },
    { id: "download", t: "Downloading and checking" },
    { id: "link", t: "Linking it to your account" },
    { id: "install", t: "Installing Couch TV" },
    { id: "home", t: "Making it your home screen" },
    { id: "smooth", t: "Checking the picture is smooth" }
  ];
  var miles = [];

  function milestoneAt(p, msg) {
    var ids = miles.map(function (m) { return m.id; });
    var now;
    if (/Measuring/i.test(msg || "")) now = "smooth";
    else if (p < 0.25) now = "download";
    else if (p < 0.27 && ids.indexOf("link") >= 0) now = "link";
    else if (p < 0.78) now = "install";
    else now = "home";
    return ids.indexOf(now);
  }

  function drawMiles(active) {
    var ul = $("work-steps");
    Array.prototype.forEach.call(ul.children, function (li, i) {
      li.className = i < active ? "done" : i === active ? "now" : "todo";
    });
    return active;
  }

  function working(title, kind, label) {
    workKind = kind || "generic";
    text("work-title", title);
    $("work-bar").style.width = "0%";
    $("work-mini").style.width = "0%";
    text("work-status", "Starting…");
    var ul = $("work-steps"); ul.textContent = "";
    miles = [];
    if (workKind === "setup") {
      miles = MILES.filter(function (m) { return m.id !== "link" || !!state.account; });
      miles.forEach(function (m) {
        var li = document.createElement("li");
        var mk = document.createElement("span"); mk.className = "mk"; mk.appendChild(icon("check"));
        li.appendChild(mk); li.appendChild(document.createTextNode(m.t)); ul.appendChild(li);
      });
      drawMiles(2);
    }
    ul.hidden = workKind !== "setup";
    text("work-label", label || (workKind === "setup" ? "Installing Couch TV" : title));
    text("work-sub", "Keep the TV on. We will tell you when it is done.");
    show("work");
    return function (f, m) {
      var pct = Math.round(f * 100) + "%";
      $("work-bar").style.width = pct;
      $("work-mini").style.width = pct;
      if (m) text("work-status", m + "…");
      if (workKind === "setup") {
        var a = drawMiles(milestoneAt(f, m));
        text("work-label", miles[a] ? miles[a].t : "Installing Couch TV");
      }
    };
  }

  // ---- the setup itself ----

  $("setup-go").addEventListener("click", function () {
    var room = $("tv-room").value.trim();
    var name = tvName();
    var named = room ? api("/api/name-tv", { ip: state.ip, room: room }).catch(function () {}) : Promise.resolve();
    named.then(function () {
      // names and a weather place are not asked here any more: an account's home details still go on the TV
      return job("/api/setup", { ambient_off: $("ambient").checked, ontv_home_off: $("ontv-off").checked, people: [], weather: null,
        restart_test: $("restart-test").checked, sleep_test: $("sleep-test").checked,
        replace_ha: !$("ha-row").hidden && $("ha-send-yes").checked },
        working("Setting up " + name, "setup"));
    })
      .then(function (r) { finish(r, name); }, function (e) { show("plan"); fail(e); });
  });

  // What setup did so Couch TV comes on when the TV does: the sleep and wake test, the permissions, the TV's Power on step,
  // and the one choice to keep this computer on. Setup applies it itself when the tests say it is needed (the answer's wake_on), so the
  // helper watches this TV without anyone pressing Done. The same tick shows on the Setup home, Power on, Connect everything and All set.
  function wakeBoxes() { return Array.prototype.slice.call(document.querySelectorAll(".wake-box")); }
  function wakeSay(t) {
    var say = $("wake-line");
    say.textContent = t; say.hidden = !t;
    document.querySelectorAll(".wake-copy-line").forEach(function (p) { p.textContent = t; p.hidden = !t; });
  }
  function wakeSet(on) { wakeBoxes().forEach(function (b) { b.checked = on; }); }
  function autostartLines(a) {
    var ul = $("done-autostart"); ul.textContent = "";
    var row = $("wake-row"), box = $("wake-on");
    var copies = document.querySelectorAll(".wake-copy");
    wakeSay("");
    if (!a) { ul.hidden = true; row.hidden = true; copies.forEach(function (c) { c.hidden = true; }); state.wakeApply = null; return; }
    var lines = [];
    if (a.test) lines.push(a.test.words);
    if (a.restart) lines.push(a.restart.words);
    (a.grants || []).forEach(function (g) { if (g.status === "done") lines.push(g.words); });
    if (a.power_on && a.power_on.status === "set") lines.push(a.power_on.words);   // the one to do by hand has its own screen
    lines.forEach(function (l) { var li = document.createElement("li"); li.textContent = l; ul.appendChild(li); });
    ul.hidden = !lines.length;
    row.hidden = false;
    copies.forEach(function (c) { c.hidden = false; });
    var declined = !!a.helper_declined;
    state.wakeDone = !!a.wake_on;             // already applied for this TV: the tick shows what is true, nothing waits
    wakeBoxes().forEach(function (b) { b.onchange = null; });
    wakeSet(!declined && !a.unticked && !!(a.wake_on || a.wake_default));      // a TV the person unticked before stays unticked
    var explain = declined ?
      "The helper is off on this computer. Ticking this turns it on, adds it to this computer's start up items and keeps this computer awake while it is plugged in." :
      "Ticking this adds Couch TV Helper to this computer's start up items and keeps this computer awake while it is plugged in. Untick it any time.";
    text("wake-explain", explain);
    document.querySelectorAll(".wake-explain-copy").forEach(function (p) { p.textContent = explain; });
    $("wake-done").hidden = state.wakeDone;
    state.wakeAllow = declined;
    var MOVE = "On for now. Move Couch TV Setup to your Applications folder, then open it from there, so it starts with this computer.";
    var DONE_BY_SETUP = "Setup switched this on. It added Couch TV Helper to this computer's start-up items and keeps this computer awake while it is plugged in. Untick it any time.";
    var bySetup = !!a.wake_on;
    function say_(on, moveFirst) {
      if (on && (moveFirst || (bySetup && a.move_first))) { wakeSay(MOVE); bySetup = false; return; }
      if (on && bySetup) { wakeSay(DONE_BY_SETUP); bySetup = false; return; }
      wakeSay(on ? "Couch TV Helper will open Couch TV when the TV turns on to its home. Keep this computer on and plugged in." :
        "Couch TV opens when you press Home. Tick this any time to have this computer open it at switch on.");
    }
    function leftAlone() { wakeSet(false); wakeSay("The helper is off on this computer, so this was left as it is."); }
    // Applied at once when the answer says so; otherwise when the person presses Done, Close setup or ticks it on any screen.
    state.wakeApply = function () {
      if (state.wakeDone) return Promise.resolve();
      state.wakeDone = true;
      $("wake-done").hidden = true;
      if (!box.checked) { say_(false); return Promise.resolve(); }
      return api("/api/helper/wake", { on: true, allow_helper: state.wakeAllow }).then(function (r) {
        if (r && r.declined) leftAlone(); else say_(true, r && r.helper && r.helper.move_first);
      }, function (e) { state.wakeDone = false; $("wake-done").hidden = false; fail(e); });
    };
    wakeBoxes().forEach(function (b) {
      b.onchange = function () {
        wakeSet(b.checked);
        if (!state.wakeDone) { if (b.checked) state.wakeApply(); return; }
        api("/api/helper/wake", { on: b.checked, allow_helper: state.wakeAllow && b.checked }).then(function (r) {
          if (r && r.declined) { leftAlone(); return; }
          say_(b.checked, r && r.helper && r.helper.move_first);
        }, fail);
      };
    });
    if (state.wakeDone && !declined) say_(true);
    $("wake-done").onclick = function () { state.wakeApply(); };
  }

  // One short line, and the TV's own settings screen opened for it (Couch TV must be in front: the server checks). Never covers an input.
  function openPower() {
    var why = $("power-why"); why.hidden = true;
    $("power-again").hidden = false;
    api("/api/power/open", {}).then(function (r) {
      if (r && r.words) text("power-words", r.words);
      why.textContent = (r && !r.opened && r.why) || ""; why.hidden = !(r && !r.opened && r.why);
      if (r && r.again) $("power-again").querySelector("span").textContent = r.again;
    }, function () { why.textContent = "Setup could not open the TV's settings. The words above say where to go on the TV."; why.hidden = false; });
  }
  $("power-again").addEventListener("click", openPower);
  $("power-go").addEventListener("click", function () { var to = state.afterPower || "done"; state.afterPower = null; show(to); });

  function finish(r, name) {
    var ul = $("done-account"); ul.textContent = "";
    var accountOn = state.accountMode !== "off";
    var lines = [];
    // Linked only when the server says so
    var linked = !!(r.account && r.account.linked);
    if (r.account) {
      lines.push("Couch TV installed and checked");
      if (linked) lines.push("Linked to your Couch TV account");
      else if (r.account.sent) lines.push(SENT);
      else if (r.account.error) lines.push("Not linked. " + r.account.error);
      if (r.account.people) lines.push("Added " + r.account.people + (r.account.people === 1 ? " person" : " people") + " from your home details");
      if (r.account.town) lines.push("Weather for " + r.account.town);
      if (r.account.design) lines.push("Sent \"" + r.account.design + "\" to the TV");
    }
    if (r.account_error) { lines.push("Not linked. " + r.account_error); checkAccount(); }
    if (r.speed && r.speed.cls) {
      lines.push("Measured how smoothly it draws: " + ({ a: "Slow", b: "Everyday", c: "Quick", d: "Fast" })[r.speed.cls] + (linked ? " (Couch TV Studio uses this)" : ""));
    }
    if (r.smart_kept) lines.push("Kept the Home Assistant the TV already had");
    if (r.apk && !r.kept_ontv) lines.push("Version " + r.apk.version + ", checked against " + r.apk.checked);
    lines.forEach(function (l) { var li = document.createElement("li"); li.textContent = l; ul.appendChild(li); });
    ul.hidden = !lines.length;
    state.kept = !!r.kept_ontv;
    state.linked = accountOn && !state.kept ? linked : null;
    state.design = (r.account && r.account.design) || null;
    state.sent = !linked && !!(r.account && r.account.sent);   // the TV was told; it says "linked" when it checks in
    state.finishName = name;
    autostartLines(r.autostart);
    var notice = r.kept_ontv ? "Couch TV's other app (the on-TV app) is still your home screen, and nothing was installed." :
      homeWords({ ok: r.front, watch_bound: r.watch_bound, warning: r.warning, other_front: r.other_front });
    text("done-line", notice);
    $("done-line").hidden = !notice;
    if (!state.kept) addSession(name, state.linked);
    $("remote-adb-google").hidden = state.facts.fire;
    $("remote-adb-fire").hidden = !state.facts.fire;
    text("debug-why", state.route === "tls" ?
      "Skip this if you use the phone remote. It needs Wireless debugging on." :
      "Skip this if the phone remote should press keys.");
    renderFinish();
    // linked TV: one Connect everything step before the home (Skip for now goes to the home); else straight to the home
    if (state.linked === true && !state.kept) autoHelper();
    var next = state.linked === true && !state.kept && state.accountMode !== "off" && window.CouchConnect ? "connect" : "done";
    var pw = r.autostart && r.autostart.power_on;
    var power = !!(pw && pw.status === "manual" && !state.kept);     // one plain step on the TV, on its own screen after Tidy up
    state.powerOpen = false;
    if (power) { text("power-words", pw.words); state.afterPower = next; }
    var landing = power ? "poweron" : next;
    show(landing);
    if (tidyOn() && !state.kept) openTidy(landing);   // the optional step between progress and the next screen
  }

  // The finish screen follows what is true: ready, installed but not linked, or (no account on this Setup) just ready.
  function renderFinish() {
    var name = state.finishName || "Your TV";
    var accountOn = state.accountMode !== "off" && !state.kept;
    var linked = state.linked === true;
    var cta = $("studio-cta"), lk = $("link-cta");
    cta.hidden = true; lk.hidden = true;
    $("fl-panel").hidden = true;
    var badge = $("fin-badge");
    text("tv-name", name);
    var ordinary = !state.kept && (!accountOn || linked);
    $("fin-badge").hidden = ordinary;
    $("fin-lede").hidden = true;
    if (state.kept) {
      badge.className = "pill dim";
      $("fin-badge-tick").hidden = true; $("fin-badge-dot").hidden = true;
      text("fin-badge-text", "Left as it was");
      text("fin-lede", "Nothing was installed.");
    } else if (!accountOn) {
      badge.className = "pill ok";
      $("fin-badge-tick").hidden = false; $("fin-badge-dot").hidden = true;
      text("fin-badge-text", name + " is ready");
      text("fin-lede", "Couch TV is your home screen. Press Home on your TV remote to see it.");
      // No account link in this Setup: the design reaches the TV by a code made on the website
      if (state.studio) {
        cta.href = state.studio + "/design/"; cta.hidden = false;
       
      }
    } else if (linked) {
      badge.className = "pill ok";
      $("fin-badge-tick").hidden = false; $("fin-badge-dot").hidden = true;
      text("fin-badge-text", name + " is ready");
      text("fin-lede", state.design ? "You now have the " + state.design + " design on your TV." : "Couch TV is your home screen.");
      if (state.studio) {
        cta.href = state.studio + "/design/"; cta.hidden = false;
      }
    } else {
      badge.className = "pill warn";
      $("fin-badge-tick").hidden = true; $("fin-badge-dot").hidden = false;
      text("fin-badge-text", "Installed. Not linked to your account");
      var can = hasFeature("link-tv");
      text("fin-lede", state.sent ? SENT : can ? "Link it to your account so Send and designs work." : "Couch TV is installed. It was not linked to your account.");
      if (can) { lk.hidden = false; }
    }
    $("fin-lede").hidden = ordinary || !$("fin-lede").textContent;
    $("tidy-go").hidden = !tidyOn();
    drawSession();
  }

  // ---- the TVs set up in this session ----

  function addSession(name, linked) {
    var hit = state.session.filter(function (s) { return s.ip === state.ip; })[0];
    if (hit) { hit.name = name; hit.linked = linked; } else state.session.push({ ip: state.ip, name: name, linked: linked });
  }

  function drawSession() {
    var ul = $("session-list"); ul.textContent = "";
    state.session.forEach(function (s) {
      var li = document.createElement("li");
      var n = document.createElement("span"); n.textContent = s.name;
      li.appendChild(n);
      li.appendChild(s.linked === null ? pillEl("Set up", "ok") : s.linked ? pillEl("Linked", "ok") : pillEl("Installed, not linked", "warn"));
      ul.appendChild(li);
    });
    $("session-box").hidden = !state.session.length;
  }

  // ---- link it to the account, from the finish screen ----

  $("link-cta").addEventListener("click", function () {
    if (state.account) return linkRun();
    $("link-cta").disabled = true;
    text("link-status", "Waiting for you to say Yes in your browser\u2026"); $("link-status").hidden = false;
    // the code shows here too: from another network the website asks for it to be typed
    browserLink(function () { linkRun(); }, function (m) {
      $("link-cta").disabled = false; text("link-status", m); $("link-status").hidden = false;
    }, function (code) {
      text("link-status", "Waiting for you to say Yes in your browser\u2026 The website should show this code: " + code + ". If it asks you to type it, type it there. If it shows a different one, press No.");
    });
  });

  // Every way linking can fail has a way on: sign in again, find the TV again, update Couch TV, or the same button.
  function linkFailed(e) {
    $("link-cta").disabled = false;
    var m = (e && e.message) || "That did not work. Try again.";
    var code = e && e.code;
    text("link-status", m); $("link-status").hidden = false;
    if (code === "signed_out" || code === "no_account") { signedOut(); $("link-status").hidden = false; text("link-status", m); }
    var lost = { no_tv: 1, lost: 1, not_allowed: 1, not_paired: 1, closed: 1 }[code], old = code === "old_app" || code === "not_installed";
    $("link-fix").hidden = !(lost || old);
    text("link-fix-go", old ? "Update Couch TV" : "Find the TV");
    state.linkFix = old ? "plan" : "scan";
    if (lost) text("link-status", "This computer lost the TV. Switch debugging on there, then find it.");
  }
  $("link-fix-go").addEventListener("click", function () {
    if (state.linkFix === "plan") { refreshPlan(); show("plan"); return; }
    state.mode = "setup"; $("debug-off").hidden = false; text("debug-line", "Switching debugging off again is safest."); scan();
  });

  function linkRun() {
    var st = $("link-status");
    text("link-status", "Linking…"); st.hidden = false;
    $("link-fix").hidden = true;
    $("link-cta").disabled = true;
    HOOKS.linkNow(function (f, m) { if (m) text("link-status", m + "…"); }).then(function (a) {
      $("link-cta").disabled = false;
      if (a.linked || a.sent) {
        state.linked = !!a.linked; state.sent = !a.linked;
        if (a.design) state.design = a.design;
        if (a.linked) autoHelper();
        var hit = state.session.filter(function (s) { return s.ip === state.ip; })[0];
        if (hit) hit.linked = !!a.linked;
        var ul = $("done-account");
        [a.linked ? "Linked to your Couch TV account" : SENT].concat(a.design ? ["Sent \"" + a.design + "\" to the TV"] : []).forEach(function (l) {
          var li = document.createElement("li"); li.textContent = l; ul.appendChild(li);
        });
        ul.hidden = false;
        st.hidden = true;
        renderFinish();
      } else {
        text("link-status", "It is still not linked. Try again.");
      }
    }, linkFailed);
  }

  // A typed code or the website's Allow only asks "Link as X?". Setup is signed in, and the TV is linked, after Yes.
  $("fl-go").addEventListener("click", function () {
    text("fl-status", "Signing in…");
    api("/api/handoff", { code: $("fl-code").value }).then(function (r) { text("fl-status", ""); ask(r.ask, linkRun); },
      function (e) { text("fl-status", (e && e.message) || "That code did not work."); });
  });
  enter("fl-code", "fl-go");

  var linkTimer = null;
  $("fl-device").addEventListener("click", function () {
    api("/api/device/start").then(function (d) {
      var p = $("fl-device-code"); p.textContent = "";
      p.appendChild(document.createTextNode("On the Couch TV website, press Allow for the code "));
      var b = document.createElement("b"); b.textContent = d.user_code; p.appendChild(b);
      p.appendChild(document.createTextNode(". "));
      var a = document.createElement("a"); a.href = d.verify; a.target = "_blank"; a.rel = "noopener";
      a.textContent = "Open the website"; p.appendChild(a);
      p.hidden = false;
      openSite(d.verify);
      clearInterval(linkTimer);
      linkTimer = setInterval(function () {
        api("/api/device/poll").then(function (r) {
          if (r.ask) { clearInterval(linkTimer); $("fl-device-code").hidden = true; ask(r.ask, linkRun); }
        }, function (e) { clearInterval(linkTimer); text("fl-status", (e && e.message) || "That did not work. Try again."); });
      }, d.interval * 1000);
    }, function (e) { text("fl-status", (e && e.message) || "That did not work. Try again."); });
  });

  // ---- Tidy up your TV (optional; its own screen and code are in tidy.js, which this only opens) ----
  // It comes after the progress screen and before Finish, and can be skipped. window.CouchTidy exists
  // only when tidy.js is part of this Setup, so without it nothing here shows.
  function tidyOn() { return !!(window.CouchTidy && window.CouchTidy.open); }
  function openTidy(returnStep) { window.CouchTidy.open(returnStep || "done"); }
  $("tidy-go").addEventListener("click", function () { if (tidyOn()) openTidy("done"); });

  // Tidy shows and hides screens itself; keep Back and the step bar in line with whatever is on screen.
  new MutationObserver(function () {
    var vis = document.querySelector("section:not([hidden])");
    var step = vis && vis.dataset.step;
    if (!step || step === current) return;
    current = step;
    var at = nav.lastIndexOf(step);
    if (at >= 0) nav.length = at + 1; else nav.push(step);
    chrome(step);
  }).observe(document.querySelector("main"), { subtree: true, attributes: true, attributeFilter: ["hidden"] });

  // ---- set up another TV: a real reset of what belongs to the TV just done ----

  function resetTv() {
    clearCompatibility();
    flow += 1;
    askThen = null;                  // a question still open signs Setup in; it never links the next TV by itself
    clearInterval(countdown); clearInterval(portTimer); clearInterval(linkTimer); clearInterval(lkTimer);
    state.linkSkipIp = null;
    clearTimeout(poll); poll = null;
    state.ip = null; state.kind = null; state.facts = null; state.route = null; state.weather = null; state.remote = false;
    state.look = null; state.tried = 0; state.guide = null; state.helperTv = null; state.ontvTakes = false;
    state.linked = null; state.sent = false; state.design = null; state.tvName = ""; state.finishName = ""; state.kept = false;
    state.mode = "setup";
    openRow = null; rows = {}; detailsOpen = {};
    ["tv-room", "ip", "code", "pair-port", "tls-port", "fl-code", "undo-details-x"].forEach(function (id) { if ($(id)) $(id).value = ""; });
    $("ambient").checked = false; $("ontv-off").checked = true; $("undo-debug").checked = false;
    $("ha-send-keep").checked = true;
    $("helper-tv-autostart").checked = true;
    ["plan-list", "done-account", "done-autostart", "undo-list", "guide-steps", "found", "fl-device-code", "session-list-x"].forEach(function (id) { if ($(id)) $(id).textContent = ""; });
    text("plan-name", "this TV"); text("done-line", ""); text("link-status", ""); text("fl-status", ""); text("pair-status", ""); text("tls-status", "");
    text("health-text", ""); text("health-status", ""); text("undo-details", "");
    ["done-line", "done-account", "link-status", "link-fix", "fl-panel", "guide", "ontv-row", "ha-row", "tcl-note", "plan-account", "fl-device-code"].forEach(function (id) { $(id).hidden = true; });
    $("health-send").hidden = false;
    ["remote-go", "health-look", "compatibility-go", "debug-off"].forEach(function (id) { $(id).hidden = false; });
    $("link-cta").disabled = false;
    text("debug-status", ""); text("remote-status", "");
  }

  $("another-go").addEventListener("click", function () {
    api("/api/reset-tv").then(function () {
      resetTv();
      nav = ["welcome"];
      scan();
    }, fail);
  });

  $("check-go").addEventListener("click", function () {
    $("check-go").classList.add("spin");
    job("/api/check").then(function (r) {
      $("check-go").classList.remove("spin");
      var said = (r.ok && r.watch_bound !== false ? "Couch TV came up when Home was pressed. " : "") + homeWords(r);
      text("done-line", said); $("done-line").hidden = !said;
    }, function (e) { $("check-go").classList.remove("spin"); fail(e); });
  });

  $("remote-go").addEventListener("click", function () {
    var back = function () { show("done"); };
    job("/api/remote", {}, working("Adding the phone remote", "remote", "Adding the phone remote")).then(function (r) {
      state.remote = true;
      text("remote-addr", r.address);
      text("remote-setup", r.setup);
      text("remote-status", "");
      show("remote");
    }, function (e) { back(); fail(e); });
  });

  $("remote-code").addEventListener("click", function () {
    api("/api/remote/code").then(function () { text("remote-status", "The code is on the TV now. It lasts 3 minutes."); }, fail);
  });

  $("debug-off").addEventListener("click", function () { text("debug-status", ""); show("debug"); });
  $("debug-go").addEventListener("click", function () {
    clearCompatibility();
    api("/api/debug-off").then(function () {
      ["debug-off", "remote-go", "health-look", "compatibility-go", "tidy-go", "perms-go"].forEach(function (id) { if ($(id)) $(id).hidden = true; });
      show("done");
      text("done-line", "Debugging is off. Couch TV keeps working."); $("done-line").hidden = false;
    }, fail);
  });

  // ---- local compatibility report: never sent to the account ----

  var compatibilityText = "", compatibilityRead = 0, compatibilityUrl = null;
  function clearCompatibility() {
    compatibilityRead += 1;
    compatibilityText = "";
    if (compatibilityUrl) URL.revokeObjectURL(compatibilityUrl);
    compatibilityUrl = null;
    text("compatibility-text", ""); text("compatibility-status", "");
    $("compatibility-save").disabled = true;
    $("compatibility-read").disabled = false;
  }
  ["compatibility-plan", "compatibility-go"].forEach(function (id) {
    $(id).addEventListener("click", function () {
      clearCompatibility();
      show("compatibility");
    });
  });
  $("compatibility-read").addEventListener("click", function () {
    clearCompatibility();
    var mine = compatibilityRead, started = flow, ip = state.ip;
    $("compatibility-read").disabled = true;
    text("compatibility-status", "Reading the TV details. Nothing is sent.");
    function stillHere() { return mine === compatibilityRead && started === flow && ip === state.ip && current === "compatibility"; }
    api("/api/compatibility/preview").then(function (r) {
      if (!stillHere()) return;
      compatibilityText = JSON.stringify(r.report, null, 2) + "\n";
      text("compatibility-text", compatibilityText);
      text("compatibility-status", r.report.complete ? "Ready to check and save." : "Ready to check and save. Some details are unknown or unavailable.");
      $("compatibility-save").disabled = false;
      $("compatibility-read").disabled = false;
    }, function (e) {
      if (!stillHere()) return;
      text("compatibility-status", e.message);
      $("compatibility-read").disabled = false;
    });
  });
  $("compatibility-save").addEventListener("click", function () {
    if (!compatibilityText) return;
    if (compatibilityUrl) URL.revokeObjectURL(compatibilityUrl);
    var url = compatibilityUrl = URL.createObjectURL(new Blob([compatibilityText], { type: "application/json" }));
    var a = document.createElement("a");
    a.href = url; a.download = "couch-tv-compatibility.json"; a.hidden = true;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); if (compatibilityUrl === url) compatibilityUrl = null; }, 1000);
  });

  // ---- health report: shown in full, sent only after Send ----

  $("health-look").addEventListener("click", function () {
    api("/api/health/preview").then(function (r) {
      text("health-text", JSON.stringify(r.report, null, 2));
      $("health-send").hidden = !r.can_send;
      text("health-status", r.can_send || state.accountMode === "off" ? "" : "Link your Couch TV account to send it.");
      show("health");
    }, fail);
  });
  $("health-send").addEventListener("click", function () {
    api("/api/health/send", { yes: true }).then(function (r) {
      text("health-status", "Sent. Thank you." + (r.ref ? " Reference " + r.ref + "." : ""));
      $("health-send").hidden = true;
    }, fail);
  });

  // ---- the Couch TV account (only when this Setup links accounts) ----

  // The account's display name, or null when it has none (Couch TV Studio never sends the email)
  function signedInWords(name) {
    return name ? "Signed in as " + name : "Signed in to your Couch TV account";
  }

  var SENT = "Sent to the TV. It shows as linked once the TV checks in.";
  var ASK_LINE = "Have a Couch TV account? Link it, and your design and home details go on the TV too.";
  function signedIn(acct) {
    state.account = acct;
    text("acct-name", acct.name || acct.email || "Signed in");
    text("acct-av", acct.name ? acct.name.charAt(0).toUpperCase() : "✓");
    $("acct-top").hidden = false;
    $("acct-out").hidden = false;
    text("acct-line", signedInWords(acct.name || acct.email) + ". Your design and home details go on the TV too.");
    $("acct-ask").hidden = true;
    $("acct-box").hidden = true;   // the chip at the top says it now
    chrome(current || "welcome");
  }
  function signedOut() {
    state.account = null;
    $("acct-top").hidden = true; $("acct-menu").hidden = true;
    text("acct-line", ASK_LINE);
    $("acct-ask").hidden = false;
    $("acct-box").hidden = state.accountMode === "off";
    $("plan-account").hidden = true;
    chrome(current || "welcome");
    if (current === "done") renderFinish();
  }
  $("acct-top").addEventListener("click", function (ev) {
    ev.stopPropagation();
    var m = $("acct-menu"); m.hidden = !m.hidden;
    $("acct-top").setAttribute("aria-expanded", String(!m.hidden));
  });
  document.addEventListener("click", function () { if ($("acct-menu")) $("acct-menu").hidden = true; });
  $("acct-out").addEventListener("click", function () { api("/api/sign-out").then(signedOut, fail); });
  // the server knows: signed out when the sign in ran out
  function checkAccount() {
    return api("/api/account").then(function (a) { if (a.account) signedIn(a.account); else if (state.account) signedOut(); }, function () {});
  }

  // "Link as X?": the code is not used, and nothing about the TV is sent, until Yes. The server keeps to that too.
  var askId = null, askThen = null;
  function ask(q, then) {
    if (!q) return;
    if (q.id === askId) { if (then) askThen = then; return; }   // the 5 s look may have shown it first
    askId = q.id; askThen = then || null;
    $("opened").hidden = true;   // the question comes first
    var x = q.account.email + (q.account.name ? ", " + q.account.name : "");   // the name is only what its account says
    text("link-ask-who", "Link as " + x + "?");
    var was = q.instead_of && (q.instead_of.name || q.instead_of.email);
    text("link-ask-mail", was ? "Setup is signed in as " + was + " now. Yes switches accounts." : "Only press Yes if you just asked for this. Check the email is yours.");
    $("link-ask").hidden = false;
    $("link-ask-who").focus();
  }
  function askDone() { $("link-ask").hidden = true; askId = null; }
  $("link-ask-yes").addEventListener("click", function () {
    var id = askId, then = askThen;
    if (!id) return;
    $("link-ask-yes").disabled = true;
    api("/api/link-yes", { id: id }).then(function (r) {
      askDone(); signedIn(r.account);
      $("fl-panel").hidden = true;
      if (smartWait) { goSmart(); return; }   // signed in for couchtv://smart: back to Smart home, never to TV setup
      // the question can outlive the screen that asked it: only Finish of that same TV goes on to link it
      if (then && current === "done") then(); else if (current === "done") renderFinish();
    }, function (e) { askDone(); fail(e); }).then(function () { $("link-ask-yes").disabled = false; });
  });
  $("link-ask-no").addEventListener("click", function () {
    askDone();
    text("fl-status", "Not linked. Sign in on the website as you, then use a new code.");
    if (!state.account) text("acct-line", "Not linked. Sign in on the website as you, then use a new code.");
    api("/api/link-no").catch(function () {});
  });

  // couchtv://smart: the Smart home step on its own, for a person whose TVs are already set up (no TV search, nothing installed).
  // It saves to the account, so a Setup that is not signed in signs in first, then comes back here.
  var smartWait = false, smartKind = "";
  function goSmart(kind) {
    if (kind !== undefined) smartKind = kind || "";
    if (state.accountMode !== "off" && !state.account) {
      smartWait = true;
      show("smart-signin");
      return;
    }
    smartWait = false;
    window.CouchSmart.open("link", smartKind);
  }
  // A link from the website is kept until it can be acted on: never dropped because Setup is busy installing (the page asks again).
  function takeIntent(a) {
    if (!a.intent || current === "work" || (a.intent === "smart" && !window.CouchSmart)) return;
    var kind = a.smart_kind || "";
    api("/api/helper/intent", { intent: "clear" }).catch(function () {});
    if (a.intent === "find" || a.intent === "watch") {   // the TV search; Now playing opens its card once the TV is connected
      state.afterConnect = a.intent === "watch" ? "watch" : "";
      scan();
    } else if (a.intent === "helper") {
      api("/api/info").then(function (i) { if (!(i.helper && i.helper.mode === "helper")) show("extras"); }, function () {});
    } else if (a.intent === "smart" && window.CouchSmart) goSmart(kind);
  }
  $("ss-skip").addEventListener("click", function () { smartWait = false; closeSetup(); });
  $("ss-go").addEventListener("click", function () {
    api("/api/handoff", { code: $("ss-code").value }).then(function (r) { ask(r.ask); }, function (e) { text("ss-status", e.message); });
  });
  enter("ss-code", "ss-go");
  var ssPoll = null;
  $("ss-device").addEventListener("click", function () {
    api("/api/device/start").then(function (d) {
      var p = $("ss-device-code"); p.textContent = "";
      p.appendChild(document.createTextNode("On the Couch TV website, press Allow for the code "));
      var b = document.createElement("b"); b.textContent = d.user_code; p.appendChild(b);
      p.appendChild(document.createTextNode(". "));
      var a = document.createElement("a"); a.href = d.verify; a.target = "_blank"; a.rel = "noopener";
      a.textContent = "Open the website"; p.appendChild(a);
      p.hidden = false;
      openSite(d.verify);
      clearInterval(ssPoll);
      ssPoll = setInterval(function () {
        api("/api/device/poll").then(function (r) {
          if (r.ask) { clearInterval(ssPoll); $("ss-device-code").hidden = true; ask(r.ask); }
        }, function (e) { clearInterval(ssPoll); fail(e); });
      }, d.interval * 1000);
    }, fail);
  });

  api("/api/account").then(function (a) {
    state.accountMode = a.mode || "off";
    chrome(current || "welcome");
    takeIntent(a);
    if (a.mode === "off") return;
    $("acct-box").hidden = false;
    if (a.account) signedIn(a.account);
    // opened from the website's Set up my TV button: whose account it is, and Yes or Not me
    if (a.ask) ask(a.ask);
    else if (a.handoff) api("/api/handoff", {}).then(function (r) { ask(r.ask); }, fail);
  }, function () {});

  // a link opened while this page was already up arrives here
  setInterval(function () {
    api("/api/account").then(function (a) {
      takeIntent(a);
      if (state.accountMode === "off") return;
      if (a.account) { if (!state.account) signedIn(a.account); if (smartWait) goSmart(); } else if (state.account) signedOut();
      if (a.ask) ask(a.ask);
      else if (a.handoff) api("/api/handoff", {}).then(function (r) { ask(r.ask); }, fail);
      else if (askId) askDone();
    }, function () {});
  }, 5000);

  $("acct-go").addEventListener("click", function () {
    api("/api/handoff", { code: $("acct-code").value }).then(function (r) { ask(r.ask); }, fail);
  });
  enter("acct-code", "acct-go");

  var devicePoll = null;
  $("acct-device").addEventListener("click", function () {
    api("/api/device/start").then(function (d) {
      var p = $("acct-device-code"); p.textContent = "";
      p.appendChild(document.createTextNode("On the Couch TV website, press Allow for the code "));
      var b = document.createElement("b"); b.textContent = d.user_code; p.appendChild(b);
      p.appendChild(document.createTextNode(". "));
      var a = document.createElement("a"); a.href = d.verify; a.target = "_blank"; a.rel = "noopener";
      a.textContent = "Open the website"; p.appendChild(a);
      p.hidden = false;
      openSite(d.verify);
      clearInterval(devicePoll);
      devicePoll = setInterval(function () {
        api("/api/device/poll").then(function (r) {
          if (r.ask) { clearInterval(devicePoll); $("acct-device-code").hidden = true; ask(r.ask); }
        }, function (e) { clearInterval(devicePoll); fail(e); });
      }, d.interval * 1000);
    }, fail);
  });

  // ---- undo ----

  $("undo-start").addEventListener("click", function () { state.mode = "undo"; scan(); });
  $("setup-start").addEventListener("click", function () { state.mode = "setup"; scan(); });

  function undoPlan() {
    api("/api/undo/plan").then(function (p) {
      var ul = $("undo-list"); ul.textContent = "";
      var items = [];
      if (p.switch_back_on.length) items.push("Switch back on what Couch TV switched off (" + p.switch_back_on.length + ").");
      items.push("Switch off Couch TV's Home button watch and make " + (p.home_name || "the TV's own home") + " the home again.");
      items.push("Put back the permissions and the Power on setting that Couch TV changed, and stop this computer opening Couch TV for this TV.");
      if (p.home_installed) items.push("Remove the Couch TV home app.");
      if (p.ontv_installed) items.push("Remove the Couch TV phone remote app.");
      if (!p.home_installed && !p.ontv_installed) items.push("Couch TV is not on this TV, so there is nothing to remove.");
      items.forEach(function (t) { var li = document.createElement("li"); li.textContent = t; ul.appendChild(li); });
      text("undo-details", p.home && p.home.indexOf("/") > 0 ? "Details: the home it goes back to is " + p.home + "." : "");
      show("undo");
    }, fail);
  }

  $("undo-go").addEventListener("click", function () {
    var off = $("undo-debug").checked;
    job("/api/undo", {}, working("Taking Couch TV off", "undo", "Taking Couch TV off")).then(function () {
      var next = off ? api("/api/debug-off") : Promise.resolve();
      return next.then(function () { show("undone"); });
    }, function (e) { show("undo"); fail(e); });
  });

  // ---- extra features (Couch TV Helper) ----
  function helperOn(autostart, extra) {
    return api("/api/helper/on", { autostart: !!autostart }).then(function (r) {
      // "start with the computer" is refused from a temporary copy: say why, in one line, instead of leaving it silently off
      text("helper-on-line", (r && r.move_first ? r.move_first + " It starts with this computer once that is done. " : "") +
        (OS === "mac" ? "Look for it in your menu bar." : "Look for it in your tray."));
      show("helper-on");
    }, fail);
  }
  $("finish-go").addEventListener("click", function () { show("ask-ai"); });
  $("extras-go").addEventListener("click", function () { show("extras"); });
  $("whatdone-go").addEventListener("click", function () {
    $("whatdone-none").hidden = !($("done-account").hidden && $("session-box").hidden);
    show("whatdone");
  });
  $("extras-done").addEventListener("click", function () { closeSetup(); });
  $("extras-on").addEventListener("click", function () { helperOn($("extras-autostart").checked); });
  $("helper-on-done").addEventListener("click", function () { closeSetup(); });
  // A TV that shows a PIN (VIDAA, Panasonic, Philips, VIZIO): the PIN box opens on this same screen, so nobody hunts for a second page.
  function askPin(t, tries) {
    var st = $("helper-pin-status");
    api("/api/helper/pair", { ip: t.ip, kind: t.kind }).then(function (r) {
      if (r && r.step === "pin") { $("helper-pin-box").hidden = false; st.textContent = ""; $("helper-pin").focus(); }
      else helperDone();
    }, function (e) {
      if (e && e.code === "helper_starting" && tries < 12) { setTimeout(function () { askPin(t, tries + 1); }, 2500); return; }
      $("helper-pin-box").hidden = true; fail(e);
    });
  }
  function helperDone() {
    $("helper-pin-box").hidden = true;
    text("helper-on-line", OS === "mac" ? "Look for it in your menu bar." : "Look for it in your tray.");
    show("helper-on");
  }
  $("helper-pin-go").addEventListener("click", function () {
    var t = state.helperTv, st = $("helper-pin-status");
    st.textContent = "Sending the PIN...";
    api("/api/helper/pair", { ip: t.ip, kind: t.kind, pin: $("helper-pin").value }).then(function (r) {
      if (r && r.paired) { $("helper-pin").value = ""; helperDone(); } else st.textContent = "The TV did not take that. Type the PIN again.";
    }, function (e) { st.textContent = (e && e.message) || "The TV did not take that. Type the PIN again."; });
  });
  $("helper-tv-go").addEventListener("click", function () {
    var t = state.helperTv;
    $("helper-pin-box").hidden = true;
    api("/api/helper/add-tv", t).then(function () {
      if (!PIN_KINDS[t.kind]) return helperOn($("helper-tv-autostart").checked);
      return api("/api/helper/on", { autostart: $("helper-tv-autostart").checked }).then(function () { askPin(t, 0); });
    }, fail);
  });
  $("helper-later-go").addEventListener("click", function () { show("extras"); });

  function closeSetup() {
    var pending = state.wakeApply && !$("wake-row").hidden ? state.wakeApply() : Promise.resolve();
    pending.then(function () { return api("/api/quit"); }).then(function () { show("closed"); }, fail);
  }
  $("close-go2").addEventListener("click", closeSetup);
  $("close-go3").addEventListener("click", closeSetup);
  $("close-top").addEventListener("click", closeSetup);

  show("welcome");
  // Turn on later: Setup reopened while extra features are off, or opened by couchtv://helper/on
  api("/api/info").then(function (i) {
    var h = i.helper || {};
    state.features = i.features || [];
    state.studio = i.studio || null;
    if (state.studio) { $("studio-top").href = state.studio + "/"; $("studio-top").hidden = false; }
    $("helper-later").hidden = h.mode === "helper";
    helperToggle(h.mode === "helper");
    // opened from Downloads or a disk image: Mac runs it from a temporary copy that goes away. One line, once.
    if (i.placement && i.placement.move && $("move-note")) { text("move-note", i.placement.line); $("move-note").hidden = false; }
    if (h.intent === "helper" && h.mode !== "helper") show("extras");
  }, function () {});
})();
