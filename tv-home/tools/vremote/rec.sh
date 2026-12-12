#!/bin/sh
# rec.sh NAME SECONDS "vremote script"  — screen-records the TV while vremote runs the script, then makes
# a contact sheet of the frames (every 100 ms) in $OUT/NAME-sheet.png. TV_IP from env.
N=$1; T=$2; SCRIPT=$3; OUT=${OUT:-/tmp/claude-1000/-home-rvssian/1570ff52-b627-412e-a328-9b8f9a78f6a4/scratchpad/rec}
S="adb -s ${TV_IP:-192.168.1.91}:5555"; mkdir -p $OUT
$S shell "rm -f /sdcard/rec.mp4; (screenrecord --time-limit $T --size 960x540 --bit-rate 12000000 /sdcard/rec.mp4 &) ; sleep 0.8; printf '$SCRIPT' | /data/local/tmp/vremote > /dev/null; sleep $T" >/dev/null
$S pull /sdcard/rec.mp4 $OUT/$N.mp4 >/dev/null
rm -f $OUT/$N-*.jpg
ffmpeg -v error -i $OUT/$N.mp4 -vf "fps=10,scale=320:-1,drawtext=text='%{pts\:flt}':x=4:y=4:fontsize=18:fontcolor=yellow:box=1:boxcolor=black" $OUT/$N-%03d.jpg
magick montage $OUT/$N-*.jpg -tile 6x -geometry +2+2 $OUT/$N-sheet.png
echo $OUT/$N-sheet.png
