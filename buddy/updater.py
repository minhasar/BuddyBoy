"""Checking GitHub for a newer released version of Buddy, and applying it.

Only ever runs because the user clicked "Check for updates" or "Update now" -
never on its own. The repository is public, so checking and downloading needs
no account or token - it only ever reads commodity metadata (a release's
version and its attached zip) and downloads that zip over HTTPS.

Updates are published as GitHub Releases, each with the built, portable
Buddy folder attached as a zip (the same kind of zip you'd share with someone
else) - never source code, and never anything built on the fly here. That
means applying an update needs no git, no Python toolchain and no build
tools on the machine it runs on: this works the same way whether it is the
machine Buddy was first built on, or a copy someone else was handed as a zip.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

from buddy import __version__ as CURRENT_VERSION

log = logging.getLogger(__name__)

OWNER = "minhasar"
REPO = "BuddyBoy"
RELEASES_URL = f"https://api.github.com/repos/{OWNER}/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{OWNER}/{REPO}/releases/latest"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_BYTES = 2_000_000  # for the JSON metadata only; the zip download has no cap


class UpdateError(Exception):
    """The message is meant to be shown to the user."""


@dataclass(frozen=True)
class Release:
    version: str  # e.g. "1.0.2"
    zip_url: str
    zip_name: str
    sha256: str | None  # None if the release has no checksum file attached


@dataclass(frozen=True)
class UpdateCheck:
    current: str
    latest: str
    available: bool
    release: Release


def parse_version(text: str) -> tuple[int, ...]:
    """"v1.2.3" or "1.2.3" -> (1, 2, 3), so versions compare numerically."""
    text = text.strip().lstrip("vV")
    parts = re.findall(r"\d+", text.split("-")[0])
    return tuple(int(p) for p in parts) or (0,)


def _get(url: str) -> bytes:
    """Blocking: call off the UI thread."""
    import pythoncom
    import win32com.client

    try:
        request = win32com.client.Dispatch("WinHttp.WinHttpRequest.5.1")
        request.SetTimeouts(8000, 8000, 8000, 15000)
        request.Open("GET", url, False)
        request.SetRequestHeader("User-Agent", "BuddyDesktopPet/1.0")
        request.SetRequestHeader("Accept", "application/vnd.github+json")
        request.Send()
        status, body = request.Status, bytes(request.ResponseBody)
    except pythoncom.com_error:
        raise UpdateError("I couldn't reach GitHub over the internet.") from None
    if status == 404:
        raise UpdateError("No published release was found on GitHub.")
    if status >= 400:
        raise UpdateError(f"GitHub answered with error {status}.")
    if len(body) > MAX_BYTES:
        raise UpdateError("GitHub's reply was far too large, so I ignored it.")
    return body


def latest_release() -> Release:
    """Raises UpdateError if there is no usable release."""
    data = json.loads(_get(RELEASES_URL))
    version = str(data.get("tag_name") or "").strip()
    if not version:
        raise UpdateError("The latest release on GitHub has no version tag.")
    assets = data.get("assets") or []
    zip_asset = next((a for a in assets if str(a.get("name", "")).lower().endswith(".zip")), None)
    if zip_asset is None:
        raise UpdateError(f"Release {version} on GitHub has no downloadable file attached.")
    zip_name = str(zip_asset["name"])
    sha256 = None
    checksum_asset = next(
        (a for a in assets if str(a.get("name", "")).lower() == f"{zip_name.lower()}.sha256"), None)
    if checksum_asset is not None:
        try:
            sha256 = _get(checksum_asset["browser_download_url"]).decode("ascii").split()[0].lower()
        except (UpdateError, UnicodeDecodeError, IndexError):
            log.warning("Could not read the checksum for %s; skipping verification", zip_name)
    return Release(version, zip_asset["browser_download_url"], zip_name, sha256)


def check() -> UpdateCheck:
    """Raises UpdateError if the check itself fails."""
    release = latest_release()
    available = parse_version(release.version) > parse_version(CURRENT_VERSION)
    return UpdateCheck(CURRENT_VERSION, release.version, available, release)


def install_dir() -> Path:
    """The folder holding the running Buddy.exe.

    Raises UpdateError when there is no built exe to replace - running from
    source (a plain `python buddy.pyw`, as during development) has nothing
    for this to swap, so applying an update isn't meaningful there.
    """
    if not getattr(sys, "frozen", False):
        raise UpdateError(
            "This is running from source, not a built copy, so there's nothing "
            "for an update to replace. Pull the latest code yourself instead.")
    return Path(sys.executable).resolve().parent


# -- applying an update: download, verify, swap, relaunch ----------------------------

SCRIPT = textwrap.dedent(r"""
    # Written by Buddy to update itself. Waits for Buddy to close, downloads
    # the latest released version, swaps it in, and starts it. Logs to
    # update.log. The previous version is kept as a backup until the new one
    # is confirmed to work, and Buddy is relaunched - the old version if
    # anything failed, the new one otherwise - so a failed update never
    # leaves nothing running.
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"  # Invoke-WebRequest is slow without this
    $dist = "{install_dir}"
    $backup = "$dist.backup"
    $zipUrl = "{zip_url}"
    $sha256 = "{sha256}"
    $log = "{log}"
    $pid_to_wait = {pid}
    $download = Join-Path $env:TEMP "buddy-update-download.zip"
    $extract = Join-Path $env:TEMP "buddy-update-extract"

    function Write-Log($text) {{
        "{{0:u}} {{1}}" -f (Get-Date), $text | Out-File -FilePath $log -Append -Encoding utf8
    }}

    "{{0:u}} starting" -f (Get-Date) | Out-File -FilePath $log -Encoding utf8
    try {{
        if ($pid_to_wait) {{
            $deadline = (Get-Date).AddSeconds(20)
            while ((Get-Process -Id $pid_to_wait -ErrorAction SilentlyContinue) `
                   -and (Get-Date) -lt $deadline) {{ Start-Sleep -Milliseconds 300 }}
        }}

        if (Test-Path $download) {{ Remove-Item $download -Force }}
        if (Test-Path $extract) {{ Remove-Item $extract -Recurse -Force }}
        Invoke-WebRequest -Uri $zipUrl -OutFile $download -UseBasicParsing
        Write-Log "downloaded the new version"

        if ($sha256) {{
            $actual = (Get-FileHash -Path $download -Algorithm SHA256).Hash.ToLower()
            if ($actual -ne $sha256.ToLower()) {{
                throw "the download's checksum did not match (got $actual)"
            }}
            Write-Log "checksum verified"
        }}

        Expand-Archive -Path $download -DestinationPath $extract -Force
        # The zip holds exactly one top-level folder (however it was named).
        $newFolder = Get-ChildItem -Path $extract -Directory | Select-Object -First 1
        if (-not $newFolder) {{ throw "the download didn't contain a folder to install" }}

        if (Test-Path $backup) {{ Remove-Item $backup -Recurse -Force }}
        if (Test-Path $dist) {{ Rename-Item $dist (Split-Path $backup -Leaf) }}
        Move-Item $newFolder.FullName $dist
        Write-Log "installed the new version"

        $built = Test-Path "$dist\Buddy.exe"
        if ($built) {{
            # A copied-in exe can still be broken (a bad download, a half
            # written file) - launch it briefly to check before trusting it.
            Write-Log "checking that it actually starts"
            $probe = Start-Process -FilePath "$dist\Buddy.exe" -PassThru
            Start-Sleep -Seconds 3
            $probe.Refresh()
            if ($probe.HasExited) {{
                $built = $false
                Write-Log "the new version crashed on startup (exit code $($probe.ExitCode))"
            }} else {{
                Stop-Process -Id $probe.Id -Force
                Start-Sleep -Seconds 1  # let it fully release before relaunching for real
            }}
        }}
        if (-not $built) {{
            Write-Log "the update failed; restoring the previous version"
            if (Test-Path $dist) {{ Remove-Item $dist -Recurse -Force }}
            if (Test-Path $backup) {{ Rename-Item $backup (Split-Path $dist -Leaf) }}
            throw "update failed"
        }}
        Remove-Item $backup -Recurse -Force -ErrorAction SilentlyContinue
        Write-Log "update complete"
    }} catch {{
        Write-Log "FAILED: $_"
    }} finally {{
        Remove-Item $download -Force -ErrorAction SilentlyContinue
        Remove-Item $extract -Recurse -Force -ErrorAction SilentlyContinue
        if (Test-Path "$dist\Buddy.exe") {{
            Start-Process -FilePath "$dist\Buddy.exe"
            Write-Log "relaunched Buddy"
        }} else {{
            Write-Log "nothing to relaunch - Buddy is not running"
        }}
    }}
    """)


def update_log_path(work_dir: Path) -> Path:
    return work_dir / "update.log"


def start_update(release: Release, work_dir: Path, current_pid: int | None) -> None:
    """Launches a detached helper and returns immediately. The caller should
    quit right after this, so the helper can replace the running files.

    Raises UpdateError if there is nothing here for an update to replace.
    """
    target = install_dir()
    script = SCRIPT.format(
        install_dir=str(target), zip_url=release.zip_url, sha256=release.sha256 or "",
        log=str(update_log_path(work_dir)), pid=current_pid or 0)
    handle, script_path = tempfile.mkstemp(suffix=".ps1", prefix="buddy-update-")
    os.close(handle)
    Path(script_path).write_text(script, encoding="utf-8")
    # DETACHED_PROCESS looks like the right flag for "outlive this process",
    # but powershell.exe needs at least a hidden console host to actually run -
    # with it, the process starts and exits immediately without ever reaching
    # the script. A Windows child survives its parent quitting regardless (no
    # SIGHUP-style signal exists), so CREATE_NO_WINDOW alone is enough: it hides
    # the console and still lets the script run.
    subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script_path],
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | NO_WINDOW,
        close_fds=True)


def sha256_of(path: Path) -> str:
    """Used when preparing a release: the checksum to publish alongside the zip."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()
