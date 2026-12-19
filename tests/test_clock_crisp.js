const assert = require("assert");
const fs = require("fs");
const path = require("path");

const root = path.join(__dirname, "..");
const js = fs.readFileSync(path.join(root, "tv-home", "web", "app.js"), "utf8");
const css = fs.readFileSync(path.join(root, "tv-home", "web", "app.css"), "utf8");

assert.ok(
  js.includes('typeof ST.clock_crisp === "boolean" ? ST.clock_crisp : HOME.clock_crisp === true'),
  "app.js must read ST.clock_crisp / HOME.clock_crisp defaulting to false"
);
assert.ok(
  js.includes('classList.toggle("clock-crisp", CLOCK_CRISP)'),
  "app.js must toggle html.clock-crisp"
);
assert.ok(
  css.includes("html.clock-crisp.clock-liquid .scene .gclock .edge") &&
    css.includes("blur(0.09rem)"),
  "app.css must define opt-in clock-crisp .edge rule"
);
assert.ok(
  css.includes("html.clock-crisp.clock-liquid .scene .gclock .fill") &&
    css.includes("contrast(1.22)"),
  "app.css must define opt-in clock-crisp .fill rule"
);
assert.ok(
  css.includes("html.clock-crisp.clock-liquid .scene .gclock .rim") &&
    css.includes("0.21rem rgba(255, 255, 255, 0.97)"),
  "app.css must define opt-in clock-crisp .rim rule"
);

console.log("test_clock_crisp.js passed.");
