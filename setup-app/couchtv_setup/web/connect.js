// Connect everything (mockups 06 and 07, 3 Dec 2026). Self-contained like smart.js. The computer does the finding (connectall);
// this page only gets names, never an address. Everything from the network goes on the page with textContent.
(function () {
  "use strict";
  var KEY = (document.querySelector('meta[name="setup-key"]') || {}).content;
  var $ = function (id) { return document.getElementById(id); };
  var rows = [], ran = false, back = "done", busy = false, pollT = null;

  function api(path, body) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Setup-Key": KEY }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "That did not work. Try again."); return j; }); });
  }
  function job(path, body) {
    return api(path, body).then(function () {
      return new Promise(function (resolve, reject) {
        (function tick() {
          api("/api/job").then(function (j) {
            if (j.running) return setTimeout(tick, 700);
            if (j.error) return reject(new Error(j.error));
            resolve(j.result);
          }, reject);
        })();
      });
    });
  }
  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
  function say(id, t) { $(id).textContent = t || ""; }
  function show(step) {
    document.querySelectorAll("section").forEach(function (s) { s.hidden = s.dataset.step !== step; });
    window.scrollTo(0, 0);
    var h = document.querySelector('section[data-step="' + step + '"] h1');
    if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); }
  }
  var TICK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12l5 5 9-10"/></svg>';

  function rowEl(r, withActions) {
    var li = el("li", "cnrow " + r.state);
    li.dataset.kind = r.kind;
    var ic = el("span", "cnic", r.icon); ic.style.background = r.colour; if (r.kind === "people") ic.style.color = "#14131A"; li.appendChild(ic);
    var t = el("span", "cnt"); t.appendChild(document.createTextNode(r.title));
    var note = r.state === "needs_step" ? "Needs you once" : r.state === "account" ? (r.detail && r.detail !== "From your account" ? "" : "From your account") : "";
    if (withActions && note) t.appendChild(el("small", null, note));
    li.appendChild(t);
    if (r.state === "connected" || r.state === "account") { var tk = el("span", "tk"); tk.innerHTML = TICK; li.appendChild(tk); }
    else if (r.state === "found") li.appendChild(el("span", "foundtag", "Found. Plays through Home Assistant."));
    else if (withActions && r.step && r.step.action === "matter_code") {
      // Matter: the box is in the row, so it is one step on this screen
      li.classList.add("inline");
      var inp = el("input", "minput"); inp.id = "cn-matter-code"; inp.placeholder = "Type its code"; inp.inputMode = "numeric"; inp.autocomplete = "off"; inp.maxLength = 40;
      inp.setAttribute("aria-label", "Matter code");
      var go = el("button", "act", "Connect"); go.type = "button"; go.id = "cn-matter-go";
      go.addEventListener("click", function () {
        say("cn-status", "Connecting. This can take a minute...");
        go.disabled = true;
        job("/api/smart/matter", { code: inp.value }).then(function () { mark("matter", "connected"); paint(); say("cn-status", "Connected."); },
          function (e) { go.disabled = false; say("cn-status", e.message); });
      });
      inp.addEventListener("keydown", function (ev) { if (ev.key === "Enter") go.click(); });
      li.appendChild(inp); li.appendChild(go);
    }
    else if (withActions && r.step) {
      var b = el("button", "act", r.step.label); b.type = "button";
      b.addEventListener("click", function () { act(r, li, b); });
      li.appendChild(b);
    }
    return li;
  }
  // the account's detail ("12 events") reads as "Calendar, 12 events" on the done screen
  function doneTitle(r) { return r.kind === "calendar" && r.detail && /^\d+ events?$/.test(r.detail) ? r.name + ", " + r.detail : r.title; }

  function paint() {
    var ul = $("cn-list"); ul.textContent = "";
    rows.forEach(function (r) { ul.appendChild(rowEl(r, true)); });
    $("cn-looking").hidden = true;
    var waiting = rows.filter(function (r) { return r.state === "needs_step"; }).length;
    if (!rows.length) say("cn-status", "Nothing found on your Wi-Fi. Check this computer is on the home Wi-Fi.");
    else if (ran && waiting) say("cn-status", waiting === 1 ? "One small step left. Do it now, or skip it." : waiting + " small steps left. Do them now, or skip them.");
    else say("cn-status", "");
    say("cn-go-text", ran ? "Done" : "Connect everything");
  }

  function scan() {
    ran = false; busy = true;
    $("cn-looking").hidden = false; say("cn-looking", "Looking on your Wi-Fi...");
    $("cn-list").textContent = "";
    say("cn-status", "");
    return job("/api/connect/scan").then(function (r) { rows = (r && r.things) || []; busy = false; paint(); },
      function (e) { busy = false; $("cn-looking").hidden = false; say("cn-looking", e.message); });
  }

  function mark(kind, state) { rows.forEach(function (r) { if (r.kind === kind) { r.state = state; r.counted = state === "connected" || state === "account"; r.step = null; } }); }

  // One small step for the ones that need it
  function act(r, li, btn) {
    var a = r.step && r.step.action;
    if (a === "ha_sign_in") {
      btn.disabled = true; btn.textContent = "Waiting for you to sign in...";
      api("/api/connect/run", { kind: r.kind }).then(function () { waitHa(r); }, function (e) { btn.disabled = false; btn.textContent = r.step.label; say("cn-status", e.message); });
    } else if (a === "airtouch") {
      btn.disabled = true; btn.textContent = "Connecting...";
      api("/api/connect/run", { kind: r.kind }).then(function (res) {
        btn.disabled = false; btn.textContent = r.step.label;
        if (res && res.status === "connected") { mark(r.kind, "connected"); paint(); }
        else if (window.CouchSmart) window.CouchSmart.open("connect", "airtouch");   // the Smart home card: add it by address
      }, function (e) { btn.disabled = false; btn.textContent = r.step.label; say("cn-status", e.message); });
    } else if (a === "hue_press_button") {
      btn.disabled = true; btn.textContent = "Press the button now...";
      job("/api/connect/hue").then(function () { mark(r.kind, "connected"); paint(); },
        function (e) { btn.disabled = false; btn.textContent = r.step.label; say("cn-status", e.message); });
    }
  }
  function waitHa(r) {
    clearTimeout(pollT);
    var t0 = Date.now();
    (function tick() {
      api("/api/smart/state").then(function (s) {
        if (s.ha) { mark(r.kind, "connected"); paint(); return; }
        if (Date.now() - t0 > 10 * 60 * 1000 || document.querySelector('section[data-step="connect"]').hidden) return;
        pollT = setTimeout(tick, 1500);
      }, function () {});
    })();
  }

  // Connect everything: what needs nothing is connected; the ones with a step keep their button
  $("cn-go").addEventListener("click", function () {
    if (busy) return;
    if (ran) return finish();
    busy = true; $("cn-go").disabled = true; say("cn-status", "Connecting...");
    if (window.CouchApp && window.CouchApp.autoHelper) window.CouchApp.autoHelper();   // the helper comes on with the first Connect
    var todo = rows.filter(function (r) { return r.state === "found" || (r.kind === "airtouch" && r.state === "needs_step"); });
    (function next(i) {
      if (i >= todo.length) {
        ran = true; busy = false; $("cn-go").disabled = false; paint();
        if (!rows.some(function (r) { return r.state === "needs_step"; })) finish();
        return;
      }
      api("/api/connect/run", { kind: todo[i].kind }).then(function (res) {
        if (todo[i].kind === "airtouch" && res && res.status === "connected") mark("airtouch", "connected");
        next(i + 1);
      }, function () { next(i + 1); });
    })(0);
  });
  $("cn-skip").addEventListener("click", function () { clearTimeout(pollT); show(back === "connect" ? "done" : "done"); });

  // 07: the count is only what is truly connected or from the account
  function finish() {
    clearTimeout(pollT);
    var n = rows.filter(function (r) { return r.counted; }).length;
    say("cd-title", "All set. Your TV has " + n + " thing" + (n === 1 ? "" : "s") + " connected.");
    var ul = $("cd-list"); ul.textContent = "";
    rows.filter(function (r) { return r.counted; }).forEach(function (r) { var c = {}; for (var k in r) c[k] = r[k]; c.title = doneTitle(r); ul.appendChild(rowEl(c, false)); });
    rows.filter(function (r) { return r.state === "found"; }).forEach(function (r) { ul.appendChild(rowEl(r, false)); });
    var a = $("cd-editor"), url = editorUrl();
    a.href = url || "#"; a.hidden = !url;
    show("connect-done");
  }
  function editorUrl() { return window.CouchApp ? window.CouchApp.editorUrl() : ""; }
  $("cd-home").addEventListener("click", function () { if (window.CouchApp) window.CouchApp.home(); else show("done"); });

  // the screen scans each time it is shown (from the finish of a setup, or the Connect everything tile)
  var sec = document.querySelector('section[data-step="connect"]');
  new MutationObserver(function () { if (!sec.hidden && !busy) scan(); }).observe(sec, { attributes: true, attributeFilter: ["hidden"] });

  window.CouchConnect = {
    open: function (from) { back = from || "done"; show("connect"); },
    editorUrl: editorUrl
  };
})();
