// Frost: the Night look's glass drawn once per scene instead of every frame (lane L, 28 Nov 2026).
//
// The dock and the Keep watching cards are frosted glass: a backdrop-filter (blur 1.75rem, saturate 170%)
// over the scene. A backdrop filter is worked out again on every frame that anything on the screen moves,
// and on a 2 GB TV that is most of the cost of moving the focus (an Android TV 12 emulator, 2 cores, CPU 8x
// slower: 28 frames a second along the dock, 42 with no glass at all). The scene under the glass holds still
// between scene changes, so the same picture can be drawn once: the part of the scene under each panel is
// cut out, blurred and saturated the same way (its edges mirrored, as the browser does), small, and shown as
// the panel's own background under its tint. Measured against the live glass in Chromium at 1920x1080: the
// same to within 1 level of 255 inside the panels, a few pixels of rounded corner a little different.
// While the cards slide, each one shows the blurred band of the scene behind the row, held still on the screen.
// The live blur stays whenever the picture could differ: while a scene fades, with a scene clip, the depth zoom,
// ambient weather, the Glass setting, Lighter home (no blur at all), a design's own glass, an old engine, or
// anything the drawing does not understand. Any error leaves the live blur.
(function () {
  "use strict";
  var root = document.documentElement;
  // The dock and the Keep watching cards (the owner approved the cards on 28 Nov 2026): on an Android
  // TV 12 emulator (WebView 91) that takes the focus moving along the dock from 41 to 52 frames a second. The glass itself
  // matches; the small app logos on the cards are vectors (app-logos.js), so they stay sharp.
  var PANELS = "#grid, #shelf .ncard";
  var gen = 0, timer = 0, drawn = [], fading = false, panels = 0;

  // Off where the live blur must stay: not the Night look, or something under the glass moves or is not drawn here
  function allowed() {
    var c = root.classList;
    if (!EDGE || !c.contains("theme-night") || c.contains("lighter") || c.contains("glass") || c.contains("old-engine") ||
        c.contains("depth-zoom") || c.contains("has-video") || c.contains("aerial-mode") || c.contains("np-sync-colors") || c.contains("theme-loop") || c.contains("amb-fx")) return false;
    if (document.querySelector("#scenes .scene.on .svid.playing")) return false;
    return true;
  }

  // "blur(28px) saturate(1.7)" (or blur alone): [radius in px, saturation]; null for anything else
  function parseGlass(s) {
    var m = /^blur\(([\d.]+)px\)(?:\s+saturate\(([\d.]+)\))?$/.exec((s || "").trim());
    return m ? [parseFloat(m[1]), m[2] ? parseFloat(m[2]) : 1] : null;
  }
  // a vertical gradient of colour stops, as getComputedStyle writes it, drawn on the canvas; false if it is something else
  function vgrad(ctx, str, w, h) {
    if (!str || str === "none") return true;
    var m = /^linear-gradient\((?:(?:180deg|to bottom),\s*)?(rgba?\(.*)\)$/.exec(str);
    if (!m) return false;
    var stops = m[1].split(/,\s*(?![^(]*\))/), g = ctx.createLinearGradient(0, 0, 0, h);
    for (var i = 0; i < stops.length; i++) {
      var c = /^(rgba?\([^)]*\))\s*([\d.]+%)?$/.exec(stops[i]);
      if (!c) return false;
      g.addColorStop(c[2] ? parseFloat(c[2]) / 100 : i / (stops.length - 1), c[1]);
    }
    ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
    return true;
  }
  function canvas(w, h) { var c = document.createElement("canvas"); c.width = Math.max(1, Math.round(w)); c.height = Math.max(1, Math.round(h)); return c; }

  // the scene showing and the scrim, as the page draws them under the home, at 1/s of the screen
  function backdrop(sc, s) {
    var W = innerWidth / s, H = innerHeight / s, b = canvas(W, H), y = b.getContext("2d");
    if (!("filter" in y)) return null;
    y.fillStyle = getComputedStyle(document.body).backgroundColor;
    y.fillRect(0, 0, b.width, b.height);
    var parts = sc.children;
    for (var i = 0; i < parts.length; i++) {
      var el = parts[i], cs = getComputedStyle(el);
      if (cs.display === "none" || cs.visibility === "hidden" || el.classList.contains("gclock")) continue;
      if (cs.transform !== "none" || +cs.opacity !== 1) return null;
      y.filter = cs.filter && cs.filter !== "none" ? cs.filter : "none";
      if (el.tagName === "IMG") {
        if (!el.getAttribute("src")) continue;
        if (!el.complete || !el.naturalWidth) return null;
        var r = Math.max(b.width / el.naturalWidth, b.height / el.naturalHeight), dw = el.naturalWidth * r, dh = el.naturalHeight * r;
        y.drawImage(el, (b.width - dw) / 2, (b.height - dh) / 2, dw, dh);
      } else if (el.tagName === "DIV") {
        if (!vgrad(y, cs.backgroundImage, b.width, b.height) || (cs.backgroundColor !== "rgba(0, 0, 0, 0)" && cs.backgroundColor !== "transparent")) return null;
      } else return null;   // a clip, or anything new: not drawn here
      y.filter = "none";
    }
    var scrim = document.querySelector(".scrim");
    if (scrim && getComputedStyle(scrim).display !== "none" && !vgrad(y, getComputedStyle(scrim).backgroundImage, b.width, b.height)) return null;
    return b;
  }
  // a panel's box on the screen, without its own transform (a focused card is a little bigger)
  // (read, never written: a focused card's scale is about its middle, so the middle stays and the size is its own);
  // null for a turn or a 3D move
  function boxOf(el) {
    var r = el.getBoundingClientRect(), tf = getComputedStyle(el).transform;
    if (!tf || tf === "none") return { left: r.left, top: r.top, width: r.width, height: r.height };
    var m = /^matrix\(([^,]+), ([^,]+), ([^,]+), ([^,]+), ([^,]+), ([^)]+)\)$/.exec(tf);
    if (!m || Math.abs(+m[2]) > 1e-6 || Math.abs(+m[3]) > 1e-6) return null;
    var w = el.offsetWidth, h = el.offsetHeight, cx = r.left + r.width / 2 - +m[5], cy = r.top + r.height / 2 - +m[6];
    return { left: cx - w / 2, top: cy - h / 2, width: w, height: h };
  }
  function overlaps(a, b) { return a.left < b.right && b.left < a.left + a.width && a.top < b.bottom && b.top < a.top + a.height; }

  // one panel's picture: its part of the scene, edges mirrored, blurred and saturated, at 1/s
  // How the browser fills in past a panel's edges before it blurs: Chrome 129 (September 2024) and newer mirror the
  // picture (the CSS spec, blink-dev "Update CSS backdrop-filter to use mirror edgeMode"); older ones repeat the edge
  // pixels. Anything else (no Chrome version to read): null, the live blur stays.
  function edgeMode(ua) {
    var m = /Chrom(?:e|ium)\/(\d+)/.exec(ua || "");   // also HeadlessChrome
    return m ? (+m[1] >= 129 ? "mirror" : "clamp") : null;
  }
  var EDGE = edgeMode(navigator.userAgent);

  function frostOf(b, r, glass, s) {
    var x = r.left / s, y = r.top / s, w = Math.max(1, Math.round(r.width / s)), h = Math.max(1, Math.round(r.height / s));
    var cut = canvas(w, h);
    cut.getContext("2d").drawImage(b, -x, -y);
    var P = Math.ceil(glass[0] * 3 / s), m = canvas(w + 2 * P, h + 2 * P), mg = m.getContext("2d");
    if (EDGE === "clamp") {   // the edge rows and columns stretched outwards, the corners from the corner pixels
      mg.drawImage(cut, P, P);
      mg.drawImage(cut, 0, 0, 1, h, 0, P, P, h); mg.drawImage(cut, w - 1, 0, 1, h, P + w, P, P, h);
      mg.drawImage(m, 0, P, w + 2 * P, 1, 0, 0, w + 2 * P, P); mg.drawImage(m, 0, P + h - 1, w + 2 * P, 1, 0, P + h, w + 2 * P, P);
    } else {
      var nx = Math.ceil(P / w), ny = Math.ceil(P / h);
      for (var kx = -nx; kx <= nx; kx++) for (var ky = -ny; ky <= ny; ky++) {
        var fx = kx % 2 !== 0, fy = ky % 2 !== 0;
        mg.setTransform(fx ? -1 : 1, 0, 0, fy ? -1 : 1, P + kx * w + (fx ? w : 0), P + ky * h + (fy ? h : 0));
        mg.drawImage(cut, 0, 0);
      }
    }
    var o = canvas(w, h), z = o.getContext("2d");
    z.filter = "blur(" + glass[0] / s + "px)" + (glass[1] !== 1 ? " saturate(" + glass[1] + ")" : "");
    z.drawImage(m, -P, -P);
    return o;
  }

  // ---- Keep watching on the move ----
  // Every card is the same size and the row moves by whole steps, so a card always comes to rest in one of a few
  // places: each place's picture is drawn once per scene, for whichever card rests there. While the row moves, a card
  // shows the blurred band of the scene behind the whole row instead, on a strip inside it (app.css, .fzw) that slides
  // the other way with the row's own start, time and curve. So the glass holds still on the screen, as the live blur
  // does, and nothing is blurred or drawn again. Before, every slide brought the live blur back for the dock and all
  // the cards: on a TCL 65C745 (Mali-G52, Android 12, WebView 158, 1920x1080) 59.9 frames a second along the first
  // three cards, 37.6 with the row sliding on every press.
  var row = null, next = null, goTimer = 0;   // { left, step, top, width, height, tint, urls: { place: url }, band: url }
  function shiftOf(tf) {   // the row's own sideways move in px, as app.js writes it or as computed; null for anything else
    if (!tf || tf === "none") return 0;
    var m = /^translateX\((-?[\d.]+)px\)$/.exec(tf) || /^matrix\(1, 0, 0, 1, (-?[\d.]+), 0\)$/.exec(tf);
    return m ? +m[1] : null;
  }
  function toGo() {   // how far the row still has to slide (0 at rest)
    var el = document.getElementById("shelf");
    if (!el) return 0;
    var to = shiftOf(el.style.transform), at = shiftOf(getComputedStyle(el).transform);
    return to === null || at === null ? null : to - at;
  }
  function track() {   // the row's own slide, as the browser runs it (one before Chrome 84 cannot tell)
    var el = document.getElementById("shelf");
    return (el && el.getAnimations ? el.getAnimations() : []).filter(function (a) { return a.transitionProperty === "transform"; })[0];
  }
  function near(a, b) { return Math.abs(a - b) <= 0.5; }
  function rowOf(cards) {   // the places of a row of cards ({ r, tint } each); null if they are not all alike and evenly spaced
    if (cards.length < 2) return null;
    var a = cards[0].r, step = cards[1].r.left - a.left;
    if (Math.abs(step) < a.width) return null;
    for (var i = 0; i < cards.length; i++) {
      var r = cards[i].r;
      if (!near(r.width, a.width) || !near(r.height, a.height) || !near(r.top, a.top) || !near(r.left, a.left + i * step) || cards[i].tint !== cards[0].tint) return null;
    }
    return { left: a.left, step: step, top: a.top, width: a.width, height: a.height, tint: cards[0].tint, urls: {}, band: "" };
  }
  function placeAt(p, left) { var k = Math.round((left - p.left) / p.step); return near(left, p.left + k * p.step) ? k : null; }
  function letGo(url) { if (url) setTimeout(function () { try { URL.revokeObjectURL(url); } catch (e) {} }, 3000); }
  function letRowGo(p) { if (p) { letGo(p.band); for (var k in p.urls) letGo(p.urls[k]); } }
  function bare(el) { var w = el.__fzw; if (w) { el.__fzw = null; if (w.parentNode) w.parentNode.removeChild(w); } }
  // card el rests in place k, or still has go px to slide there with the row (an: the row's own slide): that place's
  // picture, and the strip. A card more than a step off the screen has any picture, and a strip only to cross the screen.
  // The strip's slide is made from the row's: left to itself it starts a frame late when a press turns the row on its way
  function place(el, k, go, an) {
    var url = row.urls[k], left = row.left + k * row.step, from = left - (go || 0);
    var strip = row.band && (url || (Math.min(left, from) < innerWidth && Math.max(left, from) + row.width > 0));
    if (!url) for (var j in row.urls) { url = row.urls[j]; break; }
    if (el.__fz !== url) { el.__fz = url; el.style.setProperty("--fz", 'url("' + url + '")'); }
    if (!strip) { bare(el); return; }
    var w = el.__fzw;
    if (!w || w.parentNode !== el) {
      w = el.__fzw = document.createElement("div"); w.className = "fzw"; w.setAttribute("aria-hidden", "true");
      w.appendChild(document.createElement("div")).className = "fzs";
      el.appendChild(w);
    }
    var b = w.firstChild;
    if (b.__band !== row.band) { b.__band = row.band; b.style.backgroundImage = 'url("' + row.band + '")'; }
    b.style.transform = "translateX(" + -left + "px)";
    if (b.__an) b.__an.cancel();
    b.__an = go ? b.animate([{ transform: "translateX(" + -from + "px)" }, { transform: b.style.transform }], an.effect.getTiming()) : null;
    if (go && an.startTime !== null) b.__an.startTime = an.startTime;
  }
  // the row set off: every card to the place it is going to; false (the live blur) if one of them has no picture there
  function slide() {
    var go = row && root.classList.contains("frost") ? toGo() : null, an = go ? track() : null, to = [];
    if (go === null || (go && !an)) return false;
    for (var i = 0; i < drawn.length; i++) {
      if (!drawn[i].card) continue;
      var r = boxOf(drawn[i].el), k = r && placeAt(row, r.left + go);
      if (r === null || k === null || (!row.urls[k] && r.left + go < innerWidth && r.left + go + row.width > 0)) return false;
      to.push([drawn[i], k]);
    }
    to.forEach(function (c) { place(c[0].el, c[1], go, an); c[0].r.left = row.left + c[1] * row.step; });
    root.classList.add("fz-go");
    clearTimeout(goTimer);
    goTimer = setTimeout(rest, 400);
    return true;
  }
  // other cards in the row (a show came, went, moved on or went first): a picture belongs to a place, not to a show, so
  // where the cards stand in the same places each gets its place's picture at once. Back from a show this is the usual
  // change, and the live blur and a whole new drawing came with it. False (both again) if anything stands elsewhere
  function refit() {
    var go = row && !fading && root.classList.contains("frost") && allowed() ? toGo() : null, to = [];
    if (go === null) return false;
    var els = [].slice.call(document.querySelectorAll(PANELS));
    for (var i = 0; i < els.length; i++) {
      if (!els[i].classList.contains("ncard")) continue;
      var r = boxOf(els[i]), k = r && placeAt(row, r.left + go);
      if (r === null || k === null || !near(r.top, row.top) || !near(r.width, row.width) || !near(r.height, row.height) ||
          (!row.urls[k] && r.left + go < innerWidth && r.left + go + row.width > 0)) return false;
      to.push({ el: els[i], r: r, card: true, k: k });
    }
    panels = els.length;
    drawn = drawn.filter(function (d) { return !d.card; }).concat(to);
    to.forEach(function (d) { d.el.style.setProperty("--ft", row.tint); d.el.classList.add("fz"); });
    if (go) return slide();
    to.forEach(function (d) { place(d.el, d.k); });
    return true;
  }
  function rest() {   // the row is there: each card's own picture again. A slow box may still be sliding: then a little later
    if (track()) goTimer = setTimeout(rest, 100); else root.classList.remove("fz-go");
  }

  function clear(el) {
    el.classList.remove("fz"); bare(el); el.__fz = "";
    if (el.__fzUrl) { var u = el.__fzUrl; el.__fzUrl = ""; setTimeout(function () { try { URL.revokeObjectURL(u); } catch (e) {} }, 3000); }
  }
  function off() { gen++; root.classList.remove("frost"); }

  var draws = 0;
  function draw() {
    timer = 0;
    if (track()) { soon(100); return; }   // the row is on its way: once it is there
    draws++;
    var my = ++gen;
    try {
      if (!allowed() || fading || document.hidden) { root.classList.remove("frost"); return; }
      var sc = document.querySelector("#scenes .scene.on");
      if (!sc) { root.classList.remove("frost"); return; }
      root.classList.remove("frost");   // read each panel's own glass and tint
      var els = [].slice.call(document.querySelectorAll(PANELS)), jobs = [];
      panels = els.length;
      // a design's own background or depth picture is under every panel: the live blur
      if ([].some.call(document.querySelectorAll("#cd-bg, #cd-depth"), function (e) { return e.offsetWidth && getComputedStyle(e).display !== "none"; })) { els.forEach(clear); return; }
      // what else may be under a panel: the scene's clock, a design's added things (those panels keep the live blur)
      var clocks = [].slice.call(sc.querySelectorAll(".gclock")).concat([].slice.call(document.querySelectorAll(".cd-layer > *")))
        .filter(function (c) { return c.offsetWidth || c.offsetHeight; }).map(function (c) { return c.getBoundingClientRect(); });
      var s = 0, go = toGo();
      els.forEach(function (el) {
        var cs = getComputedStyle(el), glass = parseGlass(cs.backdropFilter || cs.webkitBackdropFilter);
        if (!glass || cs.display === "none" || cs.visibility === "hidden") { clear(el); return; }
        var r = boxOf(el), card = el.classList.contains("ncard");
        if (r && card) { if (go === null) r = null; else r.left += go; }   // where it comes to rest
        if (!r || r.width < 8 || r.height < 8 || clocks.some(function (c) { return overlaps(r, c); })) { clear(el); return; }
        jobs.push({ el: el, glass: glass, r: r, tint: cs.backgroundColor, card: card });
        // the scale: the blur stays about 7 px at the small size, so the small picture loses nothing a blur keeps
        s = Math.max(s, Math.max(1, Math.min(4, glass[0] / 7)));
      });
      if (!jobs.length) return;
      var b = backdrop(sc, s);
      if (!b) { jobs.forEach(function (j) { clear(j.el); }); return; }
      letRowGo(next);   // a drawing that a newer one overtook: never shown
      var cards = jobs.filter(function (j) { return j.card; }), now = next = cards.length === panels - 1 ? rowOf(cards) : null;
      if (now) {   // the band, and the places from a step off one side of the screen to a step off the other
        var g = cards[0].glass, box = function (x, w) { return { left: x, top: now.top, width: w, height: now.height }; };
        jobs = jobs.filter(function (j) { return !j.card; });
        jobs.push({ band: true, glass: g, r: box(0, innerWidth) });
        var past = Math.abs(now.step), one = (-now.width - past - now.left) / now.step, two = (innerWidth + past - now.left) / now.step;
        for (var k = Math.ceil(Math.min(one, two)); k <= Math.max(one, two); k++) jobs.push({ place: k, glass: g, r: box(now.left + k * now.step, now.width) });
      }
      var left = jobs.length;
      drawn = [];
      jobs.forEach(function (j) {
        var o = frostOf(b, j.r, j.glass, s);
        if (j.band) { var z = o.getContext("2d"); z.filter = "none"; z.fillStyle = cards[0].tint; z.fillRect(0, 0, o.width, o.height); }
        var done = function (url) {
          if (my !== gen) { if (url) URL.revokeObjectURL(url); return; }
          if (url && j.band) now.band = url;
          else if (url && !j.el) now.urls[j.place] = url;
          else if (url) {
            var old = j.el.__fzUrl;
            j.el.__fzUrl = url;
            j.el.style.setProperty("--ft", j.tint);
            j.el.style.setProperty("--fz", 'url("' + url + '")');
            j.el.classList.add("fz");
            drawn.push({ el: j.el, r: j.r, card: j.card });
            if (old) setTimeout(function () { try { URL.revokeObjectURL(old); } catch (e) {} }, 3000);
          }
          if (--left) return;
          letRowGo(row); row = now; next = null;
          if (row) cards.forEach(function (c) {
            if (!Object.keys(row.urls).length) { clear(c.el); return; }
            c.el.style.setProperty("--ft", row.tint);
            place(c.el, placeAt(row, c.r.left));
            c.el.classList.add("fz");
            drawn.push({ el: c.el, r: c.r, card: true });
          });
          if (drawn.length && allowed() && !fading) root.classList.add("frost");
        };
        if (o.toBlob) o.toBlob(function (blob) { done(blob ? URL.createObjectURL(blob) : ""); });
        else done("");
      });
    } catch (e) { off(); }
  }
  function soon(ms) { if (timer) clearTimeout(timer); timer = setTimeout(draw, ms == null ? 300 : ms); }

  // a panel moved or changed size since its picture was drawn
  function moved() {
    var go = toGo();
    for (var i = 0; i < drawn.length; i++) {
      var d = drawn[i];
      if (!d.el.isConnected) return true;
      var r = boxOf(d.el);
      if (r && d.card && go) r.left += go;
      if (!r || Math.abs(r.left - d.r.left) > 0.5 || Math.abs(r.top - d.r.top) > 0.5 || Math.abs(r.width - d.r.width) > 0.5 || Math.abs(r.height - d.r.height) > 0.5) return true;
    }
    return document.querySelectorAll(PANELS).length !== panels;
  }

  function start() {
    var scenes = document.getElementById("scenes");
    if (!scenes || !window.MutationObserver || !window.URL || !URL.createObjectURL) return;
    var on = null;
    // a scene starting to fade in: the live blur until the fade is over, then its picture
    new MutationObserver(function () {
      var now = scenes.querySelector(".scene.on");
      if (now === on) return;
      on = now;
      fading = true; off();
      var ms = 1700;
      try { ms = parseFloat(getComputedStyle(now || scenes).transitionDuration) * 1000 + 150 || ms; } catch (e) {}
      setTimeout(function () { fading = false; soon(0); }, ms);
    }).observe(scenes, { subtree: true, attributes: true, attributeFilter: ["class"] });
    // the look, Lighter home, the night dim (on <body>) and the rest: only these classes count (the focus
    // settling, the scene names and this file's own class come and go all the time). Home settings counts
    // too: it hides the panels, a drawing meanwhile drops their pictures, so draw again once it closes
    var KEYS = /^(theme-\w+|lighter|glass|old-engine|depth-zoom|has-video|np-sync-colors|amb-fx|night|cd|setting)$/, sig = "";
    var mine = function () { return (root.className + " " + document.body.className).split(/\s+/).filter(function (k) { return KEYS.test(k); }).sort().join(" "); };
    sig = mine();
    var classes = new MutationObserver(function () { var n = mine(); if (n !== sig) { sig = n; off(); soon(); } });
    classes.observe(root, { attributes: true, attributeFilter: ["class"] });
    classes.observe(document.body, { attributes: true, attributeFilter: ["class"] });
    // Keep watching sliding along (slide() above) or with other cards (refit()); if they cannot: the live blur, and new pictures
    var shelf = document.getElementById("shelf");
    // (this file's own --fz and --ft on a card, and the strip inside it, are changes too: those do not count)
    var strip = function (n) { return n.className === "fzw"; };
    var own = function (m) {
      if (m.type === "childList") return [].every.call(m.addedNodes, strip) && [].every.call(m.removedNodes, strip);
      return m.target.classList.contains("fz") || m.target.classList.contains("fzs");
    };
    if (shelf) new MutationObserver(function (list) {
      list = list.filter(function (m) { return !own(m); });
      if (!list.length || (list.every(function (m) { return m.type === "attributes" && m.target === shelf; }) ? slide() : refit())) return;
      if (root.classList.contains("frost")) off(); else gen++;   // (a drawing under way has the cards where they were: dropped)
      soon(450);
    })
      .observe(shelf, { subtree: true, childList: true, attributes: true, attributeFilter: ["style"] });
    if (window.ResizeObserver) {
      // (it also tells of every panel it starts to watch: a new card that refit() has dealt with needs no drawing)
      var ro = new ResizeObserver(function () { if (!root.classList.contains("frost") || moved()) soon(); }), seen = [];
      var watch = function () {
        // cards that left the page are let go, their pictures too
        seen = seen.filter(function (el) { if (el.isConnected) return true; ro.unobserve(el); clear(el); return false; });
        [].forEach.call(document.querySelectorAll(PANELS), function (el) { if (seen.indexOf(el) < 0) { seen.push(el); ro.observe(el); } });
      };
      watch();
      new MutationObserver(watch).observe(document.body, { childList: true, subtree: true });
    }
    // anything else that moved a panel: checked a moment after the remote stops
    window.addEventListener("keyup", function () { setTimeout(function () { if (moved()) { off(); soon(0); } }, 400); }, true);
    window.addEventListener("resize", function () { off(); soon(); });
    // back in view: the pictures are still right unless the scene or a panel changed meanwhile (a drawing asked for while
    // hidden drops them, see draw). Drawing them all again on every return held up a slow TV just as the home came back
    document.addEventListener("visibilitychange", function () { if (!document.hidden && (!root.classList.contains("frost") || moved())) soon(); });
    soon(1000);
  }

  window.CouchFrost = { edgeMode: edgeMode, parseGlass: parseGlass, vgrad: vgrad, shiftOf: shiftOf, rowOf: rowOf, allowed: allowed, draw: draw, off: off, draws: function () { return draws; } };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
