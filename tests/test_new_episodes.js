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
    removeItem: (k) => { delete storage[k]; },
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

const ep = (season, episode, airdate) => ({ season, episode, airdate });
assert.strictEqual(ctx.isNewerEp(ep(2, 5, "2025-01-01"), 2, 4, "2024-12-20"), true);
assert.strictEqual(ctx.isNewerEp(ep(2, 5, "2025-01-01"), 2, 5, "2024-12-20"), false);
assert.strictEqual(ctx.isNewerEp(ep(2, 5, "2025-01-01"), 3, 1, "2024-12-20"), false);

// #505: Watch Next rows give season and episode as text, so the same season matches too
assert.strictEqual(ctx.isNewerEp(ep(2, 5, "2025-01-01"), "2", "4", "2024-12-20"), true, "a text season still matches");
assert.strictEqual(ctx.isNewerEp(ep(3, 1, "2025-01-01"), "2", "10", "2024-12-20"), true, "a newer season");

// #505: only an episode out after the show was last watched, in whole days. The cards from the issue:
assert.strictEqual(ctx.isNewerEp(ep(14, 18, "2024-12-13"), "6", "19", "2026-12-22"), false, "Blue Bloods: the end of an older show is not new");
assert.strictEqual(ctx.isNewerEp(ep(2, 15, "2026-04-16"), "2", "4", "2026-12-06"), false, "The Pitt: aired months before it was watched");
assert.strictEqual(ctx.isNewerEp(ep(2, 6, "2026-11-05"), "2", "1", "2026-11-05"), false, "Black Doves: out the day it was watched is not new");
assert.strictEqual(ctx.isNewerEp(ep(2, 6, "2026-11-06"), "2", "1", "2026-11-05"), true, "out the day after: new");

// #505: no watched day or no airdate (an entry from before this fix): no badge rather than a wrong one
assert.strictEqual(ctx.isNewerEp(ep(2, 5, "2025-01-01"), 2, 4, ""), false, "no watched day");
assert.strictEqual(ctx.isNewerEp({ season: 2, episode: 5 }, 2, 4, "2024-12-20"), false, "no airdate");
assert.strictEqual(ctx.isNewerEp(null, 2, 4, "2024-12-20"), false, "no latest episode");

// the watched day: a Watch Next row's engaged (ms), a bridge card's last_played, on this TV's clock
const local = (y, m, d, h) => new Date(y, m - 1, d, h).getTime();
assert.strictEqual(ctx.watchedDay({ engaged: local(2026, 12, 22, 22) }), "2026-12-22", "a row's engaged");
assert.strictEqual(ctx.watchedDay({ last_played: new Date(local(2026, 3, 9, 8)).toISOString() }), "2026-03-09", "a card's last_played");
assert.strictEqual(ctx.watchedDay({ title: "No date" }), "", "neither");
assert.strictEqual(ctx.watchedDay({ last_played: "not a date" }), "", "a bad last_played");

// a cache from before #505 (no airdate) is not used: the show is looked up again
storage["tvhome.neweps"] = JSON.stringify({ severance: { ts: Date.now(), ep: { season: 2, episode: 5 } } });

const shows = [{ title: "Severance", season: 2, episode: 4, engaged: local(2024, 12, 20, 21) }];
ctx.checkNewEpisodes(shows);
setImmediate(() => {
  assert.strictEqual(calls.length, 2, "fetched show and episodes");
  assert.strictEqual(shows[0]._newEp.season, 2);
  assert.strictEqual(shows[0]._newEp.episode, 5);
  assert.strictEqual(rendered, 1, "re-rendered shelf with new episode");
  assert.strictEqual(JSON.parse(storage["tvhome.neweps2"]).severance.ep.airdate, "2025-01-01", "the airdate is cached");
  assert.strictEqual("tvhome.neweps" in storage, false, "the old cache is dropped");
  // Cached on second call
  const again = [{ title: "Severance", season: 2, episode: 4, engaged: local(2024, 12, 20, 21) }];
  ctx.checkNewEpisodes(again);
  assert.strictEqual(calls.length, 2, "used 6h cache");
  assert.strictEqual(again[0]._newEp.episode, 5, "badged from the cache");
  // watched after the episode came out: no badge, from the same cache
  const later = [{ title: "Severance", season: 2, episode: 4, last_played: "2025-02-01T20:00:00+00:00" }];
  ctx.checkNewEpisodes(later);
  assert.strictEqual(later[0]._newEp, undefined, "watched after it aired: not new");
  console.log("New episodes badge tests passed.");
});
