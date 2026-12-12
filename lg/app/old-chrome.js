// What the TV home uses that Chrome 38 (webOS 3.x, LG's 2016 and 2017 TVs) does not have. Each one is
// added only when the browser lacks it, so this file does nothing on a newer LG. ES5 only.
// lg/build.py loads it before every other script of index.html.
(function () {
  "use strict";
  function add(o, name, fn) {
    if (!o[name]) Object.defineProperty(o, name, { value: fn, writable: true, configurable: true });
  }

  add(Object, "assign", function (to) {
    var out = Object(to);
    for (var i = 1; i < arguments.length; i++) {
      var from = arguments[i];
      if (from === null || from === undefined) continue;
      from = Object(from);
      Object.keys(from).forEach(function (k) { out[k] = from[k]; });
    }
    return out;
  });
  add(Array.prototype, "fill", function (v) { for (var i = 0; i < this.length; i++) this[i] = v; return this; });
  if (window.Uint8ClampedArray) add(Uint8ClampedArray, "from", function (a) { return new Uint8ClampedArray(a); });
  add(Element.prototype, "matches", Element.prototype.webkitMatchesSelector);
  add(Element.prototype, "closest", function (sel) {
    for (var el = this; el && el.nodeType === 1; el = el.parentNode) if (el.matches(sel)) return el;
    return null;
  });
  if (!("isConnected" in Node.prototype)) {
    Object.defineProperty(Node.prototype, "isConnected", { configurable: true, get: function () { return document.contains(this); } });
  }

  // KeyboardEvent.key, for the remote's keys and for the Escape the home sends itself
  if (!("key" in KeyboardEvent.prototype)) {
    var KEYS = { 8: "Backspace", 13: "Enter", 27: "Escape", 37: "ArrowLeft", 38: "ArrowUp", 39: "ArrowRight", 40: "ArrowDown", 461: "GoBack" };
    Object.defineProperty(KeyboardEvent.prototype, "key", { configurable: true, get: function () {
      var c = this.keyCode;
      return KEYS[c] || (c >= 48 && c <= 57 ? String(c - 48) : "Unidentified");
    } });
    var Native = window.KeyboardEvent;
    window.KeyboardEvent = function (type, init) {
      var e = new Native(type, init);
      if (init && init.key) Object.defineProperty(e, "key", { value: init.key });
      return e;
    };
    window.KeyboardEvent.prototype = Native.prototype;
  }

  // fetch over XMLHttpRequest: the parts the home uses (weather, places, calendars)
  if (!window.fetch) {
    window.fetch = function (url, o) {
      o = o || {};
      return new Promise(function (resolve, reject) {
        var x = new XMLHttpRequest();
        function fail(why) { reject(new TypeError("Failed to fetch: " + why)); }
        x.open(o.method || "GET", url);
        x.responseType = "arraybuffer";
        x.withCredentials = o.credentials === "include";
        Object.keys(o.headers || {}).forEach(function (k) { x.setRequestHeader(k, o.headers[k]); });
        x.onerror = function () { fail("network"); };
        x.ontimeout = function () { fail("timeout"); };
        x.onabort = function () { fail("aborted"); };
        x.onload = function () {
          var a = document.createElement("a");
          a.href = url;
          if (o.redirect === "error" && x.responseURL && x.responseURL !== a.href.split("#")[0]) return fail("redirected");
          var text = function () { return new TextDecoder("utf-8").decode(new Uint8Array(x.response || new ArrayBuffer(0))); };
          resolve({
            ok: x.status >= 200 && x.status < 300, status: x.status, statusText: x.statusText, url: x.responseURL || a.href,
            headers: { get: function (n) { return x.getResponseHeader(n); } },
            arrayBuffer: function () { return Promise.resolve(x.response); },
            text: function () { return Promise.resolve().then(text); },
            json: function () { return Promise.resolve().then(function () { return JSON.parse(text()); }); }
          });
        };
        x.send(o.body === undefined ? null : o.body);
      });
    };
  }
})();
