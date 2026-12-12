#!/usr/bin/env python3
"""Prints what each thread did in the first WINDOW ms after each key press of a trace.mjs trace.
   tracecut.py TRACE.json [WINDOW_MS=150] [MIN_MS=1.0]"""
import json, re, sys
d = json.load(open(sys.argv[1])); W = float(sys.argv[2]) if len(sys.argv) > 2 else 150; MIN = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
ev = d["traceEvents"]
names = {}
for e in ev:
    if e.get("ph") == "M" and e.get("name") == "thread_name": names[(e["pid"], e["tid"])] = e["args"]["name"]
keys = [(m.group(1), int(m.group(2)) / 1000) for m in re.finditer(r"key (\w+) (\d+)", d["keys"])]
stack = {}
spans = []
for e in sorted(ev, key=lambda e: e.get("ts", 0)):
    ph = e.get("ph")
    if ph == "X": spans.append((e["ts"], e.get("dur", 0), e))
    elif ph == "B": stack.setdefault((e["pid"], e["tid"]), []).append(e)
    elif ph == "E":
        st = stack.get((e["pid"], e["tid"]))
        if st: b = st.pop(); spans.append((b["ts"], e["ts"] - b["ts"], b))
for k, t in keys:
    print("=== key", k)
    rows = [(ts - t, dur / 1000, names.get((e["pid"], e["tid"]), str(e["tid"])), e["name"]) for ts, dur, e in spans
            if t - 5000 <= ts <= t + W * 1000 and dur / 1000 >= MIN]
    for r in sorted(rows)[:70]:
        print("  %+7.1f ms  %6.1f ms  %-22s %s" % (r[0] / 1000, r[1], r[2][:22], r[3][:70]))
