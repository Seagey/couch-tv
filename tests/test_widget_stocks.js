// The Markets widget (tv-home/web/widget-web.js reads Yahoo Finance's chart data through couch-tv's own
// relay, widgets.js draws it): a saved answer for the ASX 200, BHP, the Australian dollar and Bitcoin
// read into prices and today's move; one request for the whole watchlist every 10 minutes; every size
// draws real prices or an honest state; a design keeps only symbols, never a link. No live calls.
// Run: node tests/test_widget_stocks.js
const K = require("./web-widgets-kit");
const { ok, done } = K.counter("Markets");
const NOW = Date.UTC(2026, 10, 18, 9, 0);
const T = K.home(NOW);
const WW = T.WW;

console.log("Running Markets tests...");

// ---------------- 1. reading the answer ----------------
const v = WW.parseSpark(K.fixture("yahoo-spark.json"));
const Q = v.quotes;
ok(Object.keys(Q).sort().join() === "AUDUSD=X,BHP.AX,BTC-AUD,^AXJO", "all four symbols read");
ok(Q["^AXJO"].name === "ASX 200" && Q["AUDUSD=X"].name === "AUD/USD" && Q["BTC-AUD"].name === "Bitcoin" && Q["BHP.AX"].name === "BHP", "plain names (BHP, not BHP GROUP FPO)");
ok(Q["^AXJO"].kind === "index" && Q["AUDUSD=X"].kind === "fx" && Q["BTC-AUD"].kind === "crypto" && Q["BHP.AX"].kind === "share", "what each one is");
ok(Object.keys(Q).every((s) => typeof Q[s].price === "number" && typeof Q[s].change === "number" && Q[s].points.length > 10), "a price, today's move and today's line for each");
ok(WW.price(Q["^AXJO"]) === "8,822" && WW.price(Q["AUDUSD=X"]) === "0.6726" && WW.price(Q["BHP.AX"]) === "$54.34" && WW.price(Q["BTC-AUD"]) === "$96,121", "prices the way people say them");
// a share under $2 moves in half cents and under 10 cents in tenths of a cent (ASX), a coin in less: two decimals
// showed BrainChip at $0.09 all day, and Shiba Inu at $0.00 (Yahoo's answers of 30 December 2026)
const small = [["BRN.AX", 0.092, "$0.092"], ["CXO.AX", 0.252, "$0.252"], ["DRO.AX", 1.605, "$1.605"], ["DOGE-AUD", 0.07103353, "$0.071"], ["ADA-AUD", 0.18881413, "$0.189"], ["SHIB-AUD", 0.000004713, "$0.00000471"]];
small.forEach(([s, p, want]) => { const got = WW.price({ symbol: s, kind: "share", currency: "AUD", price: p }); ok(got === want, s + " reads " + want + " (" + got + ")"); });
const asBefore = [[1.6, "$1.60"], [1, "$1.00"], [1.9996, "$2.00"], [2, "$2.00"], [2.11, "$2.11"], [0, "$0.00"], [58.55, "$58.55"], [999.5, "$999.50"], [999.996, "$1,000.00"], [96121.4, "$96,121"], [-37.63, "$-37.63"]];
asBefore.forEach(([p, want]) => { const got = WW.price({ kind: "share", currency: "AUD", price: p }); ok(got === want, p + " reads " + want + ", as before (" + got + ")"); });
ok(WW.price({ kind: "share", currency: "NZD", price: 0.382 }) === "NZD 0.382", "in another currency too");
ok(WW.change(Q["BHP.AX"]) === "-0.07%" && WW.change({ change: 1.5 }) === "+1.50%" && WW.change({ change: 0 }) === "0.00%" && WW.change({ change: null }) === "", "the move with its sign");
ok(Math.abs(Q["BHP.AX"].change - (54.34 - 54.38) / 54.38 * 100) < 0.01, "the move is from yesterday's close");
ok(Object.keys(WW.parseSpark("not json").quotes).length === 0 && Object.keys(WW.parseSpark({ spark: { result: [{ symbol: "<b>", response: [{ meta: { regularMarketPrice: 1 } }] }, { symbol: "X.AX", response: [{ meta: {} }] }] } }).quotes).length === 0, "nothing from rubbish, a bad symbol or no price");
// the names Yahoo gave on 30 December 2026: [code, short name, long name, type]. Its short names are the exchange's own line,
// cut at 31 letters with the share's face value in it: HSBC read "Hsbc $0.50 (UK", Tesla "Tesla," and Macquarie "Macq"
const NAMES = [
  ["HSBA.L", "HSBC HOLDINGS PLC ORD $0.50 (UK", "HSBC Holdings plc", "EQUITY", "HSBC"], ["BP.L", "BP PLC $0.25", "BP p.l.c.", "EQUITY", "BP"],
  ["VOD.L", "VODAFONE GROUP PLC ORD USD0.20 ", "Vodafone Group Public Limited Company", "EQUITY", "Vodafone"],
  ["TSLA", "Tesla, Inc.", "Tesla, Inc.", "EQUITY", "Tesla"], ["T", "AT&T Inc.", "AT&T Inc.", "EQUITY", "AT&T"], ["WFC", "Wells Fargo & Company", "Wells Fargo & Company", "EQUITY", "Wells Fargo"],
  ["HD", "Home Depot, Inc. (The)", "The Home Depot, Inc.", "EQUITY", "Home Depot"], ["CBA.AX", "CWLTH BANK FPO [CBA]", "Commonwealth Bank of Australia", "EQUITY", "Commonwealth Bank"],
  ["MQG.AX", "MACQ GROUP FPO [MQG]", "Macquarie Group Limited", "EQUITY", "Macquarie"], ["JBH.AX", "JB HI-FI FPO [JBH]", "JB Hi-Fi Limited", "EQUITY", "JB Hi-Fi"],
  ["GBPUSD=X", "GBP/USD", "GBP/USD", "CURRENCY", "GBP/USD"], ["VOO", "Vanguard S&P 500 ETF", "Vanguard S&P 500 ETF", "ETF", "Vanguard S&P 500 ETF"],
  // as before
  ["BHP.AX", "BHP GROUP FPO [BHP]", "BHP Group Limited", "EQUITY", "BHP"], ["AAPL", "Apple Inc.", "Apple Inc.", "EQUITY", "Apple"], ["JNJ", "Johnson & Johnson", "Johnson & Johnson", "EQUITY", "Johnson & Johnson"],
  ["TLS.AX", "TELSTRA FPO [TLS]", undefined, "EQUITY", "Telstra"], ["DOGE-AUD", "Dogecoin AUD", "Dogecoin AUD", "CRYPTOCURRENCY", "Dogecoin AUD"]];
const named = WW.parseSpark({ spark: { result: NAMES.map(([symbol, shortName, longName, instrumentType]) => ({ symbol, response: [{ meta: { symbol, shortName, longName, instrumentType, regularMarketPrice: 1 } }] })) } }).quotes;
NAMES.forEach(([s, , , , want]) => ok(named[s].name === want, s + " is called " + want + " (" + named[s].name + ")"));

ok(WW.tickersOf(["bhp.ax", "BHP.AX", "https://x", "^axjo", "a b", "CBA.AX", "WES.AX", "CSL.AX", "NAB.AX", "ANZ.AX"]).join() === "BHP.AX,^AXJO,CBA.AX,WES.AX,CSL.AX,NAB.AX", "symbols made upper case, once each, links dropped, six at most");
// dual-class shares and exchange-suffixed codes on Yahoo Finance (31 December 2026): BT-A.L (BT Group),
// NOVO-B.CO (Novo Nordisk), VOLV-B.ST (Volvo), TECK-B.TO (Teck Resources), BIP-UN.TO, DX-Y.NYB
ok(WW.tickersOf(["bt-a.l", "NOVO-B.CO", "VOLV-B.ST", "TECK-B.TO", "BIP-UN.TO", "DX-Y.NYB"]).join() === "BT-A.L,NOVO-B.CO,VOLV-B.ST,TECK-B.TO,BIP-UN.TO,DX-Y.NYB", "share codes with class and exchange suffix are accepted");
ok(["BT-A.", "BT-.L", "A-B-C-D", "A..B", "https://evil.example"].every((s) => !WW.SYMBOL.test(s)), "malformed codes and links stay refused");
ok(WW.tickersOf(undefined).join() === "^AXJO,AUDUSD=X,BTC-AUD" && WW.tickersOf(["http://x"]).join() === "^AXJO,AUDUSD=X,BTC-AUD", "no symbols: the ASX 200, the dollar and Bitcoin");

// London's shares come in pence and Johannesburg's in cents (Yahoo's answers of 30 December 2026): HSBC at
// 1,215p (12 pounds 15) read as $1,215
const abroad = WW.parseSpark({ spark: { result: [["HSBA.L", "GBp", 1215.4], ["BT-A.L", "GBp", 220.3], ["VOD.L", "GBp", 125.95], ["NPN.JO", "ZAc", 71046], ["AAPL", "USD", 254.1], ["SAP.DE", "EUR", 203.5]].map(([symbol, currency, p]) =>
  ({ symbol, response: [{ meta: { symbol, currency, instrumentType: "EQUITY", regularMarketPrice: p, chartPreviousClose: p, shortName: symbol, longName: symbol === "BT-A.L" ? "BT Group plc" : symbol } }] })) } });
ok(["HSBA.L", "BT-A.L", "VOD.L", "NPN.JO"].map((s) => WW.price(abroad.quotes[s])).join(" ") === "1,215p 220.30p 125.95p 71,046c", "shares quoted in pence and cents (" + ["HSBA.L", "BT-A.L", "VOD.L", "NPN.JO"].map((s) => WW.price(abroad.quotes[s])).join(" ") + ")");
ok(WW.price(abroad.quotes.AAPL) === "US$254.10" && WW.price(abroad.quotes["SAP.DE"]) === "EUR 203.50", "dollars and euros as before");
const uk = T.W.render({ kind: "stocks", w: 360, h: 360, opts: { tickers: ["HSBA.L", "BT-A.L"] } }, { data: { web: { stocks: { "HSBA.L,BT-A.L": { ok: true, at: NOW, v: abroad } } } } });
ok(/1,215p/.test(uk.textContent) && /220\.30p/.test(uk.textContent) && !/\$|Not a share code/.test(uk.textContent), "and as it is drawn: " + uk.textContent);

(async () => {
  // ---------------- 2. the loader: one request for the watchlist, through the relay ----------------
  const answer = () => K.fixture("yahoo-spark.json");
  const t = K.fakeTv(WW, { answer, now: NOW, widgets: [{ kind: "stocks", opts: { tickers: ["^AXJO", "BHP.AX"] } }, { kind: "stocks", opts: { tickers: ["^AXJO", "BHP.AX"] } }, { kind: "stocks", opts: {} }] });
  await t.L.tick();
  ok(t.asked.join() === "stocks:^AXJO,BHP.AX,stocks:^AXJO,AUDUSD=X,BTC-AUD", "one request per watchlist, the same list once (" + t.asked.join() + ")");
  t.now += 9 * 60000; await t.L.tick();
  ok(t.asked.length === 2, "not asked again within 10 minutes");
  t.now += 2 * 60000; await t.L.tick();
  ok(t.asked.length === 4, "asked again after 10 minutes");
  const nr = K.fakeTv(WW, { answer, relay: false, widgets: [{ kind: "stocks" }] });
  await nr.L.tick();
  ok(nr.asked.length === 0 && nr.L.data().stocks["^AXJO,AUDUSD=X,BTC-AUD"].err === "relay", "no relay: nothing asked, the widget is told why");
  const em = K.fakeTv(WW, { answer: () => "{\"spark\":{\"result\":[]}}", widgets: [{ kind: "stocks" }] });
  await em.L.tick();
  ok(em.L.data().stocks["^AXJO,AUDUSD=X,BTC-AUD"].err === "empty", "an answer with no prices: empty");

  // ---------------- 3. the widget at every size ----------------
  const key = "^AXJO,AUDUSD=X,BTC-AUD";
  const env = (r) => ({ data: { web: r === undefined ? {} : { stocks: { [key]: r } } } });
  const good = { ok: true, at: NOW, v };
  K.sizes(T.C, "stocks").forEach(([id, w, h]) => {
    const el = T.W.render({ kind: "stocks", w, h }, env(good));
    ok(!el.getAttribute("data-empty") && /ASX 200/.test(el.textContent) && /-2\.46%/.test(el.textContent), "stocks " + id + ": the real ASX 200 and its move");
    ok(!/8,412|142,310/.test(el.textContent), "stocks " + id + ": never the designer's demo prices on a TV");
    ok(/ASX 200/.test(T.W.render({ kind: "stocks", w, h }, { demo: true, designer: true }).textContent), "stocks " + id + ": the designer shows a demo watchlist");
  });
  const small = T.W.render({ kind: "stocks", w: 360, h: 360 }, env(good));
  ok(/8,822/.test(small.textContent) && /0\.6726/.test(small.textContent) && /\$96,121/.test(small.textContent), "small: all three, each with its price");
  const mine = T.W.render({ kind: "stocks", w: 360, h: 560, opts: { tickers: ["BHP.AX", "^AXJO"], label: "My shares" } }, { data: { web: { stocks: { "BHP.AX,^AXJO": good } } } });
  ok(/My shares/.test(mine.textContent) && mine.textContent.indexOf("BHP") < mine.textContent.indexOf("ASX 200"), "the design's own watchlist, in its order, and its label");
  const gone = T.W.render({ kind: "stocks", w: 360, h: 360, opts: { tickers: ["ZZZ.AX"] } }, { data: { web: { stocks: { "ZZZ.AX": good } } } });
  ok(gone.getAttribute("data-empty") === "1" && /None of these has a price/.test(gone.textContent), "symbols with no price: says so");
  // a tile has room for two or three words only: its own short line
  [[undefined, "Getting the prices", "Getting prices"], [{ ok: false, err: "failed", at: 1 }, "could not be read", "Prices failed"], [{ ok: false, err: "relay", at: 1 }, "need a home computer", "Needs set up"]].forEach(([r, says, short]) => K.sizes(T.C, "stocks").forEach(([id, w, h]) => {
    const el = T.W.render({ kind: "stocks", w, h }, env(r)), want = w < 300 || h < 200 ? short : says;
    ok(el.getAttribute("data-empty") === "1" && el.textContent.indexOf(want) >= 0, "stocks " + id + ": " + want);
  }));

  // ---------------- 4. the design and the setup record ----------------
  const CD = K.design();
  ok(JSON.stringify(K.kept(CD, "stocks", { tickers: ["bhp.ax", "bt-a.l", "NOVO-B.CO", "^AXJO", "<b>", "AUDUSD=X"], label: "Shares" }).tickers) === '["BHP.AX","BT-A.L","NOVO-B.CO","^AXJO","AUDUSD=X"]', "a design keeps symbols only, upper case, including class and exchange codes");
  ok(K.kept(CD, "stocks", { tickers: "BHP.AX", url: "x" }).tickers === undefined, "a symbol list must be a list; other options are dropped");
  ok(T.C.get("stocks").status === "works" && T.C.need("stocks", "Google TV") === "works" && T.C.need("stocks", "Tizen") === "computer" && T.C.need("stocks", "VIDAA") === "computer" && T.C.need("stocks", "Roku OS") === "no", "widget-caps: works, honest platforms");
  done();
})().catch((e) => { console.error(e); process.exit(1); });
