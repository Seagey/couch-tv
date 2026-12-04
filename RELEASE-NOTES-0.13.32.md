## Couch TV 0.13.32: rain and snow all the time, and a QR code for Couch TV Setup

### On the TV
- **Always snow and Always rain.** Home settings, Weather, Ambient weather effects is one pick now: Off, Match the real weather, Always snow or Always rain. A design can ask for Always snow or Always rain too. The TV needs this version to show them; older versions only know on and off, and a design with "snow" or "rain" shows nothing there.
- The effect pauses under the ambient clock, Screen off and the OLED look, and comes back with the home.
- When the effect is off, a line under the pick says why: Lighter home, an old browser on the TV, or the look.
- **Get Couch TV Setup.** Step 1 of the on-TV app and the Fix it card show a QR code with "Scan to put it on a computer." Scan it with a phone to open the page that puts Couch TV Setup on a computer. The code keeps its full size on every Step 1 screen.
- **Running** (Home settings, This TV) says "A computer with Couch TV Setup opens it when the TV comes on" when a computer is looking after the TV and the TV's own switch is on.
- The World clocks help is shorter, in every language.
- "When you switch the TV on" and "Open Couch TV when the TV comes on" read in the TV's language.

### Couch TV Setup and the Helper
- **A wake is not lost.** If the link to the TV drops again before Couch TV opens, the Helper still counts it as a wake the next time it reaches the TV, and after a restart it still takes the longer look.

- **Windows: a refused key says so.** When the TV refuses the computer's key, Couch TV Setup on Windows now says to pair again, instead of saying the TV may be asleep.

### The bridge (option B)
- `home.ambient_weather` in the TV's settings and in a design also takes "snow" or "rain" (that effect all the time). `true` and `false` work as before.
