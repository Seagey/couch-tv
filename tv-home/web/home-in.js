// Home in: while a slow TV starts, the page stays black (index.html sets html.home-wait before
// anything is drawn) until the home is ready to look at: the dock has its tiles and the scene showing has its photo
// decoded. Then it fades in once (html.home-in, app.css). Whatever happens it shows after 6 seconds, so a photo that
// never loads or a look with no photo can never leave the TV black. The 6 seconds are a plain timer of their own: a page
// that starts while the TV sleeps gets no frames and its decode() waits, and the black stayed on.
(function () {
  "use strict";
  var root = document.documentElement, start = Date.now(), done = false, lifted = false;

  function lift() {
    if (lifted) return;
    lifted = done = true;
    root.classList.remove("home-wait");
    root.classList.add("home-in");
    setTimeout(function () { root.classList.remove("home-in"); }, 600);
  }
  function photoReady() {
    var img = document.querySelector("#scenes .scene.on img.sbg");
    if (!img) return true;                                  // a look with no scene photo (Classic, a video, a design)
    if (!img.getAttribute("src")) return false;            // the scene is there, its photo not asked for yet
    return img.complete && img.naturalWidth > 0;
  }
  function dockReady() {
    var g = document.getElementById("grid");
    return !g || !!g.querySelector(".app");
  }
  function show() {
    if (done) return;
    done = true;
    // two frames, so the photo and the dock are painted under the black before it lifts
    requestAnimationFrame(function () {
      requestAnimationFrame(lift);
    });
  }
  function check() {
    if (done) return;
    if ((photoReady() && dockReady()) || Date.now() - start > 6000) {
      var img = document.querySelector("#scenes .scene.on img.sbg");
      // decode() lets the photo be ready to paint before the fade; an old engine without it just shows
      if (img && img.decode && img.naturalWidth) img.decode().then(show, show); else show();
      return;
    }
    setTimeout(check, 100);
  }
  if (!root.classList.contains("home-wait")) return;
  setTimeout(lift, 6000);
  check();
})();
