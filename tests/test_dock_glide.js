const assert = require("assert");
const fs = require("fs");
const path = require("path");

const root = path.join(__dirname, "..");
const js = fs.readFileSync(path.join(root, "tv-home", "web", "app.js"), "utf8");
const css = fs.readFileSync(path.join(root, "tv-home", "web", "app.css"), "utf8");

assert.ok(
  js.includes('typeof ST.dock_glide === "boolean" ? ST.dock_glide : HOME.dock_glide === true'),
  "app.js must read ST.dock_glide / HOME.dock_glide defaulting to false"
);
assert.ok(
  js.includes('classList.toggle("dock-glide", DOCK_GLIDE)'),
  "app.js must toggle html.dock-glide"
);
assert.ok(
  css.includes("html.dock-glide.dock-mac.theme-night .app") &&
    css.includes("380ms cubic-bezier(0.32, 0.72, 0, 1)") &&
    css.includes("will-change: transform"),
  "app.css must define opt-in dock-glide transition for .app"
);
assert.ok(
  css.includes("html.dock-glide.dock-mac.theme-night .grid") &&
    css.includes("html.dock-glide.dock-mac.theme-night .app .label"),
  "app.css must match glide timing on .grid and .label"
);

console.log("test_dock_glide.js passed.");
