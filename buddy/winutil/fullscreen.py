"""Do Not Disturb detection: is a game, film or presentation filling the screen?"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

# SHQueryUserNotificationState values that mean "leave me alone".
QUNS_BUSY = 2
QUNS_RUNNING_D3D_FULL_SCREEN = 3
QUNS_PRESENTATION_MODE = 4
BUSY_STATES = {QUNS_BUSY, QUNS_RUNNING_D3D_FULL_SCREEN, QUNS_PRESENTATION_MODE}

GWL_STYLE = -16
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
MONITOR_DEFAULTTONEAREST = 2
SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                 "XamlExplorerHostIslandWindow", "Windows.UI.Core.CoreWindow"}


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


_user32 = ctypes.WinDLL("user32")
_shell32 = ctypes.WinDLL("shell32")
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.IsZoomed.argtypes = [wintypes.HWND]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
_user32.MonitorFromWindow.restype = wintypes.HMONITOR
_user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]


def covers(window: tuple[int, int, int, int], monitor: tuple[int, int, int, int]) -> bool:
    """Rectangles are (left, top, right, bottom)."""
    return (window[0] <= monitor[0] and window[1] <= monitor[1]
            and window[2] >= monitor[2] and window[3] >= monitor[3])


def _foreground_covers_monitor() -> bool:
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return False
    process = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process))
    if process.value == os.getpid():
        return False
    name = ctypes.create_unicode_buffer(256)
    _user32.GetClassNameW(hwnd, name, 256)
    if name.value in SHELL_CLASSES:
        return False
    # A window with a title bar is merely maximised, not full screen. The same
    # goes for custom-title-bar apps, which matters with an auto-hiding taskbar.
    style = _user32.GetWindowLongW(hwnd, GWL_STYLE)
    if style & WS_CAPTION == WS_CAPTION:
        return False
    if style & WS_THICKFRAME and _user32.IsZoomed(hwnd):
        return False
    rect = wintypes.RECT()
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    monitor = _user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    if not _user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return False
    m = info.rcMonitor
    return covers((rect.left, rect.top, rect.right, rect.bottom), (m.left, m.top, m.right, m.bottom))


def is_busy() -> bool:
    state = ctypes.c_int()
    if _shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0 and state.value in BUSY_STATES:
        return True
    return _foreground_covers_monitor()
