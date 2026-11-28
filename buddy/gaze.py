"""When Buddy notices the mouse pointer and where their eyes go. Pure logic."""

from __future__ import annotations

import math

BORED_AFTER = 5.0  # a pointer left lying still stops being interesting
LEAVE_MARGIN = 1.2  # must retreat this much further before Buddy looks away
FALLBACK_DPI = 96.0


def pixels_for_cm(cm: float, width_px: float, width_mm: float) -> float:
    """Screen pixels covering `cm` centimetres, from the monitor's real width."""
    dpi = width_px / (width_mm / 25.4) if width_mm > 50 else FALLBACK_DPI
    if not 50 <= dpi <= 400:  # some monitors report nonsense sizes
        dpi = FALLBACK_DPI
    return cm / 2.54 * dpi


def direction(dx: float, dy: float, reach: float) -> tuple[float, float]:
    """Eye offset from -1 to 1 for a pointer at (dx, dy) from Buddy's face."""
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return 0.0, 0.0
    strength = min(1.0, length / reach) / length
    return dx * strength, dy * strength


class Watcher:
    def __init__(self):
        self.watching = False
        self._last: tuple[float, float] | None = None
        self._moved_at = float("-inf")

    def update(self, distance: float, pointer: tuple[float, float], limit: float,
               now: float) -> bool:
        """`distance` is from the pointer to the edge of Buddy, in the same
        units as `limit`. Returns whether Buddy is looking at the pointer."""
        if self._last is not None and math.dist(pointer, self._last) >= 2:
            self._moved_at = now
        if self._last is None or math.dist(pointer, self._last) >= 2:
            self._last = pointer
        reach = limit * (LEAVE_MARGIN if self.watching else 1.0)
        self.watching = distance <= reach and now - self._moved_at < BORED_AFTER
        return self.watching

    def reset(self) -> None:
        self.__init__()
