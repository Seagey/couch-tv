// Popup menus expose the highlighted entry to screen readers (#290):
// aria-current="true" on the active item and aria-activedescendant on the menu container.
// Run: node tests/test_menu_active_descendant.mjs
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.join(path.dirname(fileURLToPath(import.meta.url)), ".."));
const app = fs.readFileSync(path.join(ROOT, "tv-home/web/app.js"), "utf8").replace(/\r\n/g, "\n");

let passed = 0;
const fails = [];
const ok = (c, m) => { if (c) passed++; else { fails.push(m); console.log("FAIL " + m); } };

ok(/function markMenu\(pop, at\)/.test(app), "markMenu helper is defined");
for (const [name, call] of [
  ["inputs", "markMenu(pop, inI);"],
  ["app", "markMenu(pop, amI);"],
  ["shelf", "markMenu(pop, smI);"],
  ["gear", "markMenu(pop, gi);"],
]) ok(app.includes(call), name + " menu calls markMenu");

const body = app.split("function markMenu(")[1].split("\n  }")[0];
ok(/setAttribute\("aria-current", "true"\)/.test(body), "active item gets aria-current=true");
ok(/removeAttribute\("aria-current"\)/.test(body), "inactive items clear aria-current");
ok(/setAttribute\("aria-activedescendant", activeId\)/.test(body), "menu sets aria-activedescendant");
ok(/removeAttribute\("aria-activedescendant"\)/.test(body), "menu clears aria-activedescendant when empty");

console.log(passed + " passed, " + fails.length + " failed");
process.exit(fails.length ? 1 : 0);
