// The home's lag on a slow TV (a OnePlus TV Y1S Pro, #197, #213): work the page did for nothing while the remote moved,
// or while nobody touched it. docs/PERFORMANCE.md, "The dock while the remote moves", has the measurements.
// Run: node tests/test_home_lag.js
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");

const web = path.join(__dirname, "..", "tv-home", "web");
const read = (f) => fs.readFileSync(path.join(web, f), "utf8").replace(/\r\n/g, "\n");
const js = read("app.js"), css = read("app.css"), edge = read("liquid-edge.js");
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };

// A class list as a browser has it: add() and remove() write the attribute even when nothing changes, and a
// MutationObserver on it hears every write.
function classes(start) {
  const set = new Set(start), hear = [];
  let writes = 0;
  const wrote = () => { writes++; hear.forEach((f) => f()); };
  return { contains: (k) => set.has(k), add: (k) => { set.add(k); wrote(); }, remove: (k) => { set.delete(k); wrote(); },
    hear: (f) => hear.push(f), writes: () => writes };
}
// timers run by hand, on their own clock
function clock() {
  let now = 0, id = 0;
  const q = new Map();
  return {
    setTimeout: (fn, ms) => { q.set(++id, { fn, at: now + (ms || 0) }); return id; },
    clearTimeout: (k) => q.delete(k),
    run: (ms) => {
      const end = now + ms;
      for (let i = 0; i < 5000; i++) {
        const next = [...q].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at || a[0] - b[0])[0];
        if (!next) { now = end; return true; }
        q.delete(next[0]); now = Math.max(now, next[1].at); next[1].fn();
      }
      return false;   // never came to rest
    }
  };
}

// 1. liquid-edge.js comes to rest: its own write to html's class used to set it off again, for ever, on every TV
function runEdge(start) {
  const c = classes(start), t = clock();
  const el = () => ({ setAttribute() {}, appendChild() {}, style: {}, offsetWidth: 0 });
  const box = { document: { documentElement: { classList: c, style: { getPropertyValue: () => "" } }, readyState: "complete", addEventListener() {}, createElementNS: el, createElement: el,
      getElementById: () => null, querySelector: () => null, body: { appendChild() {} } },
    CSS: { supports: () => true }, getComputedStyle: () => ({ fontSize: "16px" }), setTimeout: t.setTimeout, clearTimeout: t.clearTimeout,
    MutationObserver: function (f) { this.observe = () => c.hear(f); }, addEventListener() {}, parseFloat, Math, String, innerWidth: 1920 };
  box.window = box;
  vm.runInNewContext(edge, box);
  return { rest: t.run(5000), writes: c.writes(), c };
}
const plain = runEdge(["theme-night"]);
ok(plain.rest && plain.writes === 0, "no liquid dock: the bend writes nothing (" + plain.writes + " writes in 5 s)");
const lighter = runEdge(["theme-night", "lighter"]);
ok(lighter.rest && lighter.writes === 0, "Lighter home: nothing either (" + lighter.writes + ")");
const liquid = runEdge(["theme-night", "dock-mac", "dock-liquid"]);
ok(liquid.rest && liquid.writes === 1 && liquid.c.contains("lq-edge"), "liquid dock: switched on once (" + liquid.writes + ")");
const left = runEdge(["theme-night", "lq-edge"]);
ok(left.rest && left.writes === 1 && !left.c.contains("lq-edge"), "liquid dock switched off: taken away once (" + left.writes + ")");

// 2. the sway and glint hold still while the remote moves, start once it rests, and settle 6 s later
{
  const src = js.match(/  var SETTLE_MS = 6000, HOLD_MS = 900, settleTimer = 0;\n  function unsettle\(\) \{[\s\S]*?\n  \}\n/);
  assert(src, "unsettle is in app.js");
  const c = classes([]), t = clock();
  const press = new Function("document", "setTimeout", "clearTimeout", src[0] + "; return unsettle;")({ documentElement: { classList: c } }, t.setTimeout, t.clearTimeout);
  let still = true;
  for (let i = 0; i < 10; i++) { press(); still = still && c.contains("settled"); t.run(700); still = still && c.contains("settled"); }
  ok(still, "ten presses 700 ms apart: still the whole way");
  ok(c.writes() === 1, "and html's class is written once for the ten (" + c.writes() + ")");
  t.run(250);
  ok(!c.contains("settled"), "about a second after the last press the sway starts");
  t.run(5900);
  ok(!c.contains("settled"), "and plays for six seconds");
  t.run(200);
  ok(c.contains("settled"), "then holds still again");
}

// 3. an arrow press writes only to the tiles that change
{
  const src = js.match(/  function markTile\(el, focused\) \{[\s\S]*?\n  \}\n/);
  assert(src, "markTile is in app.js");
  const mark = new Function(src[0] + "; return markTile;")();
  const at = {}; let writes = 0;
  const el = { textContent: "Plex", getAttribute: (k) => (k in at ? at[k] : null), setAttribute: (k, v) => { at[k] = String(v); writes++; } };
  mark(el, false);
  ok(writes === 3 && at.role === "option" && at["aria-selected"] === "false" && at["aria-label"] === "Plex", "the first time it is all written");
  mark(el, false);
  ok(writes === 3, "no change, no write");
  mark(el, true);
  ok(writes === 4 && at["aria-selected"] === "true", "the focus is still told to a screen reader");
  ok(/if \(el\.classList\.contains\("focus"\)\) el\.classList\.remove\("focus"\);\n      markTile\(el, false\);/.test(js), "clearFocus only touches the tile that had the focus");
}

// 4. the dock's ring and shadow switch at once, and Lighter home paints the scrim into the scene
ok(/\n\.theme-night \.app \.face \{ transition: none; \}/.test(css), "the dock icon's shadow is not animated");
const only = "html.lighter.theme-night:not(.theme-oled):not(.theme-loop):not(.high-contrast):not(.has-video):not(.aerial-mode):not(.cd):not(.shabbat-mode):not(.theme-christmas)";
ok(css.includes(only + " .scrim { display: none; }"), "Lighter home: no second full-screen sheet");
const rule = css.slice(css.indexOf(only + " .scene.ready::before {")).split("}")[0];
const night = css.match(/\n\.theme-night \.scrim \{ background: ([^;]+); \}/)[1];
ok(rule.includes("background: " + night + ";"), "the scene carries the same gradient as the Night scrim");

console.log("Home lag tests passed: " + n + " checks.");
