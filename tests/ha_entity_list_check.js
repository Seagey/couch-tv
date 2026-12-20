// The JavaScript half of tests/test_ha_entity_list.py (run by it, or alone: node tests/ha_entity_list_check.js).
// A big Home Assistant on a Philips TV (12 Dec 2026): the room temperature sensors and the plugs were never in the
// smart home list, and several room temperature widgets all showed one solar reading. Checks, without a browser:
//   1. ha-picks.js shown(): a search looks through every entity the TV hands over, by name and by entity id; ticked
//      ones always show; the rest stop at SHOWN with a count of how many more a search would find;
//   2. widgets.js sensorPick(): a widget that names a sensor not picked on this TV says so, and never shows another
//      sensor (or its name) in that place; a widget that names none still shows the first one picked;
//   3. widgets.js sampleSensor(): the editor's sample for a humidity sensor is in % with no degree sign, power in W,
//      energy in kWh, a temperature in °C; on the TV the unit is the entity's own, a humidity reading never gets "°".
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const web = path.join(__dirname, "../tv-home/web");
let n = 0;
const ok = (c, m) => { assert.ok(c, m); n++; };

// ---- 1. ha-picks.js ----
const box = {};
vm.createContext(box);
box.window = box;
vm.runInContext(fs.readFileSync(path.join(web, "ha-picks.js"), "utf8"), box);
const HP = box.HaPicks;
// a home like his: hundreds of sensors before "Salon", sorted by kind then name as the TV sends them
const list = [];
for (let i = 0; i < 900; i++) list.push({ entity: "sensor.livebox_stat_" + String(i).padStart(3, "0"), name: "Livebox stat " + String(i).padStart(3, "0"), unit: "B" });
list.push({ entity: "sensor.inverter_pv_power", name: "Inverter PV Power", unit: "W" });
list.push({ entity: "sensor.salon_temperature_salon_temperature", name: "Salon Temperature", unit: "°C" });
list.push({ entity: "sensor.salon_humidite_salon_humidite", name: "Salon Humidité", unit: "%" });
for (let i = 0; i < 300; i++) list.push({ entity: "switch.extra_" + i, name: "Extra " + i });
list.push({ entity: "switch.prise_1_prise", name: "Prise 1" });
const sensors = HP.GROUPS.filter((g) => g[0] === "sensors")[0], controls = HP.GROUPS.filter((g) => g[0] === "controls")[0];
ok(HP.SHOWN > 0 && HP.SHOWN <= 100, "a group shows a handful at a time: " + HP.SHOWN);
let r = HP.shown(HP.have(list, sensors), [], "");
ok(r.rows.length === HP.SHOWN && r.more === HP.have(list, sensors).length - HP.SHOWN, "no search: the first few and a count of the rest (" + r.rows.length + " + " + r.more + ")");
r = HP.shown(HP.have(list, sensors), [], "sensor.salon_temperature_salon_temperature");
ok(r.rows.length === 1 && r.rows[0].entity === "sensor.salon_temperature_salon_temperature" && r.more === 0, "the search finds sensor.salon_temperature_salon_temperature by its entity id");
r = HP.shown(HP.have(list, sensors), [], "Salon temp");
ok(r.rows.length === 1 && r.rows[0].name === "Salon Temperature", "and by its name, any case");
r = HP.shown(HP.have(list, controls), [], "switch.prise_1_prise");
ok(r.rows.length === 1 && r.rows[0].entity === "switch.prise_1_prise", "the plug switch.prise_1_prise is found among the switches");
r = HP.shown(HP.have(list, sensors), ["sensor.salon_humidite_salon_humidite"], "");
ok(r.rows.some((e) => e.entity === "sensor.salon_humidite_salon_humidite") && r.rows.length === HP.SHOWN, "a ticked sensor past the first few still shows, in the list's own order");
ok(r.rows.map((e) => e.entity).join() === HP.have(list, sensors).filter((e, i) => i < HP.SHOWN - 1 || e.entity === "sensor.salon_humidite_salon_humidite").map((e) => e.entity).join(), "order kept: the list's order, the ticked one where it belongs");
r = HP.shown(HP.have(list, sensors), [], "livebox");
ok(r.rows.length === HP.SHOWN && r.more === 900 - HP.SHOWN, "a broad search says how many more match: " + r.more);
r = HP.shown(HP.have(list, sensors), [], "nothing like this");
ok(r.rows.length === 0 && r.more === 0, "no match: nothing");

// ---- 2 and 3. widgets.js ----
const noop = () => {};
const fakeEl = () => ({ style: {}, classList: { add: noop, remove: noop, toggle: noop, contains: () => false }, setAttribute: noop, getAttribute: () => null, appendChild: noop, addEventListener: noop, querySelector: () => null, querySelectorAll: () => [] });
const sb = {
  location: { search: "", origin: "http://tv", href: "http://tv/" }, navigator: { userAgent: "node" },
  document: Object.assign(fakeEl(), { documentElement: fakeEl(), body: fakeEl(), head: fakeEl(), createElement: fakeEl, createElementNS: fakeEl, createTextNode: fakeEl, getElementById: () => null, fonts: null, hidden: false }),
  setTimeout: () => 0, clearTimeout: noop, setInterval: () => 0, clearInterval: noop, requestAnimationFrame: noop, console,
  innerWidth: 1920, innerHeight: 1080, Date, Math, JSON
};
sb.window = sb;
sb.addEventListener = noop;
vm.createContext(sb);
for (const f of ["widget-caps.js", "widgets.js"]) vm.runInContext(fs.readFileSync(path.join(web, f), "utf8"), sb, { filename: f });
const K = sb.CouchWidgets && sb.CouchWidgets.kit && sb.CouchWidgets.kit.ha;
ok(K && typeof K.sensorPick === "function", "widgets.js hands out sensorPick");
// what smarthome.js live() hands over on his TV: the solar reading picked, the room temperatures not (they were never listed)
const ha = { info: { sensors: [{ entity: "sensor.inverter_pv_power", name: "Inverter PV Power" }] },
  sensors: [{ entity: "sensor.inverter_pv_power", name: "Inverter PV Power", ok: false }] };
const env = { data: { ha } };
const w = (opts) => ({ id: "t1", kind: "sensor", opts });
let p = K.sensorPick(env, w({ reading: "sensor.salon_temperature_salon_temperature", label: "Salon" }));
ok(p && p.missing && p.entity === "sensor.salon_temperature_salon_temperature", "a named sensor not picked here is missing, not swapped: " + JSON.stringify(p));
ok(p.name === "Salon" && !/Inverter/.test(JSON.stringify(p)), "it keeps the design's own heading and never the solar reading's name: " + p.name);
p = K.sensorPick(env, w({ reading: "sensor.salon_temperature_salon_temperature" }));
ok(p.missing && p.name === "Salon temperature salon temperature", "no heading: the entity id in words: " + p.name);
ok(typeof K.SENSOR_MISSING === "string" && /not picked in Smart home/.test(K.SENSOR_MISSING), "the words it shows: " + K.SENSOR_MISSING);
p = K.sensorPick(env, w({}));
ok(p && !p.missing && p.entity === "sensor.inverter_pv_power", "a widget that names no sensor still shows the first one picked");
p = K.sensorPick(env, w({ reading: "sensor.inverter_pv_power" }));
ok(p && !p.missing && p.entity === "sensor.inverter_pv_power", "a named sensor that is picked shows itself");
p = K.sensorPick({ data: { ha: { info: { sensors: [] }, sensors: [] } } }, w({ reading: "sensor.salon_temperature_salon_temperature" }));
ok(p === null, "nothing picked at all: the setup card, as before");
p = K.sensorPick({ demo: true, data: {} }, w({ reading: "sensor.salon_temperature_salon_temperature" }));
ok(p && !p.missing, "the designer's own picture still fills in a sample");
// units: the TV shows the entity's own unit, so a humidity sensor in % has no degree sign
ok(K.sensorText({ ok: true, num: 21.46, unit: "°C" }, {}).join("|") === "21.5°|", "a temperature: 21.5°");
ok(K.sensorText({ ok: true, num: 55, unit: "%" }, {}).join("|") === "55|%", "a humidity: 55 %, no degree sign");
ok(K.sensorText({ ok: true, num: 1250, unit: "W" }, {}).join("|") === "1250|W", "power: W");
ok(K.sensorText({ ok: true, num: 12.6, unit: "kWh" }, {}).join("|") === "12.6|kWh", "energy: kWh");
// the editor's sample by the words in the entity id
const S = K.sampleSensor;
ok(typeof S === "function", "widgets.js hands out sampleSensor");
ok(S("sensor.salon_humidite_salon_humidite").join("|") === "55|%|humidity", "a humidity sample is in %: " + S("sensor.salon_humidite_salon_humidite"));
ok(S("sensor.bathroom_humidity").join("|") === "55|%|humidity", "sensor.bathroom_humidity: %");
ok(S("sensor.inverter_pv_power").join("|") === "1250|W|power", "a power sample is in W");
ok(S("sensor.solar_energy_today").join("|") === "12.6|kWh|energy", "an energy sample is in kWh");
ok(S("sensor.salon_temperature_salon_temperature").join("|") === "23.4|°C|temperature", "a temperature sample is in °C");
ok(S("sensor.cinema_temp")[1] === "°C", "a name with nem in it is not humidity");

console.log("ha_entity_list_check: " + n + " checks passed");
