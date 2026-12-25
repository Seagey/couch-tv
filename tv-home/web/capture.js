(function () {
  "use strict";
  var words = window.I18N, native = window.CaptureNative || null;
  var invalidParams = false;
  function params(text) {
    return { get: function (name) {
      var match = new RegExp("(?:^|&)" + name + "=([^&]*)").exec(text.replace(/^[?#]/, ""));
      if (!match) return null;
      try { return decodeURIComponent(match[1].replace(/\+/g, " ")); }
      catch (e) { invalidParams = true; return null; }
    } };
  }
  var query = params(location.search), fragment = params(location.hash);
  var tv = query.get("tv") || fragment.get("tv") || "", tvui = query.get("tvui") === "1";
  var id = fragment.get("capture") || "", nonce = fragment.get("share") || "", scoped = !!(id || nonce);
  var current = null, imageBlob = null, objectUrl = null, shareFile = null;
  var busy = false, disposed = false, loadingId = null, serial = 0, poll = null, expiryTimer = null;
  var selected = 0;
  function el(name) { return document.getElementById(name); }
  function t(key, vars) { return words.t(key, vars); }
  function say(message) { el("status").textContent = message || ""; }
  function fail(error) { el("error").hidden = false; el("error").textContent = error.message || String(error); }
  function clearError() { el("error").hidden = true; el("error").textContent = ""; }
  function nativeKey() {
    if (window.COUCH_CAPTURE_KEY) return window.COUCH_CAPTURE_KEY;
    if (native && native.key) return native.key();
    try { return localStorage.getItem("couchtv.key") || localStorage.getItem("couchtv.token") || ""; }
    catch (e) { return ""; }
  }
  function request(method, path, body, binary) {
    return new Promise(function (resolve, reject) {
      var x = new XMLHttpRequest();
      x.open(method, path + (tv ? "?tv=" + encodeURIComponent(tv) : ""), true);
      x.timeout = 40000;
      if (binary) x.responseType = "blob";
      if (scoped) x.setRequestHeader("Authorization", "Capture " + nonce);
      else { var key = nativeKey(); if (key) x.setRequestHeader("Authorization", "Bearer " + key); }
      if (body !== undefined) x.setRequestHeader("Content-Type", "application/json");
      x.onload = function () {
        if (x.status >= 200 && x.status < 300) {
          if (binary) {
            if ((x.getResponseHeader("Content-Type") || "").split(";")[0] !== "image/png") {
              reject(new Error(t("capture_bad_image"))); return;
            }
            resolve(x.response); return;
          }
          try {
            var data = JSON.parse(x.responseText);
            if (data.ok === false) throw new Error(words.tBridge(data.error_key, data.error_vars, data.error || t("capture_failed")));
            resolve(data);
          } catch (e) { reject(e); }
          return;
        }
        var fallback = x.status === 401 ? t(scoped ? "capture_bad_link" : "capture_pair") : x.status === 404 ? t("capture_gone") : t("capture_failed");
        if (binary) { var err = new Error(fallback); err.status = x.status; reject(err); return; }
        var message = fallback;
        try {
          var reply = JSON.parse(x.responseText);
          message = words.tBridge(reply.error_key, reply.error_vars, reply.error || fallback);
        } catch (e) { /* non-JSON error */ }
        var error = new Error(message); error.status = x.status; reject(error);
      };
      x.onerror = function () { reject(new Error(t("capture_network"))); };
      x.ontimeout = function () { reject(new Error(t("capture_timeout"))); };
      x.send(body === undefined ? null : JSON.stringify(body));
    });
  }
  function release() {
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    objectUrl = null; imageBlob = null; shareFile = null; loadingId = null;
    el("image").removeAttribute("src");
    document.documentElement.classList.remove("has-picture");
    el("download").removeAttribute("href"); el("open-image").removeAttribute("href");
    el("qr").textContent = ""; el("handoff").hidden = true; el("result").hidden = true;
  }
  function expired() {
    serial++; release(); current = null; clearTimeout(expiryTimer);
    say(t("capture_gone"));
    if (scoped) { clearInterval(poll); poll = null; }
  }
  function countdownLabel() {
    if (!current) return;
    var left = Math.max(0, Math.ceil((current.expires_at - Date.now()) / 60000));
    el("expires").textContent = t("capture_expires", { n: left });
  }
  function drawImage(meta) {
    if (!meta || !/^[A-Za-z0-9_-]{1,100}$/.test(meta.id) || !isFinite(meta.expires_at)) {
      throw new Error(t("capture_bad_image"));
    }
    if (meta.expires_at <= Date.now()) { expired(); return Promise.resolve(); }
    current = meta; countdownLabel();
    clearTimeout(expiryTimer); expiryTimer = setTimeout(expired, Math.max(0, meta.expires_at - Date.now()));
    if (loadingId === meta.id || (objectUrl && id === meta.id)) return Promise.resolve();
    var generation = ++serial; release(); loadingId = meta.id; id = meta.id;
    return request("GET", "/api/captures/" + encodeURIComponent(id) + "/image", undefined, true).then(function (blob) {
      if (disposed || generation !== serial) return;
      loadingId = null; imageBlob = blob; objectUrl = URL.createObjectURL(blob);
      el("image").onload = function () { if (!disposed && generation === serial && el("error").hidden) say(t("capture_ready")); };
      el("image").onerror = function () {
        if (!disposed && generation === serial) { say(""); fail(new Error(t("capture_bad_image"))); }
      };
      el("image").src = objectUrl; el("download").href = objectUrl; el("open-image").href = objectUrl;
      el("download").download = "couch-tv-" + meta.id + ".png";
      el("delete").checked = true;
      el("result").hidden = false;
      document.documentElement.classList.add("has-picture");
      if (!tvui && typeof File === "function" && navigator.canShare && navigator.share) {
        shareFile = new File([blob], "couch-tv.png", { type: "image/png" });
        el("share").hidden = !window.isSecureContext || !navigator.canShare({ files: [shareFile] });
      }
      el("copy").hidden = tvui || !(window.isSecureContext && navigator.clipboard && navigator.clipboard.write && window.ClipboardItem);
      el("qr").textContent = "";
      if (meta.share_url) {
        var link = new URL(meta.share_url, location.href);
        // The authenticated host chooses the trusted LAN address; its configured alias can differ from this page.
        if (link.pathname !== "/capture" || !/^https?:$/.test(link.protocol) || link.username || link.password || link.search) {
          throw new Error(t("capture_bad_link"));
        }
        el("qr").appendChild(window.TVQR.svg(link.href, 180));
        el("handoff").hidden = false;
      } else if (!scoped) {
        fail(new Error(t("capture_no_qr")));
      }
      countdownLabel();
    }).catch(function (error) {
      if (generation === serial) { loadingId = null; throw error; }
    });
  }
  function status(data) {
    var cap = data.capabilities || {};
    el("owner").hidden = scoped;
    el("take").disabled = busy || cap.ready !== true;
    el("arm").disabled = busy || cap.ready !== true;
    el("countdown").disabled = busy || cap.ready !== true;
    el("cancel").hidden = !data.armed;
    el("shortcut").hidden = !(tvui && native && native.learnShortcut && cap.supported);
    if (!cap.ready && !scoped) say(cap.reason || t("capture_unavailable"));
    else if (data.armed) say(t("capture_armed"));
    if (data.last_error) { say(""); fail(new Error(words.tBridge(data.last_error_key, data.last_error_vars, data.last_error))); }
    if (!data.capture) { if (current) expired(); return Promise.resolve(); }
    return drawImage(data.capture);
  }
  function refresh() {
    if (disposed || busy) return Promise.resolve();
    var generation = serial;
    var path = scoped ? "/api/captures/" + encodeURIComponent(id) : "/api/captures";
    return request("GET", path).then(function (data) {
      if (disposed || busy || generation !== serial) return;
      return scoped ? drawImage(data.capture) : status(data);
    })
      .catch(function (error) { if (error.status === 404 && current) expired(); else fail(error); });
  }
  function action(kind, seconds) {
    if (busy) return;
    clearError();
    var body = { action: kind, preview_on_tv: tvui };
    if (kind !== "cancel" && current) {
      if (!window.confirm(t("capture_replace"))) return;
      body.replace = current.id;
    }
    if (kind === "arm") body.countdown = seconds;
    busy = true;
    ["take", "arm", "countdown", "cancel"].forEach(function (name) { el(name).disabled = true; });
    say(t("capture_working"));
    request("POST", "/api/captures", body).then(function (data) {
      if (native && native.armed && (kind === "arm" || kind === "cancel")) {
        native.armed(data.armed ? data.armed.expires_at : 0);
      }
      if (kind === "arm" && native && native.leave) native.leave();
      return status(data);
    }).catch(fail).then(function () { busy = false; return refresh(); });
  }
  function finish() {
    if (!current || busy) return;
    if (!el("delete").checked) {
      say(t("capture_kept"));
      if (native && native.leave) native.leave();
      return;
    }
    var finishedId = current.id; busy = true; el("done").disabled = true; clearError();
    request("POST", "/api/captures/" + encodeURIComponent(finishedId) + "/finish", {}).then(function () {
      expired(); say(t("capture_deleted"));
    }).catch(fail).then(function () { busy = false; el("done").disabled = false; });
  }
  words.set(words.device());
  Array.prototype.forEach.call(document.querySelectorAll("[data-word]"), function (node) { node.textContent = t(node.getAttribute("data-word")); });
  document.title = t("capture_title") + " - Couch TV";
  if (tvui) document.documentElement.classList.add("tvui");
  el("exports").hidden = tvui; el("export-help").hidden = tvui;
  history.replaceState(null, "", location.pathname + location.search);
  el("take").onclick = function () {
    if (tvui && native && native.captureNow) {
      if (current && !window.confirm(t("capture_replace"))) return;
      native.captureNow(current ? current.id : ""); return;
    }
    action("capture");
  };
  el("arm").onclick = function () { action("arm", 0); };
  el("countdown").onclick = function () { action("arm", 10); };
  el("cancel").onclick = function () { action("cancel"); };
  el("done").onclick = finish;
  el("shortcut").onclick = function () { native.learnShortcut(); };
  el("share").onclick = function () {
    if (!shareFile) return;
    clearError();
    navigator.share({ files: [shareFile], title: t("capture_title") }).catch(function (e) {
      if (e.name !== "AbortError") fail(e);
    });
  };
  el("copy").onclick = function () {
    if (!imageBlob) return;
    var item = {}; item["image/png"] = imageBlob;
    navigator.clipboard.write([new ClipboardItem(item)]).then(function () { say(t("capture_copied")); }).catch(fail);
  };
  document.addEventListener("keydown", function (event) {
    if (!tvui) return;
    if ((event.key === "Enter" || event.keyCode === 23) && document.activeElement === el("delete")) {
      event.preventDefault(); el("delete").checked = !el("delete").checked; return;
    }
    var controls = Array.prototype.filter.call(document.querySelectorAll("button,a,input"), function (node) {
      return !node.disabled && node.getClientRects().length > 0;
    });
    var index = controls.indexOf(document.activeElement);
    if (event.key === "ArrowRight" || event.key === "ArrowDown" || event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      var forward = /Right|Down/.test(event.key);
      if (document.documentElement.dir === "rtl" && /Right|Left/.test(event.key)) forward = !forward;
      selected = Math.max(0, Math.min(controls.length - 1, (index < 0 ? 0 : index) + (forward ? 1 : -1)));
      if (controls[selected]) controls[selected].focus();
    }
  });
  function stop() { disposed = true; serial++; clearInterval(poll); clearTimeout(expiryTimer); release(); }
  window.addEventListener("pagehide", stop);
  window.addEventListener("pageshow", function (event) {
    if (event.persisted) { disposed = false; refresh(); poll = setInterval(refresh, 3000); }
  });
  if (invalidParams || (tv && !/^[A-Za-z0-9_-]{1,40}$/.test(tv)) ||
      (scoped && (!/^[A-Za-z0-9_-]{1,100}$/.test(id) || !/^[A-Za-z0-9_-]{16,128}$/.test(nonce)))) {
    fail(new Error(t("capture_bad_link"))); return;
  }
  refresh(); poll = setInterval(function () { countdownLabel(); refresh(); }, 3000);
})();
