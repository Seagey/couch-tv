// The live settings menu: a panel at the side of the home, to change a setting while looking at what it changes (app.js,
// "the live settings menu"). It draws the panel and moves in it. The settings, their words and what they do are app.js's
// own Home settings rows; app.js also has what they change on screen, saves, and gives this file the keys.
//
// It is loaded the first time it is opened, and closing it takes all of it out of the page. Moving writes to two rows and
// nothing else. Only transform and opacity move, on three layers: the panel, the row in hand and the ring. Its glass is a
// picture of what is behind it, drawn once: nothing is blurred while anything moves.
(function () {
  "use strict";
  // the parts, their words (i18n.js), what on the home they are, and their settings (keys of the rows in app.js;
  // "#look", "#show" are this file's own)
  var PARTS = [
    { id: "music", word: "np_show", icon: "note", el: "#np.on",
      keys: ["now-playing", "spotify-card-width", "spotify-wide-card", "spotify-card-style", "spotify-align", "spotify-mini-align", "spotify-mini-art", "spotify-separate-row",
        "spotify-show-app", "spotify-title-mode", "spotify-adaptive-tint", "spotify-sync-colors", "spotify-waveform"] },
    { id: "pop", word: "spotify_pop_up", icon: "expand", el: ".mp-pop",
      keys: ["spotify-pop-up", "spotify-pop-style", "spotify-pop-layout", "spotify-pop-size", "spotify-pop-position", "spotify-pop-animation", "spotify-pop-title-scroll"] },
    { id: "clock", word: "clock", icon: "moon", el: ".scene.on .gclock", or: "#time", keys: ["show-clock", "clock", "clock-seconds", "clock-style", "digits"] },
    { id: "dock", word: "tune_dock", icon: "apps", el: "#grid", keys: ["dock-mac", "dock-liquid", "glass-icons", "glass-focus", "icon-style"] },
    { id: "kw", word: "keep_watching", icon: "rewind", el: "#shelf-section .shelf-clip", free: "#shelf .focus", keys: ["keep-watching", "kw-posters", "moving-tiles"] },
    { id: "bg", word: "tune_bg", icon: "look", keys: ["#look", "scene:", "scene-secs", "glass", "glass-amount", "christmas-look"] },
    { id: "saver", word: "ambient_head", icon: "screen_off", keys: ["#show", "smart-idle-on", "smart-idle-home"] }
  ];
  var LOOKS = ["night", "oled", "classic", "loop"];
  var REPEAT_MS = 170, REST_MS = 1300;   // a held left or right goes on this often; the whole panel is back this long after a change

  var H = null, D = document, html = D.documentElement;
  var root = null, ring, panel, box, hand, bg, head, count, clip, list, foot;
  var parts, si, ri, inRows, rows, cells, tops, clipH, clipAt, scroll, lookAt, note;
  // what was changed here: the value it had, how many steps on it is now, and the order it was changed in
  var first, steps, order, wrote;   // wrote: which settings that wrote (app.js tuneWrote)
  var pos, picKey, lastTurn, restT, ringT, thumbT, laterT, jumpT, freshT;

  function t(k, v) { return H.t(k, v); }
  function esc(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
  // rem as app.css sets it (100vw / 120 * --text-scale), as app.js remPx works it out: Android's WebView
  // reports the root's font size as at least its 8 px minimum, above a small screen's rem (#636).
  function rem() { var s = parseFloat(html.style.getPropertyValue("--text-scale")); return innerWidth / 120 * (s > 0 ? s : 1); }
  function rtl() { return html.dir === "rtl"; }
  function each(l, f) { Array.prototype.forEach.call(l, f); }
  function drop(e) { if (e && e.parentNode) e.parentNode.removeChild(e); }
  function text(e, s) { if (e.textContent !== s) e.textContent = s; }

  // ---------------- the rows ----------------
  function stateOf(r) { return r.kind === "check" ? String(!!r.checked) : r.kind === "slider" ? String(r.level) : r.key === "#look" ? H.look() : String(r.value); }
  function rowsOf(p) {
    var out = H.rows(p.id, p.keys);
    if (p.id === "bg" && H.looks()) {   // a design has its own
      var now = H.look(), at = lookAt || now;
      out.unshift({ key: "#look", kind: "cycle", label: t("look_head"), value: t("look_" + at), more: at !== now ? t("tune_apply") : "" });
    }
    if (p.id === "saver") out.unshift({ key: "#show", kind: "action", label: t("tune_show"), value: t("tune_show_sub") });
    return out;
  }
  // stay: on the same setting, also when a row above it came or went
  function load(stay) {
    var key = stay && rows[ri] ? rows[ri].key : "";
    rows = rowsOf(parts[si]);
    for (var i = 0; key && i < rows.length; i++) if (rows[i].key === key) { ri = i; break; }
    ri = Math.max(0, Math.min(ri, rows.length - 1));
  }
  function items() {
    if (inRows) return rows;
    var l = parts.map(function (p) { return { key: p.id, kind: "part", label: t(p.word), icon: p.icon }; });
    if (order.length) l.push({ key: "undo", kind: "part", label: t("tune_undo"), value: t("tune_changed", { n: order.length }), icon: "repeat" });
    return l;
  }
  function at() { return inRows ? ri : si; }

  // ---------------- changing a value ----------------
  // no longer changed: what it wrote goes back to how it was, but not what another change here still needs
  function forget(key, state) {
    var mine = wrote[key] || [];
    delete first[key]; delete steps[key]; delete wrote[key];
    order = order.filter(function (k) { return k !== key; });
    if (state) state.order = order;
    if (!order.length) { H.undone(state || null); return; }
    H.restore(mine.filter(function (p) { return !order.some(function (k) { return (wrote[k] || []).indexOf(p) >= 0; }); }), state);
  }
  function noteChange(key, was, by) {
    if (first[key] === undefined) { first[key] = was; steps[key] = 0; order.push(key); }
    steps[key] += by;
  }
  function use(r, by) { if (r.kind === "slider") r.adjust(by); else r.act(by); }
  function find(l, key) { for (var i = 0; i < l.length; i++) if (l[i].key === key) return l[i]; return null; }

  function change(by) {
    var r = rows[ri], was, now;
    if (!r || r.key === "#show") return;
    if (r.key === "#look") {   // only named here: OK switches to it
      lookAt = LOOKS[(LOOKS.indexOf(lookAt || H.look()) + by + LOOKS.length) % LOOKS.length];
      if (lookAt === H.look()) lookAt = null;
      load(true); draw(); return;
    }
    was = stateOf(r);
    var before = H.now();
    use(r, by);
    var w = H.wrote(before);
    H.changed(r.key);
    load(true);
    now = find(rows, r.key);
    if (now && stateOf(now) === was) { note = H.message() || ""; draw(); return; }   // an end of the slider, or the last scene that is on
    noteChange(r.key, was, by);
    wrote[r.key] = (wrote[r.key] || []).concat(w.filter(function (p) { return (wrote[r.key] || []).indexOf(p) < 0; }));
    if (now && first[r.key] === stateOf(now)) forget(r.key);   // back where it was: not a change any more
    changed(r.key);
  }
  function changed(key) {
    note = "";
    clearTimeout(ringT); ring.className = "tn-ring";   // it may no longer be round what it was
    H.part(parts[si].id, key);
    skin(); draw(); inHand(); later();
  }
  // back to the value from before, in one step however far it is
  function putBack(key, p) {
    var r = find(rowsOf(p), key), was = first[key], by = steps[key], w = wrote[key];
    if (!r) return false;
    if (stateOf(r) !== was) { use(r, -by || 1); H.changed(key); }
    forget(key);
    r = find(rowsOf(p), key);
    if (!r || stateOf(r) === was) return true;
    first[key] = was; steps[key] = by; wrote[key] = w; order.push(key);   // refused (the last scene that is on): still a change
    return false;
  }
  function undoOne() {
    var r = rows[ri];
    if (!r || first[r.key] === undefined) return;
    if (r.key === "#look") { forget(r.key, saved()); return; }
    var done = putBack(r.key, parts[si]);
    load(true); changed(r.key);
    if (!done) { note = H.message() || ""; around(); }
  }
  function undoAll() {
    if (first["#look"] !== undefined) { first = {}; steps = {}; order = []; wrote = {}; inRows = false; H.undone(saved()); return; }
    // the last change first. A row that is not there now comes back with another one, so what is left is tried again
    for (var n = 0; n < 4 && order.length; n++) order.slice().reverse().forEach(function (key) {
      for (var i = 0; i < parts.length; i++) if (parts[i].keys.indexOf(key.indexOf("scene:") === 0 ? "scene:" : key === "spotify-show-card" ? "now-playing" : key) >= 0) { putBack(key, parts[i]); return; }
    });
    var left = order.length;   // a row that is not there any more (music from somewhere else has another one)
    first = {}; steps = {}; order = []; wrote = {};
    if (left) { inRows = false; H.undone(saved()); return; }   // the page starts again on the settings from before
    H.undone(null);
    si = 0;
    skin(); draw(); later();
  }
  // where the menu is, for after the page has started again
  function saved() { return { part: inRows ? parts[si].id : "", key: inRows && rows[ri] ? rows[ri].key : "", first: first, steps: steps, order: order, wrote: wrote }; }

  // ---------------- drawing the rows ----------------
  function rowHTML(r) {
    var turns = r.kind !== "check" && r.kind !== "part" && r.kind !== "action", val = r.kind === "check" ? "" : r.value;
    return (r.icon ? '<span class="tn-ic">' + (H.icons[r.icon] || "") + "</span>" : "") +
      (r.thumb ? '<span class="tn-pic"><img alt="" decoding="async" data-src="' + esc(r.thumb) + '"></span>' : "") +
      (turns ? '<span class="tn-go">' + "‹" + "</span>" : "") +
      '<span class="tn-w"><b>' + esc(r.label) + "</b>" + (val ? "<small>" + esc(val) + (r.more ? "<br>" + esc(r.more) : "") + "</small>" : "") + "</span>" +
      (r.kind === "check" ? '<span class="tn-mark">' + (r.checked ? H.icons.check : "") + "</span>" : turns ? '<span class="tn-go">' + "›" + "</span>" : "");
  }
  function draw() {
    var l = items(), now = at(), same = cells.length === l.length, i, c, r, s;
    for (i = 0; same && i < l.length; i++) same = cells[i].key === l[i].key;
    if (!same) {
      list.innerHTML = ""; tops = null;
      cells = l.map(function (r, i) {
        var e = D.createElement("div");
        e.id = "tune-" + i;
        list.appendChild(e);
        return { key: r.key, el: e, html: "", cls: "" };
      });
    }
    for (i = 0; i < l.length; i++) {
      c = cells[i]; r = l[i]; s = rowHTML(r);
      if (c.html !== s) {
        var img = c.el.querySelector("img[src]"), src = img && img.getAttribute("src");
        c.html = s; c.el.innerHTML = s; tops = null;
        if (src && src === r.thumb) c.el.querySelector("img").src = src;
        c.el.setAttribute("role", r.kind === "check" ? "menuitemcheckbox" : "menuitem");
        if (r.kind === "check") c.el.setAttribute("aria-checked", r.checked ? "true" : "false");
        c.el.setAttribute("aria-label", [r.label, r.kind === "check" ? t(r.checked ? "on" : "off") : r.value, r.more].filter(Boolean).join(", "));
      }
      look(c, i === now, r.kind !== "part" && first[r.key] !== undefined);
    }
    text(head, inRows ? t(parts[si].word) : t("tune_title"));
    around();
  }
  function look(c, on, ch) {
    var s = "tn-row" + (on ? " focus" : "") + (ch ? " ch" : "");
    if (c.cls === s) return;
    c.cls = s; c.el.className = s;
    if (on) { c.el.setAttribute("aria-current", "true"); list.setAttribute("aria-activedescendant", c.el.id); } else c.el.removeAttribute("aria-current");
  }
  // the words and the place in the list that go with the row the remote is on
  function around() {
    var part = parts[si], id = inRows && part.id;
    text(count, inRows ? "\u2066" + (ri + 1) + " / " + rows.length + "\u2069" : t("tune_sub"));
    text(foot, note ? note : !inRows ? t("tune_foot") : id === "pop" && !H.popOn() ? t("tune_off") : ((id === "music" || id === "pop") && H.sample() ? t("tune_sample_foot") + " " : "") + t("tune_foot_row"));
    reveal();
    H.say();
  }
  function reveal() {
    var c = cells[at()];
    if (!c) return;
    if (!tops) {   // measured once for a list, and again when words in it changed
      tops = cells.map(function (x) { return [x.el.offsetTop, x.el.offsetHeight]; });
      clipH = clip.clientHeight; clipAt = clip.offsetTop; tops.all = list.offsetHeight;
    }
    var y = tops[at()][0], h = tops[at()][1], edge = h * 0.8, to = scroll;
    if (y - edge < to) to = y - edge;
    else if (y + h + edge > to + clipH) to = y + h + edge - clipH;
    to = Math.round(Math.max(0, Math.min(to, tops.all - clipH)));
    if (to !== scroll) { scroll = to; list.style.transform = "translateY(" + -to + "px)"; }
    clearTimeout(thumbT);
    thumbT = setTimeout(thumbs, 120);
  }
  // only the pictures that can be seen are loaded, once the list is still
  function thumbs() {
    if (!root || !tops) return;
    each(list.querySelectorAll("img[data-src]"), function (im) {
      for (var e = im; e.parentNode !== list;) e = e.parentNode;
      var i = Array.prototype.indexOf.call(list.children, e);
      if (tops[i] && tops[i][0] < scroll + clipH + 80 && tops[i][0] + tops[i][1] > scroll - 80) { im.src = im.getAttribute("data-src"); im.removeAttribute("data-src"); }
    });
  }
  // while a value changes only its own row stays, so the panel hides nothing. That row is a copy in its own layer:
  // the panel fades as one thing.
  function inHand() {
    var c = cells[at()];
    clearTimeout(restT);
    reveal();
    hand.className = "tn-hand " + c.cls;
    hand.innerHTML = c.el.innerHTML;
    hand.style.transform = "translateY(" + (clipAt + tops[at()][0] - scroll) + "px)";
    root.classList.add("adj");
    restT = setTimeout(calm, REST_MS);
  }
  function calm() { clearTimeout(restT); if (root) root.classList.remove("adj"); }

  // ---------------- where the panel is ----------------
  // free: only what has to stay in sight beside the panel, when that is less than the whole of it
  function rectOf(p, free) {
    var e = p.id === "pop" && !H.popShown() ? null : free && p.free ? D.querySelector(p.free) : p.el ? D.querySelector(p.el) || (p.or && D.querySelector(p.or)) : null, r, g;
    if (!e) return null;
    if (p.id === "pop") return e.offsetWidth ? { l: e.offsetLeft, t: e.offsetTop, r: e.offsetLeft + e.offsetWidth, b: e.offsetTop + e.offsetHeight } : null;   // where it goes: it may still be on its way
    r = e.getBoundingClientRect();
    if (p.id === "clock") { g = D.createRange(); g.selectNodeContents(e.querySelector(".fill") || e); g = g.getBoundingClientRect(); if (g.width) r = g; }   // the digits, not their box
    return r.width && r.height ? { l: Math.max(8, r.left), t: Math.max(8, r.top), r: Math.min(innerWidth - 8, r.right), b: Math.min(innerHeight - 8, r.bottom) } : null;
  }
  // At the side where the page's lines end, or at the other one when it would lie on what is being changed.
  function place(now) {
    if (!root) return;
    panel.classList.toggle("slim", inRows && parts[si].id === "pop");
    var w = panel.offsetWidth, h = panel.offsetHeight, edge = 1.875 * rem(), y = Math.round((innerHeight - h) / 2), a = inRows ? rectOf(parts[si], true) : null;
    var sides = [Math.round(innerWidth - w - edge), Math.round(edge)], over = function (x) {
      return a ? Math.max(0, Math.min(a.r, x + w) - Math.max(a.l, x)) * Math.max(0, Math.min(a.b, y + h) - Math.max(a.t, y)) : 0;
    };
    if (rtl()) sides.reverse();
    // nothing to keep in sight (switched off just now, say): it stays at the side it is at
    var k = a ? (over(sides[1]) < over(sides[0]) - 400 ? 1 : 0) : inRows && pos ? pos.k : 0, x = sides[k];
    if (pos && pos.x === x && pos.y === y && pos.w === w) return;
    var go = function () { pos = { x: x, y: y, w: w, h: h, k: k }; panel.style.transform = "translate(" + x + "px," + y + "px)"; photo(true); };
    clearTimeout(jumpT);
    if (now || !pos || pos.k === k) { panel.classList.remove("away"); go(); return; }
    // to the other side: out, over, in. It never flies across the home.
    panel.classList.add("away");
    jumpT = setTimeout(function () { if (!root) return; go(); void panel.offsetWidth; panel.classList.remove("away"); }, 120);
  }
  // what is measured on the home waits until the change is on screen, so the press itself stays quick
  function later() { clearTimeout(laterT); laterT = setTimeout(function () { place(); }, 60); }
  function showRing() {
    var a = parts[si] && rectOf(parts[si]), p = 6;   // none on the last row, which puts everything back
    clearTimeout(ringT);
    if (!a || parts[si].id === "pop") { ring.className = "tn-ring"; return; }
    ring.style.width = Math.round(a.r - a.l + 2 * p) + "px"; ring.style.height = Math.round(a.b - a.t + 2 * p) + "px";
    ring.style.transform = "translate(" + Math.round(a.l - p) + "px," + Math.round(a.t - p) + "px)";
    ring.className = "tn-ring on";
    ringT = setTimeout(function () { if (root) ring.className = "tn-ring"; }, 900);
  }
  function ringSoon() { clearTimeout(ringT); ring.className = "tn-ring"; ringT = setTimeout(showRing, 90); }   // a held arrow measures nothing

  // ---------------- what the panel is made of ----------------
  // The same as the TV's own dock and menus (tune.css .sk-*). The glass ones have a picture behind them: at 1/s of the
  // screen, blurred by so many px (at 1920), more colour, a = how much its tint covers, add = the light the tint adds.
  var GLASS = {
    liquid: { s: 2, blur: 3, sat: 1.5, a: 0.24, bend: true }, clear: { s: 4, blur: 36, sat: 1.85, a: 0.2, add: 24 },
    frost: { s: 4, blur: 28, sat: 1.7, a: 0.32 }, menu: { s: 4, blur: 28, sat: 1.7, a: 0.6 }, xmas: { s: 4, blur: 28, sat: 1.7, a: 0.44 }
  };
  var AMOUNT = [1, 1.45, 1.22, 1, 0.56, 0.22];   // how clear the glass is (Home settings, 1 to 5), as a share of the blur
  var skinNow = "";
  function material() {
    var c = html.classList;
    if (c.contains("lighter") || c.contains("old-engine") || c.contains("high-contrast")) return "solid";
    if (c.contains("theme-oled")) return "oled";
    if (c.contains("theme-loop")) return "loop";
    if (c.contains("dock-liquid") && c.contains("theme-night")) return "liquid";
    if (c.contains("theme-christmas")) return "xmas";
    return c.contains("glass-lite") ? "lite" : c.contains("glass") ? "clear" : c.contains("theme-night") ? "frost" : "menu";
  }
  function skin() {
    var m = material();
    if (m !== skinNow) { root.classList.remove("sk-" + skinNow); root.classList.add("sk-" + m); skinNow = m; }
    photo();
  }
  function photo(now) {
    if (!root || !pos) return;
    var g = GLASS[skinNow], p = g && H.photo(), mine = root, go = function (im) { if (root === mine && GLASS[skinNow] === g) try { paint(im, g, now); } catch (e) { noPhoto(); } };
    if (!p) { noPhoto(); return; }
    if (typeof p === "string") { var im = new Image(); im.onload = function () { go(im); }; im.src = p; }
    else if (p.complete && p.naturalWidth) go(p);
    else p.addEventListener("load", function f() { p.removeEventListener("load", f); if (root === mine) photo(now); });
  }
  function noPhoto() { picKey = ""; bg.classList.remove("pic"); each(bg.querySelectorAll("canvas"), drop); }
  function paint(im, m, now) {
    var key = [skinNow, H.amount(), im.currentSrc || im.src, pos.x, pos.y, pos.w, pos.h].join("|");
    if (key === picKey) return;
    picKey = key;
    var u = innerWidth / 1920, s = m.s * u, c = D.createElement("canvas"), w = c.width = Math.round(pos.w / s), h = c.height = Math.round(pos.h / s);
    var g = c.getContext("2d", { willReadFrequently: true }), k = Math.max(innerWidth / im.naturalWidth, innerHeight / im.naturalHeight), iw = im.naturalWidth * k, ih = im.naturalHeight * k;
    var x = ((innerWidth - iw) / 2 - pos.x) / s, y = ((innerHeight - ih) / 2 - pos.y) / s, blur = m.blur * (skinNow === "clear" ? AMOUNT[H.amount()] || 1 : 1) * u / s;
    g.drawImage(im, x, y, iw / s, ih / s);
    if ("filter" in g) { g.filter = "blur(" + blur + "px) saturate(" + m.sat + ")"; g.drawImage(im, x, y, iw / s, ih / s); g.filter = "none"; }
    // White words have to be easy to read on it: as dark as the brightest parts need, and no darker. A photo from
    // another place cannot be read here, so that one is made dark enough for any.
    var dark = 0.6;
    try {
      var d = g.getImageData(0, 0, w, h), q = d.data, l = [], i;
      for (i = 0; i < q.length; i += 4 * 37) l.push(0.2126 * q[i] + 0.7152 * q[i + 1] + 0.0722 * q[i + 2]);
      l.sort(function (a, b) { return a - b; });
      dark = Math.max(0, 1 - 80 / Math.max(1, l[Math.floor(l.length * 0.97)] * (1 - m.a) + (m.add || 0)));
      if (m.bend) { bend(q, w, h, 2 * rem() / s, 2.1 * rem() / s, 1.9 * rem() / s); g.putImageData(d, 0, 0); }
    } catch (e) {}
    if (dark) { g.fillStyle = "rgba(20,18,26," + dark.toFixed(3) + ")"; g.fillRect(0, 0, w, h); }
    var old = bg.querySelectorAll("canvas"), jump = now || !old.length || root.className.indexOf(" on") < 0;
    c.style.opacity = jump ? 1 : 0;
    bg.insertBefore(c, bg.firstChild.nextSibling && old.length ? old[old.length - 1].nextSibling : bg.firstChild);
    bg.classList.add("pic");
    if (jump) { each(old, drop); return; }
    void c.offsetWidth; c.style.opacity = 1;
    setTimeout(function () { each(old, drop); }, 620);
  }
  // The rim of thick clear glass, as on the liquid dock (liquid-edge.js): near the edge every point shows what is a
  // little further in. r: the corners, band: how wide the rim is, by: how far it reaches in.
  function bend(q, w, h, r, band, by) {
    var src = new Uint8ClampedArray(q), hw = w / 2, hh = h / 2;
    for (var j = 0; j < h; j++) for (var i = 0; i < w; i++) {
      if (i > band && i < w - band && j > band && j < h - band) { i = Math.floor(w - band); continue; }
      var px = i + 0.5, py = j + 0.5, qx = Math.abs(px - hw) - (hw - r), qy = Math.abs(py - hh) - (hh - r), nx = 0, ny = 0, e, n;
      if (qx > 0 && qy > 0) { n = Math.sqrt(qx * qx + qy * qy) || 1; e = r - n; nx = qx / n; ny = qy / n; }
      else if (qx > qy) { e = r - qx; nx = 1; } else { e = r - qy; ny = 1; }
      if (e >= band) continue;
      if (px < hw) nx = -nx;
      if (py < hh) ny = -ny;
      var f = 1 - Math.max(0, e) / band, fx = Math.max(0, Math.min(w - 1.01, i - nx * f * f * by)), fy = Math.max(0, Math.min(h - 1.01, j - ny * f * f * by));
      var a = Math.floor(fx), b = Math.floor(fy), o = (b * w + a) * 4, z = (j * w + i) * 4, o2 = o + w * 4;
      fx -= a; fy -= b;
      for (var v = 0; v < 3; v++) q[z + v] = (src[o + v] * (1 - fx) + src[o + 4 + v] * fx) * (1 - fy) + (src[o2 + v] * (1 - fx) + src[o2 + 4 + v] * fx) * fy;
    }
  }

  // ---------------- opening, moving, closing ----------------
  function build() {
    root = D.createElement("div");
    root.id = "tune";
    root.innerHTML = '<div class="tn-ring"></div><div class="tn-panel" role="dialog" aria-modal="true"><div class="tn-box"><div class="tn-bg"><i></i><u></u></div>' +
      '<div class="tn-head"><b></b><small></small></div><div class="tn-clip"><div class="tn-list" role="menu"></div></div><div class="tn-foot" role="status"></div></div><div class="tn-hand" aria-hidden="true"></div></div>';
    var q = function (c) { return root.querySelector(c); };
    ring = q(".tn-ring"); panel = q(".tn-panel"); box = q(".tn-box"); hand = q(".tn-hand"); bg = q(".tn-bg"); head = q(".tn-head b"); count = q(".tn-head small");
    clip = q(".tn-clip"); list = q(".tn-list"); foot = q(".tn-foot");
    panel.setAttribute("aria-label", t("tune_title"));
    D.body.appendChild(root);
  }
  // host: what app.js does for it. id: the part to start in. was: saved() from before the page started again
  function open(host, id, was) {
    if (root) return;
    H = host;
    parts = PARTS.filter(function (p) { return H.has(p.id, p.keys); });
    si = ri = scroll = lastTurn = 0; inRows = false; rows = []; cells = []; tops = pos = lookAt = null; picKey = skinNow = note = "";
    first = was && was.first || {}; steps = was && was.steps || {}; order = was && was.order || []; wrote = was && was.wrote || {};
    build();
    for (var i = 0; id && i < parts.length; i++) if (parts[i].id === id) { si = i; inRows = true; }
    if (inRows) {
      H.part(parts[si].id, was && was.key || "");
      load();
      for (i = 0; was && i < rows.length; i++) if (rows[i].key === was.key) ri = i;
      H.part(parts[si].id, rows[ri] ? rows[ri].key : "");
    }
    draw(); skin(); place(true);
    void panel.offsetWidth;
    root.classList.add("on");
    ringSoon();
  }
  function close() {
    if (!root) return;
    [restT, ringT, thumbT, laterT, jumpT, freshT].forEach(clearTimeout);
    var gone = root;
    gone.classList.remove("on");
    setTimeout(function () { drop(gone); }, 180);
    root = ring = panel = box = hand = bg = head = count = clip = list = foot = H = null;   // nothing of it is kept
    parts = rows = cells = tops = first = steps = order = wrote = null;
  }
  function enter() {
    inRows = true; ri = 0; scroll = 0; note = ""; lookAt = null;
    list.style.transform = "";
    load();
    H.part(parts[si].id, rows[0] ? rows[0].key : "");
    load(true);
    draw(); later(); ringSoon();
  }
  function back() {
    if (!inRows) return false;
    calm();
    inRows = false; scroll = 0; note = ""; lookAt = null;
    list.style.transform = "";
    H.part("", "");
    draw(); later();
    return true;
  }
  function to(i) {
    var was = cells[at()];
    i = Math.max(0, Math.min(items().length - 1, i));
    if (i === at()) return false;
    calm();
    if (inRows) {
      ri = i;
      if (lookAt) { lookAt = null; load(); draw(); }
      H.part(parts[si].id, rows[ri].key);
    } else si = i;
    note = "";
    look(was, false, was.cls.indexOf(" ch") > 0);
    look(cells[i], true, cells[i].cls.indexOf(" ch") > 0);
    around();
    if (!inRows) ringSoon();
    return true;
  }
  // dx: 1 is on, -1 is back, in both writing directions (app.js turns them round)
  function move(dx, dy, held) {
    if (!root) return;
    if (dy) { to(at() + dy); return; }
    if (!inRows) { if (dx > 0 && !held) ok(); return; }
    var now = Date.now();
    if (held && now - lastTurn < REPEAT_MS) return;
    lastTurn = now;
    change(dx);
  }
  function ok() {
    if (!root) return;
    if (!inRows) { if (si < parts.length) enter(); else undoAll(); return; }
    var r = rows[ri];
    if (!r) return;
    if (r.key === "#show") { H.saver(); return; }
    if (r.key === "#look") {
      if (!lookAt) { change(1); return; }
      var next = lookAt;
      noteChange("#look", H.look(), 1);
      wrote["#look"] = ["look"];
      if (first["#look"] === next) forget("#look", saved()); else H.setLook(next, saved());
      return;
    }
    change(1);
  }
  window.CouchTune = {
    open: open, close: close, move: move, ok: ok, back: back, hold: function () { if (root && inRows) undoOne(); }, place: function () { later(); },
    // the music on the home changed: other rows and another line at the bottom may go with it
    fresh: function () { clearTimeout(freshT); freshT = setTimeout(function () { if (root && inRows) { load(true); draw(); later(); } }, 60); }, photo: function () { photo(); },
    // a pointer: the row under it (-1 none), and going there
    at: function (el) { for (; el && el.parentNode !== list; el = el.parentNode) if (el === root) return -1; return el && list ? Array.prototype.indexOf.call(list.children, el) : -1; },
    point: function (i) { return root ? to(i) : false; }
  };
})();
