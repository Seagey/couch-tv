// "Scan the QR code" on the phone page's Matter card (tv-home/web/matter-scan.js, on-tv/web/setup.html):
// a photo of the Matter QR code fills the code box; a QR that is not a Matter code, or no QR at all, gives
// the plain message. The real decoder (the vendored jsQR, tv-home/web/jsqr.js) is run on a real QR code
// drawn by qr.js, then the page's own button code is run against a fake box.
// Run: node tests/test_matter_scan.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const WEB = path.join(ROOT, "tv-home/web");
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };
const src = (f) => fs.readFileSync(path.join(WEB, f), "utf8");

function load(extra) {
  const win = Object.assign({}, extra || {});
  const ctx = vm.createContext({ window: win, Promise, console, JSON, Math, Uint8ClampedArray, setTimeout, clearTimeout });
  ["matter-scan.js"].forEach((f) => vm.runInContext(src(f), ctx));
  return win;
}
const CODE = "MT:Y.K9042C00KA0648G00";
const pic = { width: 3000, height: 2000, close() { pic.closed = (pic.closed || 0) + 1; } };
const fakePixels = (p, max) => ({ data: new Uint8ClampedArray(4), width: Math.min(p.width, max), height: 1 });
// a reader that finds `text` (or nothing), counting its calls
function reader(text) { const f = (data, w, h, o) => { f.calls++; f.opts = o; return text == null ? null : { data: text }; }; f.calls = 0; return f; }
const env = (jsqr, more) => Object.assign({ picture: () => Promise.resolve(pic), pixels: fakePixels, detect: () => Promise.resolve([]), jsqr: () => Promise.resolve(jsqr) }, more || {});

(async () => {
  const S = load().CouchMatterScan;

  // an MT: string from the decoder is the code (the same text the typed box takes)
  const r1 = reader(CODE);
  const a = await S.read({}, env(r1));
  ok(a.ok === true && a.code === CODE && r1.calls === 1 && r1.opts.inversionAttempts === "attemptBoth", "a Matter QR from the decoder gives its MT: code: " + JSON.stringify(a));
  ok(pic.closed >= 1, "the picture is let go after reading");
  const low = await S.read({}, env(reader("  mt:y.k9042c00ka0648g00 ")));
  ok(low.ok && low.code === CODE, "spaces and lower case are tidied the way the typed box does it");

  // a QR that is not a Matter code: the message key, after trying every size
  const r2 = reader("https://example.com/menu");
  const b = await S.read({}, env(r2));
  ok(b.ok === false && b.error === "no_qr" && r2.calls === 2, "a QR that is not a Matter code gives no_qr after both sizes: " + JSON.stringify(b));
  const b2 = await S.read({}, env(reader("0123456789")));
  ok(b2.ok === false && b2.error === "no_qr", "a QR with only digits in it is not the QR code either");

  // no QR in the picture at all
  const c = await S.read({}, env(reader(null)));
  ok(c.ok === false && c.error === "no_qr", "a picture with no QR gives no_qr");

  // the browser's own reader (Chrome on Android) is asked first and the decoder then is not
  let loaded = 0;
  const d = await S.read({}, env(reader(CODE), { detect: () => Promise.resolve(["junk", CODE]), jsqr: () => { loaded++; return Promise.resolve(reader(CODE)); } }));
  ok(d.ok && d.code === CODE && loaded === 0, "BarcodeDetector's Matter code is used and the decoder is not even loaded");
  const d2 = await S.read({}, env(reader(CODE), { detect: () => Promise.resolve(["https://x.example"]) }));
  ok(d2.ok && d2.code === CODE, "a detector that finds a QR that is not Matter falls through to the decoder");

  // a picture that cannot be opened, a decoder that cannot be loaded
  const e = await S.read({}, env(reader(CODE), { picture: () => Promise.reject(new Error("bad")) }));
  ok(e.ok === false && e.error === "bad_photo", "a picture that cannot be opened gives bad_photo");
  const e2 = await S.read({}, { picture: () => Promise.resolve(pic), pixels: fakePixels, jsqr: () => Promise.reject(new Error("offline")) });
  ok(e2.ok === false && e2.error === "bad_photo", "no decoder and no detector gives bad_photo, not a wrong 'no code'");
  const e3 = await S.read({}, env(reader(CODE), { pixels: () => { throw new Error("canvas"); } }));
  ok(e3.ok === false && e3.error === "bad_photo", "a canvas that fails gives bad_photo");

  // the real decoder on a real QR code: qr.js draws it, the vendored jsQR reads it, a photo's worth of
  // pixels (white border, scaled) comes back as the same MT: text
  const win = {}; const ctx = vm.createContext({ window: win, Math, Uint8ClampedArray, globalThis: win }); ctx.globalThis = win;
  vm.runInContext(src("qr.js"), ctx);
  const jsQR = require(path.join(WEB, "jsqr.js"));
  ok(typeof jsQR === "function", "jsqr.js loads (UMD, no network)");
  const M = win.TVQR.matrix(CODE);
  function draw(scale, border) {
    const side = (M.length + 2 * border) * scale, data = new Uint8ClampedArray(side * side * 4).fill(255);
    for (let y = 0; y < M.length; y++) for (let x = 0; x < M.length; x++) if (M[y][x]) for (let dy = 0; dy < scale; dy++) for (let dx = 0; dx < scale; dx++) {
      const i = (((y + border) * scale + dy) * side + (x + border) * scale + dx) * 4; data[i] = data[i + 1] = data[i + 2] = 0;
    }
    return { data, width: side, height: side };
  }
  const real = await S.read({}, { picture: () => Promise.resolve({ width: 400, height: 400 }), pixels: () => draw(6, 6), detect: () => Promise.resolve([]), jsqr: () => Promise.resolve(jsQR) });
  ok(real.ok && real.code === CODE, "the vendored decoder reads a real Matter QR: " + JSON.stringify(real));
  const inv = draw(6, 6); for (let i = 0; i < inv.data.length; i += 4) { inv.data[i] = inv.data[i + 1] = inv.data[i + 2] = 255 - inv.data[i]; }
  const real2 = await S.read({}, { picture: () => Promise.resolve({ width: 400, height: 400 }), pixels: () => inv, detect: () => Promise.resolve([]), jsqr: () => Promise.resolve(jsQR) });
  ok(real2.ok && real2.code === CODE, "a light on dark QR code (some stickers) is read too");
  const other = win.TVQR.matrix("https://example.com/not-matter"); const keep = M.slice(); M.length = 0; other.forEach((r) => M.push(r));
  const real3 = await S.read({}, { picture: () => Promise.resolve({ width: 400, height: 400 }), pixels: () => draw(6, 6), detect: () => Promise.resolve([]), jsqr: () => Promise.resolve(jsQR) });
  ok(real3.ok === false && real3.error === "no_qr", "the real decoder reads a web address QR and it is not accepted: " + JSON.stringify(real3));
  const blank = await S.read({}, { picture: () => Promise.resolve({ width: 40, height: 40 }), pixels: () => ({ data: new Uint8ClampedArray(40 * 40 * 4).fill(200), width: 40, height: 40 }), detect: () => Promise.resolve([]), jsqr: () => Promise.resolve(jsQR) });
  ok(blank.ok === false && blank.error === "no_qr", "a blank picture gives no_qr with the real decoder");

  // the phone page: the button is always there (no BarcodeDetector gate), and picking a photo fills the box
  const setup = src("../../on-tv/web/setup.html");
  ok(/<script src="\/tv\/matter-scan\.js"><\/script>/.test(setup) && /id="matter-photo"[^>]*>/.test(setup) && /accept="image\/\*" capture="environment"/.test(setup), "setup.html loads matter-scan.js and has the camera file input");
  ok(!/'BarcodeDetector' in window/.test(setup), "the button no longer waits for BarcodeDetector");
  const m = /(\$\('matter-scan'\)\.style\.display = '';[\s\S]*?\n  \};)\n\n  \/\/ -+ this TV/.exec(setup);
  ok(m, "found the scan button code in setup.html");
  function page(result) {
    const els = { "matter-scan": { style: { display: "none" } }, "matter-code": { value: "" }, "matter-msg": { textContent: "" }, "matter-photo": { files: [{ name: "p.jpg" }], value: "x" } };
    const words = { reading: "Reading the code...", got: "Got the code. Tap Add to the TV.", no_qr: "No Matter code found in that picture.", bad_photo: "That photo could not be read." };
    const sb = { window: { CouchMatterScan: { read: () => Promise.resolve(result) } }, $: (id) => els[id], say: (id, t) => { els[id].textContent = t || ""; }, mw: (k) => words[k], Promise };
    vm.runInNewContext(m[1], sb);
    return { els, change: () => els["matter-photo"].onchange.call(els["matter-photo"]) };
  }
  const p1 = page({ ok: true, code: CODE });
  ok(p1.els["matter-scan"].style.display === "", "the Scan the QR code button shows");
  p1.change(); ok(p1.els["matter-msg"].textContent === "Reading the code...", "it says it is reading");
  await new Promise((r) => setTimeout(r, 5));
  ok(p1.els["matter-code"].value === CODE && p1.els["matter-msg"].textContent === "Got the code. Tap Add to the TV." && p1.els["matter-photo"].value === "", "an MT: code fills the box and waits for Add");
  const p2 = page({ ok: false, error: "no_qr" }); p2.change(); await new Promise((r) => setTimeout(r, 5));
  ok(p2.els["matter-code"].value === "" && p2.els["matter-msg"].textContent === "No Matter code found in that picture.", "a picture with no Matter code leaves the box empty and says so");

  // the words: both lines in English and every language, plain
  const W = load().CouchMatterWords || (() => { const w = {}; vm.runInContext(src("matter-words.js"), vm.createContext({ window: w, Promise, console, JSON, Date, Math, setTimeout, clearTimeout })); return w.CouchMatterWords; })();
  ok(W.en("photo") === "Scan the QR code" && W.en("no_qr") === "No Matter code found in that picture. Try again closer, or type the 11 digit number under the code.", "the two lines read as asked");
  ok(W.langs.every((l) => W.t("photo", null, l) && W.t("no_qr", null, l) && (l === "es-MX" || W.t("no_qr", null, l) !== W.en("no_qr"))), "both lines are in every language");

  // the decoder is vendored with its licence and not fetched from anywhere
  const js = src("jsqr.js");
  ok(/jsQR 1\.4\.0/.test(js.slice(0, 400)) && /Apache License, Version 2\.0/.test(js.slice(0, 600)) && /Apache License/.test(src("jsqr-LICENSE.txt").slice(0, 200)), "jsqr.js carries its version and licence header, the licence text is beside it");
  ok(!/https?:\/\/(?!github\.com\/cozmo)/.test(src("matter-scan.js").replace(/\/\/.*$/gm, "")), "matter-scan.js fetches nothing from the internet");
  console.log("ok " + n + " Matter scan checks");
})().catch((e) => { console.error(e); process.exit(1); });
