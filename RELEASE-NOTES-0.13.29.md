## Couch TV 0.13.29: fixes from a real TV test

Found on a real Google TV (Android 11) on 4 December 2026.

### Couch TV Setup
- **A TV in standby is woken first.** Setup used to install Couch TV on a TV that was in standby and then skip the switch on test and the TV's Settings screen. Now it wakes the TV first. It never covers an HDMI input or an app you have on screen.
- **The TV's own words.** On Google TV, Setup now says **Power-on behaviour**, then **Google TV home screen**, as the TV shows it. Other TVs keep their own words.

### Fix it for me
- **The card now shows after a missed restart.** If the TV came on to its own home after a full restart and you then opened Couch TV yourself, Couch TV wrongly thought it had opened by itself, so **Let's make Couch TV open every time** never showed. It now counts that as a miss.
- **No card when nothing went wrong.** Couch TV's own reopens (the Home button watch, the computer with Couch TV Setup, an update) are now marked as its own, so they are never taken for you opening it by hand.
- On Google TV the card's steps use the TV's own words too.
