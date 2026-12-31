# Changelog

## 0.13.49

- The bridge keeps the new Shuffle choice for the wallpapers. Lighter home keeps the music bars still, and Home settings
  draws less on slow TVs.

## 0.13.48

- The bridge keeps the TV's new Show apps not made for TV choice, takes photo uploads more reliably, limits repeated
  pairing requests, and shows a clear message when a Panasonic TV refuses one.

## 0.13.47

- With a Studio design that picks its own apps, Move changes the dock you see. Keep watching shows no broken picture
  icon while a picture is being loaded again.

## 0.13.46

- Six more wallpapers, a kids bedtime and Bulgarian. Agenda, weather, market and reminder widgets show the right days,
  times and prices in more places. Settings files are read as UTF-8 everywhere, and the bridge says less in an error.

## 0.13.45

- The bridge reads the whole answer from a calendar, a feed, Home Assistant or a Hue Bridge, not only its first piece.

## 0.13.44

- Keep watching: apps hidden on the TV stay out, the new episode badge shows only for new episodes, and Jellyfin's up
  next no longer logs the wrong episode. Settings are written more safely, and guest names keep their hyphen.

## 0.13.43

- The TV home's server carries a smoother home for slower TVs, and fixes to the Spotify row's music card.

## 0.13.42

- The TV home's server carries one change: a design only has a Settings button when it asks for one.

## 0.13.41

- The bridge never serves a file from outside its own folders, reads and writes its settings as UTF-8, and has an
  optional `home_button` for Samsung TVs (off by default).

## 0.13.40

- The TV home's server carries two fixes: a design too big for the TV's storage says so instead of No internet,
  and Move says it puts an app on the Couch TV home.

## 0.13.39

- The bridge lists every Home Assistant entity (no 400 cut), and the smart home page searches all of them by name or
  entity id. Roku logo and weather unit fixes, and the TV home's server carries the new optional looks.

## 0.13.38

- Keep watching reads Jellyfin and RTP Play. The TV home's server carries the simpler Couch TV Studio designs
  (one Clock, dock icon size and rows, round YouTube icon).

## 0.13.37

- First Home Assistant app: the couch-tv bridge, the phone remote, the TV home's server and an
  MCP server for Home Assistant. (Earlier releases were made before the app existed, so the app
  starts at the first release that carries it. Its version must equal that release: scripts/release.sh
  checks it.)
