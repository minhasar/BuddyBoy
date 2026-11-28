"""Drives that are plugged in and readable, to notice new arrivals."""

from __future__ import annotations

import ctypes
import string
from ctypes import wintypes

import psutil

from buddy.models import Volume
from buddy.monitors.system import DRIVE_FIXED, DRIVE_REMOVABLE

_kernel32 = ctypes.WinDLL("kernel32")
_kernel32.GetLogicalDrives.restype = wintypes.DWORD
_kernel32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
_kernel32.GetVolumeInformationW.argtypes = [
    wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
    ctypes.c_void_p, ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD]


def _describe(root: str, removable: bool) -> Volume | None:
    """None if there is nothing readable (empty card slot, locked drive)."""
    label = ctypes.create_unicode_buffer(261)
    serial = wintypes.DWORD()
    if not _kernel32.GetVolumeInformationW(
            root, label, len(label), ctypes.byref(serial), None, None, None, 0):
        return None
    try:
        usage = psutil.disk_usage(root)
    except OSError:
        return None
    return Volume(root[:2], serial.value, label.value, usage.total, usage.free, removable)


class VolumeReader:
    """Fixed drives are described once, so sleeping disks are not woken every poll."""

    def __init__(self):
        self._fixed: dict[str, Volume] = {}

    def read(self) -> tuple[Volume, ...]:
        mask = _kernel32.GetLogicalDrives()
        found = []
        fixed: dict[str, Volume] = {}
        for index, letter in enumerate(string.ascii_uppercase):
            if not mask & (1 << index):
                continue
            root = f"{letter}:\\"
            kind = _kernel32.GetDriveTypeW(root)  # network and optical drives are skipped
            if kind == DRIVE_FIXED:
                volume = self._fixed.get(letter) or _describe(root, False)
                if volume:
                    fixed[letter] = volume
            elif kind == DRIVE_REMOVABLE:
                volume = _describe(root, True)
            else:
                continue
            if volume:
                found.append(volume)
        self._fixed = fixed
        return tuple(found)
