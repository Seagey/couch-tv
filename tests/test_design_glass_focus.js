// Glass app icons with Focused app: Stays glass (html.glass-icons.gi-stay) on a Couch TV Studio design
// (html.cd): design.js's #grid rule for hiding .glyph must not override app.css's .glyph{display:block}
// when glass-icons is on, or both the colour icon and the glyph have display:none and the selected tile
// goes blank (#603).
// Run: node tests/test_design_glass_focus.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const web = path.join(__dirname, "../tv-home/web");
const noop = () => {};
const sb = {
  location: { search: "", origin: "http://tv" },
  document: { documentElement: { classList: { add: noop, remove: noop, toggle: noop, contains: () => false } }, addEventListener: noop },
  innerWidth: 1920, innerHeight: 1080
};
sb.window = sb;
sb.addEventListener = noop;
vm.createContext(sb);
vm.runInContext(fs.readFileSync(path.join(web, "design.js"), "utf8"), sb);
const CD = sb.window.CouchDesign;

const appCss = fs.readFileSync(path.join(web, "app.css"), "utf8");
const designCss = CD.css(CD.sanitize({ elements: { dock: { icon_style: "glass" } } }));

// Minimal CSS cascade evaluator for the #grid .app .face (.glyph / > img:not(.glyph)) display rules
// across app.css followed by design.js's injected <style>.
function parseRules(css) {
  const clean = css.replace(/\/\*[\s\S]*?\*\//g, "").replace(/@[^{]+\{(?:[^{}]*|\{[^{}]*\})*\}/g, "");
  const out = [];
  const re = /([^{}]+)\{([^{}]+)\}/g;
  let m;
  while ((m = re.exec(clean))) {
    const decls = {};
    m[2].split(";").forEach((d) => {
      const i = d.indexOf(":");
      if (i > 0) decls[d.slice(0, i).trim().toLowerCase()] = d.slice(i + 1).trim();
    });
    if (!decls.display) continue;
    m[1].split(",").forEach((s) => {
      const sel = s.trim();
      if (sel) out.push({ sel, display: decls.display });
    });
  }
  return out;
}

function specificity(sel) {
  let a = 0, b = 0, c = 0;
  const s = sel.replace(/:not\(([^)]+)\)/g, (_, inner) => {
    const sp = specificity(inner);
    a += sp[0]; b += sp[1]; c += sp[2];
    return "";
  });
  a += (s.match(/#[A-Za-z0-9_-]+/g) || []).length;
  b += (s.match(/\.[A-Za-z0-9_-]+/g) || []).length;
  b += (s.match(/\[[^\]]+\]/g) || []).length;
  const stripped = s.replace(/#[A-Za-z0-9_-]+|\.[A-Za-z0-9_-]+|\[[^\]]+\]|:[A-Za-z0-9_-]+/g, " ");
  c += (stripped.match(/\b[a-zA-Z][a-zA-Z0-9_-]*\b/g) || []).length;
  return [a, b, c];
}

function cmpSpec(x, y) {
  return (x[0] - y[0]) || (x[1] - y[1]) || (x[2] - y[2]);
}

function matchSimple(part, node) {
  let p = part;
  const nots = [];
  p = p.replace(/:not\(([^)]+)\)/g, (_, inner) => { nots.push(inner); return ""; });
  if (nots.some((n) => matchSimple(n, node))) return false;
  const id = p.match(/#([A-Za-z0-9_-]+)/);
  if (id && node.id !== id[1]) return false;
  const classes = p.match(/\.([A-Za-z0-9_-]+)/g) || [];
  for (const cl of classes) if (!node.classes.includes(cl.slice(1))) return false;
  const tag = p.replace(/#[A-Za-z0-9_-]+|\.[A-Za-z0-9_-]+/g, "").trim();
  if (tag && tag !== "*" && node.tag !== tag) return false;
  return true;
}

function matchSelector(sel, chain) {
  // chain is [html, #grid, .app, .face, img]
  const tokens = sel.replace(/\s*>\s*/g, " > ").trim().split(/\s+/);
  let ti = tokens.length - 1, ci = chain.length - 1;
  if (!matchSimple(tokens[ti], chain[ci])) return false;
  ti--; ci--;
  while (ti >= 0) {
    if (tokens[ti] === ">") {
      ti--;
      if (ci < 0 || !matchSimple(tokens[ti], chain[ci])) return false;
      ti--; ci--;
    } else {
      while (ci >= 0 && !matchSimple(tokens[ti], chain[ci])) ci--;
      if (ci < 0) return false;
      ti--; ci--;
    }
  }
  return true;
}

const allRules = [...parseRules(appCss), ...parseRules(designCss)];

function displayOf(htmlClasses, appClasses, target) {
  const chain = [
    { tag: "html", id: "", classes: htmlClasses },
    { tag: "div", id: "grid", classes: ["grid"] },
    { tag: "div", id: "", classes: ["tile", "app", ...appClasses] },
    { tag: "div", id: "", classes: ["face", "clear"] },
    target === "glyph"
      ? { tag: "img", id: "", classes: ["glyph"] }
      : { tag: "img", id: "", classes: [] }
  ];
  let best = null, bestSpec = [-1, -1, -1], bestOrder = -1;
  allRules.forEach((r, idx) => {
    if (!/glyph|img/.test(r.sel)) return;
    if (!matchSelector(r.sel, chain)) return;
    const sp = specificity(r.sel);
    const cmp = cmpSpec(sp, bestSpec);
    if (cmp > 0 || (cmp === 0 && idx > bestOrder)) {
      best = r.display;
      bestSpec = sp;
      bestOrder = idx;
    }
  });
  return best || "inline";
}

let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };
console.log("Running design glass focus tests...");

// 1. Studio design + glass-icons + Stays glass (gi-stay): focused and lifted tiles keep their glyph visible
for (const extra of [[], ["cd-st-glass"]]) {
  for (const state of [["focus"], ["lifted"]]) {
    const appCls = [...extra, ...state];
    const imgDisp = displayOf(["cd", "glass-icons", "gi-stay"], appCls, "img");
    const glyphDisp = displayOf(["cd", "glass-icons", "gi-stay"], appCls, "glyph");
    ok(imgDisp === "none", `cd + glass-icons + gi-stay (${appCls.join(".")}): colour img hidden (got ${imgDisp})`);
    ok(glyphDisp === "block", `cd + glass-icons + gi-stay (${appCls.join(".")}): glyph shown instead of blank (got ${glyphDisp})`);
  }
}

// 2. Studio design + glass-icons (unfocused): glyph shown even without cd-st-glass
for (const extra of [[], ["cd-st-glass"]]) {
  ok(displayOf(["cd", "glass-icons"], extra, "img") === "none", `cd + glass-icons unfocused (${extra.join(".")}): colour img hidden`);
  ok(displayOf(["cd", "glass-icons"], extra, "glyph") === "block", `cd + glass-icons unfocused (${extra.join(".")}): glyph shown`);
}

// 3. Studio design + glass-icons + Its colours (no gi-stay): focused tile shows colour img, hides glyph
for (const extra of [[], ["cd-st-glass"]]) {
  const appCls = [...extra, "focus"];
  ok(displayOf(["cd", "glass-icons"], appCls, "img") !== "none", `cd + glass-icons Its colours (${appCls.join(".")}): colour img shown`);
  ok(displayOf(["cd", "glass-icons"], appCls, "glyph") === "none", `cd + glass-icons Its colours (${appCls.join(".")}): glyph hidden`);
}

// 4. Studio design without glass-icons: cd-st-glass unfocused shows glyph, focused shows colour img
ok(displayOf(["cd"], ["cd-st-glass"], "img") === "none", "cd + cd-st-glass unfocused: colour img hidden");
ok(displayOf(["cd"], ["cd-st-glass"], "glyph") === "block", "cd + cd-st-glass unfocused: glyph shown");
ok(displayOf(["cd"], ["cd-st-glass", "focus"], "img") !== "none", "cd + cd-st-glass focused: colour img shown");
ok(displayOf(["cd"], ["cd-st-glass", "focus"], "glyph") === "none", "cd + cd-st-glass focused: glyph hidden");

// 5. Studio design with logo-only shape (cd-sh-none): glyph stays visible focused and unfocused
for (const htmlCls of [["cd"], ["cd", "glass-icons"], ["cd", "glass-icons", "gi-stay"]]) {
  for (const appCls of [["cd-sh-none"], ["cd-sh-none", "focus"]]) {
    ok(displayOf(htmlCls, appCls, "img") === "none", `${htmlCls.join(".")} + ${appCls.join(".")}: colour img hidden`);
    ok(displayOf(htmlCls, appCls, "glyph") === "block", `${htmlCls.join(".")} + ${appCls.join(".")}: glyph shown`);
  }
}

console.log(`All ${n} design glass focus tests passed.`);
