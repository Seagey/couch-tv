## Couch TV 0.13.47: move apps on a Studio design's dock

### Fixes

- With a Couch TV Studio design that picks its own apps, Hold OK then Move now changes the dock you see. It stays on this TV only. "Use this design with its own apps" puts the design's apps back.
- With a design that hides the dock, More apps no longer offers Move.
- Keep watching: no broken picture icon while a picture is being loaded again.
- TCL: the on-TV app's self repair also allows the second auto start setting that some TCL TVs use.
- Updates: the TV home refuses an update file when its size or checksum is missing.

### New

- If the home runs slowly, a tip shows once and points to Lighter home in Home settings.
- For bug reports: the on-TV app has two new addresses for a paired phone, `/api/watch-health` and `/api/diagnostics`. They hold no keys and no network addresses.

Tested in a browser, not on a real TV. If something looks wrong, open an issue.

Thanks to wit3 and ekagra-codes.
