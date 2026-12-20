# Troubleshooting

Fixes for problems seen on real TVs, starting with a TV that goes round in a restart loop.

- [If your TV loops after a restart](#if-your-tv-loops-after-a-restart)
- [TCL: Home goes back to Google TV after every restart](#tcl-home-goes-back-to-google-tv-after-every-restart)
- [If Disney+ (or another app) signs you out after the TV turns off](#if-disney-or-another-app-signs-you-out-after-the-tv-turns-off)
- [Moving along the rows feels slow](#moving-along-the-rows-feels-slow)
- [Home opens Google TV again after an update with Downloader](#home-opens-google-tv-again-after-an-update-with-downloader)
- [The phone can't press keys (ADB or Wireless debugging won't connect)](#the-phone-cant-press-keys-adb-or-wireless-debugging-wont-connect)
- [LG: the TV refuses couch-tv, or Developer Mode won't start](#lg-the-tv-refuses-couch-tv-or-developer-mode-wont-start)
- [Something else stuck](#something-else-stuck)

## If your TV loops after a restart

**Sony Bravia and other Google TV owners: please read this.** couch-tv 0.10 and older switched off
the Google TV home and the Google TV setup app (`setupwraith`) to make couch-tv the home screen. On
some Google TVs, a Sony Bravia among them, that leaves the TV unable to start: after a restart it
shows a blank screen, restarts by itself, and goes round again. Because it keeps restarting, it may
not stay on the Wi-Fi long enough for a computer to reach it. Version 0.11 no longer switches
either of them off (below), and running its `apply.sh` on a TV set up by an older one switches them
back on.

**If your TV is in the loop now:**

1. Switch the TV off at the wall for 10 to 15 minutes, then on again. Have the computer ready.
2. As soon as the TV answers a ping, switch the two back on, from the couch-tv folder:
   ```sh
   TV_IP=<your tv address> sh tv-home/tools/undo.sh
   ```
   If `undo.sh` cannot connect, keep trying these two lines with Google's `adb` while the TV is
   up (each loop gives a short window):
   ```sh
   adb connect <your tv address>:5555
   adb shell pm enable com.google.android.apps.tv.launcherx
   adb shell pm enable com.google.android.tungsten.setupwraith
   ```
3. Once the TV starts normally, you can put couch-tv back with the new `apply.sh`, which leaves
   both on.

**Set up with 0.10 or older and not looping (yet)?** Run `undo.sh` (above) or the new `apply.sh`
before you next restart the TV. Option B: update the bridge too, so its daily check never switches
them off again. With only the TV remote: Settings, Apps, See all apps, Show system apps, then
**Enable** on both **Google TV Home** and **Setup**.

**How couch-tv stays safe now.** The TV's own home screen and setup app stay installed and on, so
the TV always has a home to start with. couch-tv is set as the chosen home, and a small Home button
watch puts couch-tv on top when the TV opens its own home from the Home key, and when the TV wakes
(Couch TV Setup turns the watch and its permissions on as part of setup). The TV's own home may flash
up for a moment first, and after a full restart or a power cut it can show a little longer. Set the TV's
Power on behaviour to Home screen (Sony, TCL, Google TV: Settings, System, Power and energy, Power on
behaviour, Home screen) so it starts on its home. For couch-tv to open every time, leave a computer on
with Couch TV Setup: it opens couch-tv each time the TV turns on. If couch-tv itself crashes twice in a
few minutes, it stands aside and leaves the TV's own home on screen, and tries again a few minutes
later, so a broken couch-tv cannot hold the TV in a loop either. Only ambient mode (the idle
adverts) and any ad tracker you name are switched off, and `apply.sh` refuses to switch off anything
the TV may need to start: a home screen, a setup app, a persistent system app or part of Android.

## Android TV 7 or 8 (Leanback): Home opens Google's home

On an older Android TV, such as a Sony Bravia KD-55X8508C on Android 7.0, Google's Leanback home (`com.google.android.leanbacklauncher`) keeps the Home button. Couch TV counts it as Google's home, so in the on-TV app press **Make Home open Couch TV** (after Settings, Phone remote, Set it up), or run `apply.sh` from a computer. Couch TV never switches Google's home off.

## Holding volume moves it only one step

While an accessibility service listens to the remote's keys, Android on a TV sends the volume keys to the speakers straight from that listener, so Android never repeats a held volume key. Unless the remote repeats it itself, that is one step per press (seen on a Sony Bravia). Couch TV services that listen to keys:

- **Home button watch** on Sony, Xiaomi, KTC/JVC, Nokia, Skyworth, Hisense, Panasonic and NVIDIA Shield, to catch the Home key as it is pressed. Since 21 December 2026 (in the release after 0.13.38) a Sony listens only while couch-tv or the Google home is on screen, so holding volume works in every app. Holding it on couch-tv's own screen still moves one step.
- **Home gear button**, on any TV where you switch it on, to catch the gear button.

If holding volume matters more to you, press volume a few times instead, or switch the service off: the TV's Settings, Accessibility, then Home button watch or Home gear button. With the Home button watch off, the Home button opens the TV's own home and you open Couch TV from the apps row.

## Sony Bravia: the TV turns very slow after switching off "unused" Sony apps

Seen on a Sony Bravia XBR-65X850G (Android TV 10, 2.3 GB of memory). Switching off Sony's browser engine, `com.vewd.core.service`, and its three `com.sony.dtv.browser.*` packages looks safe: they belong to Sony's web browser and web apps, which most people never open. But Sony's AirPlay app, `com.sony.dtv.airplayapp`, binds to `com.vewd.core.service` when it starts, so with the engine off AirPlay crashes and Android restarts it several times a second. The log shows `Unable to bind to com.vewd.core.service/.BrowserServiceImpl`, the CPU load climbs past 30, and poster pictures stop loading on the home.

The fix is to switch them back on, then restart the home:

```sh
for p in com.vewd.core.service com.sony.dtv.browser.webappruntime com.sony.dtv.browser.webappruntimeextension com.sony.dtv.browser.webappservice; do
  TV_IP=<your tv address> .venv/bin/python tv-home/tools/tvadb.py shell "pm enable --user 0 $p"
done
```

couch-tv itself never switches these off (`apply.sh` and the privacy list leave them alone). If you switch off Sony apps by hand, do it one at a time, check `logcat -d -b crash` after each, and keep a list so that you can switch each one back on with `pm enable --user 0 <package>`.

On the same TV these were switched off with no ill effect over an evening of use, about five hours (all with `pm disable-user --user 0`, never uninstalled, so no sign-in was lost): `tv.samba.ssm` (Samba TV), `com.sony.dtv.promos`, `com.sony.dtv.sonyselect`, `com.sony.dtv.notificationcenter`, the Sony analytics apps `com.qterics.da.product`, `com.sony.dtv.da.service` and `com.sonyericsson.idd.agent`, the shop demo and hotel mode apps (`com.sony.dtv.demosupport`, `com.sony.dtv.demosystemsupport`, `com.sony.dtv.multiscreendemo`, `com.sony.dtv.b2b.hotelmode`, `rs232csupport`, `prosettings`, `adminpassword`, `deviceadminsettings`, `importexport`), `com.google.android.feedback`, the Google bug report sender, Play Games, Play Movies and YouTube Music. This is one TV, so treat it as a report, not a rule.

## TCL: Home goes back to Google TV after every restart

On a TCL Google TV (reported on a TCL Smart TV Pro, Android 14) the TV's own boot manager can stop
the Home button watch from starting, so Home falls back to Google TV after each restart. Since 0.13, couch-tv adds an empty TV input on TCL TVs only, which TCL lets start at boot. Open the app once after
installing so it is switched on. Other TVs are unchanged and show no new input. Check it on a real TCL
and tell us how it goes.

**A fix confirmed on a real TCL (0.12, without the TV input):** from a computer, once, run
`adb shell appops set app.couchtv.launcher AUTO_START allow` (on some TCL builds the op is named `APP_AUTO_START` instead, and `AUTO_START` answers "Unknown operation string"; run `adb shell appops get app.couchtv.launcher` to see which name your TV lists), then on the TV itself open Settings,
Accessibility and switch on **Home button watch** and **Home gear button** with the remote (not over
ADB). After a real power cut at the wall the TV went straight to couch-tv with no flash of Google
TV, and TCL kept AUTO_START allowed. Which of the two steps does it is open, so do both. If the two services are not in the Accessibility menu yet, open couch-tv once, then set AUTO_START and write `enabled_accessibility_services` and `accessibility_enabled 1` over ADB: on that TCL the services only appeared in the menu once they were actually running.

**Not on every TCL.** On a second TCL (Smart TV Pro, build G08 AU02, Android 14, 0.12) the same two steps survived a restart from the TV's menu but not a real power cut: TCL set AUTO_START back to `ignore` about 20 seconds after boot, and only the Home gear button came back, not the Home button watch. TCL's own Safety Guard app has no switch for this, so on that TV ADB is the only way to allow it. What brought it back from a computer: set AUTO_START, run `cmd package set-home-activity`, start couch-tv, then write `enabled_accessibility_services` with the Home gear button alone first, and then with both. Writing both at once did not bring the Home button watch back.

On some TVs, installing or removing any other app makes Android forget couch-tv as the home (the Home button watch still brings it back after a flash of Google TV). Running `cmd package set-home-activity app.couchtv.launcher/.MainActivity` again fixes it straight away.

If Home still reverts, press Back twice to leave Google TV, and
from a computer after each restart run: `cmd package set-home-activity
app.couchtv.launcher/.MainActivity`, start the app, `appops set app.couchtv.launcher AUTO_START
allow`, then write `enabled_accessibility_services` and `accessibility_enabled 1` again. On that TCL
a real double press of Home also stays on Google TV; Back twice escapes.

**A brief black screen when waking from standby.** On a TCL with the Google TV launcher installed and
couch-tv set as the default home, the Home button watch puts up a black overlay when the screen turns
off, if couch-tv or the Google TV home was in front (a TV that sleeps on HDMI or live TV is not covered). After the screen-on broadcast or the display turning on, the overlay waits at least 1.5 seconds
for couch-tv to draw or for a window event from another app, such as live TV. Events from the Google
TV launcher and System UI do not qualify. A doorbell card clears the overlay immediately once the
screen is on. The overlay has a 6-second timeout from the wake event; a window event on a lit screen also counts as
the wake, in case the screen-on broadcast and the display callback are both missed.

## Android 14: the home watch switches itself off as soon as you switch it on

Reported on one real TCL (Smart TV Pro, build G08 AU14, Android 14, on-TV app 0.13.19, #368). The
**Couch TV home watch** switch flipped straight back off, and writing
`enabled_accessibility_services` over ADB was cleared at once. The TV's log said `Skipping enabling
service disallowed by device admin policy`, although the TV had no device admin. The cause there was
Android's restricted settings: `appops get dev.couchtv.ontv ACCESS_RESTRICTED_SETTINGS` answered
`deny`.

What worked for the reporter, from a computer:

```sh
adb shell appops set dev.couchtv.ontv ACCESS_RESTRICTED_SETTINGS allow
adb shell settings get secure enabled_accessibility_services
```

If the list is empty or `null`, run the next line as it is. If it already names other services, keep
them and add `dev.couchtv.ontv/.WatchService` after a `:`, so you do not switch them off.

```sh
adb shell settings put secure enabled_accessibility_services dev.couchtv.ontv/.WatchService
adb shell settings put secure accessibility_enabled 1
adb shell cmd package set-home-activity dev.couchtv.ontv/.HomeAlias
```

On that TV it did not last through a power cut at the wall: the setting went back to `deny`, and the
commands had to be run again. Some TVs also offer **Allow restricted settings** under Settings, Apps,
Couch TV, the three dots; check it on your TCL. Do this by hand; couch-tv leaves it to you.

## Hisense Google TV: the Google home after every restart or wake

On a Hisense Google TV ("SmartTV 4K", Android 11, board songshan) with the on-TV app (option C), the TV came
back on the Google home after each restart and after standby, and Home from inside an app showed the Google
home for a few seconds before couch-tv. Hisense's own framework hook (`com.vt.hisensehook`, inside the system's
`services.jar`) causes it:

- At standby it stops every app that did not come with the TV, couch-tv included.
- From boot until the TV wakes, it refuses to start any such app in the background (`Failure starting process`
  in the log). So couch-tv's start at boot and its Home button watch never run. Opening an app on the screen is
  still allowed.
- Its only exception is the list in `settings get global allowed_self_launch_3rd_packages` (package names with
  `;` between them). The TV reads it once, early in each boot, and something on the TV empties it about 25
  seconds later.

Since this change the on-TV app writes itself back into that list whenever it runs: at start, a minute and
three minutes later, and each time the screen goes on or off. So the name is there at the next boot. It
needs the `WRITE_SECURE_SETTINGS` grant the setup already gives it, and falls back to its own ADB connection
without it. Also on a Hisense:

- When the Home button watch connects and finds the Google home already in front, it opens couch-tv.
- The watch catches the remote's Home key, so Home goes straight to couch-tv with no flash of the Google home
  (#202). `adb shell input keyevent` goes past the watch, so test this with the real remote.
- When Android marks the watch crashed (Hisense stopped it at standby), the app switches it off and on again
  so it binds.
- The home waits for its own server before it loads, so a cold start no longer shows Chrome's
  `ERR_CONNECTION_REFUSED` page for about 10 seconds.

Checked on one real Hisense: three restarts in a row came back on couch-tv. `adb install -r` also empties the
list, and the app writes it again the next time it runs. Other Hisense Android TVs (#186, #188, #202) may
have the same hook: `adb shell settings get global allowed_self_launch_3rd_packages` answering anything other
than `null` says yours does.

## Fire TV: Home still opens Amazon's home right after apply.sh

Seen twice on a Fire TV Cube (3rd gen, Fire OS 7.7.1.7): `apply.sh` finished with "home screen now:
couch-tv", but a few seconds later `enabled_accessibility_services` was empty and
`accessibility_enabled` was 0 again, so the Home button watch was off and the Home key stayed on
Amazon's home. Writing the two settings once more held, through force-stops and Home presses. The
app's own rebind (it takes the watch out of the list and puts it back, ten seconds after it starts)
was tried on its own over ADB and leaves both settings intact, so it is not the cause; what clears
them is not pinned down. `apply.sh` now looks again after pressing Home and puts them back. If a
Fire TV is still on Amazon's home after `apply.sh`, run from the repo root:

```sh
TV_IP=<tv address> .venv/bin/python tv-home/tools/tvadb.py shell "settings put secure enabled_accessibility_services app.couchtv.launcher/.FireWatch; settings put secure accessibility_enabled 1"
```

## Home stays on Google TV days later, with the Home button watch "crashed"

Seen on a Hisense Google TV (Android 11): a few hours after the TV went into standby, something on
the TV killed couch-tv's process by signal (`dumpsys activity exit-info app.couchtv.launcher` said
`SIGNALED`, not a crash and not a low memory kill). The Home button watch lives in that process, so
Android listed it under "Crashed services" in `dumpsys accessibility`, set `accessibility_enabled`
to 0 and never bound it again, and the Home key stayed on Google TV's home until `apply.sh` ran.

Since then the app checks about every 15 minutes, with a job Android runs even when couch-tv is
not running (`WatchRepair.kt`): where a computer granted secure settings and the watch is still
listed as on but not running, it switches accessibility back on and takes the watch out of the
list and back in, so Android binds it afresh. A watch switched off in Settings stays off. So at
worst Home goes to the TV's own home for up to about 15 minutes. To run the check now:

```sh
TV_IP=<tv address> .venv/bin/python tv-home/tools/tvadb.py shell "cmd jobscheduler run -f app.couchtv.launcher 43017"
```

## If Disney+ (or another app) signs you out after the TV turns off

This is not couch-tv, and changing your password does not fix it. Seen on an Android TV with Disney+
26.20 (November 2026): turn the TV off with Disney+ open, turn it on later, and Disney+ tries to
refresh your sign-in within 2 seconds of waking, before the TV is back on the Wi-Fi. That fails, and
it signs you out. In the TV's log the network came back 1 second after the sign-out.

**Option B fix:** list the app in `close_on_off` for that TV in `config.json`, and restart the bridge:

```json
{ "id": "bedroom", "name": "Bedroom", "ip": "<tv address>", "close_on_off": ["com.disney.disneyplus"] }
```

When the TV turns off, the bridge closes the app completely. The next time you open it, it starts
fresh with the Wi-Fi already up, and you stay signed in. Sign in once more after adding it. Without a
bridge (options A and C), close the app before you turn the TV off (Settings, Apps, the app, Force
stop).

## Moving along the rows feels slow

If Lighter home and switching off Glass panels and the Video background did not help, the cost may not be the page at all. On some TVs the GPU cannot composite a 1080p window at 60 frames a second, so the page runs at 60 but the screen shows 30. That was the case on an XGIMI Elfin Flip Plus ([#197](https://github.com/Seagey/couch-tv/issues/197)).

**Try it for a minute** (needs ADB, so option A or B; reversible):

```sh
adb shell wm size 1280x720      # the whole TV draws at 720p
# move along the rows for a minute, then:
adb shell wm size reset         # undo
```

If the rows turn smooth, the GPU is the limit. Keep it for couch-tv only, without changing the rest of the TV:

1. Put `"render_height": 720` under `home` in `config.json` (see [CONFIG.md](CONFIG.md)).
2. Run `tv-home/tools/apply.sh`, or restart the home.

To undo it, remove the key or set it to `0`. Text and pictures are a little softer than at full size. If it helps, or does not, please say which TV and Android version on [#197](https://github.com/Seagey/couch-tv/issues/197).

## Home opens Google TV again after an update with Downloader

On the on-TV app (option C), the Home button version (put on from a computer, or by **Make Home open
Couch TV** from 0.13.9) has the Home button watch. Downloader's code 8180170 always gets the plain
app, `couch-tv-ontv.apk`, which has no watch, so after an update with Downloader Home opens Google's
home again. Your settings stay.

- Open **Couch TV** and press **Make Home open Couch TV** once more. It needs **Let the phone press
  keys** (Couch TV, More).
- Next time, update with **Home settings**, **Updates**, **Update to**: it gets the Home button version
  again, so the Home button stays.
- Or put `couch-tv-ontv-watch.apk` on from a computer, as before.

## The phone can't press keys (ADB or Wireless debugging won't connect)

On the on-TV app (option C), open Home settings on your phone, This TV, **Let the phone press keys**,
and press **Check now** under **Can't connect?**. It looks at the TV and says the one thing in the way,
with the fix:

| What it says | What to do |
|---|---|
| The phone can't reach the TV | Phone and TV on the same Wi-Fi: not a guest network, not mobile data. Check the TV is on, then load the page again. |
| The TV is on a network cable | Wireless debugging (Android 11 or newer) only works on Wi-Fi. Join the Wi-Fi on the TV, or use the older TVs steps with Network debugging, which works on a cable. |
| Debugging is off on the TV | Settings, System, About (older Android TV: Settings, Device Preferences, About): press OK on Android TV OS build (on some TVs, Build) seven times. Then Developer options, USB debugging on (some TVs call it Network debugging or ADB debugging). On a Fire TV: Settings, My Fire TV, About, press OK on the device name seven times, then My Fire TV, Developer options, ADB debugging on. |
| Wireless debugging is off | Developer options, Wireless debugging on, tick Always allow on this network, then the newer TVs steps. |
| Wireless debugging is on, but Couch TV is not paired yet | Wireless debugging, Pair device with pairing code, and type the 6 digit code on the phone. |
| This TV has no Wireless debugging | Wireless debugging is on Android 11 or newer; Android 10 or older has none. Switch on Network debugging (on some TVs, USB debugging), then press Let the phone press keys. |
| The TV is waiting for you, or nobody answered the TV's Allow question | Press Let the phone press keys and look at the TV straight away: tick Always allow and press Allow. If no question shows, restart the TV and try again. |
| The TV's debugging connection is closed | Some TVs close it after a restart: switch Wireless debugging (or Network debugging) off and on again, then press Let the phone press keys. |
| This Fire TV stops Couch TV pressing keys by itself | Amazon switched it off in a Fire TV update. Keys and typing from the phone need a home computer running couch-tv (option B). |

Still stuck: press **Copy a report** and paste it into your question or a GitHub issue. It holds the
TV model, the Android version, the network type, the debugging switches, the connection state and
the last error. Addresses are replaced with `[address]`, and there are no keys, no passwords and no
TV name in it. The box under the button shows exactly what was copied.

## LG: the TV refuses couch-tv, or Developer Mode won't start

An LG is not Android, so the Android steps (Build seven times, USB debugging) are not there. See
"If LG says no" in [LG.md](LG.md#if-lg-says-no): Developer Mode is LG's own app, what to check when
the TV refuses the `.ipk`, and why couch-tv opening at power on needs a computer at home.
## A green screen, or a black background after an app

A TV whose video decoder fails without saying so draws a clip as one flat green (seen on a TCL QM8K).
The home looks at a scene's own clip, the video link and a design's video twice, 1.5 s and 5 s after it
starts. When both looks are the same flat green, that clip goes and the still picture stays. Real
footage, leaves and grass included, is never judged green: it has red and blue in it and is not flat.
After a green scene clip or video link the home tries neither on that TV for a week; Home settings, Look
says why and has **Try the video again**, and a new video link gets its own try. A design's video only
goes for that time. The Loop look's clips are not looked at. A clip from another site cannot be looked at
either, so if the green comes from your own video link, remove the link (Look, Remove the video).
If the whole screen is green, also inside apps, it is the TV itself: check for a TV update.

Coming back from an app opened from a video link, a Fire TV could show the home black. The background
clip now lets go of the video decoder while an app is in front, and the photo shows until the clip
really plays again.

## An air mouse or a USB mouse

On a TV with an air mouse remote (or a USB mouse), the home turns its pointer on the first time the
pointer moves over it: pointing at a tile moves the focus there and a click opens it, as OK does, on
the dock, Keep watching and in Home settings. A TV that never sends a moving pointer stays arrows only.

## The screensaver says "No videos or photos found"

That message is from the TV's own screensaver app (Aerial Views, for one), not couch-tv. It starts after the TV's
screensaver time with no key pressed while another app is in front (a paused stream, say). Android takes
permissions back from apps it thinks are unused, and a screensaver never looks used, so one that plays videos from
the TV's storage loses its access to them. Seen on an NVIDIA Shield (Android 11).

`apply.sh` puts it right when aerial backgrounds (`home.aerials`) are set up: when your screensaver is an app you chose, it gives back storage access Android took away
(only that) and tells Android not to take it again. By hand, with the screensaver's package (`adb shell settings get
secure screensaver_components`, the part before the `/`):

```sh
adb shell pm grant <package> android.permission.READ_EXTERNAL_STORAGE
adb shell appops set <package> AUTO_REVOKE_PERMISSIONS_IF_UNUSED ignore
```

To try the screensaver at once: `adb shell am start -n com.android.systemui/.Somnambulator`, then any key ends it.
To undo the second line: `appops set <package> AUTO_REVOKE_PERMISSIONS_IF_UNUSED default`.

## A design code says "Could not reach the design server" (or "Check the TV is online")

Getting a design needs no computer, no ADB and no debugging switch: the TV asks Couch TV Studio's
design server over a secure (https) connection, and that is all. So when the TV is online and the
design still does not come, it is one of these:

| What is going on | How to tell | What to do |
|---|---|---|
| **Android 7.0 and Couch TV 0.13.24 or older** (a Sony Bravia, 3 Dec 2026) | The TV's Settings, About (on some TVs under Device Preferences) says Android 7.0, not 7.1; Couch TV's Home settings, About says 0.13.24 or older | Android 7.0 does not trust Let's Encrypt, the authority behind the design server's certificate, so the secure connection fails. Proven on an Android 7.0 emulator: the design server fails, a GitHub page loads. Couch TV newer than 0.13.24 carries Let's Encrypt's root itself and works. **The TV's own Updates do not download it on Android 7.0** (GitHub's download server uses Let's Encrypt too): install the new `couch-tv-home.apk` from a computer with ADB (docs/SETUP.md) or from a USB stick with a file manager app on the TV. A release from the Releases page installs over the old one and keeps its settings. Android 7.1 and newer are not affected. |
| The TV's date or time is wrong | Look at the TV's own clock | A wrong date breaks every secure connection. Set the date and time (automatic) in the TV's settings, then try again. Couch TV newer than 0.13.24 says so itself when the year is wrong. |
| The design server answered with an error | Couch TV newer than 0.13.24 shows the error number (HTTP 500 and so on) | The server's side. Try again in a few minutes; if it stays, open an issue with the number. |
| The TV really is offline, or the network blocks the server | Other apps do not load either, or a network filter is in place | Fix the connection, or let `tvdesigner.sites.underseage.studio` through the filter. |

From the release after 0.13.24 the message says which one it is, in the TV's language. Still stuck:
open an issue with the TV model, the Android version (7.0, 7.1.2, ...), the Couch TV version and the
exact words on the screen.

## Something else stuck

If the TV no longer asks "Allow USB debugging?", or the home will not go away, see "If something is stuck" in [UNINSTALL.md](UNINSTALL.md). Each TV guide in [the docs index](README.md) has its own limits and fixes, and the open issues often have a fix for your model.
