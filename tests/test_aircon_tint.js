// The aircon's colour (widget setting "tint", 7 Dec 2026): by mode is the default and stays exactly as before
// (blue cooling, orange heating); "accent" takes the widget's accent, else the design's, else a warm amber, for
// the dial, the mode and the rooms that are on, so a warm design is not cut by blue.
// A design keeps the setting, Studio lists it, and anything else is dropped.
// Run: node tests/test_aircon_tint.js
const K = require("./web-widgets-kit");
const { ok, done } = K.counter("Aircon tint");
const T = K.home(Date.UTC(2026, 11, 7, 3, 0));
const kit = T.W.kit;
const CD = K.design();

console.log("Running Aircon tint tests...");

// ---------------- 1. the colour ----------------
const cool = { entity: "climate.a", name: "A", ok: true, state: "cool", target: 22, current: 24 };
const heat = { entity: "climate.b", name: "B", ok: true, state: "heat", target: 22, current: 18 };
const env = {};
ok(kit.acTint({ opts: {} }, env) === null, "no tint: by mode");
ok(kit.acTint({ opts: { tint: "mode" } }, env) === null, "tint mode: by mode");
ok(kit.acCol(cool, null) === "#64d2ff" && kit.acCol(heat, null) === "#ff9f0a", "by mode: blue cooling, orange heating, as before");
ok(kit.acTint({ opts: { tint: "accent" }, style: { accent: "#F0A257" } }, env) === "#F0A257", "accent: the widget's own accent");
ok(kit.acTint({ opts: { tint: "accent" } }, { look: { accent: "#c8763a" } }) === "#c8763a", "accent with none on the widget: the design's accent");
ok(kit.acTint({ opts: { tint: "accent" } }, env) === "#f0a257", "accent with none anywhere: a warm amber");
ok(kit.acCol(cool, "#F0A257") === "#F0A257" && kit.acCol(heat, "#F0A257") === "#F0A257", "with a tint every room that is on takes it");

// ---------------- 2. the dial ----------------
function strokes(n, out) {
  out = out || [];
  if (n && n.getAttribute && n.getAttribute("stroke")) out.push(n.getAttribute("stroke"));
  (n && n.childNodes || []).forEach((c) => strokes(c, out));
  return out;
}
const plain = strokes(kit.dial(200, 22, 24, cool, env));
ok(plain.indexOf("#64d2ff") >= 0, "the dial without a tint is blue (" + plain.join() + ")");
const warm = strokes(kit.dial(200, 22, 24, cool, env, "#F0A257"));
ok(warm.indexOf("#F0A257") >= 0 && warm.indexOf("#64d2ff") < 0, "the dial with a tint takes it, no blue left (" + warm.join() + ")");

// ---------------- 3. a design keeps it; Studio lists it ----------------
ok(K.kept(CD, "aircon", { entity: "climate.airtouch_3", tint: "accent" }).tint === "accent", "a design keeps tint accent");
ok(K.kept(CD, "aircon", { tint: "mode" }).tint === "mode", "a design keeps tint mode");
ok(K.kept(CD, "aircon", { tint: "#ff0000" }).tint === undefined && K.kept(CD, "aircon", { tint: "<b>" }).tint === undefined, "anything else is dropped");
const st = (T.C.settings("aircon") || []).filter((s) => s.key === "tint")[0];
ok(st && st.store === "design" && st["default"] === "mode" && st.options.map((o) => o[0]).join() === "mode,accent", "widget-caps lists Colour: By mode (default) or the widget's accent");

done();
