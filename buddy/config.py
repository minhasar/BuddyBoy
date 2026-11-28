"""Settings and state, persisted together in one JSON file."""

from __future__ import annotations

import copy
import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

FILE_NAME = "buddy.json"

DEFAULT_SETTINGS: dict = {
    "thresholds": {
        "cpu": {"warn": 85, "warn_seconds": 60, "crit": 95, "crit_seconds": 120},
        "ram": {"warn": 80, "crit": 92},  # only used with ram_total_alerts
        "ram_app_gb": {"warn": 5.0},
        "disk_free": {"warn": 15, "crit": 5},
        "battery_level": {"warn": 20, "crit": 10},
        "battery_health": {"warn": 70, "crit": 50},
        "bin_size_gb": {"warn": 2.0, "crit": 10.0},
        "bin_items": {"warn": 500},
        "temperature": {"warn": 80, "crit": 90},
        "uptime_days": {"warn": 7, "crit": 14},
    },
    "ram_total_alerts": False,  # memory alerts are per app unless this is on
    "poll_seconds": 5,
    "slow_poll_seconds": 180,
    "alert_cooldown_minutes": 15,
    "sound": True,
    "auto_dnd": True,
    "walk": True,
    "drop_to_floor": True,
    "scale": 1.0,
    "check_uptime": True,
    "check_network": False,
    "include_removable_drives": False,
    "daily_summary": True,
    "daily_summary_time": "18:00",
    "lhm_web_port": 8085,
    "name_culprit": True,
    "break_reminders": True,
    "break_after_minutes": 60,
    "break_length_minutes": 5,
    "battery_care": True,
    "battery_care_hours": 48,
    "chores": True,
    "chore_minutes": 3,
    "naps": True,
    "nap_after_seconds": 60,
    "chattiness": "normal",  # "quiet", "normal" or "chatty"
    "watch_pointer": True,
    "watch_distance_cm": 2,
    "watch_camera_mic": True,
    "watch_new_drives": True,
    "watch_frozen_apps": True,
    "watch_devices": True,
    "frozen_after_seconds": 8,  # on top of the ~5 s Windows takes to call it hung
    "ignored_media_apps": [],
    "ignored_devices": [],
    "screenshot_folder": "",  # empty means Pictures\Buddy Screenshots
    "hobbies": True,
    "painting": True,
    "paintings_per_day": 3,
    "paintings_folder": "",  # empty means Pictures\Buddy Paintings
    "weather_city": "",  # empty means no weather and no internet use for it
    "skin": "classic",  # a key from buddy.ui.character.SKINS
    "topper": "sprout",  # a key from buddy.ui.character.TOPPERS
    "seasonal_skin": False,  # overrides "skin" with buddy.seasons.seasonal_skin
}

DEFAULT_STATE: dict = {
    "position_x": None,
    "visible": True,
    "snoozes": {},
    "today": {"date": "", "warnings": {}, "observed_seconds": 0},
    "streak_days": 0,
    "summary_shown_date": "",
    "paintings": {"date": "", "count": 0},
    "battery_care": {"since": 0, "last_seen": 0, "unplugged_since": 0, "last_nudge": 0},
    "reminders": [],  # [{"id", "text", "when"}, ...] - see buddy.reminders
}


def data_dir() -> Path:
    """Folder for the JSON file, log, sounds and battery report.

    This is deliberately not under %APPDATA%: the Microsoft Store build of
    Python silently redirects AppData writes into a private folder that other
    programs (such as your web browser) cannot open.
    """
    override = os.environ.get("BUDDY_HOME")
    path = Path(override) if override else Path.home() / ".buddy"
    path.mkdir(parents=True, exist_ok=True)
    return path


def merge_defaults(defaults, loaded):
    """Overlay `loaded` on `defaults`, dropping values of the wrong type."""
    if isinstance(defaults, dict):
        if not isinstance(loaded, dict):
            return copy.deepcopy(defaults)
        if not defaults:  # free-form mapping such as snoozes
            return copy.deepcopy(loaded)
        return {k: merge_defaults(v, loaded.get(k, v)) for k, v in defaults.items()}
    if defaults is None:
        return copy.deepcopy(loaded)
    if isinstance(defaults, bool):
        return loaded if isinstance(loaded, bool) else defaults
    if isinstance(defaults, (int, float)):
        if isinstance(loaded, (int, float)) and not isinstance(loaded, bool):
            return loaded
        return defaults
    return copy.deepcopy(loaded) if isinstance(loaded, type(defaults)) else copy.deepcopy(defaults)


# Thresholds where a *smaller* reading is worse.
LOWER_IS_WORSE = {"disk_free", "battery_level", "battery_health"}

THRESHOLD_NAMES = {
    "cpu": "CPU", "ram": "Total memory", "ram_app_gb": "Memory used by one app",
    "disk_free": "Drive free space", "battery_level": "Battery level",
    "battery_health": "Battery health", "bin_size_gb": "Recycle Bin size",
    "bin_items": "Recycle Bin items", "temperature": "Temperature", "uptime_days": "Uptime",
}


def validate_thresholds(thresholds: dict) -> list[str]:
    """Human-readable problems; an empty list means the values make sense."""
    problems = []
    for key, values in thresholds.items():
        if "crit" not in values:
            continue
        name = THRESHOLD_NAMES.get(key, key)
        if key in LOWER_IS_WORSE:
            if values["crit"] >= values["warn"]:
                problems.append(f"{name}: critical must be lower than warning.")
        elif values["crit"] <= values["warn"]:
            problems.append(f"{name}: critical must be higher than warning.")
    return problems


class Store:
    """In-memory settings and state with atomic saves."""

    def __init__(self, path: Path | None, settings: dict, state: dict):
        self.path = path  # None means "never write" (demo mode, tests)
        self.settings = settings
        self.state = state
        self._last_written: str | None = None

    @classmethod
    def in_memory(cls) -> "Store":
        return cls(None, copy.deepcopy(DEFAULT_SETTINGS), copy.deepcopy(DEFAULT_STATE))

    @classmethod
    def load(cls, path: Path | None = None) -> "Store":
        path = path or data_dir() / FILE_NAME
        raw: dict = {}
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise ValueError("top level is not an object")
            except (OSError, ValueError) as exc:
                log.warning("Could not read %s (%s); using defaults", path, exc)
                try:
                    os.replace(path, path.with_suffix(".json.bad"))
                except OSError:
                    pass
                raw = {}
        return cls(
            path,
            merge_defaults(DEFAULT_SETTINGS, raw.get("settings", {})),
            merge_defaults(DEFAULT_STATE, raw.get("state", {})),
        )

    def save(self) -> None:
        if self.path is None:
            return
        text = json.dumps({"settings": self.settings, "state": self.state}, indent=2)
        if text == self._last_written:
            return
        tmp = self.path.with_suffix(".json.tmp")
        try:
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, self.path)
            self._last_written = text
        except OSError as exc:
            log.warning("Could not save %s: %s", self.path, exc)
