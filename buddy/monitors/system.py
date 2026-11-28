"""CPU, memory, drives, uptime, network and user idle time."""

from __future__ import annotations

import ctypes
import string
import time
from ctypes import wintypes

import psutil

from buddy.models import GB, Drive

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32 = ctypes.WinDLL("user32", use_last_error=True)

_kernel32.GetLogicalDrives.restype = wintypes.DWORD
_kernel32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
_kernel32.GetDriveTypeW.restype = wintypes.UINT
_kernel32.GetTickCount.restype = wintypes.DWORD

DRIVE_REMOVABLE = 2
DRIVE_FIXED = 3


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def prime_cpu() -> None:
    psutil.cpu_percent(interval=None)  # the first call always returns 0


def cpu_percent() -> float:
    """Average load since the previous call."""
    return psutil.cpu_percent(interval=None)


def memory() -> tuple[float, int, int]:
    mem = psutil.virtual_memory()
    return mem.percent, mem.total - mem.available, mem.total


def drives(include_removable: bool = False) -> tuple[Drive, ...]:
    """Local drives with letters. Network and optical drives are skipped."""
    wanted = {DRIVE_FIXED} | ({DRIVE_REMOVABLE} if include_removable else set())
    mask = _kernel32.GetLogicalDrives()
    result = []
    for index, letter in enumerate(string.ascii_uppercase):
        if not mask & (1 << index):
            continue
        root = f"{letter}:\\"
        if _kernel32.GetDriveTypeW(root) not in wanted:
            continue
        try:
            usage = psutil.disk_usage(root)
        except OSError:  # empty card reader, locked BitLocker volume, ...
            continue
        if usage.total < GB:  # tiny system/recovery partitions
            continue
        result.append(Drive(f"{letter}:", usage.total, usage.free))
    return tuple(result)


def uptime_seconds() -> float:
    # With Windows Fast Startup, "Shut down" does not reset this; "Restart" does.
    return max(0.0, time.time() - psutil.boot_time())


def idle_seconds() -> float:
    info = _LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not _user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    # Both counters are 32-bit milliseconds, so subtract modulo 2**32.
    return ((_kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0


def online() -> bool | None:
    """Asks Windows whether a connection exists. Sends no network traffic."""
    try:
        flags = wintypes.DWORD()
        return bool(ctypes.WinDLL("wininet").InternetGetConnectedState(ctypes.byref(flags), 0))
    except OSError:
        return None
