# Which TVs work

Research from public sources (linked below). Google TV is the one the author runs. Everything else is what the sources say (Samsung and LG have since run on real
TVs, see their pages, and so has Hisense VIDAA; Philips Titan OS has answered a read only check on one real TV but is not paired; Roku has run as a channel on one real TV, with no bridge; Philips Saphi and Panasonic are built from the maker's documentation, so tell us how they go on yours; VIZIO's home has run on one set; on TiVo OS the keys and the way to couch-tv's page ran on one real JVC, sent by hand, see [TIVO.md](TIVO.md)).

- **A. TV home only:** an app replaces the TV's home screen.
- **B. Computer bridge:** a computer at home controls the TV with the Android TV Remote protocol
  and ADB over Wi-Fi.
- **C. Lives on the TV:** the app runs its own server on the TV and controls the TV through its
  own ADB. No computer.

| Platform | A. Home | B. Computer bridge | C. On the TV |
|---|---|---|---|
| Google TV (Chromecast with Google TV, Google TV Streamer, Sony, TCL, Hisense) | Yes | Yes | Partial |
| Fire TV on Fire OS 5 (Fire TV 2nd gen, AFTT) and any Android 5.x TV (API 22 or lower) | No | No | No |
| Older Android TV (Android 7.1 to 11) | Yes | Yes | Yes |
| Android 7.0 TV | Yes. Couch TV Studio designs need a release after 0.13.24: older ones do not reach the design server or download updates on Android 7.0 ([why](TROUBLESHOOTING.md#a-design-code-says-could-not-reach-the-design-server-or-check-the-tv-is-online)) | Not reported | Not reported |
| Android 6 TV (Xiaomi Mi TV 4A, PatchWall) | Works with couch-tv 0.13 or later | Not reported | Works with couch-tv 0.13 or later, set up from a computer |
| Xiaomi TV Stick 4K (Android TV 11) | Yes (reported by a user) | Not reported | Not reported |
| XGIMI projector (Android TV 11, XK03H) | Yes, through `apply.sh` (reported by a user) | Not reported | Yes (reported by a user: phone remote, keys, typing and apps; use `apply.sh` for the Home button) |
| XGIMI Elfin Flip Plus projector (Android TV 11, WK03C) | Yes on one unit (reported by Gil124): `apply.sh`, then switch the setup wizard off (see the report below), and `"render_height": 720` for smooth rows | Not reported | Not reported |
| Bell Streamer (Bell Canada, Android TV 12) | Yes (reported by Sparkybabcia, [#168](https://github.com/Seagey/couch-tv/issues/168)): Bell's Fibe TV app is the box's home, so `apply.sh` switches the Home button watch on. Fibe may flash up before couch-tv comes back. Opening Fibe from the couch-tv tile works; a Fibe button on the remote brings couch-tv back instead | Not reported | Not reported |
| SEI Robotics NETTV (NetTV, Android 14) | From 0.13.36 (reported by birajdotdev, [#397](https://github.com/Seagey/couch-tv/issues/397)): NetTV's own launcher is a system home, so `apply.sh` switches the Home button watch on and couch-tv comes back after it. The NetTV launcher stays installed and on. Home pressed over ADB came back to couch-tv 3 times out of 3 on their build; the remote's Home button and an off and on are not reported yet | Not reported | Not reported |
| Epson LS300 projector (Android TV 14) | Yes on one unit (reported by mazzanfar, [#194](https://github.com/Seagey/couch-tv/pull/194)): installed over paired Wireless debugging, apps, controls and a restart worked. That unit already had another launcher, so the Home button on stock firmware is for you to check ([details](EPSON.md)) | Not reported | Not reported |
| Epson LS650, LS800, and the Android TV streaming device that comes with the LS500 | Yes: they run Android TV, so the Android TV steps apply ([details](EPSON.md#other-ls-models)) | Not reported | Not reported |
| Nvidia Shield | Yes | Yes | Yes |
| Onn (Google TV) | Yes | Yes | Partial |
| Fire TV on Fire OS 6, 7 and 8 (Stick 4K 1st and 2nd gen, Stick 4K Max, Cube) | Partial (Home key watch on Fire OS 7 and 8 only; on Fire OS 6 the accessibility watcher did not hold) | Partial (Home key watch on Fire OS 7 and 8 only) | Partial (home screen confirmed on a Stick 4K 2nd gen and on an AFTMM with Fire OS 6 / Android 7.1.2 using `couch-tv-ontv-watch.apk`; phone remote keys blocked on current Fire OS) |
| Fire TV on Vega OS (Stick 4K Select, Stick HD 2026, 4K gen 3) | App only: built with Amazon's free developer tools | With a computer at home that stays on: an app the bridge opens when the stick comes up, not a home screen (Amazon's Home button still opens Amazon's home). Phone remote arrows and OK while couch-tv is in front ([FIRE-VEGA.md](FIRE-VEGA.md)) | No |
| Samsung (Tizen) | App only | As an app the bridge opens on power-on, not a home screen ([SAMSUNG.md](SAMSUNG.md)) | No |
| LG (webOS) | Home screen: root only, fragile. As an app: while Developer Mode lasts ([LG.md](LG.md)) | As an app the bridge opens on power-on, like Samsung. Built, and run on thirteen real LGs so far ([LG.md](LG.md)) | No |
| Roku (TV or box) | App only (a sideloaded channel), while Developer Mode is on | As a channel the bridge opens on power-on, like Samsung and LG. Built from Roku's documentation. The channel has run on two real Roku TVs (Roku OS 16, no bridge; Roku OS 16 refuses a channel's own ECP, so there the app list is baked in at build time with `--apps-from`). The bridge, the power on hook and deep links are **built from Roku's documentation; tell us how they go on yours** ([ROKU.md](ROKU.md)) | No |
| Hisense VIDAA | App only: a Couch TV tile on firmware that still allows it, else the TV's browser | With a computer at home that stays on: a page the bridge opens on power-on, like Samsung and LG (VIDAA's Home button still opens VIDAA's home unless you turn on `keep_home`). Confirmed on a real Hisense 55U7N, VIDAA 9 ([VIDAA.md](VIDAA.md), #128). On older firmware (P0218) it connects, pairs and opens itself from a saved browser bookmark, but that TV Browser gives the page a mouse cursor only, so you point and click, couch-tv's own settings and app management are reached from a computer or phone, not from the couch, and loading is slow; for the full experience plug in a Google TV streamer (thanks trentosc, #131) | No |
| Philips on Titan OS (mostly Europe, from 2023) | Couch TV's home needs a Titan app, from Titan's store or a Titan developer account. Until then the phone remote works and the home stays Philips's | With a computer at home that stays on: the phone remote works now (power, keys, volume, inputs, opening apps); the home opens once there is a Titan app. Checked on a real TV, a 43PUS8909/12 ([PHILIPS-TITAN.md](PHILIPS-TITAN.md)) | No |
| Older Philips with Saphi (about 2015 to 2019, not Android) | No | With a computer at home that stays on: phone remote, and couch-tv's page opens in the TV's browser if your set offers it; no real home screen (Philips's Home button still opens Philips's menu). Depends on the model and firmware ([PHILIPS-SAPHI.md](PHILIPS-SAPHI.md)) | No |
| VIZIO (SmartCast, VIZIO OS) | No (no browser, no sideloading) | **Phone remote only**, with a computer at home that stays on: power, volume, inputs and opening apps; couch-tv's home page opens in the TV's web view only when you run the script. ([VIZIO.md](VIZIO.md)) | No |
| Panasonic Viera (My Home Screen, older Vieras) | No | With a computer at home that stays on: phone remote and a page that opens itself in the TV's browser (Panasonic's Home button still opens Panasonic's home) ([PANASONIC.md](PANASONIC.md)) | No |
| Apple TV | No (Apple lets no app replace its home; tvOS has no web view) | With a computer at home that stays on: phone remote and opening apps, and Couch TV, the home as an Apple TV app that opens itself, installed free from a Mac with your own Apple ID and reinstalled weekly by the computer at home (Apple's Home button still opens Apple's home) ([APPLE-TV.md](APPLE-TV.md)) | No |
| TiVo OS (JVC, Telefunken and other Vestel built sets) | No (no outside apps, no app store) | With a computer at home that stays on: phone remote and a page the bridge opens in the TV's browser, from a Speed Dial tile added once (TiVo's Home button still opens TiVo's home). Keys and the way to the page ran on one real JVC LT-50VUQ3455; the power on hook has not been watched on a real TV ([TIVO.md](TIVO.md)) | No |

**VIZIO, what it leaves out.** couch-tv's home page does not open on a VIZIO by itself: VIZIO OS has no
browser, no sideloading and a closed app programme, and its Chromecast built in only opens registered
receivers. So option B on a VIZIO is the phone remote and the assistant, not a home. Testers who already use
Home Assistant's Cast dashboards or a DashCast style tool can try showing couch-tv's page that way and report
back ([VIZIO.md](VIZIO.md), "One open experiment"); couch-tv has no code for it.

**Couch TV Setup** (the desktop app in `setup-app/`) does option A, plus the phone remote from option C, on
Google TV, Android TV 7.1 and newer and Fire OS. The other systems above have their own way (linked in the
table), not through the app. When a TV never asks "Allow USB debugging?" over Wi-Fi, the app walks through
the fixes and then the phone only way; Android 6 and 7.0 TVs are set up from a computer with docs/SETUP.md.

## Reported by people using it

Reported by users. Each line is what someone said worked on their own device.

- **Xiaomi TV Stick 4K: works**, reported by a user. They installed `couch-tv-home.apk` from the
  Releases page (option A) and asked for the settings screen and the Spanish that are now in Home
  settings ([issue #1](https://github.com/Seagey/couch-tv/issues/1)). It runs Android TV 11, so
  use the Android TV 9 to 11 menus (Settings, Device Preferences).
- **Samsung Smart Monitor M8 (LS32BM801UUXEN, Tizen 6.5): works as an app with no computer
  left running**, reported by a user. They built it with `samsung/build.py` without `--bridge` and
  installed it with Apps2Samsung. couch-tv opened YouTube and Netflix, and Samsung's Autorun Last
  App brought it back after the monitor was switched off and on. The install stopped printing at
  65% but the app was there. If the install service is unreachable after Developer Mode, unplug
  the monitor for a minute ([issue #93](https://github.com/Seagey/couch-tv/issues/93)).
- **Samsung UN40KU6290 (KU6290, 2016, Tizen 2.4, US): works as an app with no computer left
  running**, set up from Windows with `samsung/build.py` (no `--bridge`) and Apps2Samsung, Classic
  look. The oldest Samsung so far. Its browser needed the old-engine fixes in
  [SAMSUNG.md](SAMSUNG.md) ("On a real 2016 TV"); without them the home is a black screen. Apps whose
  own icon the TV will not share show their name. Tell us how the bridge and the Night scenes go on yours.
- **Samsung UE49NU8005 (NU8000, 2018, Tizen 4.0): works as an app the bridge opens**, reported by
  cvrpierre with the bridge on Ubuntu (Python 3.14). Its One Remote has
  no number keys, and 1 2 3 4 5 on its on-screen 123 pad did not open the Developer Mode box here;
  the same digits sent through the bridge (`POST /api/key`, `1` to `5`, with the Apps screen open)
  did, once the TV had allowed the remote. Apps2Samsung's install stopped printing at 21 to 23% both
  times, but the app was there (`GET http://<tv>:8001/api/v2/applications/CouchTVApp.Home`). This
  set sends no `PowerState` and leaves the Wi-Fi in standby, so the hook opens couch-tv only after
  the TV has been off for more than two minutes (`GONE_MEANS_OFF`): a quick off and on looks like a
  dropout. Its older browser showed the tiles' corners square for about a second while a tile
  scaled; `samsung/app/tizen.css` now rounds the picture itself.
- **LG OLED65C56LA (OLED C5, 2025, webOS 11.2, firmware 43.21.96): works**, reported by BlueSpark911 with
  the bridge on Windows 10. The first LG on webOS 11.2. The snags were Windows ones and are in
  [LG.md](LG.md) ([issue #136](https://github.com/Seagey/couch-tv/issues/136)).
- **Nokia Streaming Box 8000 (Sagemcom, SEI600NK4, Android TV 14): works**, reported by lelijk1tje with
  `apply.sh` and no computer left running (option A, `KEEP_AMBIENT=1`). The box keeps Google's home as
  the Home key target, so the Home button watch brings couch-tv back after a Home press, and couch-tv
  comes up by itself after a restart. Unlike the TiVo Stream 4K, the box's own service did not remove
  it ([issue #139](https://github.com/Seagey/couch-tv/issues/139)).
- **LG QNED88T6A and NANO83A6A (2025, webOS 10.3): both work on one bridge**, reported by a user
  who followed [LG.md](LG.md) and measured key presses on the TVs. Lighter home brought a key press
  from about 50 ms to 16 ms on both. Developer Mode and couch-tv survived a firmware update; only
  Key Server had to be switched on again
  ([issue #89](https://github.com/Seagey/couch-tv/issues/89)).
- **XGIMI XK03H projector (Android TV 11): works**, reported by nithinjak. The on-TV app's "Use as home
  screen" alone did not take the Home button there: the projector still went back to Google's home. Use
  `apply.sh` (option A), whose Home button watch works: a single Home press and a restart both come back to
  couch-tv. The projector has no Wireless debugging, only USB debugging, and that alone opens ADB on port
  5555, which `check-tv.py` reports (thanks nithinjak, [#159](https://github.com/Seagey/couch-tv/issues/159)).
- **XGIMI Elfin Flip Plus projector (WK03C, Android TV 11, MediaTek, Mali-G52, 1.7 GB): works with option A,
  with four things to know**, reported by Gil124 on 0.12 and main.
  - *Smoothness.* Moving along the rows reached the screen every 33.3 ms (30 fps) in the Night look and in
    the OLED look, with Lighter home on or off, while a frame timer inside the page ran at a steady 16.7 ms.
    The GPU could not composite a 1080p WebView at 60 fps: with the display set to 1280x720 it showed 16.7 ms.
    `"render_height": 720` under `home` (#278) gave 17 ms, and the home's memory went from about 250 MB to 136 MB
    ([#197](https://github.com/Seagey/couch-tv/issues/197)).
  - *The remote's colour buttons.* This remote's YouTube and Netflix buttons are handled by XGIMI's own
    service (`com.xgimi.xrmservice`, a `GLOBAL_BUTTON` broadcast) before any app sees them, and open Google's
    YouTube. They are scancodes 398 (`KEY_RED`, Android keycode 134) and 399 (`KEY_GREEN`, keycode 139).
    `getevent -lt` shows them.
  - *Inputs.* The Input quick button (`"quick": ["input"]`) lists HDMI 1, Bluetooth and Network, and OK on
    HDMI 1 switches to the HDMI input: the passthrough link opens MediaTek's own HDMI view
    (`com.mediatek.wwtv.tvcenter`) and Home comes back to couch-tv. This firmware has no
    `com.xgimi.action.hdmiPlayer` (the Horizon S Pro needs it), so nothing extra was needed.
    Keystone and focus stay reachable: the Settings tile, TV settings, has a Projector section.
  - *Home.* This unit has no Google launcher installed: the only app that offers a Home screen apart from
    couch-tv is the setup wizard's `RecoveryActivity` (`com.google.android.tungsten.setupwraith`, priority 1,
    ahead of couch-tv's 0). `apply.sh` switched the wizard back on ("an older couch-tv had switched it off")
    and, finding no Google launcher, did not switch the Home button watch on. After
    `pm disable-user --user 0 com.google.android.tungsten.setupwraith` the Home key, a restart and the remote's
    Home button all came back to couch-tv (undo with `pm enable`). To check: whether `apply.sh` alone is enough
    with the wizard left on.
- **Hisense based VU TV FFM (Indian market, Android 11, MediaTek, Google TV home): works with option A**,
  reported by Prabhakar92 on 0.12. The TV's own Google TV home shows for a few seconds at power on before
  the Home button watch brings couch-tv forward, which is the documented behaviour
  ([#187](https://github.com/Seagey/couch-tv/issues/187)).
- **Hisense SmartTV 4K FFM (Google TV, Android 12, MediaTek MT5896, 32-bit, 1.8 GB RAM): works with
  option B**, reported by KMFSousa on 0.13.38. Build `STT2.230929.001.102` (device `lushan`), security
  patch 2026-02-05.
  - *Home.* `apply.sh` switched the Home button watch on. The remote's Home button, a full restart and a
    night in standby all came back to couch-tv.
  - *Waking up.* With Settings, System, Power & Energy, **Power on behavior** on `Google TV home screen`
    (the default), the TV opens Google's home itself on every wake
    (`launcherx/.coreservices.bootmode.DispatchActivity`), and couch-tv takes over about 2 seconds later.
    On `Last used input` the same activity opens nothing (`result is null, finish`), so the app in front
    before standby stays: no flash when that was couch-tv, but Jellyfin stayed in front when Jellyfin was
    open, and `open_on_power_on` rightly leaves an app alone. The setting is not in
    `settings global/secure/system`; only the TV's Settings screen changes it.
  - *Smoothness.* Moving along the dock (`dumpsys gfxinfo`): default 29% janky frames, 90th percentile
    69 ms; `"lighter": true` alone 27%, 69 ms; with `"render_height": 720` as well, 8%, 36 ms. The median
    stayed about 32 ms (30 fps).
  - *Hey Google.* With hands-free listening on, `com.google.android.katniss:interactor` used 21 to 31%
    CPU all the time. Settings, Privacy, Google Assistant, **Hands-free mic** off took it to 0%; Voice
    control, the remote's mic button, can stay on. Only the Settings screen can do it: adb's
    `HOTWORD_DISABLE` intent is refused ("Calling pkg is not settings app").
  - *Suggested settings for this model:* `"render_height": 720` and `"lighter": true` under `home`, and
    Hands-free mic off. Power on behavior is a choice: `Google TV home screen` always ends on couch-tv
    after the flash; `Last used input` has no flash but wakes into the last app.
- **Hisense VIDAA, older firmware P0218: connects, pairs and opens couch-tv from a browser bookmark**, reported
  by trentosc. Navigation there is point and click, because the older TV Browser never passes the D pad to a
  page. Details: [VIDAA.md](VIDAA.md) (thanks trentosc, [#131](https://github.com/Seagey/couch-tv/issues/131)).
- **Hisense 43A6N (VIDAA, firmware V0003.09.60A.Q0707, Germany): works with the bridge**, reported by
  Schielef. The modern login worked with the owner's own client certificate (from their copy of Hisense's
  app), PIN pairing held across later connections, the Couch TV tile went in and opened couch-tv, and the
  app list came through. Their report led to `keep_home` leaving the source picker alone after the Input
  key, the `pointer` option for the TV Browser, and the trace hiding the refresh token
  ([issue #145](https://github.com/Seagey/couch-tv/issues/145)).

## Notes

- **Google TV, home screen.** Install the new home first, then switch the Google one off with
  `pm disable-user`. Package names differ by device. Do not: on some Google TVs (a Sony Bravia
  among them) the TV loops at every restart once the Google home and the setup app (`setupwraith`)
  are off, and some Google Home features and the remote's YouTube button stop working. couch-tv
  leaves both on and uses a Home button watch instead, so those keep working.
  `tv-home/tools/survey-tv.py` shows what your TV has before anything changes.
- **Other makers' home screens.** `apply.sh` switches off no home screen at all, Google's or a
  maker's. The TV's default home is set to couch-tv with `cmd package set-home-activity`, the Home
  button watch covers TVs where the TV's own home still wins, and `undo.sh` puts back whichever
  home the TV had before.
- **Google TV where the home choice does not stick.** On some boxes (a Xiaomi, issue #54) Google's home stays the resolved home after `apply.sh`, so every Home press opens it first and the Home button watch brings couch-tv back (a moment later, and again after the quick presses settle). `apply.sh` says so when it sees this. It is not an error.
- **Android TV 10 and newer, no computer (issue #98).** couch-tv can ask Android to make it the home (`RoleManager.ROLE_HOME`), which shows Android's own "default home app" screen; below Android 10 it opens Home settings or the "Select a home app" chooser. This is how a Haier on Android TV 11 with no computer gets a home. On a TV with Google's Android TV Home (`com.google.android.tvlauncher`) the on-TV app does not ask until it can press keys on the TV: on a TCL on Android TV 11 switching the home on put Google's home in front with no question (23 Nov 2026), and Home kept opening Google's home anyway, so its setup screen points to Make Home open Couch TV instead. On Google TV the TV's own home can still win the Home key, so the Home button watch from `apply.sh` is needed there. Nothing here switches off the TV's own home.
- **Where the settings are.** Google TV: Settings, System, About (and Developer options under
  System). Android TV 9 to 11: Settings, Device Preferences, About (and Developer options under
  Device Preferences).
- **TCL memory manager.** A TCL TV can trim couch-tv shortly after it starts (`com.tcl.guard`, log tag
  `TGuardMemoryManagerTrimHandler`). No crash has come of it, and the home starts again when you press Home.
  A TCL on Android TV 11 also starts its Google home as `.home.VanillaModeHomeActivity`, which the Home
  button watch knows ([issue #51](https://github.com/Seagey/couch-tv/issues/51)).
- **TCL after a restart.** TCL's boot controller opens the Google home before the Home button watch is running,
  so on a TCL the watch puts couch-tv in front once in the first two minutes after a restart, as it does on
  Fire OS ([issue #94](https://github.com/Seagey/couch-tv/issues/94), PR #114). A TCL set to power on to an
  HDMI input or live TV is covered by couch-tv that one time: press Input to go back.
- **ADB port.** Most Android TVs and Google TV boxes open the fixed port 5555, which every couch-tv
  script uses: with a Network debugging switch, or on some TVs (a TCL with Android TV 11) with USB
  debugging alone. Some Android 11 and newer Google TVs only offer Wireless
  debugging (pairing code, random port). For options A and B, open port 5555 once with Google's
  platform-tools (`adb pair`, `adb connect`, `adb tcpip 5555`,
  [SETUP.md step 1](SETUP.md#step-1-developer-mode-on-the-tv-every-option)); on some TVs it
  closes again after a restart. `scripts/check-tv.py` says which kind your TV has.
- **Google TV, on the TV (C).** Many Android 11 and newer Google TVs (all the Android 13 and newer
  ones seen so far) use "Wireless debugging" with a pairing code and a random port, not the old
  fixed port 5555. The app has to pair with the TV once, and
  the port changes after a restart. See `on-tv/README.md` for how it handles that.
- **Fire OS.** Amazon blocks real home screen replacement. The workarounds relaunch your app after
  Amazon's home flashes up; for options A and B `apply.sh` switches the accessibility watcher on
  (Fire OS 7 and 8 only: on Fire OS 6, confirmed on an AFTMM with Android 7.1.2, the accessibility
  watcher did not hold), and the on-TV app (option C, `couch-tv-ontv-watch.apk`) does it on Fire OS
  6, 7 and 8 once three one-off ADB grants are given (`on-tv/README.md`, "Fire TV (Fire OS)").
  Fire OS 5 (Android 5.1, the Fire TV 2nd gen AFTT) is not supported: both apps need Android 6.0 (API 23) or newer.
  Fire OS 6 is Android 7.1 (Fire TV Stick 4K 1st gen, AFTMM); both apps run on it from the
  release after 0.3, and option C's Home watch is confirmed on a real AFTMM with Android 7.1.2. ADB from a computer works. Fire OS
  Current Fire OS (6.7.1.1, 7.6.6.9, 8.1.0.3 and newer) blocks an app on the TV from using the TV's own ADB, so on an up to
  date Fire TV option C's phone remote presses keys and types with a computer left on at home ([issue #12](https://github.com/Seagey/couch-tv/issues/12));
  option B can. `scripts/check-tv.py <tv address> --adb` now reads the Fire OS version and says which case yours is (only the version is read, and it is for you to check on a real Fire TV). Fire OS 6 never connects the accessibility watcher (it runs Amazon's own accessibility
  manager), so there the Home button watch goes by usage access, the third grant. Seen on an Insignia Fire TV
  Edition, Fire OS 6.7.1.1 ([issue #50](https://github.com/Seagey/couch-tv/issues/50)). Fire OS has no Android TV Remote protocol (a Fire TV Cube 3rd gen refuses ports 6466 and 6467), so option B's bridge needs `"adb_only": true` on that TV ([CONFIG.md](CONFIG.md), The TVs) and drives it over ADB alone.
  The bridge knows Amazon's builds of YouTube (`com.amazon.firetv.youtube`), Prime Video (`com.amazon.firebat`) and HBO Max (`com.hbo.hbonow`), seen on a Fire TV Cube: it opens the one the TV has, watches what plays in it for Keep watching, and a card's app is that build, so the home matches it to its tile.
  The gear tile's TV settings (and the Settings app tile) open Fire OS's own Settings screen by name and tell
  the Home button watch for a few seconds that Amazon's home coming forward is Settings being drawn, so Settings
  stays open ([issue #75](https://github.com/Seagey/couch-tv/issues/75), [#123](https://github.com/Seagey/couch-tv/issues/123)). Pressing the remote's Home button and then going to Amazon's Settings is still a Home press: couch-tv comes back.
- **Vega OS** is Amazon's newer Linux system. It has no APKs and no ADB, but Amazon's own Developer Mode
  does allow installing your own app (free Amazon Developer account, Vega CLI on a Mac or Linux computer, a
  USB cable once). couch-tv goes on as a WebView app the bridge opens ([FIRE-VEGA.md](FIRE-VEGA.md)); Amazon's
  home cannot be replaced. Amazon says future Fire TV sticks will run it.
- **Roku** channels are BrightScript and SceneGraph, not web pages, so the home is drawn again natively
  (`roku/`) and the bridge talks to the Roku over its External Control Protocol on port 8060
  (`bridge/roku.py`). Built from Roku's documentation, tested against a test Roku and a BrightScript
  simulator, then run as a channel on two real Roku TVs (Roku OS 16.0.4, no bridge, thanks mjiles, #152, and abishek-oss, #375); the
  bridge path is still not seen on a real one. Roku OS 16 refuses a channel's own ECP (403), so with no
  bridge `roku/build.py --apps-from <roku address>` copies the app list and icons in at build time and the
  list is a snapshot. A sideloaded channel is always one at a time, and newer Roku OS limits
  that protocol unless "Control by mobile apps" allows it ([ROKU.md](ROKU.md)). Roku's home screen is not
  replaced.
- **Panasonic Viera on My Home Screen** (Firefox OS) and older Vieras do not run Android apps or let an
  app replace the home screen. The bridge talks to the TV over its network remote (SOAP on port 55000,
  `bridge/panasonic.py`), and each time the TV comes on it opens couch-tv's home page in the TV's web
  browser. The browser hand off and the standby behaviour are described in ([PANASONIC.md](PANASONIC.md)). Limits: the browser bar stays visible, Panasonic's Home button
  still opens Panasonic's home, and the TV does not say what is on screen, so couch-tv opens only just after
  power on. 2018 and newer sets pair once with a PIN. Panasonic's Google TV models are normal couch-tv TVs.
- **Hisense VIDAA** does not run Android apps or let an app replace its home screen. The bridge talks to the
  TV the way Hisense's own phone app does (MQTT over TLS on port 36669, `bridge/vidaa.py`) and opens couch-tv's
  home page in the TV's browser, or as a tile on firmware that still accepts one, each time the TV comes on.
  Newer firmware (2024 on) needs a client certificate the owner takes from their own copy of Hisense's app;
  couch-tv never ships it. Confirmed on a Hisense 55U7N (#128) and reported working on a 43A6N (#145); parts
  of the protocol are for you to check on other firmware ([VIDAA.md](VIDAA.md)). VIDAA's Home button stays VIDAA's unless the TV is rooted, and
  couch-tv never roots a TV.
- **Philips on Titan OS** does not run Android apps, has no sideloading or developer mode switch, and runs a
  web page only as a Titan app. The bridge drives it with Philips's own network remote (JointSpace, HTTPS on
  port 1926, PIN pairing, `bridge/philips.py`): power, keys, volume, inputs and opening the apps it lists. The
  pairing needs a key from Philips's own TV Remote app that the owner saves themselves; couch-tv never ships
  it. couch-tv's home could only open through a published Titan app or Titan's DevView developer app, and
  neither exists for couch-tv ([PHILIPS-TITAN.md](PHILIPS-TITAN.md), "The home"). One real TV (a 43PUS8909/12,
  read only, not paired) has answered the check: its JointSpace API, its mDNS announcement and its browser activity
  are confirmed. Titan OS is on Philips TVs sold in Europe from 2023.
- **Older Philips with Saphi** (Philips's own Linux system, roughly 2015 to 2019) does not run Android apps or
  let an app replace its home screen. Some sets answer Philips's network remote on plain port 1925 with no
  pairing, one owner's set wanted a PIN and refused it, and some have no network remote at all. The bridge
  tries 1925 first, needs no login when the TV asks for none, and falls back to the paired path when it does
  (`bridge/philips.py`, `"saphi": true`). When the TV lists a browser, couch-tv's page opens in it at power on
  (`activities/browser`); that is a page that opens itself, not a home screen. New: checked against a
  stand in only, and every protocol detail is marked to check in [PHILIPS-SAPHI.md](PHILIPS-SAPHI.md).
- **Samsung and LG** do not run Android apps or let an app replace their home screen. On a Samsung,
  couch-tv runs as a sideloaded app that the bridge opens when the TV comes on
  ([SAMSUNG.md](SAMSUNG.md)). On an LG the same is built, through LG's Developer Mode, and has run on
  thirteen real LGs so far ([LG.md](LG.md)). LG's home screen itself can only be touched on a rooted TV, and the known root
  methods are being patched. Not recommended.
- **Google developer verification (2026).** Google's FAQ says apps installed with ADB do not need
  verification, and enforcement outside Google Play covers phones and tablets. couch-tv installs
  over ADB. [FAQ](https://developer.android.com/developer-verification/guides/faq).

## Sources

- Home replacement: [FLauncher README](https://github.com/svrooij/flauncher),
  [freya.cat, Mar 2025](https://freya.cat/blog/post/2025-03-11)
- On-TV ADB: [TV Remote on F-Droid](https://f-droid.org/en/packages/com.porter.tvremote/),
  [AFTVnews, Remote ADB](https://www.aftvnews.com/?p=7897),
  [ADB on the Google TV Streamer](https://allaboutchromecast.com/using-adb-on-google-tv-streamer/),
  [adb docs](https://developer.android.com/tools/adb)
- Fire TV: [AFTVnews, launchers](https://www.aftvnews.com/?p=41438),
  [Android Authority, Vega OS](https://www.androidauthority.com/amazon-vega-os-fire-tv-stick-3602647/)
- Roku: [External Control API](https://developer.roku.com/docs/developer-program/dev-tools/external-control-api.md),
  [deep linking](https://developer.roku.com/docs/developer-program/discovery/implementing-deep-linking.md),
  [developer setup](https://developer.roku.com/docs/developer-program/getting-started/developer-setup.md)
- Samsung and LG: [Samsung developer forum](https://forum.developer.samsung.com/t/launch-application-automatically-on-boot-of-the-device/26398),
  [webOS developer mode](https://webostv.developer.lge.com/develop/getting-started/developer-mode-app),
  [webosbrew](https://www.webosbrew.org/devmode/)
- Android TV Remote protocol: [androidtv-remote](https://github.com/kud/androidtv-remote)
- Panasonic: [Expert Reviews, Fire TV and TiVo OS in the 2024 range](https://www.expertreviews.co.uk/tvs/panasonic-debuts-fire-tv-and-tivo-os-options),
  [What Hi-Fi, Panasonic's switch to Fire OS](https://www.whathifi.com/features/panasonics-switch-to-fire-os-for-its-new-tvs-might-be-controversial-but-i-think-its-a-great-move)
  (no Panasonic on Vega OS found, checked 11 Nov 2026)
- Philips: [9to5Google, Titan OS on all 2026 Philips TVs](https://9to5google.com/2026/03/23/google-tv-just-lost-a-big-tv-brand-to-web-app-based-titan-os/),
  [Expert Reviews, Titan OS](https://www.expertreviews.co.uk/technology/tvs-home-cinema/titan-os-hands-on-preview)
