// Editor fixes (9 Dec 2026): one clock with looks, drawn in node on the small fake DOM (no layout, so sizes
// are the middling guess; this checks the structure, not the pixels).
// Run: node tests/test_clock_looks.js
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const { fakeDocument, fixedDate } = require("./fake-dom");

const web = path.join(__dirname, "../tv-home/web");
const D = fixedDate(Date);
const sandbox = { document: fakeDocument(), Date: D, setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {}, console };
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(web, "app-catalogue.js"), "utf8"), sandbox);
vm.runInContext(fs.readFileSync(path.join(web, "widgets.js"), "utf8"), sandbox);
const W = sandbox.window.CouchWidgets;
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };
const draw = (o, env) => W.render(o, env || { demo: true, designer: true, data: {} });
const html = (el) => JSON.stringify([el.textContent, el.style && el.style.cssText, el.childNodes.map(function f(c) { return c.style ? [c.style.cssText, c.childNodes.map(f)] : c.textContent; })]);
const clock = (opts, style, extra) => draw(Object.assign({ id: "c", type: "widget", kind: "clock", w: 600, h: 300, opts, style: Object.assign({ panel: "none" }, style) }, extra || {}));

ok(/Antonio/.test(html(clock({ look: "tall" }))), "tall look: Antonio when no font is chosen");
ok(!/Antonio/.test(html(clock({ look: "tall" }, { font: "mono" }))) && /Roboto Mono/.test(html(clock({ look: "tall" }, { font: "mono" }))), "tall look honours style.font");
ok(!/Antonio/.test(html(clock({ look: "plain" }))), "plain look is not Antonio");
ok(/scene-/.test(html(clock({ look: "glass" }))), "glass look draws the scene in the digits");
ok(/Antonio/.test(html(draw({ id: "t", type: "widget", kind: "tallclock", w: 600, h: 300, style: { panel: "none" } }))), "the old tallclock kind still draws, tall");
ok(/scene-/.test(html(draw({ id: "g", type: "widget", kind: "glassclock", w: 600, h: 300, style: { panel: "none" } }))), "the old glassclock kind still draws, glass");
// the date line at a low box height, small under the time
const low = clock({ look: "plain", date: "short" }, {}, { w: 500, h: 120 });
ok(/[A-Z][a-z]{2} \d{1,2} [A-Z][a-z]{2}/.test(low.textContent), "short date shows in a 120 px box: " + low.textContent);
ok(!/[A-Z][a-z]{2} \d{1,2} [A-Z][a-z]{2}/.test(clock({ look: "plain", date: false }).textContent), "date false: no date line");
// no box: no padding; a box keeps a small one
const bare = clock({ look: "tall" }), boxed = clock({ look: "tall" }, { panel: "glass" });
ok(boxed.style["--pad"] === "8px" || /--pad/.test(JSON.stringify(boxed.style)), "a boxed clock sets a small edge");
ok(bare.style["--pad"] === undefined, "a bare clock leaves the edge at 0 (cw-bare)");
// the dock: icon size, rows when the box is tall, the round YouTube icon, the widget's own opacity
const dock = (opts, style, h) => draw({ id: "d", type: "widget", kind: "dock", w: 900, h: h || 130, opts: Object.assign({ apps: ["netflix", "youtube", "stan", "iview", "sbs", "7plus", "9now", "10play"], more: false }, opts), style: Object.assign({ panel: "none" }, style) });
const rowsOf = (el) => (JSON.stringify(el.childNodes, (k, v) => (k === "parentNode" ? undefined : v)).match(/cw-rowbreak/g) || []).length;
ok(rowsOf(dock({ icon: 100 })) === 0, "a short dock stays one row");
ok(rowsOf(dock({ icon: 100 }, {}, 400)) >= 1, "a tall dock wraps into more rows");
ok(/youtube-round/.test(JSON.stringify(dock({ icon: 100 }, { app_shape: "circle" }), (k, v) => (k === "parentNode" ? undefined : v))), "circle shape asks for the round icon");
console.log("clock looks: " + n + " checks passed");
