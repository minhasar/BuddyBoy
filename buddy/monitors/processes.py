"""Which app is using the CPU or memory.

The biggest memory user is checked every few seconds for the per-app alert; CPU
is only measured when Buddy is about to talk about it. Nothing here ends or
changes a process.

Every process is read with a single Windows call (the one Task Manager relies
on). Asking about processes one at a time took about 300 ms of CPU per check.
"""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import NamedTuple

import psutil

from buddy.models import Culprit

MIN_CPU_SHARE = 10.0  # percent of the whole machine
MIN_RAM_BYTES = 500 * 1024 ** 2
MIN_RAM_FRACTION = 0.03

SYSTEM_PROCESS_INFORMATION_CLASS = 5
STATUS_INFO_LENGTH_MISMATCH = 0xC0000004

# Windows internals that the user cannot close, so naming them would not help.
IGNORED = {"system idle process", "system", "registry", "memory compression", "memcompression",
           "secure system"}

# Processes that host other people's code: grouping them would invent an "app".
SHARED_HOSTS = {"svchost", "msedgewebview2", "dllhost", "runtimebroker", "conhost"}

FRIENDLY = {
    "chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "brave": "Brave",
    "code": "VS Code", "devenv": "Visual Studio", "ms-teams": "Teams", "teams": "Teams",
    "outlook": "Outlook", "winword": "Word", "excel": "Excel", "powerpnt": "PowerPoint",
    "msmpeng": "Windows Defender", "searchindexer": "Windows Search",
    "tiworker": "Windows Update", "svchost": "Windows services", "explorer": "File Explorer",
    "vmmem": "A virtual machine", "vmmemwsl": "WSL", "msedgewebview2": "A web view",
}


class Process(NamedTuple):
    pid: int
    name: str
    memory: int  # private working set in bytes: Task Manager's "Memory" column
    cpu_seconds: float


class _UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT),
                ("Buffer", ctypes.c_void_p)]


class _PROCESS_INFORMATION(ctypes.Structure):
    """The start of SYSTEM_PROCESS_INFORMATION; entries are variably sized."""

    _fields_ = [
        ("NextEntryOffset", wintypes.ULONG),
        ("NumberOfThreads", wintypes.ULONG),
        ("WorkingSetPrivateSize", ctypes.c_int64),
        ("HardFaultCount", wintypes.ULONG),
        ("NumberOfThreadsHighWatermark", wintypes.ULONG),
        ("CycleTime", ctypes.c_uint64),
        ("CreateTime", ctypes.c_int64),
        ("UserTime", ctypes.c_int64),  # 100 ns units
        ("KernelTime", ctypes.c_int64),
        ("ImageName", _UNICODE_STRING),
        ("BasePriority", wintypes.LONG),
        ("UniqueProcessId", ctypes.c_void_p),
    ]


_ntdll = ctypes.WinDLL("ntdll")
_ntdll.NtQuerySystemInformation.argtypes = [
    ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
_ntdll.NtQuerySystemInformation.restype = ctypes.c_long


def list_processes() -> list[Process]:
    """Raises OSError if Windows will not answer."""
    size = 1 << 20
    for _ in range(6):
        buffer = ctypes.create_string_buffer(size)
        needed = wintypes.ULONG()
        status = _ntdll.NtQuerySystemInformation(
            SYSTEM_PROCESS_INFORMATION_CLASS, buffer, size, ctypes.byref(needed)) & 0xFFFFFFFF
        if status != STATUS_INFO_LENGTH_MISMATCH:
            break
        size = max(size * 2, needed.value + (1 << 16))
    if status != 0:
        raise OSError(f"NtQuerySystemInformation failed: 0x{status:08X}")
    result = []
    offset = 0
    while True:
        entry = _PROCESS_INFORMATION.from_buffer(buffer, offset)
        text = entry.ImageName
        name = ctypes.wstring_at(text.Buffer, text.Length // 2) if text.Buffer else ""
        result.append(Process(
            entry.UniqueProcessId or 0, name, entry.WorkingSetPrivateSize,
            (entry.UserTime + entry.KernelTime) / 1e7))
        if not entry.NextEntryOffset:
            return result
        offset += entry.NextEntryOffset


def display_name(process_name: str) -> str:
    stem = process_name[:-4] if process_name.lower().endswith(".exe") else process_name
    if stem.lower() in FRIENDLY:
        return FRIENDLY[stem.lower()]
    return stem[:1].upper() + stem[1:] if stem.islower() else stem


def _wanted(process: Process) -> bool:
    return bool(process.pid and process.name) and process.name.lower() not in IGNORED


def _biggest(totals: dict, minimum: float = 0.0) -> tuple[str, float] | None:
    """`totals` maps a grouping key to [label, amount]."""
    if not totals:
        return None
    label, amount = max(totals.values(), key=lambda item: item[1])
    return (label, amount) if amount >= minimum else None


def _add(totals: dict, process: Process, amount: float) -> None:
    """All of an app's processes count together (a browser has dozens)."""
    stem = process.name.lower().removesuffix(".exe")
    label = display_name(process.name)
    key = process.pid if stem in SHARED_HOSTS else label
    totals.setdefault(key, [label, 0])[1] += amount


def biggest_app() -> Culprit | None:
    """The app using the most memory."""
    totals: dict = {}
    for process in list_processes():
        if _wanted(process):
            _add(totals, process, process.memory)
    found = _biggest(totals)
    return Culprit(found[0], size=int(found[1])) if found else None


def top_by_memory() -> Culprit | None:
    """The biggest app, but only if it stands out."""
    found = biggest_app()
    minimum = max(MIN_RAM_BYTES, MIN_RAM_FRACTION * psutil.virtual_memory().total)
    return found if found and found.size >= minimum else None


def top_by_cpu(seconds: float = 1.0) -> Culprit | None:
    """Blocks for `seconds` while measuring: call from a background thread."""
    before = {p.pid: p for p in list_processes() if _wanted(p)}
    started = time.monotonic()
    time.sleep(seconds)
    after = [p for p in list_processes() if _wanted(p)]
    capacity = max(0.001, time.monotonic() - started) * (psutil.cpu_count() or 1)
    totals: dict = {}
    for process in after:
        earlier = before.get(process.pid)
        if earlier is not None and earlier.name == process.name:
            used = max(0.0, process.cpu_seconds - earlier.cpu_seconds)
            _add(totals, process, 100 * used / capacity)
    found = _biggest(totals, MIN_CPU_SHARE)
    return Culprit(found[0], share=min(100, round(found[1]))) if found else None


def find(kind: str) -> Culprit | None:
    """`kind` is "cpu" or "ram"; None when no single app stands out."""
    return top_by_cpu() if kind == "cpu" else top_by_memory()
