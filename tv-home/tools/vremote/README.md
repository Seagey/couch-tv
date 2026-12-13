# Measuring the home on a real TV

Tools for checking how quickly and smoothly the couch-tv home answers the remote, on a real Android TV over
ADB. They need `TV_IP` (the TV's address) in the environment and a home built with `-PwebDebug=true` for the
ones that talk to the page (DevTools over ADB).

| Tool | What it does |
| --- | --- |
| `vremote.c` | A virtual remote on the TV (uinput). Presses keys at exact, logged times; `input keyevent` takes about a second and is useless for timing. Build: `zig cc -target aarch64-linux-musl -O2 -static -o build/vremote vremote.c`, push to `/data/local/tmp/vremote`. Script on stdin: `k right`, `s 700` (sleep ms), `t` (print time), `q`. |
| `deploy.sh` | Builds the home (`-PconfigJson -PupdateRepo=` plus any extra Gradle flags), installs it over the old one, restarts it and checks the Home button watch is still bound. `--no-build` installs `$APK` as is. |
| `perf.py` | Press-to-frame: for each press, ms to the first new frame on screen, the frames of the motion and any stutters (gaps over 1.5 vsyncs), from SurfaceFlinger. `--idle` adds CPU with nobody pressing. |
| `svpace.sh` | Frame pacing of the native aerial layer (the SurfaceView) idle or during a vremote script. |
| `cpu.sh` | CPU of the home, its renderer, SurfaceFlinger, the codec and the composer over N seconds (runs on the TV). |
| `trace.mjs` + `tracecut.py` | A Chromium trace while keys are pressed, and a per-press breakdown of it. |
| `prof.mjs` | The page's JavaScript sampled while keys are pressed: time per function. |
| `cdp.mjs` | Evaluates an expression in the page. |
| `cold.sh` | Times cold starts (force stop, start, screen-recorded until the home stops changing). Waits 25 s between runs so the home's crash guard (two short-lived starts in 3 minutes hands over to the TV's own home for 5 minutes) is never tripped. |
| `soak.py` | A read-only health check for a long run: the home's pid, whether it restarted or crashed, memory, the clip's frame rate, the Home button watch, CPU. Appends one JSON line per run; run it from a timer on another computer. |
| `rec.sh` | Screen-records a vremote script and makes a contact sheet of the frames (every 100 ms). |

Typical loop after a change: `deploy.sh -PwebDebug=true`, then `perf.py --rounds 3 --idle` and compare with the
numbers from before it. Ship with a plain `deploy.sh` (no DevTools, no debug hooks).
