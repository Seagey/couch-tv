const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(
  path.join(__dirname, "..", "tv-home", "web", "app.js"),
  "utf8"
);
const start = src.indexOf("function lookSetting() {");
const end = src.indexOf("\n  }", start) + 4;
assert.ok(start > 0 && end > start, "lookSetting() must exist in app.js");

const snippet = src.slice(start, end);
const logs = [];
const ctx = {
  ST: { look: "classic" },
  HOME: { look: "night" },
  kept: () => null,
  console: { info: (m) => logs.push(m) },
};
vm.createContext(ctx);
vm.runInContext(snippet, ctx);

assert.strictEqual(ctx.lookSetting(), "classic");
assert.strictEqual(logs.length, 1);
assert.ok(logs[0].includes("overrides config.json home.look=night"));

logs.length = 0;
ctx.ST.look = "night";
assert.strictEqual(ctx.lookSetting(), "night");
assert.strictEqual(logs.length, 0);

console.log("test_look_override_log.js passed.");
