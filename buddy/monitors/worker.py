"""Background thread that takes snapshots so the animation never stutters."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

import psutil

from buddy.models import BatteryHealth, Snapshot
from buddy.monitors import battery, devices, hung, media, processes, recycle, system
from buddy.monitors.temperature import TemperatureReader
from buddy.monitors.volumes import VolumeReader

log = logging.getLogger(__name__)

BATTERY_HEALTH_SECONDS = 6 * 3600
ATTENTION_SECONDS = 30  # slow checks speed up while there is a bin/disk problem
TEMPERATURE_SECONDS = 10  # WMI queries cost more than the other probes
APP_MEMORY_SECONDS = 20  # per-app memory does not need watching more closely
DEVICE_SECONDS = 60
BETTER_TEMPERATURE_SECONDS = 600


def _safe(function, default=None):
    try:
        return function()
    except Exception:  # one broken sensor must not silence all the others
        log.exception("Probe %s failed", getattr(function, "__name__", function))
        return default


def _log_first_reading(snap: Snapshot) -> None:
    """One line in the log showing which sensors this PC offers."""
    battery_info = snap.battery
    health = battery_info.health if battery_info else None
    log.info(
        "First reading: %d drive(s), recycle bin %s, battery %s, battery health %s, "
        "temperature %s",
        len(snap.drives),
        "ok" if snap.recycle else "unavailable",
        "ok" if battery_info else "none",
        f"{health.percent:.0f}%" if health else "unavailable",
        f"from {snap.temperature.source}" if snap.temperature else "unavailable")


class MonitorWorker(threading.Thread):
    def __init__(
        self,
        get_settings: Callable[[], dict],
        on_snapshot: Callable[[Snapshot], None],
        work_dir: Path,
    ):
        super().__init__(name="buddy-monitor", daemon=True)
        self.get_settings = get_settings
        self.on_snapshot = on_snapshot
        self.work_dir = work_dir
        self.attention = False  # set by the UI while storage/bin warnings are active
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._force_slow = threading.Event()

    def refresh_now(self) -> None:
        self._force_slow.set()
        self._wake.set()

    def stop(self) -> None:
        self._stopping.set()
        self._wake.set()

    def run(self) -> None:
        try:
            import pythoncom

            pythoncom.CoInitialize()
        except ImportError:
            log.warning("pywin32 is missing: WMI readings are disabled")

        system.prime_cpu()
        temperature = TemperatureReader(self.get_settings().get("lhm_web_port", 8085))
        drives: tuple = ()
        recycle_bin = None
        health: BatteryHealth | None = None
        heat = None
        first = True
        top_app = None
        broken = None
        volume_reader = VolumeReader()
        next_slow = next_health = next_temperature = next_apps = next_devices = 0.0
        next_better_temperature = time.monotonic() + BETTER_TEMPERATURE_SECONDS

        self._wake.wait(1.0)  # let the first CPU average cover a real interval
        self._wake.clear()

        while not self._stopping.is_set():
            settings = self.get_settings()
            now = time.monotonic()

            forced = self._force_slow.is_set()
            self._force_slow.clear()
            if forced or now >= next_slow:
                drives = _safe(lambda: system.drives(settings["include_removable_drives"]), ())
                recycle_bin = _safe(recycle.query)
                interval = settings["slow_poll_seconds"]
                if self.attention:
                    interval = min(interval, ATTENTION_SECONDS)
                next_slow = now + interval

            level = _safe(battery.level)
            if level is not None:
                if forced or now >= next_health:
                    health = _safe(lambda: battery.health(self.work_dir)) or health
                    next_health = now + BATTERY_HEALTH_SECONDS
                level = battery.Battery(level.percent, level.plugged, level.charging, health)

            if now >= next_better_temperature:
                temperature.forget_source()
                next_better_temperature = now + BETTER_TEMPERATURE_SECONDS
            if now >= next_temperature:
                heat = _safe(temperature.read)
                next_temperature = now + TEMPERATURE_SECONDS - 0.5
            if forced or now >= next_apps:
                top_app = _safe(processes.biggest_app)
                next_apps = now + APP_MEMORY_SECONDS - 0.5
            if not settings["watch_devices"]:
                broken, next_devices = None, 0.0
            elif forced or now >= next_devices:
                broken = _safe(devices.problems)
                next_devices = now + DEVICE_SECONDS - 0.5

            memory = _safe(system.memory, (None, 0, 0))
            snapshot = Snapshot(
                monotonic=time.monotonic(),
                cpu=_safe(system.cpu_percent),
                ram=memory[0],
                ram_used=memory[1],
                ram_total=memory[2],
                drives=drives,
                battery=level,
                recycle=recycle_bin,
                temperature=heat,
                uptime=_safe(system.uptime_seconds),
                online=_safe(system.online) if settings["check_network"] else None,
                idle=_safe(system.idle_seconds, 0.0),
                top_app=top_app,
                media=_safe(lambda: media.current(psutil.boot_time()))
                if settings["watch_camera_mic"] else None,
                frozen=_safe(hung.hung_apps) if settings["watch_frozen_apps"] else None,
                devices=broken,
                volumes=_safe(volume_reader.read) if settings["watch_new_drives"] else None,
            )
            if self._stopping.is_set():
                break
            if first:
                first = False
                _log_first_reading(snapshot)
            self.on_snapshot(snapshot)

            # While Buddy is the only thing running, there is no need to rush.
            self._wake.wait(max(2, min(30, settings["poll_seconds"])))
            self._wake.clear()
