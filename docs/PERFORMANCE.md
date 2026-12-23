# Measuring how the home runs on your TV

If moving along the rows feels slow, or you want to know how much memory the home uses, measure it
instead of guessing. `tv-home/tools/bench-tv.py` reads the TV over ADB and prints one block you can
paste into an issue. It has no address, network name, serial number or account in it.

## Run it

You need the same setup as `apply.sh` (ADB to the TV, `.venv` with the bridge requirements; see
[SETUP.md](SETUP.md)). With the TV on and the home in front:

```sh
TV_IP=<your tv address> .venv/bin/python tv-home/tools/bench-tv.py --look night --lighter yes --render-height 720
```

It takes about 40 seconds. It moves the focus right three times and left three times, three rounds,
and reads what the screen really showed. It changes no setting.

| Option | What it does |
|---|---|
| `--look`, `--lighter`, `--render-height` | Only label the result (the TV does not tell the tool which look or settings you use). Say what you have set |
| `--moves N` | More rounds of moving the focus (default 3, at most 20) |
| `--cold-start` | Also times a cold start (`am start -W` after a force stop). It **restarts the home**, so the Home button watch is switched off and on again afterwards, as `apply.sh` does; the tool checks it is running again and says so if not |
| `--json` | Prints JSON instead of the table |

## Reading the result

| Line | What it means |
|---|---|
| Moving focus | The time between frames the screen showed. About 60 fps (17 ms) is smooth. About 30 fps (33 ms) with a page that itself runs at 60 means the GPU cannot composite the home at the screen's size: try `"render_height": 720` ([CONFIG.md](CONFIG.md)). A few slow frames at the start of a move are normal |
| Home process | The home's own memory (PSS). Graphics is the part the GPU holds, usually the biggest. It falls by about a third while another app is in front |
| WebView renderer | The WebView's separate process. If other apps on the TV use a WebView at the same time, they are counted here too |
| Memory (TV) | Total RAM, what Android calls available, and how much has been swapped out. A TV with a lot swapped out is short of memory whatever the home does |
| Cold start | From a force stop to the first frame. One run varies a lot (1.3 to 2.5 s over five runs on one TV), so run it a few times |

The numbers move with what is on screen and what else is running, so treat one run as a data point.
Why the frame time is read from SurfaceFlinger and not from the page: the page's own timer cannot see a
screen stuck at 30 frames a second (#197).

## Lighter home by itself, and what the Night dock costs (0.13.9)

31 people on the owner's socials said the home was laggy, many on 4 GB boxes (a Google TV Streamer, Homatics,
TCL, Sony, Fire TV; #197, #213). Lighter home turned itself on only at 1 GB, and a TV reporting 4 GB or more was
never measured, so it never got it. Since 0.13.9:

- Only 8 GB or more skips the check. Anything else, 4 GB included, measures its frames for 1.5 s, 20 s after the
  home opens and only while it is showing (kept for a week), and also times the frames while the focus really
  moves along a row (arrow presses from 30 s on, 90 frames, nothing runs between presses).
- Slow means a median frame over 22 ms or over 1.3 times the screen's own frame time, measured at rest first, so a
  smooth 30, 25 or 24 Hz screen is not a slow TV. A stutter while moving is a strike; a second start within a week
  that stutters too turns Lighter home on, and that answer is kept for 30 days.
- A median frame over 250 ms is not a slow TV but a screen that was not drawing: a 2021 Samsung Frame (Tizen 6,
  2 GB) kept a 2849.7 ms reading taken in Art Mode, where the app stays loaded and believes it is visible, and ran
  Lighter home for days on it. With its screen on it measured a 19.2 ms median (13.1 ms at rest). Such a reading,
  kept or new, now decides nothing, is not kept, and is measured again a minute later.
- The home then says once: "This TV is a bit slow, so Lighter home is on. Home settings, Look and scenes to change it."
- A choice in Home settings or `home.lighter` always wins.

What moving along the Night dock costs, measured in Chromium on a desktop Mac with the CPU slowed 6 times
(Chrome's throttle), 16 arrow presses, from a trace of each frame (`tests/test_lag_perf_browser.mjs`). "Main" is
the page's own thread, "commit" handing the frame's layers on, "draw" compositing it (in software here; the
GPU's job on a TV). Each figure is per arrow press; the lines with a range are 2 or 3 runs.

| Home | Main | Commit | Draw |
|---|---|---|---|
| Night, Glass panels on, as on integrate-0.13.9 | 10.4 to 10.8 ms | 5.7 to 5.8 ms | 7.7 to 7.8 ms |
| the same, cut 1 (no empty weather layers) | 4.4 to 6.6 ms | 0.7 to 1.3 ms | 7.3 to 8.7 ms |
| the same, cut 1 and cut 2 (no live blur on the people and quick buttons) | | | 4.0 ms |
| Night, default (Glass panels off), as on integrate-0.13.9 | 5.6 to 7.5 ms | 0.9 to 1.2 ms | 5.8 to 6.3 ms |
| Night, default, this release | 5.6 to 8.6 ms | 0.5 to 1.0 ms | 5.2 to 6.0 ms |
| Night, Lighter home | 5.5 to 7.5 ms | 0.5 to 0.7 ms | 0.7 to 0.8 ms |

One run of the test on 21 Nov 2026 (median of three each): Glass on as on integrate-0.13.9 main 13.4, commit 6.9,
draw 10.1 ms; cut 1 only 6.4, 0.6, 9.9 ms; both cuts 7.8, 0.8, 4.8 ms; the default home 6.2, 0.8, 5.4 ms; Lighter
home 4.9, 0.4, 0.7 ms.

The top costs, found by switching one thing off at a time:

1. **Two empty full screen layers.** The weather canvas and the lighting tint stayed in the page with the weather
   effects and the sun's colour off. With Glass panels on they made every panel and tile above them a layer of its
   own, so each frame took 5.8 ms of commit. They are now only in the page while one of them is in use.
2. **The live blur on the small top panels.** Every blurred panel is drawn again on every frame the dock moves,
   and each one is a blur of its own. With Glass panels on, the people pill and the quick buttons were half the
   drawing (7.7 to 4.0 ms with them flat). They now keep their tint with no blur; the dock, the cards and the date
   keep their glass. With Glass panels off the saving is small (about 6%).
3. What was left is the blur behind the dock, the cards and the date (0.3 to 1.5 ms of drawing each), and Lighter home takes all
   of it away: under an eighth of the default home's drawing. That is why a slow TV now gets Lighter home by itself.
   The focused tile's sway made no measurable difference (it already stops 6 s after the last press).

These are browser figures, not a TV's: no TV was measured for this release. To check yours, run
`tv-home/tools/bench-tv.py` (above) before and after, with Lighter home on and off.

## The dock while the remote moves (23 December 2026)

A viewer with a OnePlus TV Y1S Pro said the home felt laggy. Measured on an Android TV 12 emulator with 1.5 GB of memory
and 2 processor cores, 1080p, every frame drawn by the processor (`-gpu swiftshader_indirect`), the Night look with 12 tiles
in the dock, 48 presses for each figure, 260 ms apart. The frame times come from `dumpsys SurfaceFlinger --latency`, and a frame is slow
over 25 ms. Two emulators ran side by side, one with the version before these changes and one with them, and then swapped.

| Slow frames while moving along the dock | Before | Now |
|---|---|---|
| Lighter home off, computer otherwise idle | 11.6% | 5.3% |
| Lighter home off, computer under load | 85.4%, swapped 87.3% | 74.5%, swapped 75.3% |
| Lighter home on, computer under load | 50.6%, swapped 68.2% | 30.3%, swapped 66.8% |

With Lighter home on and the computer idle both versions were smooth (under 1% slow). Page work for each press fell by 20 to 50 percent.
The size of the gain moves a lot from run to run, so read it as "better", not as a number to expect on a TV. No real TV was measured.

What changed:

1. **An endless loop (#502).** `liquid-edge.js` took a class off the page that was not there. The browser reports that as a change,
   which ran it again, about 60 to 200 times a second, on every look, since the liquid dock came. The home now does nothing at rest.
2. **The sway waits.** The focused tile's sway and glint started on the press itself, so they were drawn all through a move. They now
   hold still while the remote moves and start 0.9 s after the last press. They still stop 6 s later.
3. **The dock icon's ring and shadow switch at once**, as the cards' already did. Fading them painted the icon again on every frame.
4. **One full-screen layer less in Lighter home.** The dark foot of the screen is painted into the scene instead of laid over it on
   every frame. The picture is the same to the pixel.
5. **A press writes only to the tiles that change**, not to every tile in the dock.

Tried and left out: a layer of its own for every dock icon (`will-change`) was a little faster, but the focused icon went soft.

## NVIDIA Shield, aerial backgrounds (perf/shield, Dec 2026)

Measured on a 2019 NVIDIA Shield (Android 11, Tegra X1, 3 GB, 1080p, WebView 158) with 24 HEVC 1080p aerial
clips, Night look, with the tools in `tv-home/tools/vremote/` ([README](../tv-home/tools/vremote/README.md)):
a virtual remote that presses keys at logged times, and SurfaceFlinger's own record of what reached the screen.

What changed, and why:

1. **The clips play natively under the page** (`AerialLayer.kt`). A WebView `<video>` plus the page's own
   frosted copy of it made the compositor redraw and blur the full screen on every video frame, and every
   arrow press competed with that. Now a SurfaceView behind the transparent WebView plays the clip through
   the hardware decoder into OpenGL, which also draws the frost from a quarter size blur. The page only sends
   the glass rectangles when they move. The next clip is prepared before the fade, so the change has no
   black gap.
2. **Drawn at vsync, blur cached.** The aerial thread draws once per display frame through a Choreographer,
   only when there is a new video frame or the glass moved, and reblurs only for a new frame.
3. **No accessibility tree without a screen reader.** The WebView built Android's accessibility tree for the
   whole page on every change (about 21 ms per trace). It is now built only while TalkBack (touch
   exploration) is on: 2 ms.
4. **App open and close animations** 300 ms instead of 450 ms.
5. **Cold start.** The card art and app icons are kept on disk (art for 7 days, icons until the app updates),
   so a restart does not fetch and shrink them again, and in native mode the page no longer lists the clip
   folder itself (150 ms of synchronous bridge call at start).

Results:

| Measure | Result |
|---|---|
| Press to first new frame (median, 3 rounds of 18 presses) | 77 to 83 ms (p90 90 to 94), the same as with the clip not drawn at all (75 ms) |
| Clip while the focus moves | steady 30 fps, no dropped frames |
| Idle CPU, whole TV | about 20 to 22% (home 7 to 9, SurfaceFlinger 5, decoder 3, composer 4) |
| Screen off | 0%, decoder stopped |
| Home memory (PSS), in front / an app in front | 323 to 337 MB / 245 MB (about 28 MB more than before: the video buffers) |
| Cold start to a fully drawn home | 2 to 3 s; all four cores busy (WebView and GPU start, image decoding, swap) |

Two hours of a read-only check every 10 minutes (`soak.py`) overnight: no restart, no crash, memory flat,
30 fps throughout. The rest of the 80 ms is the WebView's own pipeline (input, the key handler, the page's
frame, the GPU draw), so a different language for the home would not change it; that is why it was not
rewritten.

Open: about 1 press in 40 shows one slow frame (80 to 430 ms) that traces did not explain.

## Reported by people using it

Add a row by pasting your result in an issue, or in a pull request that adds the row here.
Please keep the TV model, the settings you labelled and the numbers; leave out anything personal.

| TV | Android, chip / GPU | RAM | Look, Lighter, render_height | Moving focus | Home / renderer memory | Cold start |
|---|---|---|---|---|---|---|
| XGIMI Elfin Flip Plus (WK03C), 0.13.x | 11, MediaTek (m7332) / Mali-G52 | 1.7 GB | Night, on, 720 | about 57 to 58 fps (median 17.3 to 17.6 ms) | 120 to 136 MB / 68 to 80 MB | 1.3 to 2.5 s (5 runs) |
| The same TV with the home at the screen's size (1080), before `render_height` (#197, #278) | the same | 1.7 GB | Night, on, none | about 30 fps (median 33.3 ms) | about 250 MB for the home | not measured |
