// The VPN widget (widgets.js R.vpn, Vpn.kt through TVOS.vpn): On while a VPN app on the TV is connected,
// Off when none is, "Not on this TV" where the Couch TV app's bridge is missing. Its VPN app is optional:
// none picked shows "VPN" and never every app on the TV; one picked names the widget and OK opens it; an
// app picked in a design that this TV does not have is left out. No live calls.
// Run: node tests/test_widget_vpn.js
const K = require("./web-widgets-kit");
const { ok, done } = K.counter("VPN widget");

console.log("Running VPN widget tests...");

const fs = require("fs"), path = require("path"), vm = require("vm");
const T = K.home(), W = T.W, C = T.C;
// the app catalogue too, so a design's catalogue id ("openvpn") turns into this TV's package
vm.runInContext(fs.readFileSync(path.join(__dirname, "../tv-home/web/app-catalogue.js"), "utf8"), T.sb);
const data = { apps: [{ package: "de.blinkt.openvpn", name: "OpenVPN for Android" }, { package: "com.netflix.ninja", name: "Netflix" }] };
function draw(state, opts, env, w) {
  if (state === undefined) delete T.sb.window.TVOS; else T.sb.window.TVOS = { vpn: () => state };
  return W.render({ id: "v", type: "widget", kind: "vpn", size: w > 300 ? "wtile" : "tile", w: w || 213, h: 216, opts: opts || {} }, env || { data });
}
const text = (el) => el.textContent;

// 1. on, off and could not tell
ok(/On$/.test(text(draw("on"))) && draw("on").getAttribute("data-vpn") === "on", "a VPN connected: On");
ok(/Off$/.test(text(draw("off"))) && draw("off").getAttribute("data-vpn") === "off", "none connected: Off");
ok(/Not sure$/.test(text(draw(""))) && draw("").getAttribute("data-vpn") === "unknown", "Android could not tell: Not sure");
ok(/Not sure$/.test(text(draw("tunnel"))), "anything else from the bridge: Not sure, never shown as it came");
ok(/Not on this TV/.test(text(draw(undefined))), "no bridge (a web TV, VIDAA): Not on this TV");
T.sb.window.TVOS = { vpn: () => { throw new Error("gone"); } };
ok(/Not sure$/.test(text(W.render({ id: "v", type: "widget", kind: "vpn", w: 213, h: 216, opts: {} }, { data }))), "a bridge that throws: Not sure");
ok(/^VPNOn$/.test(text(draw("off", {}, { demo: true }))), "Couch TV Studio's demo: On");

// 2. no app picked: named VPN, nothing to open, never every app on the TV
const none = draw("on");
ok(/^VPN/.test(text(none)) && none.getAttribute("data-act") !== "app", "no app picked: VPN, and OK opens no app");
ok(W.appKeys({ id: "v", kind: "vpn", opts: {} }, { data }).length === 0, "no app picked holds no app (Hold OK offers Add app)");
ok(W.appKinds().indexOf("vpn") >= 0 && W.appMax("vpn") === 1, "one app, changed with Hold OK like an App tile");

// 3. an app picked: its name, and OK opens it
const picked = draw("on", { apps: ["de.blinkt.openvpn"] });
ok(/^OpenVPN for Android/.test(text(picked)), "named after the picked app (" + text(picked) + ")");
ok(picked.getAttribute("data-act") === "app" && picked.getAttribute("data-arg") === "de.blinkt.openvpn", "OK opens the picked app");
ok(picked.getAttribute("data-slot") === "0", "the app's place, so Hold OK offers Change app and Remove");
const byId = draw("on", { apps: ["openvpn"] });
ok(byId.getAttribute("data-arg") === "de.blinkt.openvpn", "a design's catalogue id opens this TV's OpenVPN");
const labelled = draw("on", { apps: ["de.blinkt.openvpn"], label: "Home VPN" });
ok(/^Home VPN/.test(text(labelled)) && labelled.getAttribute("data-arg") === "de.blinkt.openvpn", "a heading wins over the app's name, OK still opens it");
const gone = draw("on", { apps: ["com.wireguard.android"] });
ok(/^VPN/.test(text(gone)) && gone.getAttribute("data-act") !== "app", "an app this TV does not have: plain VPN, nothing to open");

// 4. the record and the rules
const rec = C.get("vpn");
ok(rec && rec.status === "works" && rec.platforms["Google TV"].on === "yes" && rec.platforms.webOS.on === "no", "works on Google TV, not on webOS");
const s = C.settings("vpn");
ok(s.length === 1 && s[0].key === "apps" && s[0].type === "apps" && /Optional/.test(s[0].help), "one optional setting: the VPN app");
const CD = K.design();
ok(CD.wkinds().indexOf("vpn") >= 0, "the TV accepts the kind");
const keptOpts = K.kept(CD, "vpn", { label: "Home VPN", apps: ["openvpn"] });
ok(keptOpts.label === "Home VPN", "a design keeps its heading");
ok(JSON.stringify(keptOpts.apps) === '["openvpn"]', "and the VPN app picked in Couch TV Studio (" + JSON.stringify(keptOpts.apps) + ")");

done();
