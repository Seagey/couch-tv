#!/usr/bin/env node
// Records a Chromium trace of the couch-tv home (a -PwebDebug=true build) while vremote presses keys.
//   node trace.mjs OUT.json "k right\ns 700\nk right\n..."   (vremote script; \n as real newlines or escaped)
import { execFileSync, spawnSync } from "node:child_process";
import { writeFileSync } from "node:fs";
const S = (process.env.TV_IP || (console.error("set TV_IP to the TV address"), process.exit(2))) + ":5555";
const [out, script] = process.argv.slice(2);
const unix = execFileSync("adb", ["-s", S, "shell", "cat /proc/net/unix"], { encoding: "utf8" });
const sock = (unix.match(/@(webview_devtools_remote_\d+)/) || [])[1];
execFileSync("adb", ["-s", S, "forward", "tcp:9222", "localabstract:" + sock]);
const ver = await (await fetch("http://127.0.0.1:9222/json/version")).json();
const ws = new WebSocket(ver.webSocketDebuggerUrl);
await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
let id = 0; const pending = new Map(); const events = [];
let done;
const finished = new Promise((ok) => (done = ok));
ws.onmessage = (m) => {
  const j = JSON.parse(m.data);
  if (j.id && pending.has(j.id)) { pending.get(j.id)(j); pending.delete(j.id); }
  if (j.method === "Tracing.dataCollected") events.push(...j.params.value);
  if (j.method === "Tracing.tracingComplete") done();
};
const send = (method, params = {}) => new Promise((ok) => { const i = ++id; pending.set(i, ok); ws.send(JSON.stringify({ id: i, method, params })); });
const cats = ["devtools.timeline", "disabled-by-default-devtools.timeline", "disabled-by-default-devtools.timeline.frame", "input", "benchmark", "cc", "viz", "gpu", "toplevel", "blink", "latencyInfo", "v8.execute", "android_webview"];
const r = await send("Tracing.start", { traceConfig: { includedCategories: cats, recordMode: "recordContinuously" }, transferMode: "ReportEvents" });
if (r.error) { console.error(JSON.stringify(r.error)); process.exit(1); }
await new Promise((ok) => setTimeout(ok, 500));
const v = spawnSync("adb", ["-s", S, "shell", "/data/local/tmp/vremote"], { input: script.replace(/\\n/g, "\n") + "\nq\n", encoding: "utf8" });
await new Promise((ok) => setTimeout(ok, 500));
await send("Tracing.end");
await finished;
ws.close();
writeFileSync(out, JSON.stringify({ traceEvents: events, keys: v.stdout }));
console.log(out, events.length, "events");
console.log(v.stdout.trim());
