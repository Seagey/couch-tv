## Couch TV 0.13.31: a computer that really opens Couch TV every time

### Couch TV Setup and the Helper
- **The computer fallback is set up for you.** When Setup's switch-on test shows the TV needs it, "Keep this computer on" is switched on by itself at the end of Setup and shown on every finish screen, with plain words about what it adds (a start-up item, and the computer stays awake while it is plugged in). Untick it any time; an untick is remembered for that TV.
- **Opens Couch TV after a full restart.** The Helper waits for the TV to finish starting before it looks, and looks for longer. It still never covers an HDMI input or an app.
- **Opens Couch TV after a TV leaves the Wi-Fi in standby.** A TV that drops off the Wi-Fi right after it goes to standby is opened again when it comes back on.
- **Puts the Home button watch back.** Some TVs switch Couch TV's Home button watch off. The Helper now puts it back by itself, a few times a day at most, with nothing shown on screen. If you switched it off yourself in the TV's Accessibility settings, it stays off.
- **More TVs.** Setup finds Hisense VIDAA, Panasonic, Philips, VIZIO and TiVo OS TVs and offers the Helper for them, with the words for what each one does.
- **Fix it for me** says "Fixed" only when the watch is really back.
- Follows the TV's own switch: Home settings, This TV, Open Couch TV when the TV comes on.
- Plain words everywhere, and clearer lines when the computer is moved or the port is in use.

### On the TV
- **Bin night tiles are drawn again** in the small and wide sizes (they showed "This widget could not be drawn").
- Pressing **Fix it for me** asks for the watch back, even if it was switched off before.
- "Couch original" in sentence case, and plain words in every language on the TV and the phone remote.

### The bridge (option B)
- **open_on_power_on for Google TV and Android TV**: a computer that stays on opens Couch TV when the TV is switched on, with the same safe rule as the Helper. Off unless set.
