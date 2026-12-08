// "Scan the QR code" on the phone page's Matter card (on-tv/web/setup.html): reads the Matter QR code
// (the text starts MT:) out of a photo the person takes or picks. The phone page is plain http on the
// home network, so the browser gives it no live camera (getUserMedia needs https): the page uses a
// file input with capture="environment", which works over http on iPhone and Android, and this file
// reads the picture. BarcodeDetector first where the browser has it (Chrome on Android), else jsQR
// (jsqr.js, Apache 2.0, loaded here only when a photo is read). A big photo is shrunk on a canvas
// before reading, then tried again smaller. Nothing leaves the phone.
// CouchMatterScan.read(file) -> Promise of { ok: true, code: "MT:..." } or { ok: false, error: "no_qr" | "bad_photo" }
// (no_qr: no QR code, or one that is not a Matter code; bad_photo: the picture could not be opened).
// The second argument swaps the browser parts out, for the test (tests/test_matter_scan.js).
(function (root) {
  "use strict";
  var MATTER = /MT:[0-9A-Z.\-]{19,512}/;
  var SIZES = [1280, 640];   // the longest side, in pixels, tried in this order
  var DECODER = "/tv/jsqr.js";

  // the first Matter code among the texts a reader found, or ""
  function matterOf(texts) {
    for (var i = 0; i < texts.length; i++) {
      var m = MATTER.exec(String(texts[i] == null ? "" : texts[i]).trim().toUpperCase());
      if (m) return m[0];
    }
    return "";
  }

  var loading = null;
  function jsqr() {
    if (typeof root.jsQR === "function") return Promise.resolve(root.jsQR);
    if (!loading) {
      loading = new Promise(function (resolve, reject) {
        var s = root.document.createElement("script");
        s.src = DECODER;
        s.onload = function () { typeof root.jsQR === "function" ? resolve(root.jsQR) : reject(new Error("no decoder")); };
        s.onerror = function () { reject(new Error("no decoder")); };
        root.document.head.appendChild(s);
      });
      loading.catch(function () { loading = null; });   // try again on the next photo
    }
    return loading;
  }

  // the photo as something a canvas can draw: { source, width, height, close }
  function picture(file) {
    if (typeof root.createImageBitmap === "function") {
      return root.createImageBitmap(file).then(function (b) {
        return { source: b, width: b.width, height: b.height, close: function () { if (b.close) b.close(); } };
      });
    }
    return new Promise(function (resolve, reject) {
      var url = root.URL.createObjectURL(file), img = new root.Image();
      img.onload = function () { resolve({ source: img, width: img.naturalWidth, height: img.naturalHeight, close: function () { root.URL.revokeObjectURL(url); } }); };
      img.onerror = function () { root.URL.revokeObjectURL(url); reject(new Error("bad photo")); };
      img.src = url;
    });
  }

  // the picture's pixels with the longest side at most `max` (never made bigger)
  function pixels(pic, max) {
    var k = Math.min(1, max / Math.max(pic.width, pic.height));
    var w = Math.max(1, Math.round(pic.width * k)), h = Math.max(1, Math.round(pic.height * k));
    var c = root.document.createElement("canvas");
    c.width = w; c.height = h;
    var g = c.getContext("2d", { willReadFrequently: true }) || c.getContext("2d");
    g.drawImage(pic.source, 0, 0, w, h);
    var d = g.getImageData(0, 0, w, h);
    return { data: d.data, width: w, height: h };
  }

  function detect(pic) {
    if (typeof root.BarcodeDetector !== "function") return Promise.resolve([]);
    try {
      return new root.BarcodeDetector({ formats: ["qr_code"] }).detect(pic.source).then(function (found) {
        return (found || []).map(function (x) { return x.rawValue; });
      }, function () { return []; });
    } catch (e) { return Promise.resolve([]); }
  }

  function read(file, env) {
    env = env || {};
    var open = env.picture || picture, shrink = env.pixels || pixels, find = env.detect || detect, load = env.jsqr || jsqr;
    return Promise.resolve().then(function () { return open(file); }).then(function (pic) {
      function done(r) { try { if (pic.close) pic.close(); } catch (e) {} return r; }
      return find(pic).then(function (texts) {
        var code = matterOf(texts);
        if (code) return { ok: true, code: code };
        return Promise.resolve().then(load).then(function (decode) {
          for (var i = 0; i < SIZES.length; i++) {
            var px = shrink(pic, SIZES[i]);
            var r = decode(px.data, px.width, px.height, { inversionAttempts: "attemptBoth" });
            code = r ? matterOf([r.data]) : "";
            if (code) return { ok: true, code: code };
          }
          return { ok: false, error: "no_qr" };
        }, function () {
          // the reader could not be loaded: if BarcodeDetector looked and found nothing, it is just no code
          return { ok: false, error: typeof root.BarcodeDetector === "function" || env.detect ? "no_qr" : "bad_photo" };
        });
      }).then(done, function (e) { done(); return { ok: false, error: "bad_photo" }; });
    }, function () { return { ok: false, error: "bad_photo" }; });
  }

  root.CouchMatterScan = { read: read, matterOf: matterOf };
})(typeof window !== "undefined" ? window : this);
