# Connect everything: what the integrator adds

Branch `connect-all-1203`, new files only. Nothing in server.py, web/app.js or web/index.html is changed.

## Python API (`from couchtv_setup import connectall`)

- `scan(timeout_s=6)` returns a list of `{kind, name, count, devices, address, local, state, step}`.
  kinds: home_assistant, hue, sonos, chromecast, airplay, matter, airtouch. state: ready, needs_step, connected.
  step: `{label, action}` or null. Actions: `ha_sign_in`, `hue_press_button`, `matter_code`.
- `from_account(account)` returns calendar, town, people, guest_wifi, tv items, all connected, no network.
  Account keys read: calendars, calendar_link, calendar_events, town, people, guest_wifi, tv_name.
- `everything(account)` = scan + from_account.
- `connect(thing, port=None, finish=False)`; `public(things)`; `public_result(r)`.
- ALWAYS send `public(...)` / `public_result(...)` to the page or the account. `address`, `local` and `open_url` stay on this computer.
  The page gets no address, so keep the full scan result in server memory (like smarthome.SM) keyed by `kind`, and look the thing up there on connect.

## Routes to add in server.py (local, same token and Host checks as the other /api routes)

1. `POST /api/connect/scan` : runs `scan()` (about 6 s), stores the full result server side, merges `from_account(<account dict from studio>)`, returns `public(...)`. Run in a thread and poll, like smarthome.find.
2. `POST /api/connect/run` body `{kind}` : looks up the stored thing, calls `connect(thing, port=<this server's port>)`. Returns `public_result(r)`; if `r["open_url"]` exists, the SERVER opens it in the browser (Home Assistant sign in), it is not sent to the page.
3. `POST /api/connect/hue` body `{}` : after the person presses the bridge button, `connect(thing, finish=True)` (blocks up to 30 s, run in a thread; raises TvError "button not pressed").
4. Existing `ha_back` (smarthome, `/ha/back`) already finishes Home Assistant; nothing new. After it, rescan or flip that item to connected (`setup_connected()` reads smarthome state).
5. "Connect everything" button: scan, then for every thing with state `ready` call connect (sonos, chromecast, airplay need nothing); stop at items with a step and show their button. Optional: `airplay_find.report_soon(token)` already tells the account the speaker names.

## UI hooks (web/app.js, web/index.html)

- Step 3 of the stepper ("Connect") after the TV is linked: card per mockup 06. Row = icon, `name` (add `(count)` when count > 1 and kind is sonos), small line "Needs you once" when `step`, "From your account" when `detail`, step `label` as the outlined button, green tick when `connected` or `ready`-and-run.
- Button "Connect everything" -> routes 1 then 2 per ready item. "Skip for now" goes to Done.
- Done (mockup 07): "All set. Your TV has N things connected." where N = number of connected items (including the linked TV); list = `name` plus `detail` ("Calendar, 12 events" = name + ", " + detail when detail is a count).
- Wording is already plain Australian English with no dashes; keep it.

## Real vs TODO

- Real: scanning (mDNS via Setup's own mdns.browse, AirTouch broadcast, Home Assistant name guess), merging, states, privacy filter, account items, Home Assistant sign in address (smarthome.ha_start), Hue pairing (smarthome.hue_pair).
- Automatic with no step: Sonos, Chromecast, AirPlay are listed as connected (found, names reportable). `TODO_control_speakers_without_home_assistant` in connect.py is the named gap: nothing plays to them from Setup yet.
- Matter: shows the pairing code step; passing `code` to `connect(thing, code=...)` calls `smarthome.matter_add(code)` and returns `connected`.
- Calendar events count (`calendar_events`) must be supplied by the account data; nothing here fetches it.

## 3 Dec change (Setup integration)

Sonos, Chromecast, AirPlay and AirTouch connect() answers `found`, never `connected` (nothing plays to them yet; AirTouch is `connected` only when smarthome.airtouch_use really reads its zones).
