// Keep watching on a TV with a bridge, with this TV's Watch Next rows in it too (home.watch_next_with_bridge,
// off by default, #404). The bridge's cards come from couch-tv's own history, so an app whose plays it cannot
// read (Jellyfin's media session says no state while it plays) never gets a card there, though the same TV
// with no bridge shows that app's Watch Next row. Switched on, the rows join the bridge's cards the way the
// on-TV app's watch_next_with_adb does (KeepMerge.kt, #392): one card per show, the newer wins (on a tie the
// bridge's card stays), newest first. Rows from the apps the bridge leaves out of history (NOT_KEPT: YouTube,
// Spotify, Twitch, Moonlight) stay out, and so do skip_watch_next's, the apps hidden on this TV and the ones
// dismissed on this TV.
// addPicks below adds the apps' notification picks after the cards, for a Fire TV.
(function (root) {
  // Spotify puts a podcast nobody played on this TV in Watch Next (the same row, with the same time, on every TV
  // signed in to the account). It is never a show to keep watching, with a bridge or without one.
  var MUSIC = ["com.spotify.tv.android", "com.spotify.music"];
  var LEFT_OUT = ["com.google.android.youtube.tv", "tv.twitch.android.app", "com.limelight"].concat(MUSIC);

  // the bridge's "The Office" and an app's "The Office (US)" are one show, as in server.py's continue_items
  function norm(s) {
    return String(s || "").toLowerCase().replace(/\s*\([^)]*\)\s*$/, "").replace(/[^a-z0-9]+/g, " ").replace(/^ +| +$/g, "");
  }
  function pkgOf(it) { return (it.app && it.app.package) || it.package || ""; }
  function whenOf(it) {
    if (it.wn) return Number(it.engaged) || 0;
    var t = Date.parse(it.last_played || "");
    return isNaN(t) ? 0 : t;
  }

  // the packages kept out of Keep watching: home.skip_watch_next and the apps hidden on this TV (#504), so an app
  // hidden from the dock (a box's own Netflix nobody signed in to) brings no rows either. Unhiding brings them back.
  function skipped(skip, hidden) {
    var out = [];
    [skip, hidden].forEach(function (list) {
      (Array.isArray(list) ? list : []).forEach(function (p) {
        if (typeof p === "string" && p && out.indexOf(p) === -1) out.push(p);
      });
    });
    return out;
  }

  function notMusic(rows) {
    return (rows || []).filter(function (r) { return MUSIC.indexOf(pkgOf(r)) === -1; });
  }

  function usable(rows, skip, dismissed) {
    return (rows || []).filter(function (r) {
      var pkg = pkgOf(r);
      if (!pkg || !r.title || LEFT_OUT.indexOf(pkg) !== -1 || (skip || []).indexOf(pkg) !== -1) return false;
      return (dismissed || []).indexOf(String(r.id || "")) === -1 && (dismissed || []).indexOf(pkg + "|" + r.title) === -1;
    });
  }

  function merge(cards, rows, max, skip, dismissed) {
    rows = usable(rows, skip, dismissed);
    if (!rows.length) return cards.slice(0, max);
    var best = {}, keys = [];
    cards.concat(rows).forEach(function (c, i) {
      var k = norm(c.title);
      if (!k) return;
      var e = { c: c, at: whenOf(c), i: i };
      if (!Object.prototype.hasOwnProperty.call(best, k)) { keys.push(k); best[k] = e; }
      else if (e.at > best[k].at) best[k] = e;
    });
    // newest first; the index breaks ties, so the order never depends on how the browser sorts
    return keys.map(function (k) { return best[k]; })
      .sort(function (a, b) { return (b.at - a.at) || (a.i - b.i); })
      .slice(0, max)
      .map(function (e) { return e.c; });
  }

  // The recommendation cards apps post as notifications (AppPicks.kt, #122, #183) fill what is left of the row
  // after the real ones: a show already there (by its title) keeps its own card, whoever is newer, because
  // that card knows where you stopped. Picks of the same title are one card, newest first.
  function addPicks(cards, picks, max, skip, dismissed) {
    var have = {};
    cards.forEach(function (c) { have[norm(c.title)] = true; });
    var extra = usable(picks, skip, dismissed).map(function (c, i) { return { c: c, at: whenOf(c), i: i }; })
      .sort(function (a, b) { return (b.at - a.at) || (a.i - b.i); })
      .filter(function (e) {
        var k = norm(e.c.title);
        if (!k || have[k]) return false;
        return (have[k] = true);
      });
    return cards.concat(extra.map(function (e) { return e.c; })).slice(0, max);
  }

  // Android's Watch Next rows say nothing about who watched. With two or more people, each row goes to the
  // person on the couch when it first showed up or when its episode changed; rows already there the first
  // time this runs belong to everyone ("*"). `map` is what the TV kept last time: {sig: {o: owner, e: episode}}.
  // Returns {map, mine(rows, person)}; save map back. One person in the house sees every row.
  function rowSig(r) { return pkgOf(r) + "|" + (r.title || ""); }
  function rowEp(r) { return (r.season || "") + "x" + (r.episode || "") + "|" + (r.episode_title || ""); }
  function owners(rows, map, who, ids) {
    var fresh = !map || typeof map !== "object", next = {}, changed = fresh;
    (rows || []).forEach(function (r) {
      var sig = rowSig(r), ep = rowEp(r), old = fresh ? null : map[sig];
      if (!old) { next[sig] = { o: fresh ? "*" : (who || "*"), e: ep }; if (!fresh) changed = true; }
      else if (old.e !== ep) { next[sig] = { o: who || "*", e: ep }; changed = true; }
      else next[sig] = old;
    });
    if (!fresh && Object.keys(map).length !== Object.keys(next).length) changed = true;
    return {
      map: next,
      changed: changed,
      mine: function (list, person) {
        if (!ids || ids.length < 2) return list;
        return (list || []).filter(function (r) {
          var o = (next[rowSig(r)] || {}).o;
          return !o || o === "*" || o === person || ids.indexOf(o) === -1;
        });
      }
    };
  }

  root.KeepMerge = { merge: merge, addPicks: addPicks, owners: owners, skipped: skipped, notMusic: notMusic, LEFT_OUT: LEFT_OUT };
})(window);
