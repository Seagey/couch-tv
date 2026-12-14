const fs = require("fs");
const path = require("path");
const assert = require("assert");
const vm = require("vm");

console.log("Running new episodes badge tests...");
const appJs = fs.readFileSync(path.join(__dirname, "../tv-home/web/app.js"), "utf8");

// Syntax check on app.js
new vm.Script(appJs, { filename: "tv-home/web/app.js" });

const start = appJs.indexOf("  var NEW_EPS_KEY");
const end = appJs.indexOf("  // ---------------- who is watching:");
assert(start > 0 && end > start, "new episodes block found");

let rendered = 0;
const storage = {};
const calls = [];
const ctx = {
  HOME: { new_episodes: true },
  localStorage: {
    getItem: (k) => (k in storage ? storage[k] : null),
    setItem: (k, v) => { storage[k] = String(v); },
  },
  renderShelf: () => { rendered++; },
  fetch: async (url) => {
    calls.push(url);
    if (url.includes("singlesearch")) return { ok: true, json: async () => ({ id: 42 }) };
    return {
      ok: true,
      json: async () => [
        { season: 2, number: 5, airdate: "2025-01-01" },
        { season: 3, number: 1, airdate: "2099-01-01" }, // unaired
      ],
    };
  },
};

vm.runInNewContext(appJs.slice(start, end), ctx);

assert.strictEqual(ctx.isNewerEp({ season: 2, episode: 5 }, 2, 4), true);
assert.strictEqual(ctx.isNewerEp({ season: 2, episode: 5 }, 2, 5), false);
assert.strictEqual(ctx.isNewerEp({ season: 2, episode: 5 }, 3, 1), false);

const shows = [{ title: "Severance", season: 2, episode: 4 }];
ctx.checkNewEpisodes(shows);
setImmediate(() => {
  assert.strictEqual(calls.length, 2, "fetched show and episodes");
  assert.strictEqual(shows[0]._newEp.season, 2);
  assert.strictEqual(shows[0]._newEp.episode, 5);
  assert.strictEqual(rendered, 1, "re-rendered shelf with new episode");
  // Cached on second call
  ctx.checkNewEpisodes([{ title: "Severance", season: 2, episode: 4 }]);
  assert.strictEqual(calls.length, 2, "used 6h cache");
  console.log("New episodes badge tests passed.");
});
