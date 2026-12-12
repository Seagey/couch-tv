#!/bin/sh
# Frame pacing of the native aerial layer (the SurfaceView) while vremote presses keys, from SurfaceFlinger.
#   svpace.sh [vremote script]   prints how many frames and a histogram of gaps in vsyncs
A="adb -s ${TV_IP:?set TV_IP to the TV address}:5555 shell"
L="SurfaceView - app.couchtv.launcher/app.couchtv.launcher.MainActivity#0"
$A "dumpsys SurfaceFlinger --latency-clear '$L'"
sleep 1
printf '%b\nq\n' "${1:-s 3000}" | $A /data/local/tmp/vremote >/dev/null
$A "dumpsys SurfaceFlinger --latency '$L'" | python3 -c "
import sys, collections
r=sorted(int(l.split()[1]) for l in sys.stdin.read().splitlines()[1:] if len(l.split())==3 and 0<int(l.split()[1])<2**62)
g=[(b-a)/1e6 for a,b in zip(r,r[1:])]
print(len(r),'frames over %.2fs'%((r[-1]-r[0])/1e9) if r else '', 'gaps in vsyncs:', sorted(collections.Counter(round(x/16.68) for x in g).items()))"
