// Keep watching and dock tiles expose listbox/option semantics to screen readers (#290).
// Run: node tests/test_tile_aria_roles.mjs
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.join(path.dirname(fileURLToPath(import.meta.url)), ".."));
const html = fs.readFileSync(path.join(ROOT, "tv-home/web/index.html"), "utf8");
const app = fs.readFileSync(path.join(ROOT, "tv-home/web/app.js"), "utf8").replace(/\r\n/g, "\n");

let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + m); } };

ok(/id="shelf"[^>]*role="listbox"/.test(html), "#shelf has role=listbox");
ok(/id="grid"[^>]*role="listbox"/.test(html), "#grid has role=listbox");
ok(/function markTile\(el, focused\)/.test(app), "markTile helper is defined");
ok(/setAttribute\("role", "option"\)/.test(app), "tiles get role=option");
ok(/setAttribute\("aria-selected", focused \? "true" : "false"\)/.test(app), "tiles expose aria-selected");
ok(app.includes("markTile(shelfEls[s], true)"), "focused shelf tile marks aria-selected=true");
ok(app.includes("markTile(gridEls[g], true)"), "focused dock tile marks aria-selected=true");
ok(app.includes("markTile(liveEls[li], true)"), "focused live tile marks aria-selected=true");
ok(app.includes("markTile(el, false)"), "clearFocus clears aria-selected on tiles");

console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
