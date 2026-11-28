"""Configuration, parsers and Windows glue. Nothing here changes the machine."""

import ctypes
import json
import sys
from pathlib import Path

import pytest

from buddy import config
from buddy.monitors import battery, recycle, temperature
from buddy.winutil.fullscreen import covers
from buddy.winutil.sound import CUES, RATE, synthesize

REPORT = """<?xml version="1.0" encoding="utf-8"?>
<BatteryReport xmlns="http://schemas.microsoft.com/battery/2012">
  <Batteries>
    <Battery><Id>A</Id><DesignCapacity>50000</DesignCapacity>
      <FullChargeCapacity>40000</FullChargeCapacity><CycleCount>312</CycleCount></Battery>
    <Battery><Id>B</Id><DesignCapacity>10000</DesignCapacity>
      <FullChargeCapacity>8000</FullChargeCapacity><CycleCount>0</CycleCount></Battery>
  </Batteries>
</BatteryReport>"""


def test_battery_report_parsing():
    health = battery.parse_battery_report(REPORT)
    assert (health.design_mwh, health.full_mwh, health.cycles) == (60000, 48000, 312)
    assert health.percent == 80


@pytest.mark.parametrize("text", ["", "not xml", "<BatteryReport/>",
                                  "<R><Batteries><Battery/></Batteries></R>"])
def test_battery_report_without_data(text):
    assert battery.parse_battery_report(text) is None


def test_cpu_sensor_choice():
    sensors = [("/gpu-nvidia/0", "GPU Core", 70.0), ("/intelcpu/0", "CPU Core #1", 66.0),
               ("/intelcpu/0", "CPU Package", 61.0),
               ("/intelcpu/0", "CPU Core #1 Distance to TjMax", 99.0)]
    assert temperature.pick_cpu_sensor(sensors) == 61.0
    assert temperature.pick_cpu_sensor(sensors[:1]) is None


def test_lhm_web_json():
    tree = {"Text": "root", "Children": [{"Text": "Ryzen", "Children": [
        {"Text": "Core (Tctl/Tdie)", "SensorId": "/amdcpu/0/temperature/2", "Value": "55,5 °C"},
        {"Text": "CPU Total", "SensorId": "/amdcpu/0/load/0", "Value": "9 %"}]}]}
    assert temperature.parse_lhm_json(tree) == 55.5


def test_temperature_reader_survives_failing_sources():
    reader = temperature.TemperatureReader(0)

    def broken():
        raise RuntimeError("no WMI here")

    reader.sources = [("broken", broken), ("works", lambda: 42.0)]
    assert reader.read().source == "works"


def test_settings_round_trip(tmp_path):
    path = tmp_path / "buddy.json"
    store = config.Store.load(path)
    store.settings["thresholds"]["ram"]["warn"] = 70
    store.state["snoozes"]["ram"] = {"until": 5, "severity": 1}
    store.save()
    again = config.Store.load(path)
    assert again.settings["thresholds"]["ram"]["warn"] == 70
    assert again.state["snoozes"]["ram"]["until"] == 5


def test_bad_values_fall_back_to_defaults(tmp_path):
    path = tmp_path / "buddy.json"
    path.write_text(json.dumps({"settings": {"sound": "yes", "thresholds": {"ram": 5}}}))
    settings = config.Store.load(path).settings
    assert settings["sound"] is True
    assert settings["thresholds"]["ram"] == {"warn": 80, "crit": 92}


def test_corrupt_file_is_set_aside(tmp_path):
    path = tmp_path / "buddy.json"
    path.write_text("{ not json")
    assert config.Store.load(path).settings["sound"] is True
    assert path.with_suffix(".json.bad").exists()


def test_default_thresholds_match_the_spec_and_validate():
    t = config.DEFAULT_SETTINGS["thresholds"]
    assert config.validate_thresholds(t) == []
    assert (t["cpu"]["warn"], t["cpu"]["warn_seconds"], t["cpu"]["crit"],
            t["cpu"]["crit_seconds"]) == (85, 60, 95, 120)
    assert t["disk_free"] == {"warn": 15, "crit": 5}
    bad = json.loads(json.dumps(t))
    bad["disk_free"] = {"warn": 5, "crit": 15}
    bad["ram"] = {"warn": 90, "crit": 80}
    assert len(config.validate_thresholds(bad)) == 2


def test_recycle_structure_matches_windows():
    expected = 24 if ctypes.sizeof(ctypes.c_void_p) == 8 else 20
    assert ctypes.sizeof(recycle.SHQUERYRBINFO) == expected


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_recycle_query_reads_the_real_bin():
    info = recycle.query()
    assert info is not None and info.size >= 0 and info.items >= 0


def test_fullscreen_geometry():
    monitor = (0, 0, 1920, 1080)
    assert covers((0, 0, 1920, 1080), monitor)
    assert covers((-8, -8, 1928, 1088), monitor)
    assert not covers((0, 0, 1920, 1040), monitor)


def test_no_symbols_that_pull_in_fallback_fonts():
    """A single glyph missing from Segoe UI cost about 60 MB of memory."""
    allowed = set("°×…")
    package = Path(config.__file__).parent
    odd = {(path.name, char) for path in package.rglob("*.py")
           for char in path.read_text(encoding="utf-8")
           if ord(char) > 127 and char not in allowed}
    assert odd == set()


def test_sound_cues_are_short():
    for notes in CUES.values():
        assert 0 < len(synthesize(notes)) <= 2 * RATE
