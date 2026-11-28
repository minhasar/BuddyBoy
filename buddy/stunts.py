"""What being dropped, or having things dropped on them, does to Buddy. Pure logic."""

from __future__ import annotations

# Fall height as a share of the usable screen height.
SMALL = 0.06
MEDIUM = 0.22
HIGH = 0.48
FAR = 0.35  # carried this share of the screen width: "new view!"
REPEAT_WINDOW = 90.0
REPEAT_LIMIT = 3  # this many big drops in a row and Buddy gets cross

# kind -> (landing animation, seconds, sound cue)
LANDINGS = {
    "small": ("land_soft", 1.0, "boing"),
    "medium": ("land_wobble", 2.4, "boing"),
    "high": ("land_splat", 4.0, "thud"),
    "grumpy": ("angry_stomp", 3.5, "thud"),
}


def classify_drop(height: float, travel: float = 0.0) -> str | None:
    """"small", "medium", "high", "moved", or None if it is not worth a reaction."""
    if height >= HIGH:
        return "high"
    if height >= MEDIUM:
        return "medium"
    if height >= SMALL:
        return "small"
    return "moved" if travel >= FAR else None


KARATE_MOVES = ("karate_kick", "karate_chop")
KARATE_SECONDS = 2.8
MAX_NAME = 28


def item_name(path: str) -> str:
    """The last part of a path, shortened to fit a speech bubble."""
    name = path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1] or path
    return name if len(name) <= MAX_NAME else name[:MAX_NAME - 3] + "..."


class DropMemory:
    """Remembers recent big falls."""

    def __init__(self):
        self._big: list[float] = []

    def react(self, height: float, now: float, travel: float = 0.0) -> str | None:
        kind = classify_drop(height, travel)
        if kind == "high":
            self._big = [t for t in self._big if now - t < REPEAT_WINDOW] + [now]
            if len(self._big) >= REPEAT_LIMIT:
                self._big.clear()
                return "grumpy"
        return kind
