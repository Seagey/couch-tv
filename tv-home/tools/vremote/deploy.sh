#!/bin/sh
# Build couch-tv here, update it on the Shield in place (keeps its settings) and put the home and
# its Home button watch back. Usage: deploy.sh [--no-build] [extra gradle -P flags...]
set -e
ROOT=$(cd "$(dirname "$0")/../../.." && pwd); cd "$ROOT"; . .local/env.sh
S="adb -s $TV_IP:5555"
if [ "$1" = "--no-build" ]; then shift; else
  LOG=$(mktemp)
  if ! ./tv-home/android/gradlew -p tv-home/android -q assembleRelease "-PconfigJson=$ROOT/config.json" -PupdateRepo= "$@" >"$LOG" 2>&1; then
    grep -v "^w:" "$LOG"; rm -f "$LOG"; echo "build failed, nothing installed" >&2; exit 1
  fi
  grep -v "^w:" "$LOG" || true; rm -f "$LOG"
fi
APK=${APK:-tv-home/android/app/build/outputs/apk/release/app-release.apk}
CUR=$($S shell settings get secure enabled_accessibility_services | tr -d '\r')
$S install -r "$APK" | tail -1
$S shell "settings delete secure enabled_accessibility_services"; sleep 1
$S shell "settings put secure enabled_accessibility_services '$CUR'; settings put secure accessibility_enabled 1"
$S shell "am start -W -n app.couchtv.launcher/.MainActivity" | grep -E "TotalTime|Status"
sleep 2
$S shell "dumpsys accessibility | grep -m1 'Bound services'" | cut -c1-200
