#!/usr/bin/env node
// Samples the couch-tv home's JavaScript (a -PwebDebug=true build) while vremote presses keys, and prints the
// functions that took the time: self time, and total time of each function with its callees.
//   node prof.mjs "k right\ns 700\n..." [top N]
import { execFileSync, spawnSync } from "node:child_process";
const S = (process.env.TV_IP || (console.error("set TV_IP to the TV address"), process.exit(2))) + ":5555";
const [script, topN = "30"] = process.argv.slice(2);
const unix = execFileSync("adb", ["-s", S, "shell", "cat /proc/net/unix"], { encoding: "utf8" });
const sock = (unix.match(/@(webview_devtools_remote_\d+)/) || [])[1];
execFileSync("adb", ["-s", S, "forward", "tcp:9222", "localabstract:" + sock]);
const list = await (await fetch("http://127.0.0.1:9222/json")).json();
const ws = new WebSocket(list.find((t) => t.type === "page").webSocketDebuggerUrl);
await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
let id = 0; const pending = new Map();
ws.onmessage = (m) => { const j = JSON.parse(m.data); if (j.id && pending.has(j.id)) { pending.get(j.id)(j); pending.delete(j.id); } };
const send = (method, params = {}) => new Promise((ok) => { const i = ++id; pending.set(i, ok); ws.send(JSON.stringify({ id: i, method, params })); });
await send("Profiler.enable");
await send("Profiler.setSamplingInterval", { interval: 100 });
await send("Profiler.start");
spawnSync("adb", ["-s", S, "shell", "/data/local/tmp/vremote"], { input: script.replace(/\\n/g, "\n") + "\nq\n", encoding: "utf8" });
const { result: { profile } } = await send("Profiler.stop");
ws.close();
const byId = new Map(profile.nodes.map((n) => [n.id, n]));
const parent = new Map(); for (const n of profile.nodes) for (const c of n.children || []) parent.set(c, n.id);
const dt = new Map(); profile.samples.forEach((s, i) => dt.set(s, (dt.get(s) || 0) + (profile.timeDeltas[i + 1] || 0)));
const label = (n) => { const f = n.callFrame; return `${f.functionName || "(anon)"} ${f.url.split("/").pop()}:${f.lineNumber + 1}`; };
const self = new Map(), total = new Map();
for (const [nid, t] of dt) {
  const n = byId.get(nid); const l = label(n); self.set(l, (self.get(l) || 0) + t);
  const seen = new Set(); let cur = nid;
  while (cur) { const L = label(byId.get(cur)); if (!seen.has(L)) { seen.add(L); total.set(L, (total.get(L) || 0) + t); } cur = parent.get(cur); }
}
const show = (m, h) => { console.log(h); [...m].sort((a, b) => b[1] - a[1]).slice(0, +topN).forEach(([l, t]) => console.log(`  ${(t / 1000).toFixed(1).padStart(7)} ms  ${l}`)); };
show(total, "== total (with callees)"); show(self, "== self");
