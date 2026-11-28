"""Quick actions that open Windows tools. None of these delete anything."""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

from buddy.monitors.battery import NO_WINDOW, powercfg_path

log = logging.getLogger(__name__)


def _open(target: str) -> tuple[bool, str]:
    try:
        os.startfile(target)
        return True, ""
    except OSError as exc:
        # Includes the user pressing "No" on an elevation prompt.
        log.info("Could not open %s: %s", target, exc)
        return False, f"I couldn't open that: {exc.strerror or exc}"


def open_task_manager() -> tuple[bool, str]:
    system32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    return _open(os.path.join(system32, "Taskmgr.exe"))


def open_storage_settings() -> tuple[bool, str]:
    return _open("ms-settings:storagesense")


def open_network_settings() -> tuple[bool, str]:
    return _open("ms-settings:network-status")


def open_privacy_settings(device: str) -> tuple[bool, str]:
    """`device` is "camera" or "microphone"."""
    page = "webcam" if device == "camera" else "microphone"
    return _open(f"ms-settings:privacy-{page}")


def open_device_manager() -> tuple[bool, str]:
    system32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    return _open(os.path.join(system32, "devmgmt.msc"))


def open_link(url: str) -> tuple[bool, str]:
    """Opens a web page in your browser. Only https links are accepted."""
    if not url.startswith("https://"):
        return False, "I only open secure web links."
    return _open(url)


def open_file(path: Path) -> tuple[bool, str]:
    return _open(str(path))


def show_in_folder(path: Path) -> tuple[bool, str]:
    """Opens File Explorer with the file selected."""
    explorer = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")
    try:
        # Explorer wants this exact quoting; paths cannot contain double quotes.
        subprocess.Popen(f'"{explorer}" /select,"{path}"')
        return True, ""
    except OSError as exc:
        return False, f"I couldn't open the folder: {exc}"


def open_drive(letter: str) -> tuple[bool, str]:
    """Shows the drive's top folder in File Explorer; runs nothing from it."""
    return _open(f"{letter[0]}:\\")


def show_battery_report(work_dir: Path) -> tuple[bool, str]:
    """Create the powercfg HTML report and open it. Slow: run off the UI thread."""
    report = work_dir / "battery-report.html"
    try:
        report.unlink(missing_ok=True)
        result = subprocess.run(
            [powercfg_path(), "/batteryreport", "/output", str(report)],
            capture_output=True, timeout=60, creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"powercfg failed: {exc}"
    if result.returncode != 0 or not report.exists():
        return False, "Windows couldn't make a battery report (is there a battery?)."
    return _open(str(report))
