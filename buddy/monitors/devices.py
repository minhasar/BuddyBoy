"""Devices that Device Manager would mark with a warning sign.

Uses the Windows configuration manager directly: far cheaper than asking WMI,
and no administrator rights needed.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from buddy.models import DeviceProblem

CR_SUCCESS = 0
PRESENT_ONLY = 0x00000100
DN_HAS_PROBLEM = 0x00000400
DESCRIPTION = 0x01
FRIENDLY_NAME = 0x0D

# Not faults: switched off on purpose, absent, or being removed.
HARMLESS_CODES = {22, 24, 29, 45, 47}

_cfg = ctypes.WinDLL("cfgmgr32")
_ULONG_P = ctypes.POINTER(wintypes.ULONG)
_cfg.CM_Get_Device_ID_List_SizeW.argtypes = [_ULONG_P, wintypes.LPCWSTR, wintypes.ULONG]
_cfg.CM_Get_Device_ID_ListW.argtypes = [
    wintypes.LPCWSTR, ctypes.c_void_p, wintypes.ULONG, wintypes.ULONG]
_cfg.CM_Locate_DevNodeW.argtypes = [
    ctypes.POINTER(wintypes.DWORD), wintypes.LPCWSTR, wintypes.ULONG]
_cfg.CM_Get_DevNode_Status.argtypes = [_ULONG_P, _ULONG_P, wintypes.DWORD, wintypes.ULONG]
_cfg.CM_Get_DevNode_Registry_PropertyW.argtypes = [
    wintypes.DWORD, wintypes.ULONG, _ULONG_P, ctypes.c_void_p, _ULONG_P, wintypes.ULONG]


def present_ids() -> list[str]:
    """Instance ids of every device currently present. Raises OSError."""
    for _ in range(3):  # the list can grow between the two calls
        length = wintypes.ULONG()
        if _cfg.CM_Get_Device_ID_List_SizeW(ctypes.byref(length), None, PRESENT_ONLY):
            break
        buffer = ctypes.create_unicode_buffer(length.value + 1024)
        if _cfg.CM_Get_Device_ID_ListW(None, buffer, len(buffer), PRESENT_ONLY) == CR_SUCCESS:
            text = ctypes.wstring_at(buffer, len(buffer))
            return [item for item in text.split("\0\0", 1)[0].split("\0") if item]
    raise OSError("Windows would not list the devices")


def node(device_id: str) -> int | None:
    handle = wintypes.DWORD()
    if _cfg.CM_Locate_DevNodeW(ctypes.byref(handle), device_id, 0) != CR_SUCCESS:
        return None
    return handle.value


def device_name(handle: int) -> str:
    for prop in (FRIENDLY_NAME, DESCRIPTION):
        buffer = ctypes.create_unicode_buffer(256)
        size = wintypes.ULONG(ctypes.sizeof(buffer))
        if _cfg.CM_Get_DevNode_Registry_PropertyW(
                handle, prop, None, buffer, ctypes.byref(size), 0) == CR_SUCCESS and buffer.value:
            return buffer.value
    return "An unnamed device"


def problem_code(handle: int) -> int | None:
    status, problem = wintypes.ULONG(), wintypes.ULONG()
    if _cfg.CM_Get_DevNode_Status(
            ctypes.byref(status), ctypes.byref(problem), handle, 0) != CR_SUCCESS:
        return None
    return problem.value if status.value & DN_HAS_PROBLEM else None


def problems() -> tuple[DeviceProblem, ...]:
    found = []
    for device_id in present_ids():
        handle = node(device_id)
        if handle is None:
            continue
        code = problem_code(handle)
        if code is not None and code not in HARMLESS_CODES:
            found.append(DeviceProblem(device_id, device_name(handle), code))
    return tuple(found)
