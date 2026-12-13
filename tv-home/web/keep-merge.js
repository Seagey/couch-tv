// Keep watching on a TV with a bridge, with this TV's Watch Next rows in it too (home.watch_next_with_bridge,
// off by default, #404). The bridge's cards come from couch-tv's own history, so an app whose plays it cannot
// read (Jellyfin's media session says no state while it plays) never gets a card there, though the same TV
// with no bridge shows that app's Watch Next row. Switched on, the rows join the bridge's cards the way the
// on-TV app's watch_next_with_adb does (KeepMerge.kt, #392): one card per show, the newer wins (on a tie the
// bridge's card stays), newest first. Rows from the apps the bridge leaves out of history (NOT_KEPT: YouTube,
// Spotify, Twitch, Moonlight) stay out, and so do skip_watch_next's and the ones dismissed on this TV.
// addPicks below adds the apps' notification picks after the cards, for a Fire TV.
(function (root) {
  var LEFT_OUT = ["com.google.android.youtube.tv", "com.spotify.tv.android", "tv.twitch.android.app", "com.limelight"];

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

  root.KeepMerge = { merge: merge, addPicks: addPicks, LEFT_OUT: LEFT_OUT };
})(window);
