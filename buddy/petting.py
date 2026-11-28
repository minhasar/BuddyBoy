"""Recognises petting: the mouse stroking back and forth over Buddy.

Pure logic. Positions are in Buddy's own (unscaled) pixels.
"""

from __future__ import annotations

STROKE = 14.0  # how far one stroke must travel
REVERSALS = 3  # changes of direction that make a petting
WINDOW = 1.8  # ... within this many seconds
PAUSE = 0.7  # resting the mouse this long starts over
COOLDOWN = 1.5


class PettingDetector:
    def __init__(self):
        self._last_fired = float("-inf")
        self.reset()

    def reset(self) -> None:
        self._extreme: float | None = None  # furthest point of the current stroke
        self._direction = 0
        self._turns: list[float] = []
        self._last_time = 0.0

    def feed(self, x: float, now: float) -> bool:
        """Report a mouse position; True when it adds up to a petting."""
        if self._extreme is None or now - self._last_time > PAUSE:
            self.reset()
            self._extreme = x
        self._last_time = now
        travel = x - self._extreme
        if self._direction == 0:
            if abs(travel) >= STROKE:
                self._direction = 1 if travel > 0 else -1
                self._extreme = x
        elif travel * self._direction > 0:
            self._extreme = x
        elif -travel * self._direction >= STROKE:
            self._direction = -self._direction
            self._extreme = x
            self._turns.append(now)
        self._turns = [t for t in self._turns if now - t <= WINDOW]
        if len(self._turns) >= REVERSALS and now - self._last_fired >= COOLDOWN:
            self._last_fired = now
            self._turns.clear()
            return True
        return False
