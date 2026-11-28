"""Which apps are using the camera or microphone right now.

Windows records every use for its privacy settings page. Buddy only reads those
records; it never opens the camera or microphone itself.
"""

from __future__ import annotations

import logging
import re
import winreg
from typing import Callable, Iterable, NamedTuple

from buddy.models import MediaUse
from buddy.monitors import processes

log = logging.getLogger(__name__)

CONSENT = r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
CAPABILITIES = {"webcam": "camera", "microphone": "microphone"}
UNPACKAGED = "NonPackaged"  # ordinary desktop programs live under this key
STORE_NAMES = {
    "msteams": "Teams", "windowscamera": "Windows Camera", "whatsappdesktop": "WhatsApp",
    "windowssoundrecorder": "Sound Recorder", "skypeapp": "Skype",
}


class Record(NamedTuple):
    device: str
    key: str  # package name, or the program's path with "#" for "\"
    packaged: bool
    start: int  # Windows file times; stop is 0 while in use
    stop: int


def filetime_to_epoch(value: int) -> float:
    return value / 1e7 - 11_644_473_600


def _subkeys(key) -> list[str]:
    return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]


def _value(key, name: str) -> int:
    try:
        return int(winreg.QueryValueEx(key, name)[0])
    except (OSError, ValueError, TypeError):
        return -1


def _records_under(hive, path: str, device: str, packaged: bool) -> Iterable[Record]:
    try:
        base = winreg.OpenKey(hive, path)
    except OSError:
        return
    with base:
        for name in _subkeys(base):
            if name == UNPACKAGED:
                yield from _records_under(hive, f"{path}\\{name}", device, False)
                continue
            try:
                with winreg.OpenKey(base, name) as app:
                    yield Record(device, name, packaged, _value(app, "LastUsedTimeStart"),
                                 _value(app, "LastUsedTimeStop"))
            except OSError:
                continue


def read_records() -> list[Record]:
    return [record
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
            for capability, device in CAPABILITIES.items()
            for record in _records_under(hive, f"{CONSENT}\\{capability}", device, True)]


def app_label(key: str, packaged: bool) -> str:
    if not packaged:
        return processes.display_name(key.rsplit("#", 1)[-1])
    # "Publisher.AppName_hash" -> "App Name"
    name = key.split("_", 1)[0].rsplit(".", 1)[-1]
    return STORE_NAMES.get(name.lower()) or re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)


def active_uses(records: Iterable[Record], boot_time: float,
                running: Callable[[], set[str]]) -> tuple[MediaUse, ...]:
    """Records can be left "open" by a crash or power cut, so each must have
    started since the last boot, and a desktop program must still be running."""
    names: set[str] | None = None
    found = []
    for record in records:
        if record.stop != 0 or record.start <= 0:
            continue
        if filetime_to_epoch(record.start) < boot_time - 60:
            continue
        if not record.packaged:
            if names is None:
                names = running()
            if record.key.rsplit("#", 1)[-1].lower() not in names:
                continue
        use = MediaUse(record.device, app_label(record.key, record.packaged))
        if use not in found:
            found.append(use)
    return tuple(found)


def _running_names() -> set[str]:
    return {p.name.lower() for p in processes.list_processes()}


def current(boot_time: float) -> tuple[MediaUse, ...]:
    return active_uses(read_records(), boot_time, _running_names)
