## Couch TV 0.13.39: every Home Assistant device, held volume on Sony, a steadier wake up and many fixes from the community

### Smart home
- **Every Home Assistant device in the list:** a big Home Assistant was cut off at 400 things, part way through its sensors, and switches never showed, so a room temperature or a plug could not be found even by search. Now every one is there. Each group shows the ticked ones and the first 60, and the search finds the rest by name or by entity id (for example sensor.living_room_temperature).
- **A Sensor widget shows only its own sensor:** a widget that names a sensor not picked in Smart home on this TV now says so, instead of showing the first sensor that was picked under its heading. A widget that names none still shows the first one.
- **Units:** the editor's sample for a humidity sensor is in %, power in W and energy in kWh, not °C. On the TV the unit always comes from Home Assistant.
- **Cameras:** a Cameras row on the smart home screen, with stills, and OK for the whole screen.

### Your TV
- **Sony Bravia, held volume:** with the Home button watch on, holding volume moved it only one step. Now holding works in every app. See [TROUBLESHOOTING.md](https://github.com/Seagey/couch-tv/blob/main/docs/TROUBLESHOOTING.md), "Holding volume moves it only one step".
- **Black screen after a long standby:** the home and the on-TV app redraw when the TV wakes from a deep standby, so a Shield or other box no longer stays black or green until Back is pressed ([#442](https://github.com/Seagey/couch-tv/issues/442)).
- **Less memory:** the home lets go of its picture cache when Android asks for memory back ([#306](https://github.com/Seagey/couch-tv/issues/306)).
- **Fire TV:** quick Home presses no longer leave you on Amazon's home ([#264](https://github.com/Seagey/couch-tv/issues/264)), the HDMI input switch goes to the input app only ([#265](https://github.com/Seagey/couch-tv/issues/265)), Keep watching can add the picks apps post as notifications ([#122](https://github.com/Seagey/couch-tv/issues/122), [#183](https://github.com/Seagey/couch-tv/issues/183)), and Fire OS updates can be paused on request (`PAUSE_UPDATES=1`, undo turns them back on).
- **TCL on Android 14:** Setup finds and repairs the restricted settings block ([#368](https://github.com/Seagey/couch-tv/issues/368)).
- **LG:** the home starts again on webOS 3.x.
- **Roku:** app logos load faster, the weather unit from your settings is used ([#307](https://github.com/Seagey/couch-tv/issues/307)), an HDMI input opened by its id counts as opened, and a Mac waking from sleep is not taken as the TV switching on.
- **Samsung:** a Samsung without a power state reading uses its screen as the power signal.

### Keep watching
- **New episode badge** on a card when a newer episode has aired ([#215](https://github.com/Seagey/couch-tv/issues/215)).
- **Profiles:** Android's Watch Next rows go to the person who watched them, not to every profile.
- **Steadier cards:** an untitled play is shown properly ([#404](https://github.com/Seagey/couch-tv/issues/404)) and history cards match the right show ([#392](https://github.com/Seagey/couch-tv/issues/392)).

### Looks and settings (all optional, off until you choose them)
- **Liquid glass dock**, a Mac dock with name bubbles, a Mac icon style and a dock glide.
- **A crisp glass clock**, and the clock can sit in front of the scenery ([#330](https://github.com/Seagey/couch-tv/issues/330)).
- **Rename and change the icon** of any app tile from the hold OK menu ([#320](https://github.com/Seagey/couch-tv/issues/320)).
- **A VPN widget** that shows whether your VPN app is on, and opens it with OK.
- **Easier to read:** high contrast, a text size setting, longer notes on screen, larger small labels and better screen reader support ([#290](https://github.com/Seagey/couch-tv/issues/290)). UK English is a language choice.
- **Scenes** can open a web address ([#198](https://github.com/Seagey/couch-tv/issues/198)).
- **A clean start:** black while the home starts, then one fade in.

### Phone remote and reminders
- Typing from the phone reaches a field while the TV's keyboard is open ([#409](https://github.com/Seagey/couch-tv/issues/409)), and a "Then press Enter" switch can run the search.
- Reminders can be typed as well as said ([#407](https://github.com/Seagey/couch-tv/issues/407)).

### Couch TV Setup
- The Windows steps say to unzip first: running it from inside the zip stops with a python312.dll error.
- Pairing gives a clear reason when the TV refuses a secure connection ([#199](https://github.com/Seagey/couch-tv/issues/199)).

Thanks to everyone who sent pull requests and reports this round. Designs made before this release look the same on the TV.
