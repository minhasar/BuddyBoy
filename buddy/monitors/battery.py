"""Battery charge level, charging state and health."""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import xml.etree.ElementTree as ET
from ctypes import wintypes
from pathlib import Path

import psutil

from buddy.models import Battery, BatteryHealth
from buddy.monitors import wmi

log = logging.getLogger(__name__)

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FLAG_CHARGING = 8
FLAG_UNKNOWN = 255


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", wintypes.BYTE),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", wintypes.BYTE),
        ("SystemStatusFlag", wintypes.BYTE),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


def _charging_flag() -> bool | None:
    status = _SYSTEM_POWER_STATUS()
    if not ctypes.WinDLL("kernel32").GetSystemPowerStatus(ctypes.byref(status)):
        return None
    if status.BatteryFlag == FLAG_UNKNOWN:
        return None
    return bool(status.BatteryFlag & FLAG_CHARGING)


def level(health: BatteryHealth | None = None) -> Battery | None:
    """None on machines without a battery."""
    info = psutil.sensors_battery()
    if info is None:
        return None
    plugged = bool(info.power_plugged)
    charging = _charging_flag()
    if charging is None:
        charging = plugged
    return Battery(percent=float(info.percent), plugged=plugged, charging=charging, health=health)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _combine(readings: list[tuple[int, int, int]]) -> BatteryHealth | None:
    """Sum (design, full, cycles) over all batteries that report real numbers."""
    good = [r for r in readings if r[0] > 0 and r[1] > 0]
    if not good:
        return None
    cycles = max(r[2] for r in good)
    return BatteryHealth(
        design_mwh=sum(r[0] for r in good),
        full_mwh=sum(r[1] for r in good),
        cycles=cycles if cycles > 0 else None,  # 0 means "not reported"
    )


def parse_battery_report(xml_text: str | bytes) -> BatteryHealth | None:
    """Read the XML produced by `powercfg /batteryreport /xml`."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None

    def number(text) -> int:
        try:
            return int((text or "").strip())
        except ValueError:
            return 0

    readings = []
    for group in root:
        if _local(group.tag) != "Batteries":
            continue
        for node in group:
            fields = {_local(child.tag): child.text for child in node}
            readings.append((
                number(fields.get("DesignCapacity")),
                number(fields.get("FullChargeCapacity")),
                number(fields.get("CycleCount")),
            ))
    return _combine(readings)


def powercfg_path() -> str:
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "powercfg.exe")


def _health_from_powercfg(work_dir: Path) -> BatteryHealth | None:
    report = work_dir / "battery-health.xml"
    try:
        subprocess.run(
            [powercfg_path(), "/batteryreport", "/xml", "/output", str(report)],
            check=True, capture_output=True, timeout=60, creationflags=NO_WINDOW,
        )
        return parse_battery_report(report.read_bytes())
    except (OSError, subprocess.SubprocessError) as exc:
        log.info("powercfg battery report failed: %s", exc)
        return None
    finally:
        report.unlink(missing_ok=True)


def _health_from_wmi() -> BatteryHealth | None:
    try:
        design = [int(r.DesignedCapacity) for r in
                  wmi.query(r"root\wmi", "SELECT DesignedCapacity FROM BatteryStaticData")]
        full = [int(r.FullChargedCapacity) for r in
                wmi.query(r"root\wmi", "SELECT FullChargedCapacity FROM BatteryFullChargedCapacity")]
    except Exception as exc:  # pywin32 raises its own COM error types
        log.info("WMI battery query failed: %s", exc)
        return None
    try:
        cycles = [int(r.CycleCount) for r in
                  wmi.query(r"root\wmi", "SELECT CycleCount FROM BatteryCycleCount")]
    except Exception:
        cycles = []
    cycles += [0] * (len(design) - len(cycles))
    return _combine(list(zip(design, full, cycles)))


def health(work_dir: Path) -> BatteryHealth | None:
    """Slow (a second or more): call every few hours from a background thread."""
    return _health_from_powercfg(work_dir) or _health_from_wmi()
