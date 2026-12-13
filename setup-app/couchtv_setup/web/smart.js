// The Smart home step (Phase 2 lane B, 28 Nov 2026; smarthome.py on the computer, mockups in couch-tv/coord/mockups-1128/B).
// Self-contained like tidy.js: it shows its own sections and goes back where it came from. Everything from the network goes on the
// page with textContent, never as HTML. No token or key ever reaches this page: the computer keeps them until they are locked in the account.
(function () {
  "use strict";
  var KEY = (document.querySelector('meta[name="setup-key"]') || {}).content;
  var $ = function (id) { return document.getElementById(id); };
  var back = "done", S = null, haWait = null, lastBase = "";

  function api(path, body) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Setup-Key": KEY }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) { var err = new Error(j.error || "That did not work. Try again."); err.code = j.code; throw err; } return j; }); });
  }
  function job(path, body) {
    return api(path, body).then(function () {
      return new Promise(function (resolve, reject) {
        (function tick() {
          api("/api/job").then(function (j) {
            if (j.running) return setTimeout(tick, 700);
            if (j.error) { var err = new Error(j.error); err.code = j.code; return reject(err); }
            resolve(j.result);
          }, reject);
        })();
      });
    });
  }
  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }
  function say(id, t) { $(id).textContent = t || ""; }
  function sayWithTrust(id, e, base, retry) {
    var box = $(id);
    box.textContent = e && e.message ? e.message : "";
    if (e && e.code === "tls_pin_mismatch" && base) {
      box.appendChild(document.createTextNode(" "));
      var b = el("button", "link", "Trust the new certificate");
      b.type = "button";
      b.addEventListener("click", function () {
        b.disabled = true;
        api("/api/smart/ha-trust-new", { base: base }).then(retry, function (err) { say(id, err.message); });
      });
      box.appendChild(b);
    }
  }
  function show(step) { document.querySelectorAll("section").forEach(function (s) { s.hidden = s.dataset.step !== step; }); window.scrollTo(0, 0); var h = document.querySelector('section[data-step="' + step + '"] h1'); if (h) { h.tabIndex = -1; h.focus({ preventScroll: true }); } }

  function state() { return api("/api/smart/state").then(function (s) { S = s; return s; }); }

  // ---- 1. what was found (mockup 09): one row each, one action each ----
  var COLOUR = { ha: "#18BCF2", hue: "#6B4BCF", at: "#11804B", mt: "#14131A", so: "#14131A", cc: "#44424C", ap: "#5F5D67" };
  var SPEAKERS = [];   // Sonos, Chromecast and AirPlay found by the Connect everything scan: shown as Found, never as connected
  function row(ico, cls, title, sub, found, btn, onClick, done) {
    var li = el("li", "shrow" + (done ? " done" : ""));
    var ic = el("span", "shico " + cls, ico); if (COLOUR[cls]) ic.style.background = COLOUR[cls]; li.appendChild(ic);
    var g = el("div", "grow"); g.appendChild(el("b", null, title)); if (sub) g.appendChild(el("small", null, sub)); li.appendChild(g);
    if (btn) { var b = el("button", "act", btn); b.type = "button"; b.addEventListener("click", onClick); li.appendChild(b); }
    else if (done) { var t = el("span", "tk"); t.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12l5 5 9-10"/></svg>'; li.appendChild(t); }
    else if (found) li.appendChild(el("span", "foundtag", "Found"));
    return li;
  }
  function accountHa() { var h = S && S.account && S.account.ha; return !!(h && h.connected !== false); }
  function paintFound() {
    var ul = $("sh-list"); ul.textContent = "";
    var any = false;
    if (S.ha) { ul.appendChild(row("HA", "ha", "Home Assistant", S.ha.count + " things to show", true, null, null, true)); any = true; }
    else if (accountHa()) { ul.appendChild(row("HA", "ha", "Home Assistant", "In your account", true, "Connect again", function () { haConnect(lastBase); }, true)); any = true; }
    else S.ha_found.forEach(function (f) { ul.appendChild(row("HA", "ha", f.name || "Home Assistant", "", true, "Sign in once", function () { haConnect(f.base); })); any = true; });
    if (S.hue) { ul.appendChild(row("Hue", "hue", "Philips Hue", S.hue.lights.length + " lights", true, null, null, true)); any = true; }
    else S.hue_found.forEach(function (a) { ul.appendChild(row("Hue", "hue", "Philips Hue", "", true, "Press the Hue bridge button", function () { huePair(a); })); any = true; });
    if (S.air_from_ha) { ul.appendChild(row("AC", "at", "Air con", "From Home Assistant", true, null, null, true)); any = true; }
    else if (S.airtouch) { ul.appendChild(row("AT", "at", "AirTouch 5 air con", S.airtouch.zones.length ? S.airtouch.zones.length + " zones" : "", true, null, null, true)); any = true; }
    else if (!S.air_from_ha) S.airtouch_found.forEach(function (a) { ul.appendChild(row("AT", "at", "AirTouch 5 air con", "", true, "Connect", function () { atUse(a); })); any = true; });
    SPEAKERS.forEach(function (sp) { ul.appendChild(row(sp.icon, sp.kind === "sonos" ? "so" : sp.kind === "chromecast" ? "cc" : "ap", sp.title, "", true, null, null, false)); any = true; });
    var m = S.matter || {};
    var mrow = row("M", "mt", "Matter devices", m.waiting ? m.waiting + " waiting" : "", false, null, null);
    var minp = el("input", "minput"); minp.id = "sh-matter-inline"; minp.placeholder = "Type its code"; minp.inputMode = "numeric"; minp.autocomplete = "off"; minp.maxLength = 40; minp.setAttribute("aria-label", "Matter code");
    var mgo = el("button", "act", "Connect"); mgo.type = "button"; mgo.id = "sh-matter-inline-go";
    mgo.addEventListener("click", function () { $("sh-matter-code").value = minp.value; matterAdd(); minp.value = ""; });
    minp.addEventListener("keydown", function (ev) { if (ev.key === "Enter") mgo.click(); });
    mrow.appendChild(minp); mrow.appendChild(mgo); ul.appendChild(mrow);
    $("sh-looking").hidden = true;
    say("sh-status", any ? "" : "Nothing found. Check this computer is on the home Wi-Fi, or add it by address.");
    $("sh-at-label").hidden = !!S.air_from_ha;   // the air con is already there: no AirTouch to ask for
    $("sh-next").disabled = !(S.ha || S.hue || S.airtouch);
  }
  function look() {
    $("sh-looking").hidden = false; say("sh-looking-text", "Finding your smart home on this Wi-Fi...");
    $("sh-list").textContent = "";
    return job("/api/smart/find").then(function () { return job("/api/connect/scan").catch(function () { return { things: [] }; }); })
      .then(function (r) { SPEAKERS = ((r && r.things) || []).filter(function (t) { return t.state === "found"; }); return state(); })
      .then(paintFound, function (e) { say("sh-looking-text", e.message); });
  }

  // ---- 2. sign in ----
  function haConnect(base) {
    lastBase = base || lastBase;
    $("sh-ha-base").value = lastBase || "http://homeassistant.local:8123";
    say("sh-ha-status", "");
    show("smart-ha");
    api("/api/smart/ha-start", { base: lastBase }).then(waitHa, function (e) { say("sh-ha-status", e.message); $("sh-ha-tokbox").open = true; });
  }
  function waitHa() {
    clearTimeout(haWait);
    var t0 = Date.now();
    (function tick() {
      state().then(function (s) {
        if (s.ha) { show("smart"); paintFound(); say("sh-status", "Home Assistant is connected."); return; }
        if (Date.now() - t0 > 10 * 60 * 1000) { say("sh-ha-wait", "Still waiting. Use a token instead, below."); return; }
        if (document.querySelector('section[data-step="smart-ha"]').hidden) return;
        haWait = setTimeout(tick, 1500);
      });
    })();
  }
  function haToken() {
    say("sh-ha-status", "Checking...");
    var base = $("sh-ha-base").value.trim(), tok = $("sh-ha-token");
    job("/api/smart/ha-token", { base: base, token: tok.value.trim() }).then(function () {
      tok.value = "";
      return state();
    }).then(function () { show("smart"); paintFound(); say("sh-status", "Home Assistant is connected."); }, function (e) { sayWithTrust("sh-ha-status", e, base, haToken); });
  }

  // ---- Hue, AirTouch, Matter ----
  var hueAddr = "";
  function huePair(a) {
    hueAddr = a || hueAddr;
    show("smart-hue"); say("sh-hue-status", ""); say("sh-hue-wait", "Waiting for the button");
    job("/api/smart/hue", { address: hueAddr }).then(function () { return state(); }).then(function () { show("smart"); paintFound(); say("sh-status", "Hue is connected."); },
      function (e) { say("sh-hue-wait", "Waiting"); say("sh-hue-status", e.message); });
  }
  function atUse(a) {
    say("sh-status", "Reading the AirTouch zones...");
    job("/api/smart/airtouch", { address: a }).then(function () { return state(); }).then(function () { paintFound(); say("sh-status", "AirTouch is connected."); }, function (e) { say("sh-status", e.message); });
  }
  function matterAdd() {
    say("sh-matter-status", "Adding. This can take a minute...");
    job("/api/smart/matter", { code: $("sh-matter-code").value }).then(function () { $("sh-matter-code").value = ""; say("sh-matter-status", "Connected. It shows on TVs the Couch TV Helper looks after."); say("sh-status", "Matter device connected."); },
      function (e) { say("sh-matter-status", e.message); });
  }

  // ---- 3. rooms for each TV ----
  function rooms() {
    show("smart-rooms");
    say("sh-rooms-note", ""); say("sh-save-status", "");
    var box = $("sh-tvs"); box.textContent = "";
    state().then(function (s) {
      if (!s.account) { say("sh-rooms-note", s.account_error || "Link Couch TV Setup to your account first, then come back here."); $("sh-save").disabled = true; return; }
      var tvs = s.account.tvs || [];
      if (!tvs.length) { say("sh-rooms-note", "Your account has no TVs. Set up a TV first."); $("sh-save").disabled = true; return; }
      if (!s.account.trusted) say("sh-rooms-note", "To save keys, open Setup from the website's Set up my TV button on this computer.");
      $("sh-save").disabled = false;
      tvs.forEach(function (tv) { box.appendChild(tvCard(tv, s.choices)); });
    });
  }
  function had(tv, id) {
    var r = tv.room;
    if (!r) return true;   // no room yet: the whole house to start with
    var all = [].concat(r.climate || [], r.zones || [], r.lights || [], r.speakers || []);
    return all.indexOf(id) >= 0;
  }
  function tvCard(tv, ch) {
    var c = el("div", "card flat shtv"); c.dataset.tv = tv.id;
    var h = el("div", "tvh"); h.appendChild(el("span", "tvico")); var hd = el("div"); hd.appendChild(el("b", null, tv.name || "TV")); var sub = el("small"); hd.appendChild(sub); h.appendChild(hd); c.appendChild(h);
    var lab = el("label", null, "Room name"); var inp = el("input"); inp.value = (tv.room && tv.room.label) || ""; inp.maxLength = 30; inp.className = "sh-label"; lab.appendChild(inp); c.appendChild(lab);
    var sum = el("p", "shsum");
    function count() {
      var air = c.querySelectorAll('input[data-g="air"]'), on = c.querySelectorAll('input[data-g="air"]:checked');
      var allOn = c.querySelectorAll("input[type=checkbox]:checked").length === c.querySelectorAll("input[type=checkbox]").length;
      sub.textContent = allOn ? "Sees the whole house" : (inp.value.trim() || "Some rooms") + " only";
      sum.textContent = air.length ? "Sees " + on.length + " of " + air.length + " air con rooms" + (on.length < air.length ? ". Guests only reach their own room." : "") : "No air con found.";
      c.classList.toggle("on", !allOn);
    }
    [["air", "Air con"], ["lights", "Lights"], ["speakers", "Speakers"]].forEach(function (g) {
      var items = ch[g[0]] || [];
      if (!items.length) return;
      c.appendChild(el("h3", "shgrp", g[1]));
      items.forEach(function (it) {
        var l = el("label", "tick"), cb = el("input"); cb.type = "checkbox"; cb.dataset.g = g[0]; cb.value = it.id; cb.checked = had(tv, it.id);
        cb.addEventListener("change", count);
        l.appendChild(cb); l.appendChild(document.createTextNode(" " + it.name + " ")); l.appendChild(el("small", null, it.area ? it.area + ", " + it.from : it.from));
        c.appendChild(l);
      });
    });
    inp.addEventListener("input", count);
    c.appendChild(sum); count();
    return c;
  }
  function save() {
    var tvs = [];
    document.querySelectorAll("#sh-tvs .shtv").forEach(function (c) {
      var picks = { air: [], lights: [], speakers: [] };
      c.querySelectorAll("input[type=checkbox]:checked").forEach(function (cb) { picks[cb.dataset.g].push(cb.value); });
      tvs.push({ tv_id: c.dataset.tv, label: c.querySelector(".sh-label").value.trim(), picks: picks });
    });
    say("sh-save-status", "Saving to your account...");
    $("sh-save").disabled = true;
    job("/api/smart/save", { tvs: tvs }).then(function (r) {
      var ul = $("sh-done-list"); ul.textContent = "";
      var tick = function (t) { var li = el("li"); var i = el("span", "tick-icon sm"); i.innerHTML = '<svg aria-hidden="true"><use href="#check"/></svg>'; li.appendChild(i); li.appendChild(document.createTextNode(t)); ul.appendChild(li); };
      if (r.saved && r.saved.length) tick(r.saved.join(" and ") + (r.saved.length > 1 ? " keys are" : " key is") + " locked in your account");
      document.querySelectorAll("#sh-tvs .shtv").forEach(function (c) { tick(c.querySelector("b").textContent + ": " + c.querySelector("small").textContent.toLowerCase().replace(/^sees/, "sees")); });
      if (r.helper) tick("Hue and AirTouch are on the Couch TV Helper on this computer");
      if (r.helper_ha) tick("Home Assistant is on the Couch TV Helper too, for the Samsung, LG and other TVs it looks after");
      show("smart-done");
    }, function (e) { say("sh-save-status", e.message); }).then(function () { $("sh-save").disabled = false; });
  }

  // from "link": opened by the website, so Done ends Setup and the person goes back to the editor tab (no TV setup to go back to).
  // kind: the card to open first (ha, pool, airtouch, hue, matter; pool comes from Home Assistant).
  function toEditor() {
    api("/api/quit").then(function () {}, function () {}).then(function () {
      try { window.close(); } catch (e) {}
      show("closed");
      var a = $("closed-editor"); if (a && window.CouchConnect) { a.href = window.CouchConnect.editorUrl(); a.hidden = !a.href; }
    });
  }
  function leave() { if (back === "link") toEditor(); else show(back); }
  // Done: something connected and not saved yet goes on to the rooms for each TV (that is what saves it to the account); else it leaves.
  function finish() { if (S && (S.ha || S.hue || S.airtouch) && S.account) rooms(); else leave(); }
  function card(kind) {
    if (kind === "ha" || kind === "pool") { var f = S.ha_found[0]; if (f && !S.ha) haConnect(f.base); else { show("smart-ha"); say("sh-ha-wait", "Type your Home Assistant address, then connect"); $("sh-ha-tokbox").open = true; $("sh-ha-base").focus(); } }
    else if (kind === "hue") { var h = S.hue_found[0]; if (h && !S.hue) huePair(h); else { $("sh-addr-box").open = true; $("sh-hue-addr").focus(); } }
    else if (kind === "airtouch") { var a = S.airtouch_found[0]; if (a && !S.airtouch && !S.air_from_ha) atUse(a); else if (!S.air_from_ha) { $("sh-addr-box").open = true; $("sh-at-addr").focus(); } }
    else if (kind === "matter") { var mi = $("sh-matter-inline"); if (mi) mi.focus(); }
  }
  function open(from, kind) {
    back = from || "done"; show("smart");
    $("sh-looking").hidden = false;
    state().then(function () { return look(); }).then(function () { card(kind); });
  }

  $("sh-again").addEventListener("click", look);
  $("sh-skip").addEventListener("click", leave);
  $("sh-next").addEventListener("click", rooms);
  $("sh-ha-open").addEventListener("click", function () { haConnect(lastBase); });
  $("sh-ha-token-go").addEventListener("click", haToken);
  $("sh-ha-addr-go").addEventListener("click", function () { haConnect($("sh-ha-addr").value.trim()); });
  $("sh-hue-addr-go").addEventListener("click", function () { huePair($("sh-hue-addr").value.trim()); });
  $("sh-at-addr-go").addEventListener("click", function () { atUse($("sh-at-addr").value.trim()); });
  $("sh-hue-again").addEventListener("click", function () { huePair(); });
  $("sh-hue-skip").addEventListener("click", function () { show("smart"); });
  $("sh-matter-go").addEventListener("click", matterAdd);
  $("sh-save").addEventListener("click", save);
  $("sh-done0").addEventListener("click", finish);
  function haTok2() {
    say("sh-status", "Checking...");
    var base = $("sh-ha-addr").value.trim();
    job("/api/smart/ha-token", { base: base, token: $("sh-ha-tok2").value.trim() }).then(function () { $("sh-ha-tok2").value = ""; return state(); })
      .then(function () { paintFound(); say("sh-status", "Home Assistant is connected."); }, function (e) { sayWithTrust("sh-status", e, base, haTok2); });
  }
  $("sh-ha-tok2-go").addEventListener("click", haTok2);
  $("sh-done").addEventListener("click", leave);
  var go = $("smart-go"); if (go) go.addEventListener("click", function () { open("connect"); });
  window.CouchSmart = { open: open, finish: finish };
})();
