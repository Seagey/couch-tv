## Couch TV 0.13.33: the town hint points to your phone, and safer links at home

### On the TV
- **Pick your town on your phone.** With no town set, the date line said "Weather: pick your town in Home settings, Location". That page left the TV in 0.13.16. It now says "Home settings, Set up from your phone", in every language. The empty weather, sun and commute widgets and their setup steps say the same.
- **No code, no "scan the code".** On a TV that shows no code under Home settings, Set up from your phone (a Samsung, LG or Hisense with no home computer), the page now says to open couchtv.joshuaseage.com/account on your phone or use Couch TV Studio. The town steps for those TVs start with Couch TV Studio too.
- **Word of the day.** A long word gets smaller to fit a small tile instead of being cut off.
- **Adding photos on Android TV.** Some TVs answered with "You don't have an app that can do this". Couch TV now skips that empty picker and opens the one that works.
- **Designs:** a widget marked to sit on the usual home keeps the clock, Keep watching and the dock, and a scaled Keep watching row keeps its right margin.
- A TV id with a number in it (tv2) is read in full.

### Safety
- The TV app's small web servers check where each request comes from, and the sign-in cookie is only taken from the TV itself.
- The computer's ADB key (the key that lets it talk to the TV) can only be read by your own user.
- Couch TV Setup remembers a self-signed Home Assistant certificate the first time, and warns if it changes.
- The bridge's calendar fetch and Ask AI are harder to trick from outside.

### Phone page
- The town search on the phone page credits its data: "Place search by Open-Meteo.com" and "Location data based on GeoNames". A widget's own place search on the TV shows the GeoNames credit too.
