// Liquid glass dock (Home settings, Look; home.dock_glass "liquid", with the Mac-style dock): the tray and the focused
// app's name bubble bend the scene at their rims, like the edge of a lens. A backdrop-filter runs an SVG displacement
// map over the scene behind each: near the rim every pixel is taken from a little further in, so the scene there is
// stretched and curved; inside the rim nothing moves. The maps are drawn once on a canvas (red = sideways, green = up
// and down, 128 = still) and only redrawn when a panel's shape changes a lot; in between the map is stretched to the
// panel's size, which keeps a key press cheap. html.lq-edge only where the engine has SVG backdrop filters: elsewhere
// the liquid dock keeps its clear glass without the bend.
(function () {
  "use strict";
  var root = document.documentElement, NS = "http://www.w3.org/2000/svg";
  var svg = null, parts = {}, timers = [];
  if (!window.CSS || !CSS.supports || !(CSS.supports("backdrop-filter", "url(#a)") || CSS.supports("-webkit-backdrop-filter", "url(#a)"))) return;

  // rem as app.css sets it (100vw / 120 * --text-scale), as app.js remPx works it out: Android's WebView
  // reports the root's font size as at least its 8 px minimum, above a small screen's rem (#636).
  function rem() { var s = parseFloat(root.style.getPropertyValue("--text-scale")); return innerWidth / 120 * (s > 0 ? s : 1); }
  function on() {
    var c = root.classList;
    return c.contains("dock-liquid") && c.contains("dock-mac") && c.contains("theme-night") && !c.contains("lighter");
  }

  // w x h px panel (the rounded body is the top bodyH px), corner radius r, rim band px: where the bending happens
  function drawMap(w, h, bodyH, r, band) {
    var s = w > 400 ? 2 : 1, cw = Math.max(4, Math.round(w / s)), ch = Math.max(4, Math.round(h / s));
    var c = document.createElement("canvas"); c.width = cw; c.height = ch;
    var g = c.getContext("2d"), im = g.createImageData(cw, ch), d = im.data, hw = w / 2, hh = bodyH / 2;
    r = Math.min(r, hw, hh);
    for (var j = 0; j < ch; j++) {
      for (var i = 0; i < cw; i++) {
        var o = (j * cw + i) * 4, px = (i + 0.5) * s, py = (j + 0.5) * s, nx = 0, ny = 0, k = 0;
        if (py < bodyH) {
          var qx = Math.abs(px - hw) - (hw - r), qy = Math.abs(py - hh) - (hh - r), dist;
          if (qx > 0 && qy > 0) { var l = Math.sqrt(qx * qx + qy * qy) || 1; dist = r - l; nx = qx / l; ny = qy / l; }
          else if (qx > qy) { dist = r - qx; nx = 1; } else { dist = r - qy; ny = 1; }
          if (px < hw) nx = -nx;
          if (py < hh) ny = -ny;
          if (dist < band) { k = 1 - Math.max(0, dist) / band; k = k * k; }
        }
        // look inward (against the outward normal): the rim shows the scene from further in, stretched
        d[o] = Math.round(128 - nx * k * 127); d[o + 1] = Math.round(128 - ny * k * 127); d[o + 2] = 128; d[o + 3] = 255;
      }
    }
    g.putImageData(im, 0, 0);
    return c.toDataURL("image/png");
  }

  function filter(id) {
    var f = document.createElementNS(NS, "filter");
    f.setAttribute("id", id); f.setAttribute("x", "0"); f.setAttribute("y", "0");
    f.setAttribute("width", "100%"); f.setAttribute("height", "100%");
    f.setAttribute("filterUnits", "userSpaceOnUse"); f.setAttribute("color-interpolation-filters", "sRGB");
    var im = document.createElementNS(NS, "feImage");
    im.setAttribute("x", "0"); im.setAttribute("y", "0"); im.setAttribute("preserveAspectRatio", "none"); im.setAttribute("result", "m");
    var dm = document.createElementNS(NS, "feDisplacementMap");
    dm.setAttribute("in", "SourceGraphic"); dm.setAttribute("in2", "m");
    dm.setAttribute("xChannelSelector", "R"); dm.setAttribute("yChannelSelector", "G");
    f.appendChild(im); f.appendChild(dm); svg.appendChild(f);
    return { f: f, im: im, dm: dm, w: 0, h: 0 };
  }
  function ensure() {
    if (svg) return;
    svg = document.createElementNS(NS, "svg");
    svg.setAttribute("aria-hidden", "true"); svg.setAttribute("width", "0"); svg.setAttribute("height", "0");
    svg.style.cssText = "position:absolute;width:0;height:0;overflow:hidden;pointer-events:none";
    parts.dock = filter("lq-dock"); parts.bub = filter("lq-bub");
    document.body.appendChild(svg);
  }
  // size the map to the panel; redraw it only when the shape changed by more than a fifth (else it stretches)
  function fit(p, w, h, draw) {
    if (!w || !h) return;
    p.f.setAttribute("width", w); p.f.setAttribute("height", h);
    p.im.setAttribute("width", w); p.im.setAttribute("height", h);
    if (!p.w || Math.abs(w / p.w - 1) > 0.2 || Math.abs(h / p.h - 1) > 0.2) {
      p.im.setAttribute("href", draw(w, h)); p.w = w; p.h = h;
    }
  }

  function update() {
    // Only touch the class when it really changes: any write to it calls this function again, for ever.
    if (!on()) { if (root.classList.contains("lq-edge")) root.classList.remove("lq-edge"); return; }
    ensure();
    var R = rem(), grid = document.getElementById("grid");
    if (grid && grid.offsetWidth) {
      fit(parts.dock, grid.offsetWidth, grid.offsetHeight, function (w, h) { return drawMap(w, h, h, 2.875 * R, 1.6 * R); });
      parts.dock.dm.setAttribute("scale", String(Math.round(2.4 * R)));
    }
    var sp = document.querySelector("#grid .app.focus .label span");
    if (sp && sp.offsetWidth) {
      var tail = 0.5 * R;
      // a bubble is small: always draw its own map, so short and long names keep round corners
      parts.bub.w = 0;
      fit(parts.bub, sp.offsetWidth, sp.offsetHeight, function (w, h) { return drawMap(w, h, h - tail, 0.75 * R, 0.55 * R); });
      parts.bub.dm.setAttribute("scale", String(Math.round(1.1 * R)));
    }
    if (!root.classList.contains("lq-edge")) root.classList.add("lq-edge");
  }
  function soon() {
    if (!on() && !root.classList.contains("lq-edge")) return;
    for (var i = 0; i < timers.length; i++) clearTimeout(timers[i]);
    // now, and again once the dock's wave (240 ms) has settled
    timers = [setTimeout(update, 0), setTimeout(update, 300)];
  }

  document.addEventListener("keydown", soon, true);
  window.addEventListener("resize", soon);
  new MutationObserver(soon).observe(root, { attributes: true, attributeFilter: ["class"] });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", soon); else soon();
  window.addEventListener("load", soon);
})();
