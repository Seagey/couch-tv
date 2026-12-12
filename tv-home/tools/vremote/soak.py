#!/usr/bin/env python3
"""A read-only health check of the couch-tv home on a real TV, meant to run every few minutes for days.

Presses nothing and changes nothing on the TV. Each run appends one JSON line to the log:
  home      the home process is running (and its pid, to spot restarts)
  front     the home is the app on screen
  crashes   new crash or ANR lines from the home since the last run
  cpu       % of one core the home, its renderer and the graphics stack use over 5 s (only with the home in front)
  clip_fps  frames the native aerial layer showed per second over 2 s (only with the home in front)
  pss_mb    the home's memory
  watch     the Home button watch (accessibility service) is still bound

Usage: TV_IP=<tv address> soak.py [--log soak.jsonl]
A run with something wrong prints it to stderr and exits 1 (so a timer's journal shows it).
"""
import argparse, json, os, re, subprocess, sys, time

TV = (os.environ.get("TV_IP") or sys.exit("set TV_IP to the TV address")) + ":5555"
PKG = "app.couchtv.launcher"
SV = "SurfaceView - app.couchtv.launcher/app.couchtv.launcher.MainActivity#0"


def sh(cmd, timeout=60):
    r = subprocess.run(["adb", "-s", TV, "shell", cmd], capture_output=True, text=True, timeout=timeout)
    return r.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default=os.path.expanduser("~/couchtv-soak.jsonl"))
    a = ap.parse_args()
    state_f = a.log + ".state"
    state = json.load(open(state_f)) if os.path.exists(state_f) else {}
    rec = {"t": time.strftime("%Y-%m-%dT%H:%M:%S")}
    subprocess.run(["adb", "connect", TV], capture_output=True, timeout=20)
    if "device" not in subprocess.run(["adb", "-s", TV, "get-state"], capture_output=True, text=True).stdout:
        rec["error"] = "tv not reachable"
        print(json.dumps(rec), file=open(a.log, "a"))
        print("tv not reachable", file=sys.stderr)
        return 1
    pid = sh("pidof " + PKG).strip()
    rec["home"] = bool(pid)
    rec["pid"] = pid
    rec["restarted"] = bool(state.get("pid")) and pid != state.get("pid")
    top = sh("dumpsys activity activities | grep -m1 mResumedActivity")
    rec["front"] = PKG in top
    rec["screen_on"] = "mWakefulness=Awake" in sh("dumpsys power | grep -m1 mWakefulness")
    # crashes since the last run (the crash buffer keeps them across restarts of the app)
    since = state.get("logtime")
    q = "logcat -d -b crash -v epoch" + (" -T '%s'" % since if since else "")
    lines = [l for l in sh(q).splitlines() if PKG in l or "couchtv" in l]
    rec["crashes"] = lines[-5:]
    anr = sh("ls /data/anr 2>/dev/null | wc -l").strip()
    rec["anr_files"] = anr
    m = re.search(r"TOTAL PSS:\s+(\d+)", sh("dumpsys meminfo " + PKG + " | grep 'TOTAL PSS'"))
    rec["pss_mb"] = round(int(m.group(1)) / 1024) if m else None
    rec["watch"] = "Home button watch" in sh("dumpsys accessibility | grep -m1 'Bound services'")
    if rec["front"] and rec["screen_on"]:
        cpu = sh("sh /data/local/tmp/cpu.sh 5 2>/dev/null")
        rec["cpu"] = [l.split()[0] + " " + l.split()[1] for l in cpu.splitlines() if "%" in l][:5]
        sh("dumpsys SurfaceFlinger --latency-clear '%s'" % SV)
        time.sleep(2)
        out = sh("dumpsys SurfaceFlinger --latency '%s'" % SV)
        ts = sorted(int(r.split()[1]) for r in out.splitlines()[1:] if len(r.split()) == 3 and 0 < int(r.split()[1]) < 2 ** 62)
        rec["clip_fps"] = round((len(ts) - 1) / ((ts[-1] - ts[0]) / 1e9), 1) if len(ts) > 2 else 0
    now = sh("date +%s.000").strip()
    json.dump({"pid": pid, "logtime": now}, open(state_f, "w"))
    print(json.dumps(rec), file=open(a.log, "a"))
    bad = []
    if not rec["home"]: bad.append("home not running")
    if rec["restarted"]: bad.append("home restarted")
    if rec["crashes"]: bad.append("crash: " + rec["crashes"][-1][:200])
    if not rec["watch"]: bad.append("home button watch not bound")
    if rec.get("clip_fps") is not None and rec["clip_fps"] < 20: bad.append("clip at %.1f fps" % rec["clip_fps"])
    if bad:
        print("; ".join(bad), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
