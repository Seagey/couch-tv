## Couch TV 0.13.34: link your Samsung, LG, Roku and other TVs to your account from the TV itself

### Link this TV to your account
- **From the TV, with no computer.** On a Samsung or an LG: Home settings, couch-tv Studio, **Link this TV to your account**. The TV shows a short code and a QR code. Scan it, sign in to Couch TV Studio, check the code matches and press **Yes, link it**. Before this, only Couch TV Setup on a computer could link a TV.
- **On a Roku:** Settings (the * key), **Link this TV to your account**. A Roku channel cannot draw a QR code, so the TV shows the code and the short address couchtv.joshuaseage.com/link-setup to open on your phone.
- Once linked, **Send to my TV** in Couch TV Studio goes straight to that TV with no code to type, and your people, photos and town come with the link. Linking never changes the design on the TV. **Unlink this TV from your account** is in the same place.
- The link is kept only in the TV app's own storage, sent only to Couch TV Studio over https, and never logged or shown.
- Where it has run: Samsung on a real Samsung (a Frame). LG uses the same page and has not yet run on a real LG. Roku has run in the BrightScript simulator and not yet on a real Roku: tell us how it goes on yours.
- TVs whose home the computer serves to the TV's browser (VIDAA, Philips, Panasonic, VIZIO, TiVo, Fire TV on Vega OS) do not show the row yet. Android TV and Google TV still link with Couch TV Setup, as before.

### Android TV and Google TV
- **Keep debugging on.** Some TVs switch USB debugging or Wireless debugging off by themselves after an update, a restart or a Wi-Fi change, which cuts the computer off. Where a computer gave the home that permission, it puts them back within a minute. Wireless debugging waits longer each time Android refuses it. The switch is in Home settings, only on TVs where it can work.

### People
- **Your people keep their profiles.** When a linked TV sent its account's people to the home computer, each person could lose their watch history, kid and guest marks and the profile names they use inside Netflix and the other apps. The computer now matches each person by id, else by name, and keeps all of that.

### Speakers and rooms
- **Every speaker fits.** A tall Speakers widget with the AirPlay group box lists up to four speakers, with smaller rows, instead of cutting the last ones off. A long list of speakers playing together wraps to two lines.
- **Listing AirPlay speakers no longer opens Music** on the Mac. Their names come from the network, Music opens only when you press Play together, and if it was closed before, it closes again when the speakers are let go. New settings: `airplay.only` (show just these speakers) and `airplay.play_volume`.
- **A room set on a TV in config.json always applies.** A guest room TV whose account has no room is still kept to its own air con, lights and speakers.

### Designs and widgets
- **Aircon colour:** By mode (blue cooling, orange heating, as before) or the widget's accent, which suits a warm design.
- A folder widget can leave out its Add tile.
- The "x min ago" on a news widget is now readable on a bright colour.
- `tv_designs` in config.json gives one TV its own design, and a design marked `owner_config` shows on that TV without asking "Use this design?".

### Home computer (option B)
- **Keys keep working after the TV's address changes.** An old link to the TV that came back could make every key fail until the bridge restarted. Now only the current link counts, and a key pressed on a closed link reconnects and is pressed again. The optional `mdns_name` finds a TV that came back with both a new address and a new name.
- An optional `bridge/private_routes.py` (ignored by git) lets a home add its own pages to the bridge without changing couch-tv.
