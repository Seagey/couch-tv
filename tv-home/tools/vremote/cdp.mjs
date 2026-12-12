#!/usr/bin/env node
// Evaluate JavaScript in the couch-tv home over ADB (a -PwebDebug=true build). TV_IP from env.
//   node cdp.mjs "<expression>"     prints the JSON value
import { execFileSync } from "node:child_process";
const S = (process.env.TV_IP || (console.error("set TV_IP to the TV address"), process.exit(2))) + ":5555";
const unix = execFileSync("adb", ["-s", S, "shell", "cat /proc/net/unix"], { encoding: "utf8" });
const sock = (unix.match(/@(webview_devtools_remote_\d+)/) || [])[1];
if (!sock) { console.error("no inspectable WebView"); process.exit(1); }
execFileSync("adb", ["-s", S, "forward", "tcp:9222", "localabstract:" + sock]);
const pages = await (await fetch("http://127.0.0.1:9222/json")).json();
const page = pages.find((p) => p.type === "page" && /\/tv\//.test(p.url)) || pages[0];
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
const r = await new Promise((ok) => {
  ws.onmessage = (m) => { const j = JSON.parse(m.data); if (j.id === 1) ok(j); };
  ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { expression: process.argv[2], returnByValue: true, awaitPromise: true } }));
});
ws.close();
const v = r.result && r.result.result;
console.log(v && "value" in v ? JSON.stringify(v.value, null, 1) : JSON.stringify(r.result || r));
