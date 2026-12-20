"""Every Home Assistant entity reaches the smart home list, and a widget never shows the wrong sensor.

A big Home Assistant on a Philips TV (12 Dec 2026): the list the TV, the home computer and Couch TV Setup made
was sorted by kind, then name, and cut at 400, so it stopped part way through the sensors (around "Livebox")
and left out every switch. sensor.salon_temperature_salon_temperature and switch.prise_1_prise could not be
found even by search, and the room temperature widgets that named them all showed the first sensor that was
picked (an inverter's solar power) instead.

Checks:
  1. bridge/smarthome.py and setup-app smarthome.py pickable() keep every entity of a home with 1,500 of them,
     sensors after "Livebox" and switches included;
  2. HomeAssistant.kt (the Android TV and Google TV app) lists as many, the same number as the Python copies;
  3. the page side, in node (tests/ha_entity_list_check.js): the search looks through all of them, a widget
     that names a sensor not picked says so instead of showing another, and units follow the entity.
Run: .venv/bin/python tests/test_ha_entity_list.py"""
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "bridge"))
sys.path.insert(0, os.path.join(ROOT, "setup-app"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def big_home():
    """1,500 entities, as /api/states gives them: a Livebox's many sensors first, then his rooms and plugs."""
    st = []
    for i in range(1100):
        st.append({"entity_id": "sensor.livebox_stat_%04d" % i, "state": "1", "attributes": {"friendly_name": "Livebox stat %04d" % i, "unit_of_measurement": "B"}})
    st.append({"entity_id": "sensor.inverter_pv_power", "state": "unavailable", "attributes": {"friendly_name": "Inverter PV Power", "unit_of_measurement": "W", "device_class": "power"}})
    st.append({"entity_id": "sensor.salon_temperature_salon_temperature", "state": "20.5", "attributes": {"friendly_name": "Salon Temperature", "unit_of_measurement": "°C", "device_class": "temperature"}})
    st.append({"entity_id": "sensor.salon_humidite_salon_humidite", "state": "54", "attributes": {"friendly_name": "Salon Humidité", "unit_of_measurement": "%", "device_class": "humidity"}})
    for i in range(395):
        st.append({"entity_id": "binary_sensor.motion_%03d" % i, "state": "off", "attributes": {"friendly_name": "Motion %03d" % i, "device_class": "motion"}})
    st.append({"entity_id": "switch.prise_1_prise", "state": "on", "attributes": {"friendly_name": "Prise 1"}})
    st.append({"entity_id": "switch.prise_2_prise", "state": "off", "attributes": {"friendly_name": "Prise 2"}})
    return st


WANTED = ("sensor.salon_temperature_salon_temperature", "sensor.salon_humidite_salon_humidite", "switch.prise_1_prise", "switch.prise_2_prise")


class EveryEntity(unittest.TestCase):
    def check(self, mod, label):
        states = big_home()
        got = mod.pickable(states)
        ids = [e["entity"] for e in got]
        self.assertEqual(len(ids), len(states), label + ": every entity listed, not cut at 400 (%d of %d)" % (len(ids), len(states)))
        for e in WANTED:
            self.assertIn(e, ids, label + ": " + e + " is in the list")
        units = {e["entity"]: e.get("unit") for e in got}
        self.assertEqual(units["sensor.salon_temperature_salon_temperature"], "°C", label + ": temperature keeps its own unit")
        self.assertEqual(units["sensor.salon_humidite_salon_humidite"], "%", label + ": humidity keeps %")
        self.assertEqual(units["sensor.inverter_pv_power"], "W", label + ": power keeps W")
        self.assertGreaterEqual(mod.MOST_LISTED, 5000, label + ": room for a big home")

    def test_bridge(self):
        self.check(load("bridge_smarthome_list", os.path.join(ROOT, "bridge", "smarthome.py")), "bridge/smarthome.py")

    def test_setup_app(self):
        from couchtv_setup import smarthome as sh
        self.check(sh, "setup-app smarthome.py")

    def test_bridge_save_keeps_a_late_sensor(self):
        """A tick of a sensor far down the list is kept by a save (the bridge only keeps ids it listed)."""
        sm = load("bridge_smarthome_save", os.path.join(ROOT, "bridge", "smarthome.py"))
        lst = sm.pickable(big_home())
        listed = {e["entity"] for e in lst}
        self.assertTrue(set(WANTED) <= listed, "the save allow list has his sensors and plugs")

    def test_android_app_lists_as_many(self):
        with open(os.path.join(ROOT, "tv-home", "android", "shared", "java", "app", "couchtv", "ha", "HomeAssistant.kt"), encoding="utf-8") as f:
            kt = f.read()
        m = re.search(r"const val MOST_LISTED = (\d+)", kt)
        self.assertIsNotNone(m, "HomeAssistant.kt names its MOST_LISTED")
        bridge = load("bridge_smarthome_kt", os.path.join(ROOT, "bridge", "smarthome.py"))
        self.assertEqual(int(m.group(1)), bridge.MOST_LISTED, "the TV app lists as many as the home computer")
        self.assertIn("JSONArray(out.take(MOST_LISTED))", kt, "pickable() cuts at MOST_LISTED, nowhere else")
        self.assertNotIn("take(400)", kt)


class PageSide(unittest.TestCase):
    def test_node_checks(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        r = subprocess.run([node, os.path.join(HERE, "ha_entity_list_check.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("checks passed", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
