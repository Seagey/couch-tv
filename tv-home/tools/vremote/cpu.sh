# CPU use (% of one core) of the couch-tv home, its WebView renderer and the graphics stack over N seconds.
N=${1:-10}
pids=$(pidof app.couchtv.launcher) ; r=$(ps -A -o PID,NAME | grep sandboxed_process | awk '{print $1}')
sf=$(pidof surfaceflinger); mc=$(pidof media.codec); comp=$(pidof vendor.nvidia.hardware.graphics.composer@2.0-service)
tick() { for p in $pids $r $sf $mc $comp; do set -- $(cut -d' ' -f14,15 /proc/$p/stat 2>/dev/null); echo "$p $(( ${1:-0} + ${2:-0} ))"; done; }
a=$(tick); sleep $N; b=$(tick)
echo "$a" > /data/local/tmp/cpa; echo "$b" > /data/local/tmp/cpb
for p in $pids $r $sf $mc $comp; do x=$(grep "^$p " /data/local/tmp/cpa | cut -d' ' -f2); y=$(grep "^$p " /data/local/tmp/cpb | cut -d' ' -f2); n=$(cat /proc/$p/cmdline | tr '\0' ' ' | cut -c1-40); echo "$(( (y - x) * 100 / (N * 100) ))% $n"; done
