## Couch TV 0.13.49: the home comes back after an update

### New

- Home settings, Picture and sound, **Shuffle**. Your wallpapers take turns in a random order. It is off until you switch it on.

### Fixes

- After an update from Home settings, Updates, the home opens again by itself. Before, the TV could show the app behind it, such as YouTube, until you pressed Home. This works for updates from this version on, so you see it with the next one. On Android 10 and newer it needs Display over other apps, which Couch TV Setup allows, or the Home button watch.
- When Android closes the home to save memory, that no longer counts as a crash. Before, two in a row could send Home to the TV's own home for a few minutes.
- When the TV takes the home's page away while an app is open, the page loads again only when you come back, so the app keeps that memory.
- Lighter home: the music bars and the wave behind the dock hold still.
- Home settings: the home behind it is not drawn, so slow TVs do less work.
- App pictures are read once per app update, and old ones are deleted.

The return after an update was tested on Android 9 and Android 14 emulators, not on a real TV. If something looks wrong, open an issue.

Thanks to Salvatore Scalzi (wit3), who found the update problem on a Sony and made Shuffle, and to kritinvij.
