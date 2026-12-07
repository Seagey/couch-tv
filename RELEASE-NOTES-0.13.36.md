## Couch TV 0.13.36: the Home button on a NetTV box, a steadier switch on, and a compatibility report in Setup

### Android TV and Google TV
- **NetTV box (SEI Robotics NETTV, Android 14):** the Home button comes back to Couch TV. NetTV's own home counts as the TV's own home now, so the Home button watch puts Couch TV back on top. The NetTV home is never switched off. Thanks birajdotdev ([#397](https://github.com/Seagey/couch-tv/issues/397)).
- **Switching the TV on:** the cover over Google TV's home now waits until one app has stayed in front for 1 second. When Google TV starts its home a second time, it stays covered ([#370](https://github.com/Seagey/couch-tv/issues/370)).
- **On-TV app Home watch:** after it brings Couch TV back, it looks again. If Google TV or the maker's home is still in front, it tries once more, at most 3 times ([#332](https://github.com/Seagey/couch-tv/issues/332)).
- **CVTE TVs:** the Input button and input tiles open the TV's inputs on more models ([#320](https://github.com/Seagey/couch-tv/issues/320)).
- **Phone remote on the on-TV app:** a key press no longer waits while the music card reads what is playing ([#320](https://github.com/Seagey/couch-tv/issues/320)).

### Couch TV Setup
- **Compatibility report:** once the TV is connected, choose **Save a compatibility report without installing anything**, or **More, Compatibility report** after setup. It reads the TV's details, shows you all of it, and saves a file. Nothing is uploaded and nothing on the TV changes. It leaves out addresses, serial numbers, accounts, your apps, history and pictures. Thanks guimatheus92 ([#398](https://github.com/Seagey/couch-tv/pull/398)).

Thanks tabs132700 for the switch on, Home watch and CVTE fixes ([#394](https://github.com/Seagey/couch-tv/pull/394)).
