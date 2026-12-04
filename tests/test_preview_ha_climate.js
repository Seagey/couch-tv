// The editor's picture of a smart home widget (widgets.js previewHa): the account's own air conditioning and heating picks
// show with their own names in the Aircon and Room card pictures, as the other smart home picks already do.
// Run: node tests/test_preview_ha_climate.js
const K = require("./web-widgets-kit");
const { ok, done } = K.counter("Preview climate");
const T = K.home(Date.UTC(2026, 10, 18, 9, 0));
const ha = T.W.kit.ha, kit = T.W.kit;
console.log("Running preview climate tests...");

const env = { demo: true, data: { previewPicks: { ac1: ["climate.hall_split", "climate.study"], ac2: [] } } };
const got = ha.haOf(env, { id: "ac1" });
ok(Array.isArray(got.rooms) && got.rooms.length === 2, "two rooms from two picks");
ok(got.rooms[0].entity === "climate.hall_split" && got.rooms[0].name === "Hall split", "the first keeps its own name");
ok(got.rooms[1].entity === "climate.study" && got.rooms[1].name === "Study", "the second keeps its own name");
ok(got.rooms.every((r) => r.ok === true && typeof r.target === "number" && Array.isArray(r.modes)), "with sample readings in Home Assistant's shape");
ok(got.info.climate.map((c) => c.name).join() === "Hall split,Study", "info.climate carries the names");
ok(got.controls && got.controls.length > 0, "the other sample readings stay");
ok(kit.roomsOf(env, { id: "ac1" }).map((r) => r.name).join() === "Hall split,Study", "the Aircon widget draws the same names");

const none = ha.haOf(env, { id: "ac2" });
ok(!none.rooms && !(none.info && none.info.climate), "no picks: the plain demo, no rooms");
ok(ha.haOf(env, { id: "other" }) === ha.haOf({ demo: true, data: {} }), "a widget with no picks gets the plain demo");
ok(!ha.haOf({ demo: true, data: {} }).rooms, "the demo itself is not changed");

const mixed = ha.haOf({ demo: true, data: { previewPicks: { m: ["climate.lounge", "light.porch"] } } }, { id: "m" });
ok(mixed.rooms.length === 1 && mixed.controls.length === 1 && mixed.controls[0].entity === "light.porch", "climate and lights together");
done();
