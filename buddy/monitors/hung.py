"""Apps that have stopped responding, as Windows itself judges it.

A window counts as hung after about five seconds without handling messages.
Buddy only reports it; closing anything is always up to you.
"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

import psutil

from buddy.monitors.processes import display_name

DWMWA_CLOAKED = 14
FRAME_HOST = "applicationframehost.exe"  # owns the windows of many Store apps

_user32 = ctypes.WinDLL("user32")
_dwmapi = ctypes.WinDLL("dwmapi")
_EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_EnumProc, wintypes.LPARAM]
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsHungAppWindow.argtypes = [wintypes.HWND]
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_dwmapi.DwmGetWindowAttribute.argtypes = [
    wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]


def _suspended(hwnd) -> bool:
    """Sleeping Store apps stay "visible" but are cloaked; they are not frozen."""
    cloaked = wintypes.DWORD()
    result = _dwmapi.DwmGetWindowAttribute(
        hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return result == 0 and bool(cloaked.value)


def _hung_windows() -> list[tuple[int, str]]:
    """(process id, title) of every visible window that is not responding."""
    found: list[tuple[int, str]] = []

    @_EnumProc
    def visit(hwnd, _lparam):
        if _user32.IsWindowVisible(hwnd) and _user32.IsHungAppWindow(hwnd) \
                and not _suspended(hwnd):
            title = ctypes.create_unicode_buffer(200)
            # Does not wait on the hung window: Windows keeps a copy of titles.
            _user32.GetWindowTextW(hwnd, title, 200)
            if title.value:
                process = wintypes.DWORD()
                _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process))
                found.append((process.value, title.value))
        return True

    _user32.EnumWindows(visit, 0)
    return found


def hung_apps() -> tuple[str, ...]:
    names = []
    for pid, title in _hung_windows():
        if pid == os.getpid():
            continue
        try:
            process_name = psutil.Process(pid).name()
        except psutil.Error:
            continue
        name = title[:40] if process_name.lower() == FRAME_HOST else display_name(process_name)
        if name not in names:
            names.append(name)
    return tuple(names)
