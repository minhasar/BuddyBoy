"""News that is worth telling once: camera or microphone use, drives coming and going.

These are not health problems, so they do not affect mood scores or streaks.
Pure logic; times are seconds.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from buddy.models import MediaUse, Volume, fmt_size

QUIET_AFTER = 300.0  # an app that stops and soon starts again is not announced twice
REMOVAL_EXPIRES = 60.0  # old "it was unplugged" news is no news


@dataclass(frozen=True)
class Notice:
    kind: str  # "media", "drive_added" or "drive_removed"
    key: str
    values: dict = field(default_factory=dict)
    at: float = 0.0


def drive_name(volume: Volume) -> str:
    return f"{volume.letter} ({volume.label})" if volume.label else volume.letter


class NoticeBoard:
    def __init__(self, quiet_after: float = QUIET_AFTER):
        self.quiet_after = quiet_after
        self.pending: dict[str, Notice] = {}
        self._in_use: set[MediaUse] = set()
        self._stopped: dict[MediaUse, float] = {}
        self._drives: dict[tuple[str, int], Volume] | None = None  # None: not seen yet

    def media(self, uses: tuple[MediaUse, ...] | None, now: float, ignored=()) -> None:
        if uses is None:
            return
        current = {use for use in uses if use.app not in ignored}
        for use in current - self._in_use:
            if now - self._stopped.get(use, float("-inf")) >= self.quiet_after:
                key = f"media:{use.device}:{use.app}"
                self.pending[key] = Notice(
                    "media", key, {"device": use.device, "app": use.app}, now)
        for use in self._in_use - current:
            self._stopped[use] = now
            self.pending.pop(f"media:{use.device}:{use.app}", None)
        self._in_use = current

    def drives(self, volumes: tuple[Volume, ...] | None, now: float) -> None:
        """The first call only takes note of what is already there."""
        if volumes is None:
            return
        current = {(v.letter, v.serial): v for v in volumes}
        if self._drives is not None:
            for identity in current.keys() - self._drives.keys():
                volume = current[identity]
                key = f"drive:{volume.letter}:{volume.serial}"
                self.pending[key] = Notice("drive_added", key, {
                    "letter": volume.letter, "name": drive_name(volume),
                    "space": f"{fmt_size(volume.free)} free of {fmt_size(volume.total)}."}, now)
            for identity in self._drives.keys() - current.keys():
                volume = self._drives[identity]
                key = f"drive:{volume.letter}:{volume.serial}"
                if self.pending.pop(key, None) is None:  # gone before we mentioned it: silence
                    self.pending[key] = Notice(
                        "drive_removed", key, {"name": drive_name(volume)}, now)
        self._drives = current

    def forget_drives(self) -> None:
        self._drives = None
        self.pending = {k: n for k, n in self.pending.items() if not k.startswith("drive:")}

    def next(self, now: float) -> Notice | None:
        """The next thing to say (privacy first). Call `done` once it is said."""
        for key, notice in list(self.pending.items()):
            if notice.kind == "drive_removed" and now - notice.at > REMOVAL_EXPIRES:
                del self.pending[key]
        return min(self.pending.values(), key=lambda n: (n.kind != "media", n.at), default=None)

    def done(self, notice: Notice) -> None:
        self.pending.pop(notice.key, None)
