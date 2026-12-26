## Couch TV 0.13.37: put the Settings button where you want it, Couch TV as a Home Assistant app, and Quit app on the on-TV app

### Your home screen
- **The Settings button:** it is small now, the same size as a Quick button. In Couch TV Studio you choose where it goes: a free corner (automatic), where you put it, inside your apps, inside your Quick buttons, or inside another widget. You can also choose its icon (cog, round cog, sliders, dots, menu or house) and its style (dark, light or clear). A design never has two Settings buttons and never has none: if your choice cannot fit, it goes back to a free corner. OK on it opens Home settings, as before. The `home.gear` part of a design is in [docs/CONFIG.md](https://github.com/Seagey/couch-tv/blob/main/docs/CONFIG.md).
- **After the TV wakes:** the home now waits up to 15 seconds for the Wi-Fi before it shows the saved copy, then looks again. A Toshiba woke before its Wi-Fi and showed old information.
- **Now playing with a Studio design on:** the album cover shows again. Thanks z659jy4b2t-max ([#402](https://github.com/Seagey/couch-tv/issues/402)).
- **Keep watching with a Studio design on:** the Watch Next pictures load. On a TV whose ADB link works, rows from apps that never keep a history (YouTube, Spotify, Twitch, Moonlight) stay out. Thanks JORSWP ([#392](https://github.com/Seagey/couch-tv/issues/392)).
- **Night look:** Now playing no longer hides a Keep watching row of your own cards. Thanks AndrewJoji ([#401](https://github.com/Seagey/couch-tv/pull/401)).

### Android TV and Google TV
- **Android TV 7 (for example a Sony Bravia):** Google's Leanback home counts as Google's home, so setup shows the button that makes Home open Couch TV.
- **On-TV app, Quit app and Restart app:** hold OK on an app on the home to close it, or close it and open it again. They show only while the app's own link to the TV is connected, and they never close Couch TV, the TV's home, its system screens, the setup wizard or the store. Not yet tried on a real TV. Thanks Henry-Amanortey ([#308](https://github.com/Seagey/couch-tv/issues/308)).
- **Smart Idle:** a setting out of range is logged once, and Home settings can put Smart Idle back to your config. Thanks ekagra-codes ([#400](https://github.com/Seagey/couch-tv/pull/400), [#260](https://github.com/Seagey/couch-tv/issues/260)).

### Smart home
- **Matter:** on the phone page, Scan the QR code works on every phone. It reads a photo on the phone; nothing is sent anywhere.
- **Home Assistant app:** the bridge can run as a Home Assistant app, and Ask can use a Home Assistant conversation agent. Its MCP server has an HTTP mode that refuses power off, the TV's own settings and raw keys unless you allow them. Thanks vpatel9202 ([#352](https://github.com/Seagey/couch-tv/pull/352), [#353](https://github.com/Seagey/couch-tv/pull/353), [#354](https://github.com/Seagey/couch-tv/pull/354), [#399](https://github.com/Seagey/couch-tv/pull/399)).

### Couch TV Setup
- **The Helper login item** never points at a temporary copy of Setup, so the Helper still starts when you log in.
