#!/usr/bin/env python3
"""Measures how quickly and smoothly the couch-tv home answers the remote, on a real TV over ADB.

Presses come from vremote (a native virtual remote on the TV, see vremote.c) at known CLOCK_MONOTONIC times;
the frames the screen really showed come from SurfaceFlinger (`--latency`, the same clock). For each press:
  first   ms from the press to the first new frame of the home on screen (what the eye calls lag)
  frames  the frames of the motion that follows (until 600 ms after the press, or the next press)
  jank    gaps over 1.5 vsyncs inside that motion (a stutter)
Also, with --idle, the CPU the home and the graphics stack use over 10 s with nobody pressing anything.

Usage: perf.py [--rounds N] [--seq "right right right left left left"] [--gap MS] [--idle] [--json]
TV_IP (the TV address) from the environment. Needs build/vremote pushed to /data/local/tmp/vremote.
"""
import argparse, json, os, re, statistics, subprocess, sys, time

TV = os.environ.get("TV_IP") or sys.exit("set TV_IP to the TV address") + ":5555"
PKG = "app.couchtv.launcher"


def sh(cmd, inp=None, timeout=120):
    return subprocess.run(["adb", "-s", TV, "shell", cmd], input=inp, capture_output=True, text=True, timeout=timeout).stdout


def home_layer():
    for line in sh("dumpsys SurfaceFlinger --list").splitlines():
        line = line.strip()
        if line.startswith(PKG + "/") and "MainActivity#" in line:
            return line
    return None


def vsync_ns():
    m = re.search(r"refresh-rate\s*:\s*([\d.]+)", sh("dumpsys SurfaceFlinger | grep -m1 refresh-rate"))
    return 1e9 / float(m.group(1)) if m else 1e9 / 60


def presents(layer):
    out = sh("dumpsys SurfaceFlinger --latency '%s'" % layer)
    rows = [l.split() for l in out.splitlines()[1:] if len(l.split()) == 3]
    return sorted(int(r[1]) for r in rows if 0 < int(r[1]) < 2 ** 62)


def run_keys(keys, gap_ms):
    script = "".join("k %s\ns %d\n" % (k, gap_ms) for k in keys) + "q\n"
    out = sh("/data/local/tmp/vremote", inp=script)
    return [(m.group(1), int(m.group(2))) for m in re.finditer(r"key (\w+) (\d+)", out)]


def analyse(presses, frames, vs, window_ms=600):
    res = []
    for i, (k, t) in enumerate(presses):
        end = min(t + window_ms * 1e6, presses[i + 1][1] if i + 1 < len(presses) else t + window_ms * 1e6)
        fr = [f for f in frames if t < f <= end]
        if not fr:
            res.append({"key": k, "first_ms": None, "frames": 0, "jank": 0, "worst_ms": None})
            continue
        gaps = [(b - a) / 1e6 for a, b in zip(fr, fr[1:])]
        # a gap over 1.5 vsyncs inside the motion is a dropped frame; the motion ends at the last frame in the window
        jank = sum(1 for g in gaps if g > 1.5 * vs / 1e6)
        res.append({"key": k, "first_ms": round((fr[0] - t) / 1e6, 1), "frames": len(fr), "jank": jank,
                    "worst_ms": round(max(gaps), 1) if gaps else None})
    return res


def idle_cpu(seconds=10):
    out = sh("sh /data/local/tmp/cpu.sh %d" % seconds, timeout=seconds + 30)
    vals = [int(m.group(1)) for m in re.finditer(r"^(\d+)%", out, re.M)]
    return {"total_pct": sum(vals), "lines": out.strip().splitlines()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--seq", default="right right right left left left")
    ap.add_argument("--gap", type=int, default=700)
    ap.add_argument("--idle", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    layer = home_layer()
    if not layer:
        sys.exit("the home is not on screen")
    vs = vsync_ns()
    allr = []
    for _ in range(a.rounds):
        sh("dumpsys SurfaceFlinger --latency-clear '%s'" % layer)
        pr = run_keys(a.seq.split(), a.gap)
        time.sleep(0.3)
        allr += analyse(pr, presents(layer), vs)
    firsts = [r["first_ms"] for r in allr if r["first_ms"] is not None]
    summary = {
        "presses": len(allr),
        "first_ms_median": round(statistics.median(firsts), 1) if firsts else None,
        "first_ms_p90": round(sorted(firsts)[int(len(firsts) * 0.9)], 1) if firsts else None,
        "frames_per_press": round(statistics.mean(r["frames"] for r in allr), 1),
        "janky_presses": sum(1 for r in allr if r["jank"]),
        "jank_total": sum(r["jank"] for r in allr),
        "worst_gap_ms": max((r["worst_ms"] or 0) for r in allr),
        "no_frame": sum(1 for r in allr if r["first_ms"] is None),
    }
    if a.idle:
        summary["idle"] = idle_cpu()
    if a.json:
        print(json.dumps({"summary": summary, "presses": allr}, indent=1))
    else:
        print(json.dumps(summary))
        for r in allr:
            print("  ", r)


if __name__ == "__main__":
    main()
