// A design code on Android 7.0 (a Sony Bravia, 3 Dec 2026: every code said "Check the TV is online").
// Android 7.0 has no ISRG Root X1 (AOSP added it in 7.1), so every https site on a Let's Encrypt
// certificate failed there, the design store and GitHub's download host among them. Checks:
//   1. both TV apps carry Let's Encrypt's two roots (the right certificates, by SHA-256) in a network
//      security config that keeps the TV's own roots and plain http, and point their manifest at it;
//   2. a failed call to the store says why (HTTP answer, the TV's clock, a timeout, Android 7.0 on an
//      app without the roots, else connect), for a typed code and for the phone inbox, and stays kind
//      "offline" so it is tried again as before;
//   3. each of those lines is in every language the TV speaks (tv-words.js swaps them in).
// Run: node tests/test_design_code_android7.js
const assert = require("assert");
const crypto = require("crypto");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };

// ---- 1. the roots and the config ----
const ROOTS = {
  isrg_root_x1: "96:BC:EC:06:26:49:76:F3:74:60:77:9A:CF:28:C5:A7:CF:E8:A3:C0:AA:E1:1A:8F:FC:EE:05:C0:BD:DF:08:C6",
  isrg_root_x2: "69:72:9B:8E:15:A8:6E:FC:17:7A:57:AF:B7:17:1D:FC:64:AD:D2:8C:2F:CA:8C:F1:50:7E:34:45:3C:CB:14:70"
};
for (const app of ["tv-home", "on-tv"]) {
  const res = path.join(ROOT, app, "android/app/src/main/res");
  for (const [name, fp] of Object.entries(ROOTS)) {
    // .crt, not .pem: git ignores *.pem (private keys); these are public roots in PEM text
    const pem = fs.readFileSync(path.join(res, "raw", name + ".crt"), "utf8");
    const blocks = pem.match(/-----BEGIN CERTIFICATE-----/g) || [];
    ok(blocks.length === 1, app + " " + name + ": one certificate in the file");
    const x = new crypto.X509Certificate(pem);
    ok(x.fingerprint256 === fp, app + " " + name + ": SHA-256 " + x.fingerprint256);
    ok(x.ca && x.subject === x.issuer, app + " " + name + ": a self signed root");
  }
  const nsc = fs.readFileSync(path.join(res, "xml/network_security_config.xml"), "utf8");
  ok(/<base-config cleartextTrafficPermitted="true">/.test(nsc), app + ": plain http still allowed (bridge, the TV's own pages)");
  ok(/<certificates src="system" \/>/.test(nsc), app + ": the TV's own roots still trusted");
  ok(/<certificates src="@raw\/isrg_root_x1" \/>/.test(nsc) && /<certificates src="@raw\/isrg_root_x2" \/>/.test(nsc), app + ": both Let's Encrypt roots");
  ok(!/src="user"/.test(nsc) && !/overridePins|domain-config/.test(nsc), app + ": no user roots, no per site rules");
  const man = fs.readFileSync(path.join(ROOT, app, "android/app/src/main/AndroidManifest.xml"), "utf8");
  ok(/android:networkSecurityConfig="@xml\/network_security_config"/.test(man), app + ": the manifest uses it");
  ok(/android:usesCleartextTraffic="true"/.test(man), app + ": Android 6 keeps plain http (it ignores the config)");
}

// ---- 2. the words for a failed call ----
const web = path.join(ROOT, "tv-home/web");
function load(tvos, now) {
  const RealDate = Date;
  const FakeDate = function (...a) { return a.length ? new RealDate(...a) : new RealDate(now); };
  FakeDate.now = () => now;
  const sandbox = {
    location: { search: "" },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    atob: (s) => Buffer.from(s, "base64").toString("latin1"), setTimeout, clearTimeout,
    COUCH_CONFIG: { design_store: "https://designs.example" }, TVOS: tvos, Date: now ? FakeDate : RealDate
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(path.join(web, "design-code.js"), "utf8"), sandbox);
  return sandbox;
}
const tvos = (sdk, version) => ({ tvProfile: () => JSON.stringify({ sdk: sdk }), version: () => version, memoryMb: () => 2048 });
const NOW = Date.UTC(2026, 11, 4);
const CODE = "CTV1-" + "A".repeat(43);

async function why(sb, answer) {
  sb.fetch = answer;
  try { await sb.window.CouchDesignCode.get(CODE); return null; } catch (e) { return e; }
}
async function inboxWhy(sb, answer) {
  sb.fetch = answer;
  try { await sb.window.CouchDesignCode.openInbox(); return null; } catch (e) { return e; }
}
const refused = () => Promise.reject(new TypeError("Failed to fetch"));
const status = (s) => () => Promise.resolve({ status: s, ok: s >= 200 && s < 300, headers: { get: () => null }, text: () => Promise.resolve("") });

(async () => {
  // Android 7.0 with an app that has no roots of its own (0.13.24): the real reason, and how to get past it
  let sb = load(tvos(24, "0.13.24"), NOW), C = sb.window.CouchDesignCode;
  let e = await why(sb, refused);
  ok(e && e.kind === "offline" && e.why === "android7", "Android 7.0, 0.13.24: why android7, still kind offline (" + (e && e.why) + ")");
  ok(e.message === C.WHY.android7 && /Android 7\.0/.test(e.message) && /computer or a USB stick/.test(e.message), "Android 7.0: says Android 7.0 and how to install");
  e = await inboxWhy(sb, refused);
  ok(e && e.kind === "offline" && e.why === "android7", "phone inbox on Android 7.0 says the same");
  // a beta of 0.13.24 is still 0.13.24
  ok((await why(load(tvos(24, "0.13.24-beta.2"), NOW), refused)).why === "android7", "0.13.24 beta: android7");
  // an older app, or one that does not say its version
  ok((await why(load(tvos(24, "0.13.9"), NOW), refused)).why === "android7", "0.13.9: android7");
  ok((await why(load({ tvProfile: () => JSON.stringify({ sdk: 24 }) }, NOW), refused)).why === "android7", "no version: android7");
  // an app with the roots (newer than 0.13.24) on Android 7.0: not the certificate, the general words
  e = await why(load(tvos(24, "0.13.25"), NOW), refused);
  ok(e.why === "connect", "Android 7.0 with the roots: connect (" + e.why + ")");
  ok((await why(load(tvos(24, "0.14.0"), NOW), refused)).why === "connect", "0.14.0: connect");
  // Android 7.1 (25) and newer trust Let's Encrypt already
  for (const s of [23, 25, 28, 34]) ok((await why(load(tvos(s, "0.13.24"), NOW), refused)).why === "connect", "sdk " + s + ": connect");
  e = await why(load(undefined, NOW), refused);
  ok(e.why === "connect" && e.message === C.WHY.connect, "a browser (no TVOS): connect");
  ok(/date and time/.test(C.WHY.connect), "connect mentions the clock");

  // the TV's clock is years out: that first (it breaks every secure connection)
  e = await why(load(tvos(24, "0.13.24"), Date.UTC(2017, 0, 15)), refused);
  ok(e.why === "clock" && /says 2017\./.test(e.message), "clock in 2017: " + e.message);

  // the store answered: the HTTP status, never the online words
  sb = load(tvos(34, "0.13.24"), NOW);
  e = await why(sb, status(500));
  ok(e.kind === "offline" && e.why === "http" && e.status === 500 && /HTTP 500/.test(e.message), "HTTP 500: " + e.message);
  e = await why(sb, status(403));
  ok(e.why === "http" && /HTTP 403/.test(e.message), "HTTP 403");
  e = await inboxWhy(sb, status(502));
  ok(e.kind === "offline" && e.why === "http" && /HTTP 502/.test(e.message), "inbox HTTP 502");
  // the answers that already had their own words keep them
  ok((await why(sb, status(404))).kind === "notfound", "404 still notfound");
  ok((await why(sb, status(429))).kind === "slow", "429 still slow");
  ok((await why(sb, status(503))).kind === "paused", "503 still paused");
  ok((await inboxWhy(sb, status(404))).kind === "none", "inbox 404 still none");

  // our own 15 s limit stopped it (AbortController fires, fetch rejects as aborted)
  sb = load(tvos(34, "0.13.24"), NOW);
  const realSet = sb.setTimeout;
  sb.setTimeout = (f) => realSet(f, 5);
  vm.runInContext(fs.readFileSync(path.join(web, "design-code.js"), "utf8"), sb);
  sb.AbortController = undefined;
  sb.fetch = (u, o) => new Promise((res, rej) => { setTimeout(() => rej(new TypeError("aborted")), 30); });
  try { await sb.window.CouchDesignCode.get(CODE); ok(false, "no throw"); } catch (x) { ok(x.why === "timeout" && /15 seconds/.test(x.message), "timeout: " + x.why); }

  // ---- 3. every language has the words ----
  const ctx = { window: {}, localStorage: { getItem() { return null; }, setItem() {} }, navigator: { language: "en" }, document: { documentElement: { setAttribute() {} }, addEventListener() {} } };
  Object.assign(ctx.window, { localStorage: ctx.localStorage, navigator: ctx.navigator, document: ctx.document, addEventListener() {} });
  vm.runInNewContext(fs.readFileSync(path.join(web, "i18n.js"), "utf8"), ctx);
  const S = ctx.window.I18N.strings;
  const KEYS = { http: "tw_net_http", clock: "tw_net_clock", timeout: "tw_net_timeout", android7: "tw_net_android7", connect: "tw_net_connect" };
  for (const [w, k] of Object.entries(KEYS)) {
    ok(S.en[k] === C.WHY[w], k + " in English is design-code.js's line");
    for (const lang of Object.keys(S)) {
      if (lang === "en" || lang === "es-MX") continue;   // es-MX falls back to es
      const v = S[lang][k];
      ok(typeof v === "string" && v && v !== S.en[k], lang + " has " + k);
      for (const ph of (S.en[k].match(/\{\w+\}/g) || [])) ok(v.includes(ph), lang + " " + k + " keeps " + ph);
      if (k === "tw_net_android7") ok(v.includes("7.0") && v.includes("0.13.24"), lang + " android7 names 7.0 and 0.13.24");
    }
  }
  console.log("design code on Android 7: " + n + " checks passed");
})().catch((err) => { console.error(err); process.exit(1); });
