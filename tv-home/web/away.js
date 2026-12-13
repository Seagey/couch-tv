// The home behind an app, as the page sees it. Loaded before every other script.
//
// On the Android home (MainActivity) with the aerial clips on (home.aerials), the WebView is no longer told that
// its window went away when an app opens: told that, Chromium threw away everything it had drawn (every tile, every decoded picture, the clip's
// decoder), and coming back it drew the whole home again before the aerial clip could move (on a Shield, Home to
// the clip fading in went from 672 ms to 388 ms without it). So for Chromium the page stays "visible" while an app is in
// front; it draws nothing meanwhile, since Android does not draw a window that is out of sight, and the page's
// timers are held (pauseTimers) as before.
//
// The page itself must still know the home is away: the clock, the clips, the polls, the screensaver all
// listen to document.hidden and visibilitychange. MainActivity says so here (couchAway(true) when an app comes
// in front, couchAway(false) when the home is back), and document.hidden, document.visibilityState and the
// visibilitychange event follow it exactly as they followed the WebView before. Where nothing calls couchAway
// (the clips off, a browser, Studio) nothing changes.
(function () {
  var away = false;
  var proto = typeof Document !== "undefined" && Document.prototype;
  var hid = proto && Object.getOwnPropertyDescriptor(proto, "hidden");
  var state = proto && Object.getOwnPropertyDescriptor(proto, "visibilityState");
  if (!hid || !hid.get) return;
  try {
    Object.defineProperty(document, "hidden", { configurable: true, get: function () { return away || hid.get.call(document); } });
    if (state && state.get) Object.defineProperty(document, "visibilityState", { configurable: true, get: function () { return away ? "hidden" : state.get.call(document); } });
  } catch (e) { return; }
  window.couchAway = function (on) {
    on = !!on;
    if (on === away) return;
    var before = document.hidden;
    away = on;
    if (document.hidden === before) return;   // the WebView's own state already said so
    var ev;
    try { ev = new Event("visibilitychange"); } catch (e) { ev = document.createEvent("Event"); ev.initEvent("visibilitychange", false, false); }
    document.dispatchEvent(ev);
  };
})();
