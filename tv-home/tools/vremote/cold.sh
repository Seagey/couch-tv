#!/bin/sh
# Cold start of the home, as after Android let it go for memory: force-stops it, screen-records while it
# starts again, and prints when the screen first changed and when it settled (ms after the start command),
# from the frames of the recording. Puts the Home button watch back afterwards.
# Each start is left running 25 s before the next force-stop: CrashGuard counts a home stopped within 20 s of
# starting as a crash, and two in three minutes make it stand aside for the TV's own home for five minutes.
#   cold.sh [runs]     needs TV_IP; ffmpeg and ImageMagick here
S="adb -s ${TV_IP:?set TV_IP to the TV address}:5555"
OUT=${OUT:-${TMPDIR:-/tmp}/couchtv-cold}; mkdir -p "$OUT"
CUR=$($S shell settings get secure enabled_accessibility_services | tr -d '\r')
for i in $(seq 1 "${1:-1}"); do
  sleep 25
  $S shell am force-stop app.couchtv.launcher
  sleep 2
  T=$($S shell "rm -f /sdcard/cold.mp4; (screenrecord --time-limit 6 --size 480x270 --bit-rate 4000000 /sdcard/cold.mp4 &); sleep 0.7; date +%s%N; am start -n app.couchtv.launcher/.MainActivity >/dev/null; sleep 6" | tr -d '\r' | head -1)
  $S pull /sdcard/cold.mp4 "$OUT/cold.mp4" >/dev/null 2>&1
  rm -f "$OUT"/f-*.png
  ffmpeg -v error -i "$OUT/cold.mp4" -vf "fps=30" "$OUT/f-%04d.png"
  # mean brightness per frame; the recording starts ~0.7 s before the start command
  python3 - "$OUT" <<'PY'
import glob, subprocess, sys
# The lower part of the screen (people, Keep watching, the dock) against the last frame: the home is "up" at the
# first frame that matches it (the clip above moves, so it is left out). The recording starts ~0.7 s early.
fs = sorted(glob.glob(sys.argv[1] + "/f-*.png"))
def diff(a, b):
    r = subprocess.run(["magick", "compare", "-metric", "RMSE", "-crop", "480x150+0+120", a, b, "null:"], capture_output=True, text=True)
    try: return float(r.stderr.split("(")[1].split(")")[0])
    except Exception: return 1.0
d = [diff(f, fs[-1]) for f in fs]
up = next((i for i in range(len(d)) if all(x < 0.06 for x in d[i:])), None)
gone = next((i for i in range(len(d)) if d[i] > 0.06 and d[0] < 0.06 or abs(d[i] - d[0]) > 0.03), None)
f = lambda i: "%d ms" % ((i / 30 - 0.7) * 1000) if i is not None else "never"
print("old screen left at %s, home up at %s" % (f(gone), f(up)))
PY
done
$S shell "settings put secure enabled_accessibility_services '$CUR'; settings put secure accessibility_enabled 1"
