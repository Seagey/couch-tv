// The widgets that read the web: where each one's data comes from, the readers that turn a source's
// answer into what the widget draws, and the loader that asks each source only while its widget is on
// the home, at most once per refresh, and keeps the last answer on the TV so a reload asks nothing.
//
// Every source is free, needs no key and no account, and no server of couch-tv's is in the way: the TV
// asks the source itself, or, for a source a web page may not read (a news feed sends no CORS header),
// it asks through a relay that is part of couch-tv at home: the launcher on a Google TV, Android TV or
// Fire TV (http://tvos.invalid/webdata), the on-TV app or the home computer's bridge (/api/webdata).
// A relay only knows the sources named here (an id, never a link), so it can never be pointed elsewhere.
//
// What a widget gets (env.data.web, read by widgets.js and widget-detail.js), per source and id:
//   { ok: true, at: <ms>, v: <what the reader made>, stale: true when the last ask failed }
//   { ok: false, at: <ms>, err: "relay" | "failed" | "empty" | "paused" }   nothing to show, and why
//   nothing at all                                                    still being asked
//
// ES5 on purpose: old Android TV WebViews. Also a CommonJS module for tests.
(function (root) {
  "use strict";

  var MIN = 60000;

  // ---------------- news: public RSS feeds (each outlet's RSS terms: personal, non commercial reading) ----------------
  // Only the headline, its time and the outlet's name are shown; nothing is kept but the last answer.
  var FEEDS = {
    abc: { name: "ABC News", url: "https://www.abc.net.au/news/feed/45910/rss.xml" },
    "abc-justin": { name: "ABC News, just in", url: "https://www.abc.net.au/news/feed/51120/rss.xml" },
    "abc-sport": { name: "ABC Sport", url: "https://www.abc.net.au/news/feed/2942460/rss.xml" },
    "abc-business": { name: "ABC Business", url: "https://www.abc.net.au/news/feed/51892/rss.xml" },
    sbs: { name: "SBS News", url: "https://www.sbs.com.au/news/topic/latest/feed" },
    guardian: { name: "The Guardian Australia", url: "https://www.theguardian.com/au/rss" },
    bbc: { name: "BBC World", url: "https://feeds.bbci.co.uk/news/world/rss.xml" },
    rnz: { name: "RNZ", url: "https://www.rnz.co.nz/rss/national.xml" }
  };
  var FEED_DEFAULT = "abc";
  function feedOf(id) { return FEEDS[id] ? id : FEED_DEFAULT; }

  // the words a feed's markup may hold, as plain text (a headline is text, never markup)
  var ENT = { amp: "&", lt: "<", gt: ">", quot: "\"", apos: "'", nbsp: " ", ndash: "-", mdash: "-", lsquo: "'", rsquo: "'", ldquo: "\"", rdquo: "\"", hellip: "...", eacute: "é" };
  function plain(s) {
    s = String(s || "");
    s = s.replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, "$1");
    s = s.replace(/<[^>]*>/g, " ");
    s = s.replace(/&(#x[0-9a-f]{1,6}|#[0-9]{1,7}|[a-z]{2,8});/gi, function (m, e) {
      if (e.charAt(0) === "#") {
        var n = e.charAt(1).toLowerCase() === "x" ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
        return isFinite(n) && n > 31 && n < 0x110000 && n !== 0x7f ? (n > 0xffff ? String.fromCharCode(0xd800 + ((n - 0x10000) >> 10), 0xdc00 + ((n - 0x10000) & 0x3ff)) : String.fromCharCode(n)) : " ";
      }
      return Object.prototype.hasOwnProperty.call(ENT, e.toLowerCase()) ? ENT[e.toLowerCase()] : m;
    });
    // an em or en dash in a headline reads as a plain dash on the TV
    return s.replace(/[–—]/g, "-").replace(/[\u0000-\u001f\u007f\s]+/g, " ").trim();
  }
  function tagText(block, tag) {
    var m = new RegExp("<" + tag + "(?:\\s[^>]*)?>([\\s\\S]*?)</" + tag + ">", "i").exec(block);
    return m ? plain(m[1]) : "";
  }
  // RSS 2.0 <item> and Atom <entry>: the headline and when it was published (ms, or 0 when unknown),
  // newest first (headlines with no time keep their place after those with one)
  function parseRss(text, max) {
    text = String(text || "");
    max = max || 12;
    var out = [], seen = {}, re = /<(item|entry)[\s>][\s\S]*?<\/\1>/gi, m;
    while ((m = re.exec(text)) && out.length < 40) {
      var block = m[0], title = tagText(block, "title");
      if (!title || title.length < 4 || seen[title.toLowerCase()]) continue;
      seen[title.toLowerCase()] = 1;
      var when = tagText(block, "pubDate") || tagText(block, "dc:date") || tagText(block, "updated") || tagText(block, "published");
      var at = when ? Date.parse(when) : NaN;
      out.push({ title: title.length > 160 ? title.slice(0, 157).replace(/\s+\S*$/, "") + "..." : title, at: isFinite(at) ? at : 0, i: out.length });
    }
    out.sort(function (a, b) { return (b.at || 0) - (a.at || 0) || a.i - b.i; });
    return out.slice(0, max).map(function (x) { return { title: x.title, at: x.at }; });
  }
  // "12 min ago", "3 h ago", "Yesterday", "2 days ago": how long ago, plain; after a day it goes by the date
  function ago(at, now) {
    if (!at) return "";
    now = now || Date.now();
    var m = Math.round((now - at) / MIN);
    if (m < 1) return "Just now";
    if (m < 60) return m + " min ago";
    var h = Math.round(m / 60);
    var days = Math.round((new Date(now).setHours(0, 0, 0, 0) - new Date(at).setHours(0, 0, 0, 0)) / 86400000);
    return h < 24 || days < 1 ? h + " h ago" : days === 1 ? "Yesterday" : days + " days ago";
  }

  // ---------------- scores: ESPN's public scoreboards (free, no key, open to web pages) ----------------
  // Unofficial and undocumented: ESPN publishes no terms for them and may change them. Each TV asks for
  // its own household's viewing, one league per request, and shows only teams and scores.
  var ESPN = "https://site.api.espn.com/apis/site/v2/sports/";
  // teams: the competition's ladder, which names every team (asked at most once a week, for the Your
  // team picker). ESPN's /teams list would do too, but it sends no CORS header, so a TV page cannot
  // read it; the ladder can. Cricket has no ladder: its teams are the ones seen in its games.
  var LADDER = "https://site.api.espn.com/apis/v2/sports/";
  var LEAGUES = {
    afl: { name: "AFL", url: ESPN + "australian-football/afl/scoreboard", teams: LADDER + "australian-football/afl/standings" },
    nrl: { name: "NRL", url: ESPN + "rugby-league/3/scoreboard", teams: LADDER + "rugby-league/3/standings" },
    aleague: { name: "A-League", url: ESPN + "soccer/aus.1/scoreboard", teams: LADDER + "soccer/aus.1/standings" },
    epl: { name: "Premier League", url: ESPN + "soccer/eng.1/scoreboard", teams: LADDER + "soccer/eng.1/standings" },
    nba: { name: "NBA", url: ESPN + "basketball/nba/scoreboard", teams: LADDER + "basketball/nba/standings" },
    bbl: { name: "Big Bash", url: ESPN + "cricket/8044/scoreboard", teams: LADDER + "cricket/8044/standings" },
    cricket: { name: "Cricket", url: "https://site.web.api.espn.com/apis/v2/scoreboard/header?sport=cricket&lang=en&region=au", header: true }
  };
  var LEAGUE_DEFAULT = "nrl";
  var TEAMS = {};   // ESPN's team lists asked this session: { id: { at, list } }
  function leagueOf(id) { return LEAGUES[id] ? id : LEAGUE_DEFAULT; }
  function hex(c) { return /^#?[0-9a-f]{6}$/i.test(String(c || "")) ? "#" + String(c).replace("#", "").toLowerCase() : ""; }
  function cut(s, n) { s = plain(s); return s.length > n ? s.slice(0, n - 1).replace(/\s+\S*$/, "") : s; }
  function stateOf(s) { return s === "in" || s === "post" ? s : "pre"; }
  // full: the team's whole name ("Melbourne Renegades"), kept to match the household's team by
  function side(name, abbr, colour, score, win, home, full) {
    return { name: cut(name, 22), abbr: cut(abbr, 5).toUpperCase(), colour: hex(colour), score: plain(score === undefined || score === null ? "" : String(score)).slice(0, 40), win: win === true, home: !!home,
      full: cut(full || name, 40) };
  }
  // the name a game shows: ESPN's short name, unless that is only the letters (Big Bash: "MR" for the
  // Melbourne Renegades), then the whole name
  function shortName(t) {
    var s = String(t.shortDisplayName || ""), a = String(t.abbreviation || "");
    return s && s.length > 3 && s.toUpperCase() !== a.toUpperCase() ? s : t.displayName || t.name || s || a;
  }
  // one league's games: { league, round, games: [{ id, at, state, detail, teams: [home, away] }] }
  // detail: ESPN's own short line ("Final", "Q3 4:12", "62'", "Australia need 224 runs")
  function parseScores(j, id) {
    id = leagueOf(id);
    j = j && typeof j === "object" ? j : {};
    var L = LEAGUES[id], games = [];
    if (L.header) {
      // cricket: the matches on now or lately that an Australian household follows: Australia's first,
      // then other internationals, then the Australian competitions (Big Bash, Sheffield Shield, the
      // one day cup); other countries' domestic matches are left out
      (((j.sports || [])[0] || {}).leagues || []).forEach(function (lg) {
        var local = /big bash|bbl|sheffield|marsh|wbbl|australia/i.test(String(lg.name || "") + " " + String(lg.shortName || ""));
        (lg.events || []).forEach(function (e) {
          var fs = e.fullStatus || {}, ty = fs.type || {}, cs = e.competitors || [];
          if (cs.length < 2) return;
          var teams = cs.slice(0, 2).map(function (c) { return side(c.displayName, c.abbreviation, c.color, c.score, c.winner, c.homeAway === "home", c.displayName); });
          var intl = e["class"] && e["class"].internationalClassId && e["class"].internationalClassId !== "0";
          var aus = teams.some(function (t) { return /^australia/i.test(t.name); });
          if (!intl && !local) return;
          games.push({ id: String(e.id || ""), at: Date.parse(e.date) || 0, state: stateOf(ty.state || e.status), detail: cut(fs.summary || e.summary || ty.shortDetail || "", 60),
            title: cut(e.title || "", 30), teams: teams, rank: aus ? 0 : intl ? 1 : 2 });
        });
      });
      games.sort(function (a, b) { return a.rank - b.rank || b.at - a.at; });
    } else {
      (j.events || []).forEach(function (e) {
        var c = (e.competitions || [])[0] || {}, cs = c.competitors || [], st = (e.status || {}).type || {};
        if (cs.length < 2) return;
        // home first, the way Australian codes say a game ("Roosters v Knights")
        cs = cs.slice(0, 2).sort(function (a, b) { return (a.homeAway === "home" ? 0 : 1) - (b.homeAway === "home" ? 0 : 1); });
        games.push({ id: String(e.id || ""), at: Date.parse(e.date) || 0, state: stateOf(st.state), detail: cut(st.shortDetail || st.detail || "", 40),
          teams: cs.map(function (x) { var t = x.team || {}; return side(shortName(t), t.abbreviation, t.color, x.score, x.winner, x.homeAway === "home", t.displayName); }) });
      });
      games.sort(function (a, b) { return a.at - b.at; });
    }
    games.forEach(function (g) { delete g.rank; if (g.state === "pre") g.teams.forEach(function (t) { t.score = ""; }); });
    var wk = j.week && isFinite(j.week.number) ? +j.week.number : 0;
    return { league: L.name, round: wk && (id === "afl" || id === "nrl") ? "Round " + wk : "", games: games.slice(0, 16) };
  }
  // every team in a competition: [{ name, short, abbr }], by name, each once. From its ladder
  // (children[].standings.entries[].team, conferences nested) or ESPN's team list (sports[].leagues[].teams[])
  function parseTeams(j) {
    var out = [], seen = {};
    var put = function (t) {
      t = t || {};
      var name = cut(t.displayName || t.name || "", 40);
      if (!name || seen[name.toLowerCase()]) return;
      seen[name.toLowerCase()] = 1;
      out.push({ name: name, short: cut(shortName(t), 22), abbr: cut(t.abbreviation || "", 5).toUpperCase() });
    };
    var walk = function (o, depth) {
      if (!o || typeof o !== "object" || depth > 4) return;
      ((o.standings && o.standings.entries) || []).forEach(function (e) { put(e && e.team); });
      (o.children || []).forEach(function (c) { walk(c, depth + 1); });
    };
    walk(j, 0);
    ((((j && j.sports) || [])[0] || {}).leagues || []).forEach(function (lg) { (lg.teams || []).forEach(function (x) { put(x && x.team); }); });
    return out.sort(function (a, b) { return a.name < b.name ? -1 : a.name > b.name ? 1 : 0; });
  }
  // every team a widget can pick for one competition's answer (v from parseScores, with v.teams from
  // ESPN's team list when it has one): the list, then any team seen in the games, by name
  function teamList(v) {
    var out = [], seen = {};
    var put = function (name, short, abbr) { var k = String(name || "").toLowerCase(); if (!k || seen[k]) return; seen[k] = 1; out.push({ name: name, short: short || name, abbr: abbr || "" }); };
    ((v && v.teams) || []).forEach(function (t) { put(t.name, t.short, t.abbr); });
    ((v && v.games) || []).forEach(function (g) { (g.teams || []).forEach(function (t) { put(t.full || t.name, t.name, t.abbr); }); });
    return out.sort(function (a, b) { return a.name < b.name ? -1 : a.name > b.name ? 1 : 0; });
  }
  // the household's team is this side of a game: its whole name, short name or letters, or a part of
  // the whole name of four letters or more ("Broncos", "Brisbane Broncos", "BRI")
  // exact: only the whole name, short name or letters (so "North Melbourne" is never "Melbourne")
  function isTeam(team, t, exact) {
    team = String(team || "").toLowerCase().replace(/\s+/g, " ").trim();
    if (!team || !t) return false;
    var full = String(t.full || t.name || "").toLowerCase(), short = String(t.name || t.short || "").toLowerCase(), abbr = String(t.abbr || "").toLowerCase();
    if (team === full || team === short || team === abbr) return true;
    return !exact && team.length >= 4 && (full.indexOf(team) >= 0 || short.indexOf(team) >= 0 || (short.length >= 4 && team.indexOf(short) >= 0));
  }
  // the team from v's list that a typed or picked team means, or null when the competition has no such team
  function teamOf(team, v) {
    var l = teamList(v);
    for (var pass = 0; pass < 2; pass++) for (var i = 0; i < l.length; i++) if (isTeam(team, { full: l[i].name, name: l[i].short, abbr: l[i].abbr }, pass === 0)) return l[i];
    return null;
  }
  // the season around these games: { off: "over" } when every game is a result more than 10 days old,
  // { off: "soon", at } when every game is more than 10 days away, else { off: "" }
  function seasonOf(games, now) {
    now = now || Date.now();
    var gs = games || [], day = 86400000;
    if (!gs.length) return { off: "" };
    if (gs.every(function (g) { return g.state === "post" && g.at && now - g.at > 10 * day; })) return { off: "over" };
    if (gs.every(function (g) { return g.state === "pre" && g.at && g.at - now > 10 * day; })) return { off: "soon", at: Math.min.apply(null, gs.map(function (g) { return g.at; })) };
    return { off: "" };
  }
  // the games one widget shows: "all", "live" (live games and the household's team) or "mine" (only
  // the household's team), in the widget's order
  function scoreFilter(games, team, mode, now) {
    var g = scoreOrder(games, team, now);
    if (mode === "mine") return g.filter(function (x) { return x.mine; });
    if (mode === "live") return g.filter(function (x) { return x.state === "in" || x.mine; });
    return g;
  }
  // the games in the order a widget shows them: live first, then the household's team, then the
  // latest results, then what is next
  function scoreOrder(games, team, now) {
    var exact = !!team && (games || []).some(function (g) { return g.teams.some(function (t) { return isTeam(team, t, true); }); });
    var mine = function (g) { return !!team && g.teams.some(function (t) { return isTeam(team, t, exact); }); };
    var rank = function (g) { return g.state === "in" ? 0 : mine(g) ? 1 : g.state === "post" ? 2 : 3; };
    return games.slice().sort(function (a, b) {
      var d = rank(a) - rank(b);
      if (d) return d;
      return a.state === "post" ? b.at - a.at : a.at - b.at;
    }).map(function (g) { g = JSON.parse(JSON.stringify(g)); g.mine = mine(g); return g; });
  }
  var WEEKDAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  // when a game starts, in the TV's own time: "7:40pm", "Tomorrow 7:40pm", "Sat 7:40pm", "17 Mar"
  function kickoff(at, now, h24) {
    if (!at) return "";
    var d = new Date(at), n = new Date(now || Date.now());
    var hm = h24 ? d.getHours() + ":" + ("0" + d.getMinutes()).slice(-2) : ((d.getHours() % 12) || 12) + ":" + ("0" + d.getMinutes()).slice(-2) + (d.getHours() < 12 ? "am" : "pm");
    var day = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()) - new Date(n.getFullYear(), n.getMonth(), n.getDate())) / 86400000);
    if (day === 0) return hm;
    if (day === 1) return "Tomorrow " + hm;
    if (day > 1 && day < 7) return WEEKDAY[d.getDay()] + " " + hm;
    return d.getDate() + " " + ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][d.getMonth()];
  }

  // ---------------- markets: Yahoo Finance's public chart data, through the relay ----------------
  // Free, no key, but unofficial (Yahoo publishes no terms for it, and asks for personal use): the
  // TV or the household's own computer asks for its own watchlist, one request for every symbol on
  // a widget, prices about 20 minutes late on the ASX. Symbols as Yahoo writes them: BHP.AX, BT-A.L,
  // ^AXJO, AUDUSD=X, BTC-AUD.
  var SYMBOL = /^\^?[A-Z0-9]{1,8}([.=-][A-Z0-9]{1,4}){0,2}$/;
  var TICKERS_DEFAULT = ["^AXJO", "AUDUSD=X", "BTC-AUD"];
  var TICKER_NAMES = { "^AXJO": "ASX 200", "^AORD": "All Ords", "AUDUSD=X": "AUD/USD", "AUDNZD=X": "AUD/NZD", "AUDEUR=X": "AUD/EUR", "AUDGBP=X": "AUD/GBP", "AUDJPY=X": "AUD/JPY",
    "BTC-AUD": "Bitcoin", "ETH-AUD": "Ether", "XNO-AUD": "Nano", "^GSPC": "S&P 500", "^IXIC": "Nasdaq", "^DJI": "Dow Jones", "^FTSE": "FTSE 100", "^NZ50": "NZX 50", "^N225": "Nikkei", "GC=F": "Gold", "CL=F": "Oil" };
  function tickersOf(list) {
    var out = [];
    (Object.prototype.toString.call(list) === "[object Array]" ? list : []).forEach(function (s) {
      s = String(s || "").trim().toUpperCase();
      if (SYMBOL.test(s) && out.indexOf(s) < 0 && out.length < 6) out.push(s);
    });
    return out.length ? out : TICKERS_DEFAULT.slice();
  }
  function num(v) { return typeof v === "number" && isFinite(v) ? v : null; }
  // "BHP GROUP FPO" reads as "BHP" and "Tesla, Inc." as "Tesla": the company, without the share class and Limited
  function company(s) {
    s = plain(s);
    var caps = s === s.toUpperCase();
    s = s.replace(/\s*\[[^\]]*\]/g, "").replace(/^The /, "").replace(/( and| &| Public Limited)? Company\b/, "").replace(/\b(FPO|LIMITED|LTD|GROUP|HOLDINGS|INC|INCORPORATED|CORP|CORPORATION|PLC|P\.L\.C|ORD|NPV)\b\.?/gi, "").replace(/\s+/g, " ").trim();
    if (s && caps) s = s.split(" ").map(function (w) { return w.length > 3 ? w.charAt(0) + w.slice(1).toLowerCase() : w; }).join(" ");
    return cut(s, 20).replace(/( and|[\s,&])+$/, "");
  }
  // { quotes: { SYMBOL: { symbol, name, kind, currency, price, prev, change (per cent), points, at } } }
  function parseSpark(j) {
    if (typeof j === "string") { try { j = JSON.parse(j); } catch (e) { j = null; } }
    var out = {};
    (((j && j.spark) || {}).result || []).forEach(function (r) {
      var x = (r && r.response || [])[0] || {}, m = x.meta || {}, sym = String(r.symbol || m.symbol || "").toUpperCase();
      if (!SYMBOL.test(sym)) return;
      var price = num(m.regularMarketPrice), prev = num(m.chartPreviousClose) !== null ? num(m.chartPreviousClose) : num(m.previousClose);
      if (price === null) return;
      var closes = ((((x.indicators || {}).quote || [])[0] || {}).close || []).filter(function (v) { return num(v) !== null; }).slice(-96);
      var type = String(m.instrumentType || "").toUpperCase();
      out[sym] = { symbol: sym, name: TICKER_NAMES[sym] || (type === "CURRENCY" ? plain(m.shortName) : company(type === "EQUITY" && m.longName || m.shortName || m.longName || "")) || sym.replace(/\.AX$/, ""),
        kind: type === "CURRENCY" ? "fx" : type === "INDEX" ? "index" : type === "CRYPTOCURRENCY" ? "crypto" : "share",
        currency: /^([A-Z]{3}|GBp|ZAc)$/.test(m.currency || "") ? m.currency : "", price: price, prev: prev,
        change: prev ? Math.round((price - prev) / prev * 10000) / 100 : null, points: closes, at: num(m.regularMarketTime) ? m.regularMarketTime * 1000 : 0 };
    });
    return { quotes: out };
  }
  // a small price keeps the part that moves: $1.605 and $0.092 as the ASX quotes them, $0.00000471 for a coin
  function small(p) {
    var a = Math.abs(p);
    return a > 0 && a < 2 ? p.toFixed(a >= 0.1 ? 3 : Math.min(12, Math.ceil(-Math.log(a) / Math.LN10) + 2)).replace(/(\.\d\d\d*?)0+$/, "$1") : thousands(p, 2);
  }
  function thousands(n, dp) { var s = n.toFixed(dp), p = s.split("."); p[0] = p[0].replace(/\B(?=(\d{3})+(?!\d))/g, ","); return p.join("."); }
  // London quotes its shares in pence and Johannesburg in cents: Yahoo's own codes for them
  var HUNDREDTHS = { GBp: "p", ZAc: "c" };
  // a price the way people say it: 8,412 for an index, 0.6726 for a currency, $54.34 for a share, 1,215p in London
  function price(q) {
    if (!q || q.price === null || q.price === undefined) return "";
    var p = q.price;
    if (q.kind === "fx") return p.toFixed(4);
    if (q.kind === "index") return thousands(p, p >= 1000 ? 0 : 2);
    if (HUNDREDTHS[q.currency]) return thousands(p, p >= 1000 ? 0 : 2) + HUNDREDTHS[q.currency];
    var sign = q.currency === "AUD" || !q.currency ? "$" : q.currency === "USD" ? "US$" : q.currency + " ";
    return sign + (p >= 1000 ? thousands(p, 0) : small(p));
  }
  function change(q) { return q && q.change !== null && q.change !== undefined ? (q.change > 0 ? "+" : q.change < 0 ? "-" : "") + Math.abs(q.change).toFixed(Math.abs(q.change) < 10 ? 2 : 1) + "%" : ""; }

  // ---------------- the commute: OSRM's public route server (free, no key, open to web pages) ----------------
  // The usual drive by road, from OpenStreetMap: no live traffic (traffic needs a paid map service).
  // The two places are kept on the TV only (Home settings: the home's town, set from the phone, Studio or the account page, and Commute, where to),
  // never in a design; both are sent rounded to about a kilometre, the suburb, never the house. The
  // demo server asks for light use and credit to OpenStreetMap: one request when the places change,
  // then every 6 hours.
  var OSRM = "https://router.project-osrm.org/route/v1/driving/";
  function r2(v) { return Math.round(+v * 100) / 100; }
  function placeOk(p) { return !!p && isFinite(+p.lat) && isFinite(+p.lon) && Math.abs(+p.lat) <= 90 && Math.abs(+p.lon) <= 180; }
  // the id of a drive: both places, rounded ("-37.56,143.85;-37.65,143.88", Ballarat to Buninyong), or null without both
  function routeKey(from, to) { return placeOk(from) && placeOk(to) ? r2(from.lat) + "," + r2(from.lon) + ";" + r2(to.lat) + "," + r2(to.lon) : null; }
  function routeUrl(key) {
    var p = String(key || "").split(";").map(function (x) { return x.split(","); });
    if (p.length !== 2 || p[0].length !== 2 || p[1].length !== 2) return null;
    // OSRM takes longitude first
    return OSRM + r2(p[0][1]) + "," + r2(p[0][0]) + ";" + r2(p[1][1]) + "," + r2(p[1][0]) + "?overview=false&alternatives=false&steps=false";
  }
  // { minutes, km } for the drive, or null when there is no road route
  function parseRoute(j) {
    var r = j && j.code === "Ok" && j.routes && j.routes[0];
    if (!r || !isFinite(r.duration) || !isFinite(r.distance)) return null;
    return { minutes: Math.max(1, Math.round(r.duration / 60)), km: Math.round(r.distance / 100) / 10 };
  }
  // when to leave to arrive by hh:mm with a few minutes to spare, on the next day it is needed (the
  // next weekday unless weekends count): { at: Date, day: "" | "Tomorrow" | "Monday" }
  function leaveBy(minutes, hh, mm, spare, now, weekdays) {
    if (!isFinite(hh) || !isFinite(mm) || !isFinite(minutes)) return null;
    var n = new Date(now || Date.now()), names = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
    for (var add = 0; add < 8; add++) {
      var d = new Date(n.getFullYear(), n.getMonth(), n.getDate() + add, hh, mm, 0, 0), leave = new Date(d.getTime() - (minutes + (spare || 0)) * MIN);
      if (weekdays !== false && (d.getDay() === 0 || d.getDay() === 6)) continue;
      if (leave.getTime() < n.getTime()) continue;
      return { at: leave, day: add === 0 ? "" : add === 1 ? "Tomorrow" : names[d.getDay()] };
    }
    return null;
  }

  // ---------------- picks: from this TV's own Keep watching, no outside service ----------------
  // household: [{ id, name, kid, shows: [Keep watching items, newest first] }], who: the person watching,
  // apps: the packages this TV has (empty when not known). Picks, in order: what other grown ups at home
  // are watching that this person is not (never a kids profile's shows), then this person's own shows
  // left part way further back than Keep watching's first three; each only once, and only from apps
  // this TV still has. Every pick keeps who it came from and its place in their list, to play it.
  function picks(household, who, apps, max) {
    var out = [], seen = {}, have = (apps || []).filter(Boolean), me = null;
    (household || []).forEach(function (p) { if (p && p.id === who) me = p; });
    var mine = {};
    ((me && me.shows) || []).forEach(function (s) { if (s && s.title) mine[String(s.title).toLowerCase()] = 1; });
    var push = function (s, owner, i, why) {
      if (!s || !s.title) return;
      var key = String(s.title).toLowerCase(), pkg = s.app && s.app.package || s.package || "";
      if (seen[key] || (have.length && pkg && have.indexOf(pkg) < 0)) return;
      seen[key] = 1;
      out.push({ title: cut(s.title, 60), sub: s.season && s.episode ? "S" + s.season + " E" + s.episode : "", app: pkg, art: s.backdrop || s.poster || "",
        progress: +s.progress || 0, why: why, owner: owner, i: i });
    };
    (household || []).forEach(function (p) {
      if (!p || p.id === who || p.kid || p.guest) return;
      (p.shows || []).forEach(function (s, i) { if (s && s.title && !mine[String(s.title).toLowerCase()]) push(s, p.id, i, cut(p.name, 20) + " is watching"); });
    });
    ((me && me.shows) || []).forEach(function (s, i) { if (i >= 3 && (+s.progress || 0) < 0.95) push(s, me.id, i, "Pick up again"); });
    return out.slice(0, max || 8);
  }

  // ---------------- the remote off switch ----------------
  // Scores and Markets read unofficial sources, so the design store can pause any source for every
  // TV without an update: GET <store>/v1/config/sources answers { "v": 1, "paused": ["sports"] }. The
  // TV asks at most once a day (app.js) and treats no answer as everything on. A paused source is
  // never asked; its widget says calmly that the feed is paused.
  var PAUSABLE = ["news", "sports", "stocks", "commute"];
  function pausedOf(j) {
    if (typeof j === "string") { try { j = JSON.parse(j); } catch (e) { j = null; } }
    var p = j && typeof j === "object" ? j.paused : null, out = [];
    if (Object.prototype.toString.call(p) === "[object Array]") p.forEach(function (x) { if (PAUSABLE.indexOf(x) >= 0 && out.indexOf(x) < 0) out.push(x); });
    return out;
  }

  // ---------------- the sources the loader knows ----------------
  // key(w): which answer a widget on the home needs (widgets with the same key share one request);
  // every: how long an answer is good for; get(h, id): one request, through the relay or straight
  // from the TV, answering the reader's value (or throwing).
  var SOURCES = {
    news: {
      key: function (w) { return feedOf((w.opts || {}).feed); },
      every: function () { return 15 * MIN; },
      relay: true,
      get: function (h, id) {
        return h.relay("news", id).then(function (text) {
          var items = parseRss(text, 12);
          if (!items.length) throw new Error("empty");
          return items;
        });
      }
    },
    sports: {
      key: function (w) { return leagueOf((w.opts || {}).league); },
      // every 2 minutes while a game is on or about to start, else every 15
      every: function (v, t) {
        var soon = (v && v.games || []).some(function (g) { return g.state === "in" || (g.state === "pre" && g.at - t < 20 * MIN && g.at - t > -3 * 60 * MIN); });
        return (soon ? 2 : 15) * MIN;
      },
      // the round, and ESPN's team list for the Your team picker once a week (a list that cannot be read
      // leaves the round as it is: the picker then offers the teams seen in the games)
      // A ladder that hangs never holds up the scores: after 8 seconds (h.ladderWait) the kept list is used.
      get: function (h, id) {
        var L = LEAGUES[id], t = h.now ? h.now() : Date.now(), kept = TEAMS[id], keptList = function () { return kept ? kept.list : null; };
        var teams = !L.teams || (kept && t - kept.at < 7 * 24 * 60 * MIN) ? Promise.resolve(keptList())
          : Promise.race([h.json(L.teams).then(function (j) { var l = parseTeams(j); if (l.length) TEAMS[id] = { at: t, list: l }; return l.length ? l : keptList(); }, keptList),
            new Promise(function (r) { setTimeout(function () { r(keptList()); }, isFinite(h.ladderWait) ? h.ladderWait : 8000); })]);
        return Promise.all([h.json(L.url), teams]).then(function (r) {
          var v = parseScores(r[0], id), k = TEAMS[id];
          if (r[1] && r[1].length) { v.teams = r[1]; v.teamsAt = k && k.list === r[1] ? k.at : t; }
          return v;
        });
      }
    },
    stocks: {
      // one request for every symbol on the widget (the id is the symbols, in the widget's order)
      key: function (w) { return tickersOf((w.opts || {}).tickers).join(","); },
      every: function () { return 10 * MIN; },
      relay: true,
      get: function (h, id) {
        return h.relay("stocks", id).then(function (text) {
          var v = parseSpark(text);
          if (!Object.keys(v.quotes).length) throw new Error("empty");
          return v;
        });
      }
    },
    commute: {
      // the places come from the TV (h.places(w)), never from the widget's options: each Commute widget
      // its own drive. A Where to set for this widget on this TV (w.__tv.to, from
      // CouchWidgets.withSettings: kept on the TV only) goes over the home's own Where to
      key: function (w, h) {
        var p = h.places ? h.places(w) : null, own = w && w.__tv && placeOk(w.__tv.to) ? w.__tv.to : null;
        return p ? routeKey(p.from, own || p.to) : null;
      },
      every: function () { return 6 * 60 * MIN; },
      get: function (h, id) {
        var url = routeUrl(id);
        if (!url) return Promise.reject(new Error("empty"));
        return h.json(url).then(function (j) { var v = parseRoute(j); if (!v) throw new Error("empty"); return v; });
      }
    }
  };

  // ---------------- the loader ----------------
  // h: { widgets(): [{kind, opts}] on the home now, paused(): the sources switched off by the store,
  //      canRelay(): whether this TV has a relay,
  //      relay(src, id): a Promise of the source's text through it, json(url): a Promise of JSON from a
  //      source that allows pages,
  //      load(): the last answers kept on this TV, save(o), changed(): the widgets draw again,
  //      now(): ms, hidden(): true while the home is not on screen, ladderWait: ms a ladder may take (8000) }
  function Loader(h) {
    var web = {}, busy = {}, timer = null;
    try { var kept = h.load && h.load(); if (kept && typeof kept === "object") Object.keys(SOURCES).forEach(function (s) { if (kept[s] && typeof kept[s] === "object") web[s] = kept[s]; }); } catch (e) {}
    // each competition's ladder kept with its last answer: a reload uses it until it is a week old,
    // rather than asking ESPN for it again
    try {
      Object.keys(web.sports || {}).forEach(function (id) {
        var r = web.sports[id], v = r && r.v;
        if (LEAGUES[id] && v && v.teams && v.teams.length && isFinite(v.teamsAt) && (!TEAMS[id] || TEAMS[id].at < v.teamsAt)) TEAMS[id] = { at: +v.teamsAt, list: v.teams };
      });
    } catch (e) {}
    function now() { return h.now ? h.now() : Date.now(); }
    function wanted() {
      var out = {};
      (h.widgets() || []).forEach(function (w) {
        var src = SOURCES[w && w.kind];
        if (!src) return;
        var id = src.key(w, h);
        if (id === null || id === undefined) return;
        out[w.kind + "\n" + id] = { src: w.kind, id: String(id) };
      });
      return out;
    }
    function put(src, id, rec) {
      web[src] = web[src] || {};
      web[src][id] = rec;
      try { if (h.save) h.save(web); } catch (e) {}
      try { if (h.changed) h.changed(src, id); } catch (e2) {}
    }
    function ask(src, id) {
      var S = SOURCES[src], k = src + "\n" + id;
      if (busy[k]) return busy[k];
      if (isPaused(src)) { put(src, id, { ok: false, at: now(), err: "paused" }); return null; }
      if (S.relay && !(h.canRelay && h.canRelay())) { put(src, id, { ok: false, at: now(), err: "relay" }); return null; }
      busy[k] = S.get(h, id).then(function (v) {
        delete busy[k];
        put(src, id, { ok: true, at: now(), v: v });
      }, function (e) {
        delete busy[k];
        var last = web[src] && web[src][id];
        // a failed ask keeps the last good answer (marked stale) and tries again after a short wait
        if (last && last.ok) { last.stale = true; last.retry = now(); put(src, id, last); }
        else put(src, id, { ok: false, at: now(), err: e && e.message === "empty" ? "empty" : "failed" });
      });
      return busy[k];
    }
    function isPaused(src) { try { return !!h.paused && (h.paused() || []).indexOf(src) >= 0; } catch (e) { return false; } }
    function due(src, id) {
      var rec = web[src] && web[src][id], t = now();
      if (!rec) return true;
      // paused: asked again only once it is switched back on (then straight away)
      if (rec.err === "paused" || isPaused(src)) return isPaused(src) ? rec.err !== "paused" : true;
      if (!rec.ok || rec.stale) return t - (rec.retry || rec.at) >= 3 * MIN;
      return t - rec.at >= SOURCES[src].every(rec.v, t);
    }
    function tick() {
      if (h.hidden && h.hidden()) return [];
      var w = wanted(), jobs = [];
      Object.keys(w).forEach(function (k) { if (due(w[k].src, w[k].id)) { var p = ask(w[k].src, w[k].id); if (p) jobs.push(p); } });
      return jobs;
    }
    return {
      // one look now, then every 30 seconds (each source keeps to its own refresh)
      start: function () { if (!timer) { tick(); timer = setInterval(tick, 30000); } return this; },
      stop: function () { if (timer) clearInterval(timer); timer = null; },
      tick: function () { return Promise.all(tick()); },
      data: function () { return web; },
      wanted: function () { return Object.keys(wanted()); }
    };
  }

  var API = {
    FEEDS: FEEDS, FEED_DEFAULT: FEED_DEFAULT, SOURCES: SOURCES,
    feedOf: feedOf, plain: plain, parseRss: parseRss, ago: ago,
    LEAGUES: LEAGUES, LEAGUE_DEFAULT: LEAGUE_DEFAULT, leagueOf: leagueOf, parseScores: parseScores, scoreOrder: scoreOrder, kickoff: kickoff,
    parseTeams: parseTeams, teamList: teamList, isTeam: isTeam, teamOf: teamOf, seasonOf: seasonOf, scoreFilter: scoreFilter,
    SYMBOL: SYMBOL, TICKERS_DEFAULT: TICKERS_DEFAULT, TICKER_NAMES: TICKER_NAMES, tickersOf: tickersOf, parseSpark: parseSpark, price: price, change: change,
    routeKey: routeKey, routeUrl: routeUrl, parseRoute: parseRoute, leaveBy: leaveBy, picks: picks, PAUSABLE: PAUSABLE, pausedOf: pausedOf,
    loader: function (h) { return Loader(h); }
  };
  root.CouchWidgetWeb = API;
  if (typeof module !== "undefined" && module.exports) module.exports = API;
})(typeof window !== "undefined" ? window : this);
