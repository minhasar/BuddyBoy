"""Recycle Bin size and item count through the Windows shell API."""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes

from buddy.models import RecycleBin

log = logging.getLogger(__name__)

SHERB_NOCONFIRMATION = 0x00000001
E_UNEXPECTED = 0x8000FFFF  # returned when the bin is already empty


class SHQUERYRBINFO(ctypes.Structure):
    # shellapi.h packs this structure to 1 byte on 32-bit Windows only.
    if ctypes.sizeof(ctypes.c_void_p) == 4:
        _pack_ = 1
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("i64Size", ctypes.c_int64),
        ("i64NumItems", ctypes.c_int64),
    ]


_shell32 = ctypes.WinDLL("shell32")
_shell32.SHQueryRecycleBinW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(SHQUERYRBINFO)]
_shell32.SHQueryRecycleBinW.restype = ctypes.c_long
_shell32.SHEmptyRecycleBinW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.DWORD]
_shell32.SHEmptyRecycleBinW.restype = ctypes.c_long


def query() -> RecycleBin | None:
    """Totals across all drives, or None if Windows would not say."""
    info = SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(info)
    result = _shell32.SHQueryRecycleBinW(None, ctypes.byref(info))
    if result != 0:
        log.debug("SHQueryRecycleBinW failed: 0x%08X", result & 0xFFFFFFFF)
        return None
    return RecycleBin(size=info.i64Size, items=info.i64NumItems)


def empty(hwnd: int | None = None) -> tuple[bool, str]:
    """PERMANENTLY deletes everything in the Recycle Bin.

    Only call this after the user has confirmed in Buddy's own dialog; that is
    why Windows' second confirmation is suppressed. Blocks until finished, so
    run it off the UI thread. Windows shows its normal progress window.
    """
    result = _shell32.SHEmptyRecycleBinW(hwnd, None, SHERB_NOCONFIRMATION) & 0xFFFFFFFF
    if result in (0, E_UNEXPECTED):
        return True, ""
    return False, f"Windows could not empty the bin (error 0x{result:08X})."
