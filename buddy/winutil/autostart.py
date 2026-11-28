"""Optional "start with Windows" through the current user's Run registry key."""

from __future__ import annotations

import os
import subprocess
import sys
import winreg
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "Buddy"


def unsupported_reason() -> str | None:
    """The Microsoft Store Python keeps registry writes private to itself."""
    if not getattr(sys, "frozen", False) and "WindowsApps" in sys.base_prefix:
        return ("Not available with Microsoft Store Python. "
                "Use the built Buddy.exe, or Python from python.org.")
    return None


def command() -> str:
    if getattr(sys, "frozen", False):
        return subprocess.list2cmdline([sys.executable])
    interpreter = Path(sys.executable)
    windowless = interpreter.with_name("pythonw.exe")
    if windowless.exists():
        interpreter = windowless
    launcher = Path(__file__).resolve().parents[2] / "buddy.pyw"
    return subprocess.list2cmdline([os.fspath(interpreter), os.fspath(launcher)])


def is_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
        return True
    except OSError:
        return False


def set_enabled(enabled: bool) -> None:
    """Raises OSError if the registry refuses."""
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError:
                pass
