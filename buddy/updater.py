"""Checking GitHub for a newer version of Buddy, and applying it.

Only ever runs because the user clicked "Check for updates" or "Update now" -
never on its own. The repository is public, so checking needs no account or
token; it only ever reads commodity metadata (a commit hash), never a token.

This only works on the machine Buddy was built on, with its own checkout and
build tools (git, the project's own virtual environment, PyInstaller) still in
place - it is not a generic auto-updater for a copy of Buddy handed to someone
else.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

OWNER = "minhasar"
REPO = "BuddyBoy"
BRANCH = "main"
COMMIT_URL = f"https://api.github.com/repos/{OWNER}/{REPO}/commits/{BRANCH}"
REPO_URL = f"https://github.com/{OWNER}/{REPO}.git"
# Where this was first set up. Overridable with the "repo_path" setting.
DEFAULT_REPO_PATH = Path(r"C:\Claude\Buddy")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_BYTES = 200_000


class UpdateError(Exception):
    """The message is meant to be shown to the user."""


@dataclass(frozen=True)
class UpdateCheck:
    local: str  # commit hash running right now
    remote: str  # latest commit hash on GitHub
    available: bool


def _get(url: str) -> bytes:
    """A GitHub API request. Blocking: call off the UI thread."""
    import pythoncom
    import win32com.client

    try:
        request = win32com.client.Dispatch("WinHttp.WinHttpRequest.5.1")
        request.SetTimeouts(8000, 8000, 8000, 12000)
        request.Open("GET", url, False)
        request.SetRequestHeader("User-Agent", "BuddyDesktopPet/1.0")
        request.SetRequestHeader("Accept", "application/vnd.github+json")
        request.Send()
        status, body = request.Status, bytes(request.ResponseBody)
    except pythoncom.com_error:
        raise UpdateError("I couldn't reach GitHub over the internet.") from None
    if status == 404:
        raise UpdateError("That GitHub repository doesn't seem to exist (or isn't public).")
    if status >= 400:
        raise UpdateError(f"GitHub answered with error {status}.")
    if len(body) > MAX_BYTES:
        raise UpdateError("GitHub's reply was far too large, so I ignored it.")
    return body


def repo_root(setting: str) -> Path:
    return Path(setting).expanduser() if setting else DEFAULT_REPO_PATH


def is_checkout(path: Path) -> bool:
    return (path / ".git").is_dir() and (path / "build.ps1").is_file()


def run_git(path: Path, *args: str) -> str:
    """Raises UpdateError with git's own message on failure."""
    try:
        result = subprocess.run(
            ["git", "-C", str(path), *args], capture_output=True, text=True,
            timeout=30, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdateError(f"Could not run git: {exc}") from None
    if result.returncode != 0:
        raise UpdateError((result.stderr or result.stdout or "git failed").strip()[:300])
    return result.stdout.strip()


def local_commit(path: Path) -> str:
    return run_git(path, "rev-parse", "HEAD")


def remote_commit() -> str:
    data = json.loads(_get(COMMIT_URL))
    sha = data.get("sha")
    if not sha:
        raise UpdateError("GitHub's reply didn't include a commit.")
    return sha


def check(path: Path) -> UpdateCheck:
    """Raises UpdateError if this isn't a git checkout, or the check fails."""
    if not is_checkout(path):
        raise UpdateError(f"{path} doesn't look like Buddy's project folder.")
    local = local_commit(path)
    remote = remote_commit()
    return UpdateCheck(local, remote, local != remote)


# -- applying an update: pull, rebuild, relaunch -------------------------------------

SCRIPT = textwrap.dedent(r"""
    # Written by Buddy to update itself. Waits for Buddy to close, pulls the
    # latest code, rebuilds, and starts the new version. Logs to update.log.
    # The previous build is kept as a backup until the new one is confirmed
    # to work, and Buddy is relaunched - the old version if anything failed,
    # the new one otherwise - so a failed update never leaves nothing running.
    $ErrorActionPreference = "Stop"
    $repo = "{repo}"
    $log = "{log}"
    $pid_to_wait = {pid}
    $dist = Join-Path $repo "dist\Buddy"
    $backup = Join-Path $repo "dist\Buddy.backup"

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
        Set-Location $repo
        # Native commands (git, and build.ps1's own PyInstaller run) write
        # routine progress to stderr. Redirecting that through PowerShell's
        # own streams (*>>, 2>&1) wraps each line in a terminating error, even
        # on success - so each step runs through cmd.exe instead, which
        # redirects at the file-descriptor level and never does that.
        # build.ps1 also runs as its own powershell.exe process: running it
        # in-process here would share this script's scope, including the
        # $ErrorActionPreference it sets for itself.
        cmd /c "git pull --ff-only origin main >> `"$log`" 2>&1"
        if ($LASTEXITCODE -ne 0) {{ throw "git pull failed" }}
        Write-Log "pulled the latest code"

        if (Test-Path $backup) {{ Remove-Item $backup -Recurse -Force }}
        if (Test-Path $dist) {{ Rename-Item $dist "Buddy.backup" }}
        cmd /c "powershell -NoProfile -ExecutionPolicy Bypass -File `"$repo\build.ps1`" >> `"$log`" 2>&1"
        $built = ($LASTEXITCODE -eq 0) -and (Test-Path "$dist\Buddy.exe")
        if ($built) {{
            # A successful PyInstaller build is not proof the result actually
            # runs - a broken module can still get bundled and only fail the
            # moment the exe starts. Launch it briefly to check.
            Write-Log "build finished; checking that it actually starts"
            $probe = Start-Process -FilePath "$dist\Buddy.exe" -PassThru
            Start-Sleep -Seconds 3
            $probe.Refresh()
            if ($probe.HasExited) {{
                $built = $false
                Write-Log "the new build crashed on startup (exit code $($probe.ExitCode))"
            }} else {{
                Stop-Process -Id $probe.Id -Force
                Start-Sleep -Seconds 1  # let it fully release before relaunching for real
            }}
        }}
        if (-not $built) {{
            Write-Log "the rebuild failed; restoring the previous version"
            if (Test-Path $dist) {{ Remove-Item $dist -Recurse -Force }}
            if (Test-Path $backup) {{ Rename-Item $backup "Buddy" }}
            throw "build failed"
        }}
        Remove-Item $backup -Recurse -Force -ErrorAction SilentlyContinue
        Write-Log "rebuilt successfully"
    }} catch {{
        Write-Log "FAILED: $_"
    }} finally {{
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


def start_update(path: Path, work_dir: Path, current_pid: int | None) -> None:
    """Launches a detached helper and returns immediately. The caller should
    quit right after this, so the helper can replace the running exe."""
    script = SCRIPT.format(repo=str(path), log=str(update_log_path(work_dir)),
                           pid=current_pid or 0)
    handle, script_path = tempfile.mkstemp(suffix=".ps1", prefix="buddy-update-")
    os.close(handle)
    Path(script_path).write_text(script, encoding="utf-8")
    subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script_path],
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        | NO_WINDOW,
        close_fds=True)
