// The music pop-up: the song, the progress and the player's buttons over the home, opened from the Now playing card
// (spotify.pop_up, docs/CONFIG.md). It draws and moves inside the pop-up only. app.js decides when it opens, reads the
// player and sends the commands; this file knows nothing about zones, storage or Android.
//
// It has to open like a phone does, on a TV box with little memory. So it is always in the page, hidden, with the last
// song in it: everything that is measured is measured while it is hidden, and opening it only puts a class on it. Only
// transform and opacity move. Closed, it has no timer, no animation and no layer of its own.
(function () {
  "use strict";
  // a button: its icon in app.js ICONS, its words, and the other icon it can change to
  var ACTS = {
    previous: ["prev", "np_prev"], rewind: ["rewind", "np_rewind"], play_pause: ["play", "np_play", "pause"],
    fast_forward: ["ff", "np_ff"], next: ["next", "np_next"],
    shuffle: ["shuffle", "np_shuffle"], repeat: ["repeat", "np_repeat", "repeatOne"], music_sleep: ["moon", "music_sleep"],
    audio_output: ["soundscape", "audio_output"], open_app: ["launch", "np_open_app"]
  };
  var MAIN = ["previous", "rewind", "play_pause", "fast_forward", "next"];
  var SMALL = ["shuffle", "repeat", "music_sleep", "audio_output", "open_app"];
  // the first of each is the default
  var PICK = {
    style: ["glass", "solid", "cover", "minimal"], layout: ["wide", "tall", "compact"], size: ["m", "s", "l"],
    position: ["center", "bottom", "left", "right"], border_color: ["soft", "white", "cover", "orange"],
    animation: ["grow", "fade", "slide", "none"], speed: ["fast", "vfast", "relaxed"],
    title_scroll: ["same", "pingpong", "continuous", "off"]
  };
  var NUM = { dim: [55, 0, 85], border_width: [2, 1, 8], radius: [36, 0, 70] };   // default, least, most
  var FLAG = { border: true, cover: true, app: true, artist: true, progress: true, up_next: true, auto_open: false };
  var SIZE = { s: 0.85, m: 1, l: 1.2 }, SPEED = { vfast: 100, fast: 160, relaxed: 280 };
  var WAIT_MS = 2500;   // how long what a press shows at once may stand without the player saying the same
  var REST_MS = 600;    // the arrows have rested on the progress bar (longer than a held arrow takes to repeat)

  function list(v, known, def) {
    if (!Array.isArray(v)) return def.slice();
    var out = v.filter(function (a, i) { return known.indexOf(a) >= 0 && v.indexOf(a) === i; });
    return out.length || !v.length ? out : def.slice();   // an empty list means no buttons, a list of nonsense does not
  }
  function norm(raw) {
    var r = raw && typeof raw === "object" ? raw : {}, o = {}, k;
    for (k in PICK) o[k] = PICK[k].indexOf(r[k]) >= 0 ? r[k] : PICK[k][0];
    for (k in NUM) o[k] = typeof r[k] === "number" && isFinite(r[k]) ? Math.round(Math.max(NUM[k][1], Math.min(NUM[k][2], r[k]))) : NUM[k][0];
    for (k in FLAG) o[k] = typeof r[k] === "boolean" ? r[k] : FLAG[k];
    o.buttons = list(r.buttons, MAIN, ["previous", "play_pause", "next"]);
    o.small_buttons = list(r.small_buttons, SMALL, ["shuffle", "repeat", "open_app"]);
    return o;
  }

  var host = {}, P = null, mode = "dots", ms = 160;
  var root = null, pop, el = {}, btns = {};
  var now = null;                 // the last report, copied: app.js changes its own object in place
  var cur = {}, on = {};          // what is written in the page now; which parts take up room in it
  var isOpen = false, shown = false, box = { x: 0, y: 0 }, sized = "", origin = "";
  var foc = "", scrub = null, scrubT = 0;
  var held = null, moveT = 0;     // a report that came in while the pop-up was opening or closing
  var pend = null, pendT = 0;     // what a press showed before the player said so
  var tickT = 0, hideT = 0, runT = 0, run = null, title = null;   // title: how far it has to move, once measured
  var idleT = 0, jobs = {}, glassKey = "", glassAsk = null, tintOf = null;

  function esc(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
  function rtl() { return document.documentElement.dir === "rtl"; }
  function ask(name, arg) { try { return typeof host[name] === "function" ? host[name](arg) : undefined; } catch (e) { return undefined; } }
  function word(k, v) { try { return host.t(k, v) || ""; } catch (e) { return ""; } }
  function seekMs() { var s = +ask("seek"); return (s > 0 ? s : 10) * 1000; }   // optional: app.js's own Skip step, in seconds
  function still() {
    if (ask("lighter")) return true;
    try { return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches); } catch (e) { return false; }
  }
  function fmt(t) { var s = Math.max(0, Math.floor((t || 0) / 1000)), r = s % 60; return Math.floor(s / 60) + ":" + (r < 10 ? "0" : "") + r; }
  function flag(node, name, want) { if (node.classList.contains(name) !== !!want) node.classList.toggle(name, !!want); }
  function text(node, key, v) { if (cur[key] !== v) { cur[key] = v; node.textContent = v; return true; } return false; }

  // ---------------- work that can wait ----------------
  // the blurred photo, the cover's colours, the title's length: one at a time, when the page has nothing else to do
  function later(job) {
    jobs[job] = 1;
    if (!idleT) idleT = window.requestIdleCallback ? window.requestIdleCallback(idle, { timeout: 400 }) : setTimeout(idle, 120);
  }
  function idle() {
    idleT = 0;
    if (!root) return;
    var j = jobs.title ? "title" : jobs.colours ? "colours" : jobs.glass ? "glass" : "";
    if (!j || (j === "glass" && isOpen && glassKey)) return;   // nobody sees the photo behind change while it is dimmed: after it closes
    delete jobs[j];
    if (j === "title") measureTitle(); else if (j === "colours") colours(); else glass();
    for (j in jobs) { later(j); break; }
  }

  // ---------------- the page part ----------------
  function button(a) {
    var d = ACTS[a], s = d[0] === "rewind" || d[0] === "ff" ? { s: seekMs() / 1000 } : null, ic = host.icons || {};
    var svg = function (k, c) { return '<i class="' + c + '" aria-hidden="true">' + (ic[k] || "") + "</i>"; };
    return '<span class="mp-b' + (a === "play_pause" ? " big" : "") + '" id="mp-' + a + '" data-act="' + a +
      '" role="button" aria-label="' + esc(word(d[1], s)) + '">' + svg(d[0], "one") + (d[2] ? svg(d[2], "two") : "") +
      (SMALL.indexOf(a) >= 0 ? "<b></b>" : "") + "</span>";
  }
  function row(cls, acts) { return acts.length ? '<div class="' + cls + '">' + acts.map(button).join("") + "</div>" : ""; }
  function build() {
    var words = (P.app ? '<div class="mp-app"></div>' : "") +
      '<div class="mp-title" dir="auto"><span class="mp-track"><span class="mp-one"></span><span class="mp-dup" aria-hidden="true"></span></span></div>' +
      (P.artist ? '<div class="mp-artist" dir="auto"></div>' : "");
    var prog = P.progress ? '<div class="mp-prog" id="mp-progress" role="slider" aria-label="' + esc(word("np_head")) +
      '" aria-valuemin="0"><span class="mp-now">0:00</span><div class="mp-bar"><div class="mp-fill"></div></div><span class="mp-dur"></span></div>' : "";
    var main = row("mp-main", P.buttons), small = row("mp-small", P.small_buttons), next = P.up_next ? '<div class="mp-next" dir="auto"></div>' : "";
    var art = P.cover ? '<div class="mp-art">' + ((host.icons || {}).note || "") + '<img alt="" decoding="async"></div>' : "";
    pop.innerHTML = '<div class="mp-back"><img class="mp-glass" alt=""><div class="mp-shade"></div></div><div class="mp-in">' +
      (P.layout === "compact" ? '<div class="mp-top">' + art + '<div class="mp-txt">' + words + "</div>" + main + "</div>" + prog + small + next
        : art + '<div class="mp-txt">' + words + prog + main + small + next + "</div>") + '</div><div class="mp-line"></div>';
    var q = function (c) { return pop.querySelector(c); };
    el = { app: q(".mp-app"), title: q(".mp-title"), track: q(".mp-track"), one: q(".mp-one"), dup: q(".mp-dup"), artist: q(".mp-artist"), prog: q(".mp-prog"),
      now: q(".mp-now"), dur: q(".mp-dur"), fill: q(".mp-fill"), next: q(".mp-next"), art: q(".mp-art"), img: q(".mp-art img"), glass: q(".mp-glass"),
      main: q(".mp-main"), small: q(".mp-small") };
    btns = {};
    P.buttons.concat(P.small_buttons).forEach(function (a) { btns[a] = q("#mp-" + a); });
    if (el.img) {
      var box = el.art;   // its own: a cover may come in after the pop-up was built again
      el.img.onload = function () { flag(box, "has", true); };
      el.img.onerror = function () { flag(box, "has", false); };
    }
  }

  function setup(p, titleMode) {
    P = norm(p);
    ms = P.animation === "none" ? 0 : SPEED[P.speed];
    mode = P.title_scroll === "same" ? (titleMode === "pingpong" || titleMode === "continuous" ? titleMode : "dots") : P.title_scroll === "off" ? "dots" : P.title_scroll;
    stopTimers();
    if (held) take(held);
    if (!root) {
      root = document.createElement("div");
      root.id = "music-pop";
      root.setAttribute("aria-hidden", "true");
      root.innerHTML = '<div class="mp-dim"></div><div class="mp-pop" role="dialog" aria-modal="true"></div>';
      pop = root.lastChild;
      root.addEventListener("click", click);
      document.body.appendChild(root);
      window.addEventListener("resize", placeAgain);
      // the words are a little wider or narrower once the page's own font is there
      if (document.fonts && document.fonts.ready && document.fonts.status !== "loaded") document.fonts.ready.then(placeAgain, function () {});
    }
    pop.setAttribute("aria-label", word("np_head"));
    root.className = "mp s-" + P.style + " l-" + P.layout + " a-" + P.animation + (P.cover ? "" : " no-art") + (P.border ? "" : " no-line") +
      (root.classList.contains("mp-warm") ? " mp-warm" : "") + (shown ? " mp-show" : "") + (isOpen ? " mp-open" : "");
    var s = root.style, px = function (n) { return (n / 19.2).toFixed(4) + "vw"; };   // px on a screen 1920 wide
    s.setProperty("--mp-ms", ms + "ms"); s.setProperty("--mp-r", px(P.radius)); s.setProperty("--mp-bw", px(P.border_width)); s.setProperty("--mp-dim", P.dim / 100);
    cur = {}; on = {}; sized = ""; tintOf = null; glassKey = "";
    build();
    paintColours(null);
    render(true);
    var f = foc; foc = "";
    focus(isOpen && usable(f) ? f : first());
    if (isOpen) opened();
    if (P.style === "glass") later("glass");
  }

  // Where it goes and how big, worked out while it is hidden (or when a song brings a part that was not there).
  function place() {
    // rem as app.js remPx works it out: the WebView reports the root font size as at least 8 px (#636)
    var W = window.innerWidth, H = window.innerHeight, ts = parseFloat(document.documentElement.style.getPropertyValue("--text-scale"));
    var rem = W / 120 * (ts > 0 ? ts : 1);
    var fs = 1.25 * rem * SIZE[P.size], w = 0, h = 0;
    for (var i = 0; i < 5; i++) {   // never taller or wider than the screen (twice is enough, unless a row of buttons wraps)
      pop.style.fontSize = fs.toFixed(2) + "px";
      w = pop.offsetWidth; h = pop.offsetHeight;
      if (h <= H * 0.93 && w <= W * 0.96) break;
      fs *= Math.min(H * 0.93 / h, W * 0.96 / w) * 0.995;
    }
    var m = Math.min(W * 70 / 1920, (H - h) / 2), n = Math.min(W * 70 / 1920, (W - w) / 2);
    box.x = Math.round(P.position === "left" ? n : P.position === "right" ? W - w - n : (W - w) / 2);
    box.y = Math.round(P.position === "bottom" ? H - h - m : (H - h) / 2);
    pop.style.left = box.x + "px"; pop.style.top = box.y + "px";
    var g = el.glass.style;   // the blurred photo is as big as the screen, behind the hole the pop-up makes in it
    g.left = -box.x + "px"; g.top = -box.y + "px"; g.width = W + "px"; g.height = H + "px";
    if (sized !== fs + " " + w) { sized = fs + " " + w; newTitle(); titleLater(); }
  }
  function placeAgain() { if (root && P) { sized = ""; place(); if (P.style === "glass") later("glass"); } }

  // ---------------- the song ----------------
  function copy(m) {
    var sp = !!m.isSpotify, app = m.app || {};
    return { sp: sp, web: !sp && m.source === "spotify", title: m.title || "", artist: m.artist || m.album || "", app: app.name || "", hasApp: !!m.app,
      art: m.art || "", dur: Math.max(0, (+m.duration || 0) * (sp || m.sample ? 1 : 1000)), playing: m.state === "playing",   // app.js: other players count in seconds
      up: m.up_next_title || "", upBy: m.up_next_artist || "", shuffle: m.shuffle || "off", repeat: m.repeat || "off",
      canShuffle: !!m.can_shuffle, canRepeat: !!m.can_repeat, actions: +m.actions || 0 };
  }
  // the buttons this player answers to (renderNp in app.js: the same bits of Android's PlaybackState)
  function can(a) {
    if (!now) return true;
    if (ask("can", a) === false) return false;
    var bits = { previous: 16, rewind: 256 | 8, play_pause: 512 | 4 | 2, fast_forward: 256 | 64, next: 32 }[a];
    if (a === "open_app") return now.sp || now.hasApp;
    if (now.web) return false;
    if (!now.sp) return a === "previous" || a === "play_pause" || a === "next";
    if (a === "shuffle") return now.canShuffle;
    if (a === "repeat") return now.canRepeat;
    return !bits || !now.actions || (now.actions & bits) !== 0;
  }
  function canSeek() { return !!(now && now.sp && now.dur > 0 && on.progress === 1 && (!now.actions || (now.actions & 256))); }

  // A part the song does not have takes no room. While the pop-up is open a part that goes keeps its room, empty, until
  // it closes: players leave out the length or a button for a moment at every new song, and the pop-up would jump.
  function part(key, node, want) {
    if (!node) return false;
    var was = on[key], v = want ? 1 : isOpen && was ? 2 : 0;
    if (was === v) return false;
    on[key] = v;
    flag(node, "no", !v); flag(node, "hid", v === 2);
    return !was !== !v;
  }
  function some(acts) { return acts.some(function (a) { return on[a]; }); }

  // Writes what is different from what the page shows, and nothing else.
  function render(all) {
    var n = now || copy({}), next = !!(pend && pend.title != null), moved = !!all, a;
    var t = next ? pend.title : n.title, by = next ? pend.artist : n.artist, up = next ? "" : n.up, playing = isPlaying(), dur = next ? 0 : n.dur;
    if (el.app) text(el.app, "app", n.app || (n.sp ? "Spotify" : word("np_head")));
    if (text(el.one, "title", t)) { newTitle(); titleLater(); }
    if (el.artist) { moved = part("artist", el.artist, by || !now || next) || moved; text(el.artist, "artist", by); }
    if (el.next) {
      moved = part("up", el.next, up || !now) || moved;
      if (up || on.up !== 2) text(el.next, "next", up ? word("np_up_next") + " " + up + (n.upBy ? " · " + n.upBy : "") : "");
    }
    if (el.prog) { moved = part("progress", el.prog, dur > 0 || !now || next) || moved; text(el.dur, "dur", dur ? fmt(dur) : ""); }
    for (a in btns) {
      moved = part(a, btns[a], can(a)) || moved;
      if (SMALL.indexOf(a) >= 0) {
        var label = a === "open_app" ? n.app : a === "shuffle" ? (n.shuffle === "smart" ? word("np_shuffle_smart_short") : "") : a === "repeat" ? "" : String(ask("text", a) || "");
        if (text(btns[a].lastChild, "t-" + a, label)) moved = true;
        if (a !== "open_app" && a !== "audio_output") pressed(a, a === "shuffle" ? n.shuffle !== "off" : a === "repeat" ? n.repeat !== "off" : !!label);
      }
    }
    if (el.main) moved = part("main", el.main, some(P.buttons)) || moved;
    if (el.small) moved = part("small", el.small, some(P.small_buttons)) || moved;
    if (btns.repeat) flag(btns.repeat, "alt", n.repeat === "one");
    if (btns.play_pause && cur.playing !== playing) {
      cur.playing = playing;
      flag(btns.play_pause, "alt", playing);
      btns.play_pause.setAttribute("aria-label", word(playing ? "np_pause" : "np_play"));
    }
    cover(n.art);
    if (moved) place();
    if (foc && !usable(foc)) focus(first());
  }
  function pressed(a, yes) {
    if (cur["on-" + a] === yes) return;
    cur["on-" + a] = yes;
    flag(btns[a], "on", yes);
    btns[a].setAttribute("aria-pressed", yes ? "true" : "false");
  }
  // the same cover is never loaded or decoded again; the old one stays until the new one is there
  function cover(art) {
    if (cur.art === art) return;
    cur.art = art;
    if (el.img) {
      if (art) el.img.src = art; else { el.img.removeAttribute("src"); flag(el.art, "has", false); }
    }
    if (P.style === "cover" || P.border_color === "cover") later("colours");
  }

  function song(m) {
    var n = m ? copy(m) : null;
    held = null;
    if (n && pend) n.echo = Date.now() - pend.at < 50;   // app.js drawing its own guess, not the player's answer
    if (n && root && (moveT || hideT)) { held = n; return; }   // a part that comes or goes would make it jump half way
    take(n);
    if (!root) return;
    if (!n) { dropPend(); if (isOpen) close(); return; }
    render();
    if (isOpen) { tick(); ticking(); }
  }
  function take(n) {
    var was = now;
    now = n; held = null;
    if (scrub != null && was && (!now || now.title !== was.title)) { clearTimeout(scrubT); scrubT = 0; scrub = null; }   // that place was in the song before
    if (now && pend && settled()) dropPend();
  }

  // ---------------- answering at once ----------------
  // A press shows its result before the player has said a word. Reports from before the press still come in for a
  // moment: those are kept, not drawn. The player's own answer ends it, or WAIT_MS without one.
  function isPlaying() { return pend && pend.playing != null ? pend.playing : !!(now && now.playing); }
  function position() {
    var p = pend && pend.pos != null ? pend.pos + (isPlaying() ? Date.now() - pend.at : 0) : +ask("position") || 0, d = now && !(pend && pend.title != null) ? now.dur : 0;
    return Math.max(0, d ? Math.min(d, p) : p);
  }
  function settled() {
    if (now.title + "\n" + now.artist !== pend.song) return true;
    if (now.echo) return false;
    var p = +ask("position") || 0;
    if (pend.skip) return p < pend.from - 1500;   // the same song from its start
    return (pend.playing == null || pend.playing === now.playing) && Math.abs(p - position()) < 3000;
  }
  function dropPend() { clearTimeout(pendT); pendT = 0; pend = null; }
  function answer(a, to) {
    if (!now) return;
    var m = held || now;   // the last word before this press, so not the answer to it
    if (held) held.echo = true;
    var p = position(), n = { song: pend && !held ? pend.song : m.title + "\n" + m.artist, at: Date.now(), pos: p, from: pend && pend.skip ? pend.from : p, skip: !!(pend && pend.skip),
      playing: pend ? pend.playing : null, title: pend ? pend.title : null, artist: pend ? pend.artist : null };
    if (a === "next" || a === "previous") {
      n.pos = 0; n.skip = true;
      if (a === "previous") n.title = n.artist = null;   // back from the song that was only guessed
      else if (m.up && !(pend && pend.skip)) { n.title = m.up; n.artist = m.upBy; }
    } else if (a === "play_pause") n.playing = !isPlaying();
    else if (a === "rewind") n.pos = Math.max(0, p - seekMs());
    else if (a === "fast_forward") n.pos = now.dur ? Math.min(now.dur, p + seekMs()) : p + seekMs();
    else if (a === "seek") n.pos = to;
    else return;
    pend = n;
    clearTimeout(pendT);
    pendT = setTimeout(function () { dropPend(); if (!moveT && !hideT) { render(); tick(); ticking(); } }, WAIT_MS);
    render(); tick(); ticking();
  }
  function send(a, v) {
    answer(a, v);
    try { if (a === "seek") host.control(a, v); else host.control(a); } catch (e) {}
  }

  // ---------------- the progress ----------------
  function tick() {
    if (!el.prog || !on.progress) return;
    var p = scrub != null ? scrub : position(), d = now && !(pend && pend.title != null) ? now.dur : 0, s = fmt(p);
    text(el.now, "now", s);
    var x = "scaleX(" + (d ? Math.min(1, p / d) : 0).toFixed(4) + ")";
    if (cur.fill !== x) { cur.fill = x; el.fill.style.transform = x; }
    if (foc === "progress" && cur.said !== s) {
      cur.said = s;
      el.prog.setAttribute("aria-valuemax", Math.round(d / 1000));
      el.prog.setAttribute("aria-valuenow", Math.round(p / 1000));
      el.prog.setAttribute("aria-valuetext", s);
    }
  }
  function ticking() {
    var want = isOpen && !!el.prog && !!on.progress && isPlaying();
    if (want === !!tickT) return;
    clearInterval(tickT);
    tickT = want ? setInterval(tick, 1000) : 0;
  }
  function seekTo(p) {
    scrub = Math.max(0, Math.min(now.dur, p));
    tick();
    clearTimeout(scrubT);
    scrubT = setTimeout(seekNow, REST_MS);
  }
  function seekNow() {
    clearTimeout(scrubT); scrubT = 0;
    if (scrub == null) return;
    var p = Math.round(scrub);
    scrub = null;
    send("seek", p);
  }

  // ---------------- a long title ----------------
  function measureTitle() {
    title = { by: 0, ms: 0 };
    if (mode === "dots" || still()) { flag(el.title, "run", false); return; }
    flag(el.title, "run", true); flag(el.title, "round", false);
    var over = el.one.offsetWidth - el.title.clientWidth, k = window.innerWidth / 1920;
    if (over <= 1) { flag(el.title, "run", false); return; }
    if (mode === "continuous") {
      el.dup.textContent = cur.title;
      flag(el.title, "round", true);
      over = Math.abs(el.dup.offsetLeft - el.one.offsetLeft);
    }
    title.by = over * (getComputedStyle(el.title).direction === "rtl" ? 1 : -1);
    title.ms = mode === "continuous" ? 1500 + over / k * 18 : 3000 + over / k * 36;
  }
  function startRun(wait) {
    clearTimeout(runT); runT = 0;
    if (mode === "dots") return;
    runT = setTimeout(function () {
      runT = 0;
      if (!isOpen || run) return;
      if (!title) measureTitle();
      if (!title.by || !el.track.animate) return;
      var to = "translateX(" + title.by.toFixed(1) + "px)", stay = "translateX(0px)";
      run = el.track.animate(mode === "continuous" ? [{ transform: stay }, { transform: stay, offset: 0.12 }, { transform: to }] :
        [{ transform: stay }, { transform: stay, offset: 0.15 }, { transform: to, offset: 0.5 }, { transform: to, offset: 0.65 }, { transform: stay }],
        { duration: Math.round(title.ms), iterations: Infinity });
    }, wait);
  }
  function stopRun() {
    clearTimeout(runT); runT = 0;
    if (run) { run.cancel(); run = null; }
  }
  function titleLater() { if (isOpen) startRun(ms + 500); else if (mode !== "dots") later("title"); }
  function newTitle() {
    stopRun(); title = null;
    flag(el.title, "run", false); flag(el.title, "round", false);
  }

  // ---------------- colours and glass ----------------
  // the cover's strongest colour (extractArtworkTint in app.js), once per cover
  function colours() {
    var art = cur.art;
    if (tintOf === art) return;
    tintOf = art;
    if (!art || !host.tint) { paintColours(null); return; }
    host.tint(art, function (rgb) {
      if (cur.art === art && root) paintColours(rgb);
      else if (tintOf === art) tintOf = null;   // another cover by now: this one is worked out again if it comes back
    });
  }
  function paintColours(rgb) {
    var c = rgb || [92, 88, 110], s = root.style;
    var lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2], k = Math.min(0.72, 95 / Math.max(1, lum));   // white words stay readable on a bright cover
    var mix = function (f) { return "rgb(" + c.map(function (v) { return Math.round(v * f); }).join(",") + ")"; };
    if (P.style === "cover") { s.setProperty("--mp-c1", mix(k)); s.setProperty("--mp-c2", mix(k * 0.42)); }
    s.setProperty("--mp-bc", P.border_color === "white" ? "#fff" : P.border_color === "orange" ? "#ff7a3d" : P.border_color === "cover" && rgb ?
      "rgb(" + c.map(function (v) { return Math.min(255, v + 70); }).join(",") + ")" : "rgba(255,255,255,0.3)");
  }

  // The glass: the photo behind the home, 48 points wide and blurred once, stretched to the size of the screen. frost.js
  // does this for the dock and the cards, sharper; here nobody can compare it with what is behind, so the smallest does.
  // An <img>, because a canvas in the page is a layer of its own. A photo the page may not read back: the plain tint.
  function glass() {
    if (P.style !== "glass") return;
    var p = ask("lighter") ? null : ask("photo");
    if (!p) { noGlass(); return; }
    if (typeof p === "string") {
      if (glassKey === p) return;
      var im = glassAsk = new Image();
      im.onload = function () { if (glassAsk === im && root) { glassAsk = null; drawGlass(im, p); } };
      im.onerror = function () { if (glassAsk === im && root) { glassAsk = null; noGlass(); } };
      im.src = p;
      return;
    }
    glassAsk = null;
    if (!p.complete) { var again = function () { p.removeEventListener("load", again); if (root && P.style === "glass") later("glass"); }; p.addEventListener("load", again); return; }
    var key = p.currentSrc || p.src || "";
    if (key && glassKey === key) return;
    if (p.naturalWidth) drawGlass(p, key); else noGlass();
  }
  function noGlass() { glassKey = ""; flag(root, "mp-photo", false); }
  function drawGlass(img, key) {
    try {
      var c = document.createElement("canvas"), W = 48, H = Math.max(8, Math.round(48 * window.innerHeight / window.innerWidth)), x = c.getContext("2d");
      c.width = W; c.height = H;
      var r = Math.max(W / img.naturalWidth, H / img.naturalHeight), w = img.naturalWidth * r, h = img.naturalHeight * r;
      x.imageSmoothingQuality = "medium";
      x.drawImage(img, (W - w) / 2, (H - h) / 2, w, h);
      if ("filter" in x) { x.filter = "blur(2px) saturate(1.5)"; x.drawImage(c, 0, 0); x.filter = "none"; }
      else { var s = document.createElement("canvas"); s.width = 12; s.height = 7; s.getContext("2d").drawImage(c, 0, 0, 12, 7); x.drawImage(s, 0, 0, W, H); }
      // a bright photo is darkened, so the white words can be read on it
      var d = x.getImageData(0, 0, W, H).data, sum = 0;
      for (var i = 0; i < d.length; i += 4) sum += 0.2126 * d[i] + 0.7152 * d[i + 1] + 0.0722 * d[i + 2];
      var dark = Math.max(0, 1 - 105 / Math.max(1, sum / (d.length / 4)));
      if (dark) { x.fillStyle = "rgba(22,20,34," + dark.toFixed(3) + ")"; x.fillRect(0, 0, W, H); }
      el.glass.src = c.toDataURL();
      glassKey = key;
      flag(root, "mp-photo", true);
    } catch (e) { noGlass(); }
  }
  function photoChanged() { if (root && P.style === "glass") later("glass"); }

  // ---------------- moving about ----------------
  // the rows, from the top down, that have something to stop on
  function acts(r) { return (r === "main" ? P.buttons : P.small_buttons).filter(usable); }
  function rows() {
    return (P.layout === "compact" ? ["main", "progress", "small"] : ["progress", "main", "small"]).filter(function (r) {
      return r === "progress" ? canSeek() : acts(r).length;
    });
  }
  function usable(f) { return f === "progress" ? canSeek() : !!(btns[f] && on[f] === 1); }
  function rowOf(f) { return f === "progress" ? "progress" : MAIN.indexOf(f) >= 0 ? "main" : "small"; }
  function firstIn(r) { return r === "progress" ? r : r === "main" && usable("play_pause") ? "play_pause" : acts(r)[0]; }
  function first() { var r = rows(); return acts("main").length ? firstIn("main") : r.length ? firstIn(r[r.length - 1]) : ""; }
  function nodeOf(f) { return f === "progress" ? el.prog : btns[f]; }
  function focus(f) {
    if (f === foc) return false;
    if (foc && nodeOf(foc)) nodeOf(foc).classList.remove("focus");
    foc = f || "";
    if (foc) { nodeOf(foc).classList.add("focus"); pop.setAttribute("aria-activedescendant", "mp-" + foc); }
    else pop.removeAttribute("aria-activedescendant");
    return true;
  }
  // dx is in reading order, as app.js's move() has it (it turns left and right round on a right to left page). The
  // progress and the player's buttons keep their place there, as on every player, so for those it is turned back.
  function move(dx, dy) {
    if (!isOpen || !foc) return false;
    var r = rowOf(foc);
    if (dy) {
      if (scrub != null) seekNow();
      var all = rows(), to = all[all.indexOf(r) + (dy > 0 ? 1 : -1)];
      return to ? focus(firstIn(to)) : false;
    }
    if (!dx) return false;
    if (r !== "small" && rtl()) dx = -dx;
    if (r === "progress") { seekTo((scrub != null ? scrub : position()) + (dx > 0 ? 1 : -1) * seekMs()); return true; }
    var l = acts(r);
    return focus(l[Math.max(0, Math.min(l.length - 1, l.indexOf(foc) + (dx > 0 ? 1 : -1)))]);
  }
  function press() {
    if (!isOpen || !foc) return;
    if (foc === "progress") { if (scrub != null) seekNow(); else send("play_pause"); return; }
    var b = btns[foc];
    if (b.animate && !still()) b.animate([{ transform: "scale(0.92)" }, { transform: "scale(1.12)" }], { duration: 140, easing: "ease-out" });
    send(foc);
  }
  // a remote with a pointer
  function click(e) {
    if (!isOpen) return;
    var under = Object.keys(btns).concat("progress").filter(function (f) {
      if (!usable(f)) return false;
      var b = nodeOf(f).getBoundingClientRect();
      return e.clientX >= b.left && e.clientX <= b.right && e.clientY >= b.top && e.clientY <= b.bottom;
    })[0];
    if (!under) return;
    focus(under);
    if (under !== "progress") { press(); return; }
    var bar = el.fill.parentNode.getBoundingClientRect();
    seekTo((e.clientX - bar.left) / bar.width * now.dur); seekNow();
  }

  // ---------------- open and close ----------------
  function warm(yes) {
    if (!root) return;
    if (yes) tick();
    flag(root, "mp-warm", yes);
  }
  function open(rect) {
    if (!root || isOpen) return;
    // it grows out of the button that opened it. Its own place is known already; half way through closing it keeps the old one
    if (rect && !shown && P.animation === "grow") {
      var o = Math.round(rect.left + rect.width / 2 - box.x) + "px " + Math.round(rect.top + rect.height / 2 - box.y) + "px";
      if (o !== origin) { origin = o; pop.style.transformOrigin = o; }
    }
    clearTimeout(hideT); hideT = 0;
    isOpen = shown = true;
    clearTimeout(moveT); moveT = setTimeout(arrived, ms + 40);
    focus(first());
    root.classList.add("mp-show", "mp-open");
    root.setAttribute("aria-hidden", "false");
    requestAnimationFrame(function () { setTimeout(opened, 0); });
  }
  // once the first frame is on its way: the time that has gone by since the last report, and the timers
  function opened() {
    if (!isOpen) return;
    tick(); ticking();
    if (!run) startRun(ms + 40);
  }
  function arrived() {
    moveT = 0;
    if (held) take(held);
    render(); tick(); ticking();
  }
  function close() {
    if (!isOpen) return;
    if (scrub != null) seekNow();
    isOpen = false;
    clearTimeout(moveT); moveT = 0;
    ticking();
    root.classList.remove("mp-open");
    clearTimeout(hideT);
    hideT = setTimeout(hidden, ms + 40);
  }
  // out of sight: stop what still moves and get everything ready for the next time
  function hidden() {
    hideT = 0; shown = false;
    root.classList.remove("mp-show");
    root.setAttribute("aria-hidden", "true");
    stopTimers();
    if (held) take(held);
    render();
    focus(first());
    if (!title) titleLater();
    if (jobs.glass) later("glass");
  }
  function stopTimers() {
    clearInterval(tickT); tickT = 0;
    clearTimeout(moveT); moveT = 0;
    clearTimeout(scrubT); scrubT = 0; scrub = null;
    dropPend(); stopRun();
  }
  // the pop-up is switched off in settings: nothing of it stays in the page
  function off() {
    if (!root) return;
    clearTimeout(hideT); hideT = 0;
    stopTimers();
    window.removeEventListener("resize", placeAgain);
    root.parentNode.removeChild(root);
    root = pop = P = null; el = {}; btns = {}; cur = {}; on = {}; jobs = {}; held = null; foc = origin = glassKey = ""; glassAsk = null;
    isOpen = shown = false;
  }

  window.MusicPop = {
    norm: norm, init: function (h) { host = h || {}; }, setup: setup, song: song, photoChanged: photoChanged, warm: warm,
    open: open, close: close, isOpen: function () { return isOpen; }, move: move, press: press, off: off
  };
})();
