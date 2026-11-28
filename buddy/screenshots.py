"""Where Buddy's screenshots and paintings go. Pictures are saved on this computer."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

FOLDER_NAME = "Buddy Screenshots"


def folder(chosen: str, pictures: str, name: str = FOLDER_NAME) -> Path:
    """`chosen` is the optional setting; otherwise a folder inside Pictures."""
    if chosen:
        return Path(chosen).expanduser()
    return Path(pictures or Path.home() / "Pictures") / name


def next_path(directory: Path, now: datetime, kind: str = "Screenshot") -> Path:
    """A new file name; an existing picture is never overwritten."""
    stem = f"{kind} {now:%Y-%m-%d %H%M%S}"
    path = directory / f"{stem}.png"
    number = 2
    while path.exists():
        path = directory / f"{stem} ({number}).png"
        number += 1
    return path
