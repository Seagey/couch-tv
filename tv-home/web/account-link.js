// Link this TV to your account, from the TV itself (Samsung, LG and the other web TVs; 7 Dec 2026).
// On Android the launcher keeps the link (AccountLink.kt, written by Couch TV Setup over ADB) and the page only asks
// window.TVOS.accountLinked(). A Samsung or LG has no ADB and no Setup, so here the page does what Setup does, with
// Couch TV Studio's device sign in (tools/tv-designer/server/cloud/setup.mjs):
//   POST /v1/setup/device        -> a short code and the page to press Allow on (shown big, and as a QR code)
//   POST /v1/setup/device/poll   every few seconds while the screen is open, until Allow (or it runs out)
//   POST /v1/setup/tv            this TV, named and described (platform, brand, model): its link, its design code, its home
//   POST /v1/setup/done          the TV took the link, then /v1/setup/end lets the 2 hour sign in go
// and then, with the link: GET /v1/setup/inbox (sends made for this TV) and POST /v1/setup/leave (Unlink).
//
// The link is a password. It is kept only in this app's own storage (localStorage of the packaged TV app, which no
// website and no other app can read), sent only to Couch TV Studio's own address over https, with no cookie and no
// redirect followed, and never logged, shown, put in a design, a share, an export or the bridge. Nothing here runs
// when the launcher keeps the link itself (TVOS.accountLinked), so Android is unchanged.
(function () {
  "use strict";
  var STUDIO = "https://couchtv.joshuaseage.com";
  var KEY = "couchtv.account.link";       // the link (a password)
  var TV_KEY = "couchtv.account.tv";      // { id, name }: this TV's row in the account, so linking again finds the same TV
  var LINK = /^[A-Za-z0-9_-]{32,128}$/, CODE = /^CTV1-[A-Za-z0-9_-]{43}$/, UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
  var USER_CODE = /^[23456789ABCDEFGHJKMNPQRSTVWXYZ]{4}-[23456789ABCDEFGHJKMNPQRSTVWXYZ]{4}$/;
  var TIMEOUT = 15000, INBOX_MAX = 64 * 1024;
  var Q = typeof location !== "undefined" ? String(location.search || "") : "";

  // a browser preview (?mock) may use a local site, given as ?linkstore=http://127.0.0.1:<port>; the TV never does
  function studio() {
    if (/[?&]mock\b/.test(Q)) {
      var m = /[?&]linkstore=([^&]*)/.exec(Q), v = m ? decodeURIComponent(m[1]) : "";
      if (/^http:\/\/127\.0\.0\.1:\d{1,5}$/.test(v)) return v;
    }
    return STUDIO;
  }
  // the launcher keeps the link itself (Android): this file does nothing
  function native() { var T = window.TVOS; return !!(T && typeof T.accountLinked === "function"); }
  // Only a packaged TV app (file://, a widget or app scheme) may link: Couch TV Studio allows only those origins (and none).
  // A page the bridge serves over http (VIDAA, Philips, Panasonic, VIZIO, TiVo, Fire Vega) would be refused, so it shows
  // no Link row. A ?mock preview with a local site (?linkstore=) is the one http page that may.
  var PROTO = typeof location !== "undefined" ? String(location.protocol || "").toLowerCase() : "";
  function appPage() { return !/^https?:$/.test(PROTO) || (/[?&]mock\b/.test(Q) && /[?&]linkstore=/.test(Q)); }
  function can() { return !native() && typeof fetch === "function" && appPage(); }
  function store(k, v) {
    try {
      if (v === undefined) return localStorage.getItem(k);
      if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v);
    } catch (e) {}
    return null;
  }
  function link() { var v = store(KEY); return v && v.length <= 128 && LINK.test(v) ? v : null; }
  function linked() { return can() && !!link(); }
  function tvKept() {
    try { var t = JSON.parse(store(TV_KEY) || "null"); return t && typeof t.id === "string" && UUID.test(t.id) ? t : null; } catch (e) { return null; }
  }

  // one call to Studio: { status, body (parsed JSON or null), retry (seconds, from Retry-After) }; status 0 is no answer
  function call(method, path, body, bearer) {
    var ctl = typeof AbortController === "function" ? new AbortController() : null, timer;
    var headers = { accept: "application/json" };
    if (body !== undefined) headers["content-type"] = "application/json";
    if (bearer) headers.authorization = "Bearer " + bearer;
    return new Promise(function (resolve) {
      timer = setTimeout(function () { if (ctl) ctl.abort(); resolve({ status: 0, body: null }); }, TIMEOUT);
      fetch(studio() + path, { method: method, mode: "cors", credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer", redirect: "error",
        headers: headers, body: body === undefined ? undefined : JSON.stringify(body), signal: ctl ? ctl.signal : undefined })
        .then(function (r) {
          var retry = Number(r.headers && r.headers.get ? r.headers.get("retry-after") : 0);
          return r.text().then(function (t) {
            var j = null;
            if (t && t.length <= INBOX_MAX) { try { j = JSON.parse(t); } catch (e) {} }
            clearTimeout(timer);
            resolve({ status: r.status || 0, body: j && typeof j === "object" ? j : null, retry: isFinite(retry) && retry > 0 ? retry : 0 });
          });
        }).then(null, function () { clearTimeout(timer); resolve({ status: 0, body: null }); });
    });
  }

  // ---- what this TV says about itself: a name for the account and the profile Studio checks (setupProfile) ----
  function clean(s, n) { return String(s || "").replace(/[\u0000-\u001f\u007f<>]/g, " ").replace(/\s+/g, " ").trim().slice(0, n); }
  function platform() {
    var ua = typeof navigator !== "undefined" ? String(navigator.userAgent || "") : "";
    if (typeof window.tizen !== "undefined" || /Tizen/i.test(ua)) return "Tizen";
    if (typeof window.webOS !== "undefined" || typeof window.PalmSystem !== "undefined" || /Web0S|webOS/i.test(ua)) return "webOS";
    return "";
  }
  function model() {
    try { if (window.webapis && webapis.productinfo && webapis.productinfo.getRealModel) return clean(webapis.productinfo.getRealModel(), 40); } catch (e) {}
    try { if (window.webapis && webapis.productinfo && webapis.productinfo.getModel) return clean(webapis.productinfo.getModel(), 40); } catch (e) {}
    try { var T = window.TVOS, p = T && T.tvProfile ? JSON.parse(String(T.tvProfile() || "")) : null; if (p && typeof p.model === "string") return clean(p.model, 40); } catch (e) {}
    return "";
  }
  function profile() {
    var plat = platform(), p = {};
    if (plat) { p.platform = plat; p.brand = plat === "Tizen" ? "Samsung" : "LG"; }
    var m = model(); if (m) p.model = m;
    var v = window.TVOS && window.TVOS.version ? clean(window.TVOS.version(), 20) : "";
    if (/^v?\d{1,3}\.\d{1,3}\.\d{1,4}$/.test(v)) p.couchtv = v;
    if (typeof screen !== "undefined" && screen.width && screen.height) {
      var w = Math.round(screen.width * (window.devicePixelRatio || 1)), h = Math.round(screen.height * (window.devicePixelRatio || 1));
      if (w >= 100 && w <= 9999 && h >= 100 && h <= 9999) p.res = w + "x" + h;
    }
    return p;
  }
  function tvName(given) {
    var kept = tvKept(), plat = platform();
    return clean(given, 40) || (kept && clean(kept.name, 40)) || (plat === "Tizen" ? "Samsung TV" : plat === "webOS" ? "LG TV" : "My TV");
  }

  // ---- the link, in steps the Home settings screen drives (app.js, Link this TV to your account) ----
  // start(): { code: "ABCD-EFGH", page: the address to open (the QR), verify: the site's page, every: ms, expires: ms time, device }
  // Errors: { kind: "offline" | "slow" | "busy" }
  function failed(kind, wait) { var e = new Error(kind); e.kind = kind; if (wait) e.wait = wait; return e; }
  function start(name) {
    if (!can()) return Promise.reject(failed("busy"));
    return call("POST", "/v1/setup/device", {}).then(function (r) {
      var b = r.body || {};
      if (r.status === 429) throw failed("slow", r.retry || 60);
      if (r.status !== 201 || typeof b.device_code !== "string" || !LINK.test(b.device_code) || !USER_CODE.test(String(b.user_code || ""))) throw failed(r.status ? "busy" : "offline");
      var verify = /^https:\/\/[A-Za-z0-9.-]+(:\d{1,5})?\/link-setup$/.test(String(b.verify || "")) || /^http:\/\/127\.0\.0\.1:\d{1,5}\/link-setup$/.test(String(b.verify || "")) ? b.verify : STUDIO + "/link-setup";
      var secs = Math.max(60, Math.min(900, +b.expires_in || 600)), every = Math.max(3, Math.min(30, +b.interval || 5));
      return { device: b.device_code, code: b.user_code, verify: verify, name: tvName(name),
        page: verify + "?c=" + b.user_code.replace("-", "") + "&n=" + encodeURIComponent(tvName(name)) + "&t=1",
        every: every * 1000, expires: Date.now() + secs * 1000 };
    });
  }
  // one look: "waiting", "denied" (No was pressed, or it ran out), or the linked TV { state: "linked", name, design, code, home }
  function poll(s) {
    if (!s || !s.device) return Promise.resolve({ state: "denied" });
    if (Date.now() > s.expires) return Promise.resolve({ state: "denied" });
    return call("POST", "/v1/setup/device/poll", { device_code: s.device }).then(function (r) {
      if (r.status === 428 || r.status === 429) return { state: "waiting" };
      if (r.status === 401) return { state: "denied" };
      if (r.status !== 200 || !r.body || typeof r.body.token !== "string" || !LINK.test(r.body.token)) return { state: r.status ? "waiting" : "offline" };
      s.device = null;   // used: never asked with again
      return finish(r.body.token, s.name);
    });
  }
  // the setup token (2 hours, this sign in only) registers this TV, and the link is kept; the token is then let go
  function finish(token, name) {
    var kept = tvKept(), body = { tv: profile(), name: name, tv_page: true };
    if (kept) body.tv_id = kept.id;
    return call("POST", "/v1/setup/tv", body, token).then(function (r) {
      // this TV's row was removed from the account since: once more, as a new TV
      if (r.status === 404 && kept) { store(TV_KEY, null); return finish(token, name); }
      var b = r.body || {};
      if (r.status === 409) return { state: "full" };
      if (r.status !== 200 || typeof b.link !== "string" || !LINK.test(b.link) || !UUID.test(String(b.tv_id || ""))) return { state: r.status ? "failed" : "offline" };
      var had = link();
      store(KEY, b.link);
      if (link() !== b.link) { call("POST", "/v1/setup/done", { tv_id: b.tv_id, ok: false, linked: false, link: b.link }, token); return { state: "failed" }; }
      store(TV_KEY, JSON.stringify({ id: b.tv_id, name: clean(b.name, 40) }));
      if (had && had !== b.link) call("POST", "/v1/setup/leave", {}, had);   // the link before this one: let go
      var p = profile();
      return call("POST", "/v1/setup/done", { tv_id: b.tv_id, ok: true, linked: true, link: b.link, couchtv: p.couchtv, tv: p }, token).then(function () {
        call("POST", "/v1/setup/end", {}, token);   // the sign in is used up: nothing else waits on it
        // the design code carries the home pack with it, once (as Setup's does on Android: design-code.js get)
        return { state: "linked", name: clean(b.name, 40), design: clean(b.design, 60), code: typeof b.code === "string" && CODE.test(b.code) ? b.code : "" };
      });
    });
  }
  // Unlink this TV: Studio is told (its inbox is emptied), and the link is gone here whatever it answers
  function unlink() {
    var had = link();
    store(KEY, null);
    if (had) call("POST", "/v1/setup/leave", {}, had);
    return !!had;
  }
  // The TV inbox, answered in the shape the launcher gives the page (AccountLink.kt readInbox): {state: "item", code, title,
  // poll}, {state: "none", poll}, {state: "unlinked"}, {state: "wait", wait} or {state: "error"}. A 401 forgets the link
  // that was asked with (a newer one written meanwhile stays).
  function inbox() {
    var asked = link();
    if (!asked) return Promise.resolve({ state: "unlinked" });
    return call("GET", "/v1/setup/inbox", undefined, asked).then(function (r) {
      if (r.status === 401) { if (link() === asked) store(KEY, null); return { state: link() ? "error" : "unlinked" }; }
      if (r.status === 429) return { state: "wait", wait: Math.max(30, Math.min(86400, r.retry || 900)) };
      var j = r.body;
      if (r.status !== 200 || !j || !Array.isArray(j.items)) return { state: "error" };
      var poll = typeof j.poll === "number" && isFinite(j.poll) ? Math.max(30, Math.min(1728000, Math.round(j.poll))) : 604800;
      var out = { state: "none", poll: poll };
      if (j.drop_keys === true) out.drop_keys = true;
      for (var i = j.items.length - 1; i >= Math.max(0, j.items.length - 5); i--) {
        var it = j.items[i];
        if (!it || typeof it.code !== "string" || it.code.length !== 48 || !CODE.test(it.code)) continue;
        out.state = "item"; out.code = it.code; out.title = clean(it.title, 60);
        break;
      }
      return out;
    });
  }

  window.CouchAccountLink = { can: can, linked: linked, start: start, poll: poll, unlink: unlink, inbox: inbox, tvName: tvName,
    _profile: profile, _studio: studio };
})();
