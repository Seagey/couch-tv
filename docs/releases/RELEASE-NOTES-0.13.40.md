## Couch TV 0.13.40: samsung app logos and clearer messages

### Samsung
- **App logos:** apps couch-tv has a logo for now show it on a Samsung even when the TV lists the app under an id couch-tv did not know (for example ABC iview, SBS On Demand, DAZN and Crunchyroll, or Netflix on a new TV year). Before, the tile showed only the app's name. This works with no bridge. An app couch-tv has no logo for still gets its picture from the bridge, or shows its name. See [SAMSUNG.md](https://github.com/Seagey/couch-tv/blob/main/docs/SAMSUNG.md#app-pictures), "App pictures".
- **Move says where the app goes:** Move (hold OK on an app in More apps) puts it on the Couch TV home, and the message now says so. On a Samsung a second line says the remote's Home button still opens Samsung's own home, because Samsung lets no app replace it. Move on an app that is already on the home picks it up, so you can change its place.

### Designs from Couch TV Studio
- **A design too big for the TV says so:** when a design is too big for the TV's storage (a big photo on an older Samsung, for example), the TV now says "This TV has no room to keep that design. In Couch TV Studio, take a photo out of a widget or use a smaller one, then send again." Before, it said No internet when you asked for the design, and nothing when the design arrived by itself. Couch TV Studio now also makes big photos smaller before it sends them; that part is live already.

Designs made before this release look the same on the TV.
