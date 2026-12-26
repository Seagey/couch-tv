## Couch TV 0.13.41: safer waking after a long standby

### Waking the TV

- If the TV takes the home's page away to save memory while it sleeps, the on-TV app builds the page again. Before, the whole app closed.
- The black start cover always lifts after 6 seconds, also when the home starts while the TV sleeps.
- With several Night scenes on, the next picture is not loaded while the TV sleeps or an app is in front.

These faults were found while looking into a Shield that stays black after a long standby. They were checked on an Android TV emulator, not on a Shield. If yours still stays black on 0.13.41, please tell us.

### Home key

- The Home button watch also catches the Home key on Skyworth TVs. Thanks paulsandkuijl.
- Samsung: `home_button` brings Couch TV back after Home. It is off unless you switch it on ([how](https://github.com/Seagey/couch-tv/blob/main/docs/SAMSUNG.md)). Thanks MaheshGit31.

### Bridge

- Accented names in settings survive on Windows.
- Security: the bridge never serves a file that a link points to outside its own folders. Thanks ekagra-codes.

Designs made before this release look the same on the TV.
