# couch-tv on a Fire TV Stick

Written by [killy10o10](https://github.com/killy10o10/couch-tv), who runs couch-tv's on-TV app
(`dev.couchtv.ontv`, option C) as the home screen of a
**Fire TV Stick 4K (2nd gen, model AFTKM) on Fire OS 8.1.8.5 (Android 11)**. Everything below was
done on that stick. Other Fire OS 7 and 8 sticks should behave the same; sticks on **Vega OS**
have no APKs or ADB: they use a different path ([FIRE-VEGA.md](FIRE-VEGA.md)).

> [!NOTE]
> On **Fire OS 6** (confirmed on a Fire TV Stick 4K 1st gen, model AFTMM, Android 7.1.2), option C
> (`couch-tv-ontv-watch.apk`) is the one that brings Home back, using the third grant below
> (`GET_USAGE_STATS`). Options A and B do not hold the Home key on Fire OS 6 because the
> accessibility watcher did not hold on that stick.

![couch-tv on the Fire TV Stick](screens/firestick-home.jpg)

## The Fire TV extras

- **Bluetooth and Network buttons** at the top right of the home. Fire OS's long-press Home menu
  has neither. On a Fire TV they open Amazon's own screens (Fire OS has no Bluetooth settings
  action); other TVs get Android's standard ones.
- **Amazon's YouTube app** (`com.amazon.firetv.youtube`) is recognised as YouTube.

## What works, and what does not

| | |
|---|---|
| Home screen, clock, scenes, weather, dock | Yes |
| Home button brings couch-tv back | Yes. Amazon's home flashes up for a moment first: Fire OS allows nothing better without root |
| Survives a restart | Yes (the accessibility watcher stays on) |
| Bluetooth button | Yes. If parental controls are on, Fire OS asks for the Prime Video PIN first |
| Network button | Yes |
| Phone remote | Opening apps works without ADB. Keys, typing and "what's playing" need the TV's own ADB (Connect ADB in the app), which current Fire OS blocks: `scripts/check-tv.py <tv address> --adb` says whether yours does, and points to option B (the computer bridge) for the full remote |
| Keep watching | Only fills from shows started from the phone remote |
| Appstore tile | Fire OS 8: opens Amazon's Appstore page, which stays until you press Home ([#300](https://github.com/Seagey/couch-tv/issues/300)). Older Fire OS opens the Appstore as before |
| Amazon's YouTube app | Yes, shown and sorted as YouTube |

**Keep watching with no computer (option A)** is Android's own Watch Next list, which couch-tv reads
and nothing else. It shows only what the apps themselves put there. On Fire OS that has been seen
to be Hotstar and not Netflix or Prime Video ([#183](https://github.com/Seagey/couch-tv/issues/183)):
those apps may keep their "continue watching" for Amazon's home instead. That is not confirmed, and
couch-tv has no other source for them without the bridge. With the bridge (option B), shows you
start through couch-tv are remembered by the bridge itself. Netflix and some other apps do post
recommendations as notifications, which Amazon's home reads: give the home notification access
(`APP_PICKS=1 sh tv-home/tools/apply.sh`, or the `adb shell cmd notification allow_listener` line in
[CONFIG.md](CONFIG.md), "Apps' picks") and Keep watching adds them after the shows it already has.

## Install

You need a computer with `adb` (macOS: `brew install --cask android-platform-tools`) on the same
network as the stick.

1. **Developer options.** Settings, My Fire TV, About: press the device name seven times. Then
   Settings, My Fire TV, Developer options: **ADB debugging** on.
2. **Find the stick's address.** Settings, My Fire TV, About, Network. It changes when the stick
   joins another network (a phone hotspot, say), so look again after a move. A DHCP reservation in
   the router keeps it fixed.
3. **Connect**, then press **Allow** on the TV (tick "Always allow from this computer"):
   ```sh
   adb connect <stick-ip>:5555
   ```
4. **Install** `couch-tv-ontv-watch.apk` from [the Releases page](https://github.com/Seagey/couch-tv/releases)
   (the on-TV app with the home watch a Fire TV needs; the plain `couch-tv-ontv.apk` leaves it out):
   ```sh
   adb -s <stick-ip>:5555 install couch-tv-ontv-watch.apk
   ```
5. **Open Couch TV** on the stick and press **Use as home screen**. Skip Connect ADB unless you
   want the phone remote's keys.
6. **Three grants** so it can take the Home key back (they survive restarts):
   ```sh
   adb -s <stick-ip>:5555 shell pm grant dev.couchtv.ontv android.permission.WRITE_SECURE_SETTINGS
   adb -s <stick-ip>:5555 shell appops set dev.couchtv.ontv SYSTEM_ALERT_WINDOW allow
   adb -s <stick-ip>:5555 shell appops set dev.couchtv.ontv GET_USAGE_STATS allow
   ```
   (On Fire OS 8.1.8.5 the second was already `allow` after install; running it does no harm. The
   third is for Fire OS 6, where the accessibility watcher never connects and the app watches usage
   events instead; on 7 and 8 it is simply not used.)
7. **Press "Use as home screen" after the grants** (if it was already on, press it off and on
   again). The app switches its accessibility watcher on when that switch is pressed and at every
   boot, and it needs the grant to be there first. Check it took:
   ```sh
   adb -s <stick-ip>:5555 shell settings get secure enabled_accessibility_services
   ```
   The answer should include `dev.couchtv.ontv/dev.couchtv.ontv.WatchService`. If it does not,
   add it yourself (keep anything already in the list, joined with `:`):
   ```sh
   adb -s <stick-ip>:5555 shell settings put secure enabled_accessibility_services dev.couchtv.ontv/dev.couchtv.ontv.WatchService
   ```
8. Press Home from any app: couch-tv comes back.

## Settings

The gear tile in the dock opens Home settings (weather place, apps, quick buttons, look). They can
also be set from a computer through the app's API, after pairing like a phone (the code shows on
the TV):

```sh
curl -X POST http://<stick-ip>:5400/api/pair/start
curl -X POST http://<stick-ip>:5400/api/pair -H 'Content-Type: application/json' -d '{"pin":"<code>","name":"My computer"}'
# returns {"token": ...}; send it as  Authorization: Bearer <token>
```

- `POST /api/settings` with `weather` (`lat`, `lon`, `place`, `timezone`), `country` (two
  letters), `people`, and `settings.hidden_apps` (packages to hide completely).
- `POST /api/app-order` with `order` (packages, first ones first) and `line` (how many sit in the
  dock before Settings and More apps).

**Forget phones** on the Couch TV screen signs every phone and computer out again.

## Things that will save you time

- **Fire OS 8.1.8 protects most Amazon apps.** `pm uninstall --user 0` fails with
  `DELETE_FAILED_INTERNAL_ERROR` for nearly all of them; `pm disable-user --user 0` works for most.
  Never touch `com.amazon.tv.launcher`: couch-tv relies on it staying put, and the stick can lose
  its home without it.
- **Only one Home watcher at a time.** If another launcher (Projectivy, Wolf) also overrides the
  Home key, they fight. Turn the other one's override off; it can stay installed as a fallback.
- **The Bluetooth screen asks for a PIN** when Amazon parental controls are on. That is Fire OS,
  not couch-tv.
- **Uninstalling the app removes its watcher and grants.** After a reinstall, redo Install steps
  5 to 7. An update (`adb install -r`, same signing key) keeps everything.
- **Restart the stick after an update if Home lands on Amazon's home.** Fire OS keeps the watcher
  switched on but does not always reconnect it after the app is updated (seen on 8.1.8.5). A
  restart reconnects it. To check: `adb shell dumpsys accessibility | grep "Bound services"`
  should list "Couch TV home watch".
- **Prime Video crashes at boot if you switched it off.** With Prime Video (`com.amazon.firebat`)
  disabled, Fire OS still starts it at boot and it crashes 2 to 3 times in the log. That is
  Amazon's and harmless.
- **The setup screen remembers which button had focus.** Count your D-pad presses from what is
  highlighted, not from the left: it is easy to press Forget phones by mistake.
- **Weather defaults to Sydney** until you set a place in Home settings or through the API.

## Pause Fire OS updates (optional)

A Fire OS update can undo the home takeover or a tidy-up, and several of the Fire OS reports are
version specific ([#300](https://github.com/Seagey/couch-tv/issues/300),
[#374](https://github.com/Seagey/couch-tv/issues/374)). To stop the stick updating itself, run
`apply.sh` with `PAUSE_UPDATES=1`:

```sh
PAUSE_UPDATES=1 TV_IP=<stick-ip> sh tv-home/tools/apply.sh
```

It suspends Amazon's two update packages (`com.amazon.device.software.ota` and
`com.amazon.device.software.ota.override`) and stops them running in the background. Fire OS refuses
`pm disable-user`, force-stop and uninstall on them, but allows this, and it holds across restarts.
App updates through the Appstore keep working. Without `PAUSE_UPDATES=1` nothing changes, and on a
TV that is not a Fire TV it is skipped and says so. If Fire OS refuses the suspend, `apply.sh` says updates are NOT paused.

**The trade-off: while updates are paused the stick gets no Fire OS security updates.** Pause it
only while you need the setup to hold, and run undo when you want updates back.

To undo, run `sh tv-home/tools/undo.sh` (it also puts the home back), or only this part:

```sh
adb -s <stick-ip>:5555 shell pm unsuspend com.amazon.device.software.ota
adb -s <stick-ip>:5555 shell pm unsuspend com.amazon.device.software.ota.override
```

and set `RUN_ANY_IN_BACKGROUND` and `RUN_IN_BACKGROUND` back to `default` for both with
`adb shell cmd appops set <package> <op> default`. These are the commands we have used on our own Fire OS 8 sticks since early December 2026. The `apply.sh` path itself is covered by a stand-in test, not yet run on a stick.

## Undo

Open Couch TV and press **Stop being the home screen**, or remove it:

```sh
adb -s <stick-ip>:5555 uninstall dev.couchtv.ontv
```

Amazon's home is back on the Home key straight away.
