<p align="center"><img src="docs/screens/banner.png" alt="couch-tv on a TV: the Night home screen with the glass clock, Keep watching and the app dock" width="100%"></p>

<p align="center">
  <b>Your own home screen and phone remote for the TV.</b><br>
  Scenes with a glass clock, your apps in your order, Keep watching across apps,
  and a phone remote that finds a show and starts it. No ads on the home screen. Open source.
</p>

<p align="center">
  <a href="https://github.com/Seagey/couch-tv/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Seagey/couch-tv?style=flat-square&label=release&color=5b5bd6"></a>
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-3a3a40?style=flat-square"></a>
  <a href="#will-it-work-on-my-tv"><img alt="Google TV, Android TV, Fire TV, Samsung, LG, Roku, Apple TV and more" src="https://img.shields.io/badge/TVs-Google%20TV%20%C2%B7%20Android%20TV%20%C2%B7%20Fire%20TV%20%C2%B7%20Samsung%20%C2%B7%20LG%20%C2%B7%20Roku%20%C2%B7%20more-3a3a40?style=flat-square"></a>
</p>

<p align="center"><b>
  <a href="#get-started">Set it up</a>
  &nbsp;·&nbsp; <a href="#will-it-work-on-my-tv">Which TVs</a>
  &nbsp;·&nbsp; <a href="docs/README.md">Docs</a>
  &nbsp;·&nbsp; <a href="docs/UPDATES.md">What's new</a>
</b></p>

## Get started

First time? [docs/START-HERE.md](docs/START-HERE.md) walks you through it, one step at a time.

1. **With the TV remote, the easiest way.** On Google TV and Android TV you need no computer: the
   steps for your TV are at [couchtv.joshuaseage.com/get](https://couchtv.joshuaseage.com/get/),
   with the free Setup app for the TVs that need a Mac or Windows computer once (Fire TV, or the Home
   button on Google TV from a computer). It also checks whether your TV will work.
2. **With your AI agent.** Open this folder in Claude Code (it needs a paid Claude plan; any coding AI
   agent works) and say "set this up on my TV". It reads [AGENTS.md](AGENTS.md), finds your TV, asks
   which option you want and a few questions (who watches, the look, your apps), reads the plan back,
   and changes nothing on the TV until you say yes.
3. **By hand:** [docs/SETUP.md](docs/SETUP.md) has every step, from developer mode to the TV home,
   and how to [undo it](docs/SETUP.md#undo-put-the-google-home-screen-back).

**Pick the way for your TV before you start.** Not every way does the whole job on every TV:

| Way | What you need | Google TV | Android TV | Fire TV | Samsung or LG |
|---|---|---|---|---|---|
| **AI agent** ([AGENTS.md](AGENTS.md)) | A computer on the TV's Wi-Fi with Claude Code (a paid Claude plan) or another coding agent | Yes, Home button included | Yes | Yes, Home button included (Amazon's home flashes up first). The full phone remote keeps a computer on at home | Yes, as an app that a computer at home that stays on opens. Their own Home button still opens their own menu |
| **From your phone** ([website](https://couchtv.joshuaseage.com/get/)) | The TV remote and a phone on the same Wi-Fi. No computer | Yes. From 0.13.9, Let the phone press keys, then one press of Make Home open Couch TV, gives it the Home button with no computer (Couch TV Setup on a computer does it too) | Yes. On Android TV 10 and newer the app asks Android to make it the home | Only part: Home needs three one off grants from a computer, and on current Fire OS the phone remote presses keys and types with a computer left on at home | No |
| **Setup app** ([website](https://couchtv.joshuaseage.com/help/tv-google-computer/)) | A Mac or Windows computer on the same Wi-Fi, once | Yes, Home button included | Yes, Android TV 7.1 and newer | Yes on Fire OS 6, 7 and 8 (Amazon's home flashes up first) | No |
| **By hand** ([docs/SETUP.md](docs/SETUP.md)) | A Mac or Linux computer with Python 3.11 or newer | Yes | Yes | [on-tv/README.md, Fire TV](on-tv/README.md#fire-tv-fire-os) | [docs/SAMSUNG.md](docs/SAMSUNG.md), [docs/LG.md](docs/LG.md), with a computer at home that stays on |

Other TVs: [Will it work on my TV?](#will-it-work-on-my-tv)

> [!NOTE]
> Set couch-tv up with 0.10 or older on a Google TV? 0.11 and newer leave the Google home and setup
> apps switched on. Read [If your TV loops after a restart](docs/TROUBLESHOOTING.md#if-your-tv-loops-after-a-restart)
> before you next restart your TV.

<a name="setup"></a><a name="setting-it-up-with-an-ai-agent"></a><a name="what-you-need"></a><a name="step-1-developer-mode-on-the-tv-every-option"></a><a name="step-2-get-the-code-and-set-up-python-every-option"></a><a name="step-3-pair-the-tv-with-the-bridge-option-b"></a><a name="step-4-build-the-phone-remote-option-b"></a><a name="step-5-run-the-bridge-option-b"></a><a name="step-6-put-the-tv-home-on-the-tv-options-a-and-b-it-becomes-the-home-the-google-home-stays-on"></a><a name="building-the-app-instead-of-downloading-it"></a><a name="undo-put-the-google-home-screen-back"></a><a name="if-your-tv-loops-after-a-restart"></a><a name="troubleshooting"></a><a name="tcl-home-goes-back-to-google-tv-after-every-restart"></a><a name="if-disney-or-another-app-signs-you-out-after-the-tv-turns-off"></a><a name="seeing-every-app"></a>

## Updates

The newest release is **0.13.45**, on [the Releases page](https://github.com/Seagey/couch-tv/releases): your home comes up right after a restart ([details](docs/UPDATES.md#24-december-2026-release-01345-your-home-comes-up-right-after-a-restart)). 0.13.44 brought: no green flash on Back and Home ([details](docs/UPDATES.md#24-december-2026-release-01344-no-green-flash-on-back-and-home)). 0.13.43 brought: a smoother home on slower TVs ([details](docs/UPDATES.md#23-december-2026-release-01343-a-smoother-home-on-slower-tvs)). 0.13.42 brought: the Settings button is up to you ([details](docs/UPDATES.md#23-december-2026-release-01342-the-settings-button-is-up-to-you)). 0.13.41 brought: safer waking after a long standby ([details](docs/UPDATES.md#23-december-2026-release-01341-safer-waking-after-a-long-standby)). 0.13.40 brought: samsung app logos and clearer messages ([details](docs/UPDATES.md#21-december-2026-release-01340-samsung-app-logos-and-clearer-messages)). 0.13.39 brought: every Home Assistant device, held volume on Sony, a steadier wake up and many fixes from the community ([details](docs/UPDATES.md#21-december-2026-release-01339-every-home-assistant-device-held-volume-on-sony-a-steadier-wake-up-and-many-fixes-from-the-community)). 0.13.38 brought: a simpler Couch TV Studio editor: one Clock, free sizing and layers, and a dock you can make taller ([details](docs/UPDATES.md#9-december-2026-release-01338-a-simpler-couch-tv-studio-editor-one-clock-free-sizing-and-layers-and-a-dock-you-can-make-taller)). 0.13.37 brought: put the Settings button where you want it, Couch TV as a Home Assistant app, and Quit app on the on-TV app ([details](docs/UPDATES.md#9-december-2026-release-01337-put-the-settings-button-where-you-want-it-couch-tv-as-a-home-assistant-app-and-quit-app-on-the-on-tv-app)). 0.13.36 brought: the Home button on a NetTV box, a steadier switch on, and a compatibility report in Setup ([details](docs/UPDATES.md#8-december-2026-release-01336-the-home-button-on-a-nettv-box-a-steadier-switch-on-and-a-compatibility-report-in-setup)). 0.13.35 brought: couch TV Setup gets its downloads even when GitHub is busy or a VPN is in the way, and the Mac app is notarised by Apple ([details](docs/UPDATES.md#7-december-2026-release-01335-couch-tv-setup-gets-its-downloads-even-when-github-is-busy-or-a-vpn-is-in-the-way-and-the-mac-app-is-notarised-by-apple)). 0.13.34 brought: link your Samsung, LG, Roku and other TVs to your account from the TV itself ([details](docs/UPDATES.md#7-december-2026-release-01334-link-your-samsung-lg-roku-and-other-tvs-to-your-account-from-the-tv-itself)). 0.13.33 brought: the town hint points to your phone, and safer links at home ([details](docs/UPDATES.md#6-december-2026-release-01333-the-town-hint-points-to-your-phone-and-safer-links-at-home)). 0.13.32 brought: rain and snow all the time, and a QR code for Couch TV Setup on the TV ([details](docs/UPDATES.md#5-december-2026-release-01332-rain-and-snow-all-the-time-and-a-qr-code-for-couch-tv-setup)). 0.13.31 brought: a computer that really opens Couch TV every time ([details](docs/UPDATES.md#4-december-2026-release-01331-a-computer-that-really-opens-couch-tv-every-time)). 0.13.30 brought: Setup keeps going if the TV restarts itself, with clearer words when the TV goes away ([details](docs/UPDATES.md#4-december-2026-release-01330-setup-keeps-going-if-the-tv-restarts-itself)). 0.13.29 brought: fixes from a real Google TV test: a TV in standby is woken before the switch on test, and Google TV's own words for Power-on behaviour ([details](docs/UPDATES.md#4-december-2026-release-01329-fixes-from-a-real-tv-test)). 0.13.28 brought: Fix it for me on the TV, Power on behaviour in one press, and a computer left on that opens Couch TV every time ([details](docs/UPDATES.md#4-december-2026-release-01328-fix-it-for-me-and-power-on-behaviour-in-one-press)). 0.13.27 brought: 0.13.26 with its Setup downloads fixed ([details](docs/UPDATES.md#4-december-2026-release-01327-the-couch-tv-setup-downloads-for-01326)). 0.13.26 brought: Couch TV opens every time you switch an Android TV or Google TV on ([details](docs/UPDATES.md#4-december-2026-release-01326-opens-every-time-you-switch-the-tv-on)). 0.13.25 brought: an Android 7.0 fix, clearer reasons when a code fails, people from the phone page and world clocks that show every city ([details](docs/UPDATES.md#4-december-2026-release-01325-an-android-70-fix-and-clearer-widgets)). 0.13.24 brought: small home screen fixes ([details](docs/UPDATES.md#4-december-2026-release-01324-small-home-screen-fixes)). 0.13.23 brought: Send goes straight to your TV, a simpler Setup with Connect everything, and update from your account ([details](docs/UPDATES.md#3-december-2026-release-01323-send-straight-to-your-tv-a-simpler-setup-update-from-your-account)). 0.13.22 brought: the Helper turns itself on and website links open Setup on the right step ([details](docs/UPDATES.md#3-december-2026-release-01322-pre-release-the-helper-turns-itself-on-website-links-open-setup-on-the-right-step)). 0.13.21 brought: a simpler Couch TV Setup, one click Connect and send straight to the TV ([details](docs/UPDATES.md#3-december-2026-release-01321-pre-release-a-simpler-couch-tv-setup-one-click-connect-send-straight-to-the-tv)). 0.13.20 brought: Couch TV Setup opens straight at Smart home with `couchtv://smart`, the TV's own music card has a full screen music view, and a tap never presses a reset, erase or uninstall button ([details](docs/UPDATES.md#2-december-2026-release-01320-add-your-smart-home-without-setting-up-a-tv-again-a-music-screen-and-safer-taps)). 0.13.19 brought: each widget can be Snug, Normal or Airy inside, the 45 widgets that said set up on the TV now say the computer route, and the Classic badge and Loop look have sharp logos ([details](docs/UPDATES.md#29-november-2026-release-01319-space-inside-widgets-a-clearer-computer-route-sharper-logos)). 0.13.18 brought back the Couch TV Setup downloads for Mac and Windows that 0.13.17 went out without ([details](docs/UPDATES.md#28-november-2026-release-01318-the-windows-download-of-couch-tv-setup-is-back)). 0.13.17 brought: your account's home arrives on the TV with a design you send, Couch TV Setup has a Smart home step, there is a pool widget, two Fast TV looks and every widget can be any size ([details](docs/UPDATES.md#28-november-2026-release-01317-your-accounts-home-on-the-tv-a-smart-home-step-a-pool-widget-fast-tv-looks-and-every-widget-at-any-size)). 0.13.16 brought: Couch TV Setup links your TV to your account with no codes to type, a design you send arrives finished on a TV you trust, sharper app icons, slimmer TV settings and clearer help for the Mac download ([details](docs/UPDATES.md#27-november-2026-release-01316-linking-inside-couch-tv-setup-with-no-codes-finished-sends-sharp-icons-and-slimmer-tv-settings)). 0.13.15 brought: a redesigned Couch TV Setup that links your TV to your account after asking whose it is, an optional Tidy up your TV step, and a Make it yours card on a new TV ([details](docs/UPDATES.md#25-november-2026-release-01315-a-redesigned-couch-tv-setup-that-links-your-tv-to-your-account-tidy-up-your-tv-and-make-it-yours)). 0.13.14 brought: Couch TV Setup can stay on your computer as Couch TV Helper for extras like turning the TV on from your phone, and Couch TV Studio can show the apps on your TV ([details](docs/UPDATES.md#24-november-2026-release-01314-couch-tv-helper-apps-on-your-tv-in-studio-and-a-fix-for-home-settings)). 0.13.13 brought: your names, photos, town and guest Wi-Fi can come from your Couch TV account, Couch TV Setup finds the TV on your Wi-Fi and links it to your account so a design you send goes on with one click, and widgets get Glass and Liquid glass text ([details](docs/UPDATES.md#24-november-2026-release-01313-your-home-from-your-couch-tv-account-setup-finds-the-tv-for-you-and-glass-text)). 0.13.12 made getting a design by code tell Couch TV Studio the TV has Couch TV, and the Now playing card follow Spotify at once and send nothing to Spotify ([details](docs/UPDATES.md#24-november-2026-release-01312-the-tv-tells-couch-tv-studio-it-has-couch-tv-and-a-steadier-now-playing-card)). 0.13.11 made one Add apps sheet fill a folder, the Dock, an app grid or Games with every app on the TV, widgets in Jost or Cormorant Garamond draw in those fonts, and the on-TV app moved to its own signing key ([details](docs/UPDATES.md#24-november-2026-release-01311-add-many-apps-at-once-jost-and-cormorant-on-the-tv-and-the-on-tv-apps-own-signing-key)). 0.13.10 made the on-TV app set up in two steps, a new TV opens on a one question welcome, and widgets that need your town, calendar or photos are set up on your phone ([details](docs/UPDATES.md#23-november-2026-release-01310-a-simpler-start-on-a-new-tv-and-widgets-set-up-on-your-phone)). 0.13.9 made the on-TV app update itself with one button, Home settings can be changed from your phone or a computer, a phone pairs in one scan, a couch-tv Studio design can be sent from the phone instead of typed with the remote, each widget has its own settings, and settings and setup use plain words ([details](docs/UPDATES.md#20-november-2026-release-0139-one-button-updates-home-settings-on-your-phone-settings-for-each-widget-and-plain-words)). 0.13.8 made Home settings pages such as Update couch-tv open at the top, with Up reaching the lines above the first button ([details](docs/UPDATES.md#20-november-2026-release-0138-home-settings-pages-open-at-the-top)). 0.13.7 made sure Hold OK never opens the app on a TCL either, the arrow that points at the Settings gear reaches it, and on a Samsung Home settings, About shows the version and how to update, while a Frame opens couch-tv more reliably after Art Mode ([details](docs/UPDATES.md#20-november-2026-release-0137-hold-ok-on-a-tcl-the-gear-by-arrow-and-samsung-updates)). 0.13.6 brought update news on the TV (Home settings, About, Update couch-tv, now on the on-TV app too), a Settings gear that never covers a widget, and a Hold OK that never opens the app ([details](docs/UPDATES.md#19-november-2026-release-0136-the-tv-tells-you-about-updates-and-the-settings-gear-stays-clear)). 0.13.5 brought fixes from a real beginner on a TCL (Use as home screen asks properly and Cancel means no, the TV says plainly when Google keeps the Home button, and design codes are easy to type with the remote) ([details](docs/UPDATES.md#19-november-2026-release-0135-fixes-from-a-real-beginner-on-a-tcl)). 0.13.4 brought Samsung, with couch-tv Studio, a setup you run yourself with no AI agent (`couch-tv-samsung-setup.zip`), and a Frame that opens couch-tv after Art Mode and goes to Art Mode when the phone says off; plus couch-tv Studio designs in the Apple TV app ([details](docs/UPDATES.md#19-november-2026-release-0134-samsung-with-couch-tv-studio-and-a-setup-that-needs-no-ai-agent)). 0.13.3 made it easier for beginners (a Settings button on every design, a phone only install that no longer asks for the accessibility permission Play Protect flags, plain words on the TV and in the Setup app), greeted guests by name with no computer, and brought your home into couch-tv Studio. 0.13.2 brought Ask AI, your own AI agent, smart home set up on the TV and designs on Roku. New in 0.13:

- **14 November:** custom cards with a web link open in the TV's browser on Android TV, LG and Samsung, thanks ekagra-codes ([#207](docs/UPDATES.md#14-november-2026-custom-cards-with-a-web-link-open-on-android-tv-lg-and-samsung-since-013))
- **14 November:** choose where the home starts: profiles (as before), Keep watching or apps, thanks nidhalmouldi and ekagra-codes ([#211](docs/UPDATES.md#14-november-2026-choose-where-the-home-starts-profiles-keep-watching-or-apps-since-013))

- **15 November:** the clock follows the TV's 12 or 24 hour setting, and Keep watching stays in view while you remove a show, thanks devmaliakbar and Hiren-Patel1 ([#221, #218](docs/UPDATES.md#15-november-2026-the-clock-follows-the-tvs-12-or-24-hour-setting-and-keep-watching-stays-in-view-while-you-remove-a-show-since-013))
- **14 November:** Restart home in Home settings, About, thanks janooh37-hue ([#217](docs/UPDATES.md#14-november-2026-restart-home-in-home-settings-about-since-013))
- **14 November:** two more real LGs (a NANO80TNA app only, a 28TQ515S with the bridge in Docker on a Synology), and `--apps tv` pairs by itself, thanks Anshul7171 and adri07 ([#219](docs/UPDATES.md#14-november-2026-two-more-real-lgs-and---apps-tv-pairs-by-itself-since-013), #220)
- **14 November:** on a VIZIO, couch-tv's home in the TV's own webview, tried on one set, thanks lukionsp ([#206](docs/UPDATES.md#14-november-2026-vizio-couch-tvs-home-in-the-tvs-own-webview-tried-on-one-set-since-013))
- **14 November:** input tiles for each TV, and a picture on an input tile, thanks BireshwarChakravarty ([#205](docs/UPDATES.md#14-november-2026-input-tiles-for-each-tv-and-a-picture-on-an-input-tile-since-013))
- **14 November:** an LG goes back to couch-tv in about half a second, and input tiles switch straight to HDMI, thanks BireshwarChakravarty ([#204](docs/UPDATES.md#14-november-2026-lg-goes-back-to-couch-tv-in-about-half-a-second-and-input-tiles-switch-straight-to-hdmi-since-013))
- **14 November:** remove a card from Keep watching on the phone remote, and it returns when you play the show again, thanks poinch ([#176](docs/UPDATES.md#14-november-2026-remove-a-card-from-keep-watching-on-the-phone-remote-since-013))
- **14 November:** your own cards on the home from a small JSON file, display only, thanks geissmannz on Instagram for the idea ([custom cards](docs/UPDATES.md#14-november-2026-your-own-cards-on-the-home-without-changing-couch-tv-since-013))
- **14 November:** the bridge's messages in Polish, and the assistant answers in the home's language, thanks Azumi0 ([#196](docs/UPDATES.md#14-november-2026-polish-bridge-messages-and-the-assistant-answers-in-polish-since-013))
- **14 November:** a TV settings quick button, and Settings opens on its own screen, thanks syedhabibtirmizi ([#190](docs/UPDATES.md#14-november-2026-a-tv-settings-quick-button-and-settings-opens-on-its-own-screen-since-013))
- **14 November:** the TV home installs over paired Wireless debugging, tested on an Epson LS300, thanks mazzanfar ([#194](docs/UPDATES.md#14-november-2026-tv-home-over-paired-wireless-debugging-tested-on-an-epson-ls300-since-013))
- **14 November:** the Look button and Home settings changes show at once on the TV home, thanks clembgrn and syedhabibtirmizi ([#185](docs/UPDATES.md#14-november-2026-the-look-button-and-home-settings-changes-show-at-once-on-the-tv-home-since-013))
- **14 November:** the phone remote is complete in Brazilian Portuguese, thanks scursel ([#195](docs/UPDATES.md#14-november-2026-the-phone-remote-is-complete-in-brazilian-portuguese-since-013))
- **14 November:** Czech is complete on the TV home and the phone remote speaks Czech, thanks slezaCZ ([#180](docs/UPDATES.md#14-november-2026-czech-is-complete-and-the-phone-remote-speaks-czech-too-since-013))
- **14 November:** `home.hi_res: "always"` loads the sharper 4K scenes on a 4K TV that draws its interface at 1080, thanks Hiren-Patel1 ([#191](docs/UPDATES.md#14-november-2026-sharper-scenes-on-a-4k-tv-that-draws-its-interface-at-1080-since-013))
- **14 November:** an app banner that is not 16:9 keeps its proportions instead of being squeezed, thanks niravsaxena30 ([#181](docs/UPDATES.md#14-november-2026-an-app-banner-that-is-not-169-is-no-longer-squeezed-since-013))
- **13 November:** the TV home speaks Czech, thanks slezaCZ ([#178](docs/UPDATES.md#13-november-2026-czech-on-the-tv-home-since-013))
- **13 November:** Bell Streamer's Fibe TV home is replaced by couch-tv, thanks Sparkybabcia ([#168](docs/UPDATES.md#13-november-2026-bell-streamer-with-fibe-tv-as-its-home-since-013))
- **13 November:** Privacy clean: `PRIVACY=1` switches off known tracking, ad and ACR apps, reversibly ([docs/PRIVACY.md](docs/PRIVACY.md), [details](docs/UPDATES.md#13-november-2026-privacy-clean-opt-in-on-main))
- **13 November:** the home comes back to the tile you left after Settings, thanks IshMehta ([#166](docs/UPDATES.md#13-november-2026-the-home-comes-back-to-the-tile-you-left-since-013))
- **13 November:** on Fire OS 7 Couch TV comes back without the 5 second wait, thanks atul016 ([#162](docs/UPDATES.md#13-november-2026-fire-os-7-brings-couch-tv-back-without-the-5-second-wait-since-013))
- **13 November:** the Next song button skips the track again on a Mi Box, thanks NathanGlasby ([#158](docs/UPDATES.md#13-november-2026-the-next-song-button-skips-the-track-again-since-013))
- **14 November:** Brazilian Portuguese on the TV home and the phone remote, thanks scursel ([#193](docs/UPDATES.md#14-november-2026-brazilian-portuguese-on-the-tv-home-and-the-phone-remote-since-013))
- **14 November:** Polish on the TV home and the phone remote, thanks Azumi0 ([#184](docs/UPDATES.md#14-november-2026-polish-on-the-tv-home-and-the-phone-remote-since-013))
- **13 November:** the TV home speaks Hebrew, right to left, thanks YuvalHir ([#153](docs/UPDATES.md#13-november-2026-hebrew-and-right-to-left-layout-on-the-tv-home-since-013))

Every change, with credits: [docs/UPDATES.md](docs/UPDATES.md).

## Three ways to run it

- **A. TV home only.** The new home screen, and you use your normal TV remote. No computer has to
  stay on. Set up with [docs/SETUP.md](docs/SETUP.md), steps 1, 2 and 6.
- **B. Computer bridge.** The home, the phone remote, "put on Bluey", turning the TV on from the
  phone, Keep watching across apps and the optional assistant. A Mac, a Linux box or a Raspberry Pi
  at home stays on and runs the bridge. Set up with [docs/SETUP.md](docs/SETUP.md), steps 1 to 6.
- **C. Lives on the TV.** The home and the phone remote with no computer: the bridge runs inside an
  app on the TV. Set up with [on-tv/README.md](on-tv/README.md).

## Will it work on my TV?

A is the TV home only, B adds the computer bridge, C lives on the TV ([the three ways](#three-ways-to-run-it)).

| Your TV | A | B | C | When you switch the TV on |
|---|---|---|---|---|
| [Google TV](docs/PLATFORMS.md#google-tv-and-android-tv) | Yes | Yes | Partial | Couch TV opens when you switch the TV on. After a full restart Google TV may show first; Couch TV Setup on a computer that stays on opens Couch TV every time |
| [Google TV box](docs/PLATFORMS.md#google-tv-and-android-tv) | Yes | Yes | Partial | Same as Google TV: Couch TV opens when you switch it on, and a computer with Couch TV Setup left on opens it every time |
| [Older Android TV](docs/PLATFORMS.md#google-tv-and-android-tv) | Yes | Yes | Yes | Couch TV opens when you switch the TV on. A computer with Couch TV Setup left on opens it every time |
| [Android 6 TV](docs/PLATFORMS.md#all-tvs-in-one-table) | Works with 0.13 or later | Not reported | Works with 0.13 or later | Couch TV opens when you switch the TV on (it is the home). Couch TV Setup needs Android 7.1 or newer |
| [XGIMI projector](docs/PLATFORMS.md#all-tvs-in-one-table) | Yes | Not reported | Yes | Couch TV opens when you switch it on. A computer with Couch TV Setup left on opens it every time |
| [Nvidia Shield](docs/PLATFORMS.md#google-tv-and-android-tv) | Yes | Yes | Yes | Couch TV opens when you switch it on. A computer with Couch TV Setup left on opens it every time |
| [Fire TV on Fire OS](docs/PLATFORMS.md#fire-tv-on-fire-os) | Partial | Partial | Partial | Amazon's home shows first, then Couch TV takes over. A computer with Couch TV Setup left on opens Couch TV every time |
| [Fire TV on Vega OS](docs/PLATFORMS.md#fire-tv-on-vega-os) | App only | With a computer at home | No | A computer at home that stays on opens it every time |
| [Samsung](docs/PLATFORMS.md#samsung) | App only | As an app | No | A computer at home that stays on opens it every time |
| [LG](docs/PLATFORMS.md#lg) | App only | As an app | No | A computer at home that stays on opens it every time |
| [Roku](docs/PLATFORMS.md#roku) | App only | As a channel | No | A computer at home that stays on opens it every time |
| [Hisense VIDAA](docs/PLATFORMS.md#hisense-vidaa) | App only | With a computer at home | No | A computer at home that stays on opens it every time |
| [Philips with Titan OS](docs/PLATFORMS.md#philips-with-titan-os) | Needs a Titan app, from Titan's store or a Titan developer account | Remote only, with a computer at home | No | The phone remote works now. The home opens at switch on once there is a Titan app, from a computer at home that stays on |
| [Older Philips with Saphi](docs/PLATFORMS.md#older-philips-with-saphi) | No | With a computer at home | No | A computer at home that stays on opens it in the TV's browser every time |
| [VIZIO](docs/PLATFORMS.md#vizio) | No | The phone remote, with a computer left on at home (the home opened in the TV's web view by hand on one set) | No | A computer at home that stays on runs the phone remote; the home opens in the TV's web view when you run the script |
| [Panasonic Viera](docs/PLATFORMS.md#panasonic-viera) | No | With a computer at home | No | A computer at home that stays on opens it every time |
| [Apple TV](docs/PLATFORMS.md#apple-tv) | No | With a Mac left on at home (free signing runs out every 7 days) | No | A Mac at home that stays on opens it every time |
| [TiVo OS](docs/PLATFORMS.md#tivo-os) | No | With a computer at home | No | A computer at home that stays on opens it every time |

**With a computer at home** means a computer at home that stays on, and the maker's own Home button still opens the maker's own home.

**It depends on the model, not the brand.** Open **Settings, System, About** (or **Device Preferences, About**) on the TV: "Android TV OS" means yes ([brand by brand](docs/TV-BRANDS.md)).

**Want everything on a TV that is not Google TV or Android TV?** Plug in a Google TV box (for example the Google TV Streamer) and set couch-tv up on that, and you get everything, on any TV with an HDMI port.

**Test your own TV** (changes nothing on it, and installs nothing outside this folder):

```sh
git clone https://github.com/Seagey/couch-tv.git && cd couch-tv
python3 --version                                  # needs 3.11 or newer
python3 -m venv .venv && .venv/bin/pip install -r bridge/requirements.txt
.venv/bin/python scripts/find-tvs.py               # lists the TVs on your Wi-Fi
.venv/bin/python scripts/check-tv.py <tv address>  # says which options that TV can run
```

It knocks on the ports each kind of TV answers on, so it can tell a Samsung from a Google TV without touching anything. More, including the check by hand and `--adb`: [docs/PLATFORMS.md](docs/PLATFORMS.md#test-your-own-tv).

## Home backgrounds

Five scenes take turns every 20 seconds, each with a big glass clock that sits just behind the
scenery: the peaks, the volcano and the misty hills overlap the digits, and on the lake the clock
floats with its reflection under the water. Or pick the Classic look, your own photos, or
[a scene you design yourself](docs/MAKE-A-SCENE.md).

## The easy way: Couch TV Setup

A free app for Mac and Windows that puts couch-tv's home screen on a **Google TV, Android TV or
Fire TV** with no command line and no AI agent. It opens a page in your browser and walks you
through it: Developer options with the TV remote, a 6 digit code (Google TV with Wireless debugging, Android 11 or newer)
or one Allow press (Android TV, and Android 11 Google TVs with no Wireless debugging), then it installs couch-tv from this
repo's Releases, checks it, sets it up the way `apply.sh` does (option A), and can add the phone
remote. It shows the plan and waits for your yes before it changes anything, and it can undo all of
it. Download it from [the Releases page](https://github.com/Seagey/couch-tv/releases) (the Mac zip
and the Windows zip); how to open it the first time: [setup-app/README.md](setup-app/README.md).

If the TV never shows "Allow USB debugging?", the app walks you through the fixes one at a time,
and if the TV still says no, it shows how to put couch-tv on with just your phone instead.

**Other TVs, not through this app** (each has its own way, most with a computer at home that stays on):

| TV system | How |
|---|---|
| **Samsung (Tizen)** | `couch-tv-samsung-setup.zip` from [the Releases page](https://github.com/Seagey/couch-tv/releases): double-click its installer on a Mac or Windows computer, no AI agent needed ([docs/SAMSUNG.md](docs/SAMSUNG.md#the-quick-way-no-ai-agent-no-paid-plan)) |
| **LG (webOS)** | [docs/LG.md](docs/LG.md) |
| **Roku OS** (Roku TVs and sticks) | [docs/ROKU.md](docs/ROKU.md) |
| **VIDAA** (Hisense's own system) | [docs/VIDAA.md](docs/VIDAA.md) |
| **Apple TV (tvOS)** | [docs/APPLE-TV.md](docs/APPLE-TV.md) |
| **Fire TV on Vega OS** (Fire TV Stick 4K Select, Fire TV Stick HD 2026, Fire TV Stick 4K 3rd gen) | [docs/FIRE-VEGA.md](docs/FIRE-VEGA.md) |
| **Panasonic with My Home Screen** | [docs/PANASONIC.md](docs/PANASONIC.md) (Panasonic's Fire TV and Google TV models work with this app) |
| **TiVo OS** on any brand | [docs/TIVO.md](docs/TIVO.md) |
| **Philips with Titan OS or Saphi** | [docs/PHILIPS-TITAN.md](docs/PHILIPS-TITAN.md), [docs/PHILIPS-SAPHI.md](docs/PHILIPS-SAPHI.md) (Philips Google TV and Android TV models work with this app) |

A Google TV box (for example the Google TV Streamer) plugged into any of these gets everything.
Android 6 and 7.0 TVs (for example the Xiaomi Mi TV 4A with PatchWall) are set up from a computer
with the steps below; the app says so before it changes anything.

The Fire TV setup builds on couch-tv-setup by killy10o10.

### Community tools

Made by people outside this repo, not checked by us after the version named:
- [couch-tv-setup](https://github.com/killy10o10/couch-tv-setup) by killy10o10: a setup app for
  couch-tv's "lives on the TV" app on Fire TV sticks, with an optional switch off for Amazon's
  advert and tracking apps (we reviewed v0.1.2: [setup-app/REVIEW-killy10o10.md](setup-app/REVIEW-killy10o10.md)).

## Setting it up with an AI agent

<p align="center">
  <img src="docs/screens/home-night.jpg" alt="Night" width="32%">
  <img src="docs/screens/home-golden.jpg" alt="Golden hour" width="32%">
  <img src="docs/screens/home-water.jpg" alt="Waterline" width="32%">
  <img src="docs/screens/home-fog.jpg" alt="Fog" width="32%">
  <img src="docs/screens/home-dawn.jpg" alt="Dawn" width="32%">
  <img src="docs/screens/home-classic.jpg" alt="Classic" width="32%">
</p>

<p align="center"><sub>Night, Golden hour, Waterline, Fog, Dawn and Classic. Shown with sample shows and sample people.</sub></p>

## The phone remote

Your phone becomes the remote: arrows, volume, typing and the power button. Ask for a show by name
("put on Bluey") and couch-tv finds where it streams and starts it in the right app, past "Who's
watching?" on Android TV. There is an optional assistant for "put on something funny": Claude with the
bridge, or Claude and other AI services in on-TV mode. Needs [option B or C](#three-ways-to-run-it).

<p align="center"><img src="docs/screens/phone-remote.png" alt="The phone remote: the Remote tab with The Bear playing, and the Watch tab with Keep watching and the apps" width="72%"></p>

<p align="center"><sub><a href="docs/REMOTE.md">The phone remote</a> · <a href="docs/REMOTES.md">TV remotes and keys</a> · <a href="docs/ASK-PROVIDERS.md">Ask with any AI service</a></sub></p>

## Kids mode

A kids profile's home is one shelf of shows you chose, as big posters that open straight into each
show, plus only the apps you allow. No other apps, no settings, no grown ups' Keep watching. Leaving
it needs the parent PIN. Optional, and off unless you set it up.

<p align="center">
  <img src="docs/screens/kids-home.jpg" alt="Kids mode on the TV" width="49%">
  <img src="docs/screens/kids-pin.jpg" alt="The parent PIN" width="49%">
</p>

<p align="center"><sub><a href="docs/TV-HOME.md#kids-mode">How Kids mode works and what it covers</a> · <a href="docs/CONFIG.md#kids-mode">Every setting</a></sub></p>

## Settings on the TV

No computer and no `config.json` needed for the everyday settings. Pick the gear in the dock, or
press the remote's own Settings button, and change the language, the weather, the look and scenes,
your apps and their order and the quick buttons, with any remote. Your town and
[who is watching](docs/TV-HOME.md#people) are set on your phone, with no account.

<p align="center"><img src="docs/screens/home-settings.jpg" alt="Home settings on the TV" width="80%"></p>

<p align="center"><sub><a href="docs/TV-HOME.md#home-settings">Every Home setting in full</a></sub></p>

## And a lot more

- **[Keep watching](docs/TV-HOME.md#scenes-and-looks)**: up to 10 shows you were part way through, newest first, per person with options B and C.
- **[Now playing](docs/TV-HOME.md#now-playing)**: the song, the artist and its cover while music plays, with play, pause and skip.
- **[Glass and video](docs/TV-HOME.md#glass-and-video)**: clear glass panels and icons, a liquid glass clock, or a looping video behind it all.
- **[Quick buttons](docs/TV-HOME.md#quick-buttons)**: sleep timer, picture mode, inputs by name, screensaver and more, one press from the home.
- **[Smart home](docs/TV-HOME.md#smart-home)**: air conditioning, scenes and a doorbell card from Home Assistant. Off unless you add it.
- **[Eighteen languages](docs/TV-HOME.md#languages)**: English, Spanish, Mexican Spanish, Italian, German, French, Turkish, Serbian, Polish, Dutch, Hebrew, Czech, Brazilian Portuguese, Arabic, Romanian, Bulgarian, Simplified Chinese and Korean.
- **[Your own photos](docs/TV-HOME.md#your-own-photos)**: from a USB drive, the TV or the web, taking turns with the scenes. On TVs whose photo picker is broken (`com.android.tv.frameworkpackagestubs` placeholder only), an opt-in ADB helper is available in `tv-home/tools/import-photos.py`.
- **[Two TVs, one show](docs/SYNC.md)**: start the same show on two TVs at once, so two rooms do not echo.
- **[Move to another TV](docs/MOVE.md)**: carry on in another room. One tap on the phone pauses the show here and starts it there, as the same person. New, Android and Google TV with the bridge.
- **[Updates on the TV](docs/TV-HOME.md#updates)**: off until you say yes. Then the TV tells you about a new version and hands it to Android to install.

## couch-tv Studio (optional)

[couch-tv Studio](https://couchtv.joshuaseage.com) is a website for designing your TV
home: place the clock, the dock and widgets where you like, then send the design to your TV with a
short code. It also has a gallery of designs other people made.

- **couch-tv stays free and open source** (MIT). Studio is an optional hosted service, run
  separately, and its source is not open. You never need it to use couch-tv.
- **Off until you turn it on.** Installing or updating couch-tv never switches it on. Until someone
  at the TV turns it on (Home settings, Designs; couch-tv Studio before 0.13.9) or types a code there, the TV asks Studio
  for nothing. Turning **Your design** off (before 0.13.9, Back to my classic home) switches it off again in one step.
- **What the TV sends to Studio:** the code you typed, with no cookies and no referrer. From
  0.13.12 the Android apps add two numbers with it: the Couch TV version and the TV's total memory in
  MB, so Studio's "Will it play on your TV?" can answer for a TV you added in My TVs. From 0.13.13 they also
  say what kind of TV it is: the platform (Google TV, Android TV or Fire OS), the Android version number,
  the memory, the screen size and the model name (such as "Smart TV Pro"). No serial number, no ids, no
  address, no location. While a
  design is on, the TV also fetches the fonts the design names from Studio, and the design's
  background video, if it has one, by the video's id and a size (720p or 1080p, short clip or long
  loop), with no cookies and no referrer; once it has played, the TV keeps its own copy and does
  not ask again. While a news,
  scores, markets or commute widget is on, it asks Studio once a day whether that source is paused.
  **Open this home in couch-tv Studio** (called Share this home on 0.13.0 to 0.13.2) sends the
  layout of the home you have now, without names, photos, places, keys or calendar links.
- **Bring the home you have now into Studio.** On the TV: Home settings, Designs, **Open this
  home in couch-tv Studio**. The TV shows a QR code and a 10 letter code; scan it, or type the code
  under "Already use couch-tv from GitHub?" on Studio's start screen. It opens as a design you can change, keep
  in My designs and send back. Only the look (scenes, clock, glass, the dock's style and size,
  Keep watching and Now playing on or off) and the dock's apps go, in order. On a TV older than 0.13, do it from the computer that set it up: open Studio, press **Open my config.json** and
  pick the `config.json` in your couch-tv folder. It brings the look from `home`; your people,
  weather place, bridge, Home Assistant and Plex sections are left out on purpose. Never pick `.env`:
  it only holds keys, and Studio does not need it. Step by step, with pictures: Studio's help,
  "Bring your couch-tv home into Studio".
- **What never leaves the TV:** your watch history, your people, things typed at home (the note,
  lists, the guest Wi-Fi password, the house guide, a calendar address) and a Home Assistant token.
  A design or a share refuses anything that looks like a token or a private key.
- **What it costs:** making a design and the starter designs are free. Some gallery designs cost a
  little. The gallery takes a flat 20% of a sale, and the person who made the design keeps 80%,
  less the card payment fee.
- Every setting a design can carry, and the checks the TV makes on it: [docs/CONFIG.md, Design](docs/CONFIG.md#design-design-from-couch-tv-studio).

## One home, many TVs

The same home on Google TV and Android TV, an app on Apple TV, a channel on Roku, and Fire TV,
Samsung and LG versions, with more paths for other TVs.

<p align="center">
  <img src="docs/screens/appletv-home.jpg" alt="Couch TV on Apple TV" width="32%">
  <img src="docs/screens/roku-simulator-night.jpg" alt="The couch-tv channel on Roku" width="32%">
  <img src="docs/screens/firestick-home.jpg" alt="couch-tv on a Fire TV Stick" width="32%">
</p>

<p align="center"><sub>Apple TV, Roku and a Fire TV Stick.</sub></p>

## Android permissions, and why

Every permission the Android apps ask for, read from their manifests. Several strong ones are not
granted when you install: they are granted over ADB, after you allowed that computer or app at the
TV, and only for the feature that needs them. `tests/test_docs_permissions.py` fails if a manifest
gains a permission these tables do not explain.

**The TV home** (`tv-home/`, the app called Home, options A and B):

| Permission | Granted | Why |
|---|---|---|
| `INTERNET` | On install | The home's own page: your bridge on the home network (option B), the weather, posters, the update check and the widgets you add |
| `ACCESS_NETWORK_STATE` | On install | To tell whether the TV is online before it asks for anything, and for the VPN widget: whether a VPN app on the TV is connected (only on or off) |
| `READ_TV_LISTINGS` | By `apply.sh` | Keep watching: reads Android's Watch Next list (what each app says you are part way through). Read only |
| `READ_EXTERNAL_STORAGE` (Android 12 and older), `READ_MEDIA_VIDEO` (13 and newer) | By `apply.sh`, only when `config.json` has `home.aerials` | Aerial backgrounds: reads the video clips in the one folder you name (Apple's aerial screen savers, say) to play them behind the home. Read only. Android grants it for all the shared videos on the TV, not one folder; the home itself lists and opens only the files directly in the folder you name, no sub folders. A later `apply.sh` run without `aerials` takes it back |
| Notification access (`AppPicksListener`) | Only with `APP_PICKS=1`, or the `adb shell cmd notification allow_listener` line in docs/CONFIG.md | Keep watching on a Fire TV: reads the recommendation notifications apps post (title, text, picture), kept in memory on the TV and sent nowhere. Off unless you grant it. `undo.sh` takes it back |
| `PACKAGE_USAGE_STATS` | Only with `SCREEN_TIME=1`, or when you switch Home on in the TV's Usage access screen | The Screen time widget: today's time in each app. Off unless you ask for it |
| `SYSTEM_ALERT_WINDOW` | By `apply.sh`, only when `config.json` has a doorbell | The doorbell card over whatever is playing. The next `apply.sh` run without a doorbell takes it back |
| `BLUETOOTH_CONNECT` | Android 12 and newer: only when you press OK on a Batteries widget and pick Allow on Android's question | The Batteries widget: the charge left in remotes and controllers paired with the TV. Only their names and levels, kept on the TV |
| `BLUETOOTH` | On install, Android 11 and older only | The same Batteries widget, on older Android: lists the paired remotes and controllers |
| `REQUEST_INSTALL_PACKAGES` | Android asks you once | Updates: hands a new release to Android's installer, which always asks the person at the TV first |
| `REQUEST_DELETE_PACKAGES` | On install | Hold OK on an app, Uninstall: opens Android's own remove dialog, which always asks first |
| `WRITE_SECURE_SETTINGS` | By `apply.sh`, on a Fire TV only | Keeps the Home button watch switched on after updates and restarts |
| `WRITE_SETTINGS` | By `apply.sh` | The screensaver quick button shortens the screen timeout for a moment so the TV starts its own screensaver |
| `RECEIVE_BOOT_COMPLETED` | On install | Puts the Home button watch back after a restart or an update |

**The on-TV app** (`on-tv/`, Couch TV, option C, the bridge inside the TV):

| Permission | Granted | Why |
|---|---|---|
| `INTERNET` | On install | The phone remote's server on your home network, and finding shows |
| `ACCESS_NETWORK_STATE`, `ACCESS_WIFI_STATE` | On install | To see the network and Wi-Fi connection the phone remote uses, and for the VPN widget whether a VPN app on the TV is connected (only on or off) |
| `CHANGE_WIFI_MULTICAST_STATE` | On install | Hears the TV's own wireless debugging port being announced on the network, so the app can connect to the TV's ADB |
| `WAKE_LOCK` | On install | Keeps Wi-Fi awake so the phone remote can still reach the TV |
| `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_SPECIAL_USE` | On install | Keeps the phone remote's server running, declared to Android as "Local-network server for a phone remote control of this TV" |
| `POST_NOTIFICATIONS` | Not asked for by the app | Lets the notice Android shows while that server runs appear on Android 13 and newer |
| `RECEIVE_BOOT_COMPLETED` | On install | Starts the server again after a restart or an update |
| `QUERY_ALL_PACKAGES` | On install | To tell which streaming apps are installed, so the remote can open them. This app is sideloaded, not from a store |
| `REQUEST_DELETE_PACKAGES` | On install | Settings, Undo Couch TV: lets the app bring up Android's own "Uninstall?" question for itself. It removes nothing on its own |
| `SYSTEM_ALERT_WINDOW` | By the app over the TV's own ADB, after you press Allow | Lets it open apps from the background when you pick one on the phone |
| `WRITE_SECURE_SETTINGS` | The same way | Switches wireless debugging back on after a restart, and the Home button watch on a Fire TV |
| `READ_TV_LISTINGS`, `READ_EPG_DATA` | The same way | Keep watching: reads Android's Watch Next rows to name what is playing when an app does not say. Read only |
| `PACKAGE_USAGE_STATS` | The same way, or from a computer where Fire OS blocks the TV's own ADB | Fire TV only in use: lets the home watch see Amazon's home come forward on Fire OS builds where the accessibility watch never connects |

**The sync helper** (`sync/`, only for [Two TVs, one show](docs/SYNC.md)):

| Permission | Granted | Why |
|---|---|---|
| `INTERNET` | On install | A tiny clock answer on the home network, so the computer can time two TVs together. It reveals only the TV's uptime |

**Services the apps hold** (Android binds these; the app does not ask for them):

- **Self repair** (`SelfRepair`, Couch TV on-TV app): a background job about every 15 minutes that puts the watch and the permissions back if Android dropped them. It opens no screen and reads nothing.
- **Home button watch** (`FireWatch`, Home) and **home watch** (`WatchService`, Couch TV): accessibility
  services, off until a computer switches them on. They see which window came forward, by its app and
  screen name, and put couch-tv's home back when the TV opens its own. They read no screen content. On a
  TCL with the Google TV home installed, the Home button watch also shows a black overlay for up to 6
  seconds when the TV wakes, so the Google TV home does not flash.
  The Home one declares the screen reading capability only because some TVs (a TCL on Android 12)
  send window events to nothing else.
- **Home button watch check** (`WatchRepair`, Home): a job Android runs about every 15 minutes, even
  when the app is not open. Where a computer granted secure settings and the Home button watch is
  listed as on but not running, it switches the watch back on. A watch you switched off stays off.
  It reads nothing from the screen.
- **Home gear button** (`KeyWatch`, Home): an accessibility service you switch on yourself in
  Accessibility. It catches only the remote's gear button.
- **Spotify playback access** (`SpotifySessionAccess`, Home): a notification listener you switch on yourself
  in Android settings, only when you turn on the Spotify card. It lets the home read the Spotify TV app's
  song and send previous, play or pause and next. It reads no notifications.
- **Spotify Now playing card** (`SpotifyMediaListener`, Home): a notification listener that `apply.sh` grants
  over ADB (docs/CONFIG.md, Spotify). The home asks it only when `spotify.enabled` is on: it reads the
  Spotify app's song, cover and position from the TV's own media session and sends its playback buttons,
  with no account and nothing sent to Spotify. It reads no notifications.
- **TCL placeholder input** (`TclPlaceholderInput`, Home): an empty TV input, switched on only on a
  TCL, so TCL's start manager lets Home start at power on. It shows nothing and receives nothing.
- **Sync listener** (`Listener`, sync helper): a notification listener, granted over ADB, only so the
  helper may read the play position of the show on screen. It does nothing with notifications. Its
  commands come only from ADB.
- `tests/fake-player/` and `sync/testplayer/` are test apps for checks on a real TV. They are not
  in a release.

**What the TV home talks to.** Your bridge or the on-TV app on your home network; Open-Meteo for
the weather (and air quality, surf and place search when you use them); JustWatch for posters;
Bing for the daily picture and FotMob for football scores (both only when you turn those on, in the Android TV app); YouTube's image host (`i.ytimg.com`) for the picture on a YouTube video card, named by that video's
id, once the bridge has found the video (option B); GitHub for the update check (only with updates on); Twitch (api.twitch.tv, id.twitch.tv and its image server) for the Live now row, only with `home.twitch_live` set up; Cinemeta, Stremio's public catalogue, by a Stremio series' IMDb id, for its next episode (only with `home.stremio_up_next` on); Home Assistant on your home network, if you set
it up; couch-tv Studio only once it is turned on (above); and, only while that widget is on the
home, its own source (news feeds, ESPN for scores, Yahoo Finance for markets, OSRM for commute
times, your own calendar address). The home's page rules allow any https address, because the
calendar and video links in Home settings are addresses you choose. A design carries no code and
no outside links, and the TV drops any it finds. The bridge (option B) also looks up each YouTube
video it writes down on YouTube's public results page, by its title and channel, with no key and no
sign in, to find the exact video for its card.

## Documentation

| Set up | Use | Your TV |
|---|---|---|
| [Every setup step](docs/SETUP.md) | [The TV home](docs/TV-HOME.md) | [Samsung](docs/SAMSUNG.md) |
| [config.json, every setting](docs/CONFIG.md) | [The phone remote](docs/REMOTE.md) | [LG](docs/LG.md) |
| [On-TV mode, no computer](on-tv/README.md) | [TV remotes and keys](docs/REMOTES.md) | [Roku](docs/ROKU.md) |
| [The bridge in Docker](docs/DOCKER.md), or [as a Home Assistant app](docs/HOME-ASSISTANT.md) | [Make your own scene](docs/MAKE-A-SCENE.md) | [Fire TV Stick](docs/FIRE-TV-STICK.md) |
| [For your AI agent](AGENTS.md) | [Ask with any AI service](docs/ASK-PROVIDERS.md) | [Hisense VIDAA](docs/VIDAA.md) |
| [Take couch-tv off](docs/UNINSTALL.md) | [All updates](docs/UPDATES.md) | [Apple TV](docs/APPLE-TV.md) |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | [Two TVs in sync](docs/SYNC.md) | [Every brand](docs/TV-BRANDS.md) |
| [Which TVs work](docs/PLATFORMS.md) | [How it works, privacy, limits](docs/HOW-IT-WORKS.md) | [Philips, Panasonic, VIZIO and more](docs/README.md#per-tv) |

Everything else: [docs/](docs/README.md).

<a name="how-it-fits-together"></a><a name="privacy-and-safety"></a><a name="limits"></a><a name="two-tvs-one-show"></a>

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).

This is for the Windows version of Couch TV Setup (`couch-tv-Setup-windows.zip` on the
[Releases page](https://github.com/Seagey/couch-tv/releases)). Each signed file is built from this repository by
GitHub Actions (`.github/workflows/`), from the same commit as its release. Releases from before signing starts are
not signed, and Windows may warn about them.

Team roles:

- Committers and reviewers: [Seagey](https://github.com/Seagey), the maintainer. Changes from anyone else come in as pull
  requests, and Seagey reviews each one before it is merged.
- Approvers: [Seagey](https://github.com/Seagey) approves each signing request by hand.

Privacy: Couch TV's privacy policy is on [couchtv.joshuaseage.com/privacy](https://couchtv.joshuaseage.com/privacy/), and
[docs/PRIVACY.md](docs/PRIVACY.md) and [Android permissions, and why](#android-permissions-and-why) say what the TV home and the
home computer part fetch, and from where. Couch TV Setup
talks to your TV on your own Wi-Fi and to GitHub to get Couch TV. The rest happens only after you choose it:

- **Your Couch TV account**, when you sign in. After that, Setup also tells your account the names of the AirPlay speakers
  it finds on your Wi-Fi, and an AI key you type in is kept in your account, not sent to the AI service by Setup.
- **Other devices on your Wi-Fi** (Home Assistant, Hue, Sonos, Chromecast), when you press Connect everything or set up
  Smart home.
- **Open-Meteo**, when you search for your town. **nodejs.org and the npm registry (registry.npmjs.org)**, when you set up
  Matter: Setup downloads Node.js and the Matter packages from them.
- **Couch TV Helper**, when you keep it on. It runs Couch TV's home computer part, which fetches what your widgets show
  (weather, shows, news and the rest) from the services listed in [docs/PRIVACY.md](docs/PRIVACY.md). Switch the Helper
  off in Setup to stop it.

## Credits

- The five scene backgrounds (`scene-*.jpg`) were generated for this project and are free to use.
  The Classic look's photos are Creative Commons from Wikimedia Commons. Both are listed in
  `tv-home/web/backgrounds/CREDITS.md`.
- The streaming app logos in `remote/src/app-logos/` belong to their owners.
- Fonts: Inter and Antonio (both SIL Open Font Licence).
- QR reading on the phone page (Scan the QR code for a Matter device): [jsQR](https://github.com/cozmo/jsQR) 1.4.0 (Apache 2.0), vendored unchanged as `tv-home/web/jsqr.js` with its licence in `tv-home/web/jsqr-LICENSE.txt`.
- Show data and posters: JustWatch (credit them if you publish anything built on this).
- Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0); the TV says "Weather data by Open-Meteo.com" under the forecast, air quality and surf it opens. Town search: Open-Meteo's place search, location data based on [GeoNames](https://www.geonames.org/) (CC BY 4.0), credited beside the town search on the phone page.
- The doorbell card and Home Assistant scenes on the TV started in the
  [roliusz fork](https://github.com/roliusz/couch-tv).
- The no-computer install for option A came from
  [udhava2-stack](https://github.com/Seagey/couch-tv/pull/14).
- Kids mode: idea from Natalie Bruss (@nataliebruss on Instagram).
- The Bluetooth and Network buttons, Amazon YouTube support and the Fire TV Stick guide came from
  the [killy10o10 fork](https://github.com/killy10o10/couch-tv); the unpaired TV guard from the
  [Justin1491 fork](https://github.com/Justin1491/couch-tv).
- Couch TV Setup (`setup-app/`): the Fire TV setup builds on
  [couch-tv-setup](https://github.com/killy10o10/couch-tv-setup) by killy10o10 (MIT); the reused
  parts and their notice are in `setup-app/THIRD-PARTY.md`.

## Who made it

couch-tv is made by [Joshua Seage](https://joshuaseage.com), who builds with AI and runs [in house AI training for businesses](https://joshuaseage.com/in-house-ai-training).

## Shout me a coffee

couch-tv is free. If it made your day a bit easier and you'd like to say thanks, you can [shout me a coffee](https://buy.stripe.com/14A14m5Mk6cndtNeax6Vq0t), any amount you like.

<p align="center"><sub>MIT licence, see <a href="LICENSE">LICENSE</a>. Your settings, secrets and watch history stay on your own computer and TV: <a href="docs/HOW-IT-WORKS.md#privacy-and-safety">privacy and safety</a>.</sub></p>
