const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(
  path.join(__dirname, "..", "tv-home", "web", "app.js"),
  "utf8"
);

const start = src.indexOf("function myScenes(list) {");
const end = src.indexOf("function sceneClass(s)", start);
assert.ok(start > 0 && end > start, "myScenes() must exist in app.js");

const snippet = src.slice(start, end);
const ctx = { BUILT_IN: [{ id: "night" }] };
vm.createContext(ctx);
vm.runInContext(snippet, ctx);

const res = ctx.myScenes([
  { id: "lake", name: "Lake", url: "https://example.com/lake.jpg", cutout: true, video: true },
  { id: "bad", name: "Bad", url: "javascript:alert(1)" },
  { id: "local", name: "Local", cutout: true, video: true },
]);

assert.strictEqual(res.length, 3);

// Web URL scene
assert.strictEqual(res[0].id, "lake");
assert.strictEqual(res[0].src, "https://example.com/lake.jpg");
assert.strictEqual(res[0].photo, "");
assert.strictEqual(res[0].fg, false);
assert.strictEqual(res[0].glass, false);
assert.strictEqual(res[0].video, false);

// Non-http(s) URL falls back to local path
assert.strictEqual(res[1].id, "bad");
assert.strictEqual(res[1].src, "");
assert.strictEqual(res[1].photo, "mine/scene-bad");

// Local scene unchanged
assert.strictEqual(res[2].id, "local");
assert.strictEqual(res[2].src, "");
assert.strictEqual(res[2].photo, "mine/scene-local");
assert.strictEqual(res[2].fg, true);
assert.strictEqual(res[2].glass, true);
assert.strictEqual(res[2].video, true);

console.log("test_my_scenes_url.js passed.");
