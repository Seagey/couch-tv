// Keep watching on a TV with a bridge, with this TV's Watch Next rows merged in (tv-home/web/keep-merge.js,
// home.watch_next_with_bridge, #404): a show only an app's row knows gets a card, one card per show with the
// newer winning, and the rows the bridge leaves out, skips or had dismissed stay out.
// Run: node tests/test_keep_merge.mjs
import fs from "node:fs";
import vm from "node:vm";
import path from "node:path";
import assert from "node:assert";
import { fileURLToPath } from "node:url";

const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const ctx = { window: {} };
vm.runInNewContext(fs.readFileSync(path.join(ROOT, "tv-home/web/keep-merge.js"), "utf8"), ctx);
const { merge, addPicks } = ctx.window.KeepMerge;
let n = 0;
const eq = (a, b, m) => { assert.deepStrictEqual(a, b, m); n++; };

const H = 3600 * 1000, NOW = Date.parse("2026-12-11T21:00:00+00:00");
const iso = (ms) => new Date(ms).toISOString().replace(".000Z", "+00:00");
const card = (title, ago, pkg = "com.netflix.ninja") => ({ id: "h-" + title, title, last_played: iso(NOW - ago), source: "bridge", app: { package: pkg } });
const row = (title, ago, pkg = "org.jellyfin.androidtv", id = "wn-" + title) => ({ id, wn: true, title, engaged: NOW - ago, package: pkg, app: { package: pkg } });
const ids = (list) => Array.from(list, (c) => c.id);

// the case in #404: Jellyfin's Blue Bloods row, which the bridge never logged, gets a card in time order
eq(ids(merge([card("Ozark", 2 * H), card("Lupin", 30 * H)], [row("Blue Bloods", 1 * H)], 10)),
  ["wn-Blue Bloods", "h-Ozark", "h-Lupin"], "a show only a row knows gets a card");

// one card per show: the newer wins, a tie keeps the bridge's card, and "(US)" is the same show
eq(ids(merge([card("Ozark", 5 * H)], [row("Ozark", 1 * H, "com.netflix.ninja")], 10)), ["wn-Ozark"], "a newer row wins");
eq(ids(merge([card("Ozark", 1 * H)], [row("Ozark", 5 * H, "com.netflix.ninja")], 10)), ["h-Ozark"], "an older row does not");
eq(ids(merge([card("Ozark", 1 * H)], [row("Ozark", 1 * H, "com.netflix.ninja")], 10)), ["h-Ozark"], "a tie keeps the bridge's card");
eq(ids(merge([card("The Office", 1 * H)], [row("The Office (US)", 3 * H)], 10)), ["h-The Office"], "a bracket is the same show");

// rows that stay out: the apps history leaves out, skip_watch_next, dismissed by id or by app and title
const out = merge([card("Ozark", 2 * H)], [
  row("A video", 1 * H, "com.google.android.youtube.tv"), row("A song", 1 * H, "com.spotify.tv.android"),
  row("Skipped", 1 * H, "com.tcl.browser"), row("Gone by id", 1 * H), row("Gone by title", 1 * H),
], 10, ["com.tcl.browser"], ["wn-Gone by id", "org.jellyfin.androidtv|Gone by title"]);
eq(ids(out), ["h-Ozark"], "left out, skipped and dismissed rows stay out");

// no usable rows: the bridge's cards as they came; and never more than max
const cards = [card("B", 1 * H), card("A", 1 * H)];
eq(ids(merge(cards, [], 10)), ["h-B", "h-A"], "no rows changes nothing");
eq(ids(merge(cards, null, 10)), ["h-B", "h-A"], "no Watch Next at all changes nothing");
eq(merge([card("A", 1 * H)], [row("B", 2 * H), row("C", 3 * H)], 2).length, 2, "at most max cards");

// the apps' notification picks (AppPicks.kt, #122 and #183, a Fire TV's Netflix): they come after the real cards
const pick = (title, ago, pkg = "com.netflix.ninja", id = "nt:" + title) => ({ id, wn: true, pick: true, title, engaged: NOW - ago, package: pkg, app: { package: pkg } });
eq(ids(addPicks([card("Ozark", 5 * H)], [pick("Lupin", 1 * H), pick("Dark", 2 * H)], 10)), ["h-Ozark", "nt:Lupin", "nt:Dark"],
  "picks follow the real cards, newest first, even when newer than them");
eq(ids(addPicks([card("Ozark", 5 * H)], [pick("Ozark", 1 * H), pick("Lupin", 2 * H)], 10)), ["h-Ozark", "nt:Lupin"],
  "a show already in the row keeps its own card, whoever is newer");
eq(ids(addPicks([card("The Office", 5 * H)], [pick("The Office (US)", 1 * H)], 10)), ["h-The Office"], "a bracket is the same show");
eq(ids(addPicks([], [pick("Lupin", 3 * H, "a.one", "x"), pick("Lupin", 1 * H, "a.two", "y")], 10)), ["y"], "one pick per show, the newer");
eq(ids(addPicks([], [pick("A", 1 * H), pick("B", 1 * H), pick("C", 1 * H)], 10)), ["nt:A", "nt:B", "nt:C"], "a batch posted at once keeps its order");
eq(ids(addPicks([card("A", 1 * H), card("B", 2 * H)], [pick("C", 1 * H), pick("D", 1 * H)], 3)), ["h-A", "h-B", "nt:C"], "picks fill only what is left of max");
eq(ids(addPicks([card("A", 1 * H), card("B", 2 * H)], [pick("C", 1 * H)], 1)), ["h-A"], "max below the cards never adds a pick");
const left = addPicks([], [
  pick("A video", 1 * H, "com.google.android.youtube.tv"), pick("Skipped", 1 * H, "com.tcl.browser"),
  pick("Gone by id", 1 * H), pick("Gone by title", 1 * H), pick("Kept", 1 * H),
], 10, ["com.tcl.browser"], ["nt:Gone by id", "com.netflix.ninja|Gone by title"]);
eq(ids(left), ["nt:Kept"], "left out, skipped and dismissed picks stay out");
eq(ids(addPicks([card("A", 1 * H)], [], 10)), ["h-A"], "no picks changes nothing");
eq(ids(addPicks([card("A", 1 * H)], null, 10)), ["h-A"], "no picks at all changes nothing");
eq(ids(addPicks([], [pick("", 1 * H), { id: "z", title: "No app" }], 10)), [], "a pick with no title or no app is left out");

// Watch Next rows by person: the same rows no longer show on both profiles
{
  const { owners } = ctx.window.KeepMerge;
  const ppl = ["a", "b"];
  const r1 = row("Ozark", 1 * H, "com.netflix.ninja"), r2 = row("Bluey", 2 * H, "com.disney.disneyplus");
  const first = owners([r1, r2], null, "a", ppl);
  eq(ids(first.mine([r1, r2], "b")), ["wn-Ozark", "wn-Bluey"], "rows there the first time belong to everyone");
  const r3 = row("Lupin", 0, "com.netflix.ninja");
  const second = owners([r3, r1, r2], first.map, "b", ppl);
  eq(ids(second.mine([r3, r1, r2], "a")), ["wn-Ozark", "wn-Bluey"], "a new row goes to the person who was on the couch, not the other");
  eq(ids(second.mine([r3, r1, r2], "b")), ["wn-Lupin", "wn-Ozark", "wn-Bluey"], "and that person sees it");
  const r1b = { ...r1, episode: 4, season: 1 };
  const third = owners([r3, r1b, r2], second.map, "a", ppl);
  eq(ids(third.mine([r3, r1b, r2], "b")), ["wn-Lupin", "wn-Bluey"], "a new episode moves the show to whoever watched it");
  eq(ids(third.mine([r3, r1b, r2], "a")), ["wn-Ozark", "wn-Bluey"], "the watcher keeps it, the other profile loses it");
  eq(ids(owners([r1], second.map, "a", ["a"]).mine([r1, r3], "b")), ["wn-Ozark", "wn-Lupin"], "one person in the house sees every row");
  eq(third.changed, true, "a change is flagged so it is saved");
  eq(owners([r3, r1b, r2], third.map, "a", ppl).changed, false, "nothing changed, nothing saved");
}

// apps hidden on this TV count as skipped (#504): a box's own Netflix, hidden from the dock, posts rows nobody watched
{
  const { skipped } = ctx.window.KeepMerge;
  eq(Array.from(skipped(["com.tcl.browser"], ["com.netflix.ninja", "com.tcl.browser"])), ["com.tcl.browser", "com.netflix.ninja"],
    "skip_watch_next and the hidden apps, once each");
  eq(Array.from(skipped(undefined, ["com.netflix.ninja"])), ["com.netflix.ninja"], "no skip_watch_next: the hidden apps alone");
  eq(Array.from(skipped(["a.b"], null)), ["a.b"], "nothing hidden: skip_watch_next alone");
  eq(Array.from(skipped("a.b", [1, "", "c.d"])), ["c.d"], "anything but a list of package names is ignored");
  const hidden = skipped([], ["com.netflix.ninja"]);
  eq(ids(merge([card("Ozark", 2 * H, "org.jellyfin.androidtv")], [row("Grifters", 1 * H, "com.netflix.ninja"), row("Blue Bloods", 3 * H)], 10, hidden)),
    ["h-Ozark", "wn-Blue Bloods"], "a hidden app's rows stay out of the merge");
  eq(ids(addPicks([], [pick("Lupin", 1 * H), pick("Dark", 1 * H, "com.disney.disneyplus")], 10, hidden)), ["nt:Dark"],
    "and its picks too");
  eq(ids(merge([], [row("Grifters", 1 * H, "com.netflix.ninja")], 10, skipped([], []))), ["wn-Grifters"], "unhidden, its rows come back");

  // all three places in app.js that keep rows out go through keepSkip, so none of them misses the hidden apps
  const app = fs.readFileSync(path.join(ROOT, "tv-home/web/app.js"), "utf8");
  eq((app.match(/keepSkip\(/g) || []).length, 4, "keepSkip is defined once and used in three places");
  eq(/skip_watch_next\)? \|\| \[\]/.test(app), false, "no place reads skip_watch_next on its own any more");
}

// Spotify's podcast row is never a show, on a TV with no bridge too; every other app's row stays there
{
  const { notMusic } = ctx.window.KeepMerge;
  eq(ids(notMusic([row("A podcast", 0, "com.spotify.tv.android"), row("A song", 0, "com.spotify.music"),
    row("Ozark", 1 * H, "com.netflix.ninja"), row("A video", 1 * H, "com.google.android.youtube.tv")])), ["wn-Ozark", "wn-A video"],
    "Spotify stays out with no bridge, the rest stays in");
  eq(ids(notMusic(null)), [], "no rows is fine");
  const app = fs.readFileSync(path.join(ROOT, "tv-home/web/app.js"), "utf8");
  const offline = app.slice(app.indexOf("function refreshNow()"), app.indexOf('api("GET", "/api/people")', app.indexOf("function refreshNow()")));
  eq(/wn = window\.KeepMerge\.notMusic\(wn\)/.test(offline), true, "the home with no bridge uses it");
}

console.log("ok " + n + " checks");
