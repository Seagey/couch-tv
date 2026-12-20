## Couch TV 0.13.39 (not released yet: lines for the next release)

### Smart home
- **Every Home Assistant device in the list:** a big Home Assistant was cut off at 400 things, part way through its sensors, and switches never showed, so a room temperature or a plug could not be found even by search. Now every one is there. Each group shows the ticked ones and the first 60, and the search finds the rest by name or by entity id (for example sensor.living_room_temperature).
- **A Sensor widget shows only its own sensor:** a widget that names a sensor not picked in Smart home on this TV now says so, instead of showing the first sensor that was picked under its heading. A widget that names none still shows the first one.
- **Units:** the editor's sample for a humidity sensor is in %, power in W and energy in kWh, not °C. On the TV the unit always comes from Home Assistant.
