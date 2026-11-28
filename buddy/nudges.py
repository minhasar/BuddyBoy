"""Gentle reminders that are not health problems: take a break, ease off charging.

Nudges never change the wellness score, the healthy streak or the daily
summary. Pure logic; times are seconds since the epoch.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from buddy.models import Battery


@dataclass(frozen=True)
class Nudge:
    key: str  # "break" or "battery_care"
    values: dict = field(default_factory=dict)


PRESENT_IDLE = 60.0  # input more recent than this means you are at the PC
BREAK_REPEAT = 20 * 60.0


class BreakTimer:
    """Measures how long you have been at the PC without a real break."""

    def __init__(self):
        self.start: float | None = None
        self._last_seen: float | None = None
        self._last_nudge = 0.0
        self._nudged = False
        self._earned_welcome = False

    def update(self, idle: float, now: float, break_seconds: float) -> bool:
        """True when you have just come back from a break Buddy asked for."""
        # A long silence (sleep, shutdown of the monitor) is a break too.
        slept = self._last_seen is not None and now - self._last_seen >= break_seconds
        self._last_seen = now
        if slept or idle >= break_seconds:
            self._earned_welcome = self._earned_welcome or self._nudged
            self._nudged = False
            self._last_nudge = 0.0
            self.start = None
        if idle < PRESENT_IDLE:
            if self.start is None:
                self.start = now
            if self._earned_welcome:
                self._earned_welcome = False
                return True
        return False

    def due(self, now: float, after_seconds: float, idle: float) -> Nudge | None:
        if self.start is None or idle >= PRESENT_IDLE:
            return None  # nobody there to read it
        if now - self.start < after_seconds or now - self._last_nudge < BREAK_REPEAT:
            return None
        return Nudge("break", {"minutes": int((now - self.start) // 60)})

    def shown(self, now: float) -> None:
        self._last_nudge = now
        self._nudged = True

    def restart(self, now: float) -> None:
        """"I'm on it": start counting again."""
        self.start = now
        self._last_nudge = 0.0


FULL_PERCENT = 95.0
USED_PERCENT = 90.0  # dropping below this ends the "held at full" streak
UNPLUGGED_RESET = 30 * 60.0
MAX_GAP = 24 * 3600.0  # unwatched longer than this: we cannot claim it stayed full
CARE_REPEAT = 24 * 3600.0


def describe_duration(seconds: float) -> str:
    hours = int(seconds // 3600)
    if hours >= 48:
        return f"{hours // 24} days"
    return f"{hours} hour{'s' if hours != 1 else ''}"


class BatteryCare:
    """Notices a laptop that stays plugged in at (nearly) full charge for days."""

    def __init__(self, state: dict):
        self.state = state  # persisted: since, last_seen, unplugged_since, last_nudge

    def update(self, battery: Battery | None, now: float) -> None:
        if battery is None:
            return
        s = self.state
        if now - s["last_seen"] > MAX_GAP:
            s["since"] = s["unplugged_since"] = 0
        s["last_seen"] = now
        if battery.plugged:
            s["unplugged_since"] = 0
        else:
            s["unplugged_since"] = s["unplugged_since"] or now
            if now - s["unplugged_since"] >= UNPLUGGED_RESET:
                s["since"] = 0
        if battery.percent < USED_PERCENT:
            s["since"] = 0
        elif battery.plugged and battery.percent >= FULL_PERCENT and not s["since"]:
            s["since"] = now

    def due(self, now: float, after_seconds: float) -> Nudge | None:
        s = self.state
        if not s["since"] or s["unplugged_since"] or now - s["since"] < after_seconds:
            return None
        if now - s["last_nudge"] < CARE_REPEAT:
            return None
        return Nudge("battery_care", {"duration": describe_duration(now - s["since"])})

    def shown(self, now: float) -> None:
        self.state["last_nudge"] = now
