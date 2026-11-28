"""CPU temperature, when anything on the machine is willing to report it.

Windows has no standard, non-administrator CPU temperature API, so sources are
tried from best to worst:

1. LibreHardwareMonitor / OpenHardwareMonitor sensors published through WMI
2. LibreHardwareMonitor's Remote Web Server on this PC (127.0.0.1 only)
3. The ACPI thermal zone (a motherboard reading, not always the CPU)
"""

from __future__ import annotations

import json
import logging
import re
import time

from buddy.models import Temperature
from buddy.monitors import wmi

log = logging.getLogger(__name__)

RETRY_SECONDS = 600  # how long to wait before probing again after finding nothing
PREFERRED = ("cpu package", "core (tctl/tdie)", "tctl", "cpu cores", "core average", "core max")


def _plausible(value: float) -> bool:
    return 1.0 < value < 125.0


def pick_cpu_sensor(sensors: list[tuple[str, str, float]]) -> float | None:
    """Choose from (parent identifier, sensor name, value) tuples."""
    cpu = [(name.lower(), value) for parent, name, value in sensors
           if "cpu" in parent.lower() and _plausible(value) and "distance" not in name.lower()]
    for wanted in PREFERRED:
        for name, value in cpu:
            if wanted in name:
                return value
    return max((value for _, value in cpu), default=None)


def _from_monitor_wmi(namespace: str) -> float | None:
    rows = wmi.query(namespace, "SELECT Parent, Name, Value FROM Sensor WHERE SensorType='Temperature'")
    return pick_cpu_sensor([(str(r.Parent), str(r.Name), float(r.Value)) for r in rows])


def parse_lhm_json(tree: dict) -> float | None:
    sensors: list[tuple[str, str, float]] = []

    def walk(node: dict) -> None:
        sensor_id = str(node.get("SensorId", ""))
        if "/temperature/" in sensor_id:
            match = re.match(r"\s*(-?\d+(?:[.,]\d+)?)\s*°C", str(node.get("Value", "")))
            if match:
                sensors.append((sensor_id, str(node.get("Text", "")),
                                float(match.group(1).replace(",", "."))))
        for child in node.get("Children", []):
            walk(child)

    walk(tree)
    return pick_cpu_sensor(sensors)


def _from_lhm_web(port: int) -> float | None:
    from http.client import HTTPConnection  # lazy: rarely needed

    connection = HTTPConnection("127.0.0.1", port, timeout=0.5)
    try:
        connection.request("GET", "/data.json")
        response = connection.getresponse()
        if response.status != 200:
            return None
        return parse_lhm_json(json.loads(response.read(2_000_000)))
    finally:
        connection.close()


def _from_thermal_zone() -> float | None:
    rows = wmi.query(
        r"root\cimv2",
        "SELECT HighPrecisionTemperature, Temperature FROM "
        "Win32_PerfFormattedData_Counters_ThermalZoneInformation",
    )
    values = []
    for row in rows:
        kelvin = float(row.HighPrecisionTemperature or 0) / 10 or float(row.Temperature or 0)
        celsius = kelvin - 273.15
        if _plausible(celsius):
            values.append(celsius)
    return max(values, default=None)


class TemperatureReader:
    """Remembers which source worked so the others are not probed every time."""

    def __init__(self, lhm_port: int = 8085):
        sources = [
            ("LibreHardwareMonitor", lambda: _from_monitor_wmi(r"root\LibreHardwareMonitor")),
            ("OpenHardwareMonitor", lambda: _from_monitor_wmi(r"root\OpenHardwareMonitor")),
        ]
        if lhm_port:
            sources.append(("LibreHardwareMonitor", lambda: _from_lhm_web(lhm_port)))
        sources.append(("thermal zone", _from_thermal_zone))
        self.sources = sources
        self._current = None
        self._retry_at = 0.0

    def read(self) -> Temperature | None:
        if self._current is not None:
            reading = self._try(self._current)
            if reading is not None:
                return reading
            self._current = None
        if time.monotonic() < self._retry_at:
            return None
        for source in self.sources:
            reading = self._try(source)
            if reading is not None:
                self._current = source
                return reading
        self._retry_at = time.monotonic() + RETRY_SECONDS
        return None

    def forget_source(self) -> None:
        self._current = None
        self._retry_at = 0.0

    @staticmethod
    def _try(source) -> Temperature | None:
        name, reader = source
        try:
            value = reader()
        except Exception as exc:  # COM errors, refused connections, bad JSON
            log.debug("Temperature source %s unavailable: %s", name, exc)
            return None
        return None if value is None else Temperature(round(value, 1), name)
