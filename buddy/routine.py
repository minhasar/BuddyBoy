"""Buddy's day when nothing is wrong: potter about, make the rounds, enjoy a
hobby, nap.

Pure logic; times are seconds. Chores only *look* at the PC - they never
change, clean or delete anything.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace

from buddy.models import Snapshot, fmt_size

# chore -> (animation, prop)
CHORES = {
    "bin": ("sweep", "broom"),
    "drive": ("inspect", "magnifier"),
    "cpu": ("listen", "stethoscope"),
    "ram": ("organize", "blocks"),
    "temperature": ("write", "thermo_check"),
    "battery": ("write", "battery_check"),
    "water": ("water", "watering_can"),
    "polish": ("polish", "cloth"),
}

# hobby -> (animation, prop): what Buddy does for fun in quiet moments
HOBBIES = {
    "read": ("read", "book"),
    "dance": ("dance", "speaker"),
    "ball": ("juggle", "balls"),
    "exercise": ("exercise", "dumbbells"),
    "tea": ("sip", "teacup"),
    "bubbles": ("blow", "wand"),
    "paint": ("paint", "easel"),
    "weather": ("read_news", "newspaper"),
}

CHORE_SECONDS = 9.0
HOBBY_SECONDS = 15.0
PAINT_SECONDS = 24.0
HOBBY_PAUSE = 6.0  # a breather between one hobby and the next
HOBBIES_PER_NAP = 2
NAP_SECONDS = (60.0, 150.0)  # how long a nap lasts before the next hobby
WAKE_SECONDS = 2.6
FIRST_CHORE_AFTER = 40.0
DOZE_AFTER_CHORE = 15.0
USER_AWAY = 300.0  # no input this long: nobody is watching, so Buddy just sleeps


def chore_values(chore: str, snap: Snapshot | None) -> dict | None:
    """The real readings a chore talks about, or None if it cannot be done here."""
    if chore in ("water", "polish"):
        return {}
    if snap is None:
        return None
    if chore == "bin" and snap.recycle is not None:
        count = snap.recycle.items
        return {"size": fmt_size(snap.recycle.size),
                "items": f"{count} item{'' if count == 1 else 's'}"}
    if chore == "drive" and snap.drives:
        drive = min(snap.drives, key=lambda d: d.free_percent)
        return {"drive": drive.name, "free": fmt_size(drive.free)}
    if chore == "cpu" and snap.cpu is not None:
        return {"cpu": round(snap.cpu)}
    if chore == "ram" and snap.ram is not None:
        return {"ram": round(snap.ram)}
    if chore == "temperature" and snap.temperature is not None:
        return {"degrees": round(snap.temperature.celsius)}
    if chore == "battery" and snap.battery is not None:
        health = snap.battery.health
        note = f", health {health.percent:.0f}%" if health else ""
        return {"percent": round(snap.battery.percent), "health_note": note}
    return None


@dataclass(frozen=True)
class Activity:
    state: str = "awake"  # "awake", "asleep", "waking", "chore" or "hobby"
    chore: str | None = None
    started: bool = False  # True only the first time a chore or hobby is reported
    hobby: str | None = None
    finished: str | None = None  # a hobby that just ran to its end, reported once


AWAKE = Activity()
ASLEEP = Activity("asleep")
WAKING = Activity("waking")


class Routine:
    def __init__(self, now: float, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.asleep = False
        self._quiet_since = now
        self._next_chore = now + FIRST_CHORE_AFTER
        self._chore: str | None = None
        self._chore_start = self._chore_end = 0.0
        self._announced = True
        self._wake_until = 0.0
        self._forced_sleep_until = 0.0
        self._queue: list[str] = []
        self._previous: str | None = None
        self._hobby: str | None = None
        self._hobby_start = self._hobby_end = 0.0
        self._hobby_announced = True
        self._hobby_queue: list[str] = []
        self._previous_hobby: str | None = None
        self._since_nap = 0
        self._nap_until = 0.0
        self._finished: str | None = None

    def poke(self, now: float) -> None:
        """Something happened (a click, an alert...): wake up and stay up a while."""
        if self.asleep:
            self._wake_until = now + WAKE_SECONDS
        self.asleep = False
        self._chore = None
        self._hobby = None  # interrupted, so not "finished"
        self._forced_sleep_until = 0.0
        self._nap_until = 0.0
        self._quiet_since = now

    def rouse(self, now: float) -> None:
        """Quietly wake, or stay awake, without interrupting a chore."""
        self.asleep = False
        self._forced_sleep_until = 0.0
        self._quiet_since = max(self._quiet_since, now)

    def force(self, what: str, now: float, seconds: float | None = None) -> None:
        """Do a particular chore, hobby (or "asleep") right now."""
        self.poke(now)
        self._wake_until = 0.0
        if what == "asleep":
            self._forced_sleep_until = now + (seconds or CHORE_SECONDS)
        elif what in HOBBIES:
            self._begin_hobby(what, now, seconds)
        else:
            self._begin(what, now, seconds or CHORE_SECONDS)

    def _begin_hobby(self, hobby: str, start: float, seconds: float | None = None) -> None:
        seconds = seconds or (PAINT_SECONDS if hobby == "paint" else HOBBY_SECONDS)
        self._hobby = self._previous_hobby = hobby
        self._hobby_start, self._hobby_end = start, start + seconds
        self._hobby_announced = False
        self._since_nap += 1

    def _pick_hobby(self, available) -> str:
        """Like chores: everything gets a turn. News goes first when there is some."""
        if "weather" in available and self._previous_hobby != "weather":
            self._hobby_queue = [h for h in self._hobby_queue if h != "weather"]
            return "weather"
        self._hobby_queue = [h for h in self._hobby_queue if h in available]
        if not self._hobby_queue:
            self._hobby_queue = list(available)
            self.rng.shuffle(self._hobby_queue)
            if len(self._hobby_queue) > 1 and self._hobby_queue[0] == self._previous_hobby:
                self._hobby_queue.append(self._hobby_queue.pop(0))
        return self._hobby_queue.pop(0)

    def _begin(self, chore: str, start: float, seconds: float) -> None:
        self._chore = self._previous = chore
        self._chore_start, self._chore_end = start, start + seconds
        self._announced = False

    def _pick(self, available: list[str]) -> str:
        """Every chore gets a turn before any repeats, in a fresh order each round."""
        self._queue = [c for c in self._queue if c in available]
        if not self._queue:
            self._queue = list(available)
            self.rng.shuffle(self._queue)
            if len(self._queue) > 1 and self._queue[0] == self._previous:
                self._queue.append(self._queue.pop(0))
        return self._queue.pop(0)

    def update(self, now: float, *, calm: bool, idle: float, available: list[str],
               chores: bool = True, every: float = 180.0, naps: bool = True,
               nap_after: float = 60.0, hobbies=()) -> Activity:
        activity = self._step(now, calm, idle, available, chores, every, naps, nap_after,
                              list(hobbies))
        if self._finished:
            activity, self._finished = replace(activity, finished=self._finished), None
        return activity

    def _step(self, now, calm, idle, available, chores, every, naps, nap_after,
              hobbies) -> Activity:
        if not calm:  # there is a problem to attend to
            self.asleep = False
            self._chore = self._hobby = None
            self._wake_until = self._forced_sleep_until = 0.0
            self._quiet_since = now
            self._next_chore = max(self._next_chore, now + 30)
            return AWAKE
        if now < self._forced_sleep_until:
            self.asleep = True
            return ASLEEP
        if idle >= USER_AWAY and not (self._hobby and now < self._hobby_end
                                      and not hobbies):
            self.asleep = True
            self._chore = self._hobby = None
            self._next_chore = max(self._next_chore, now + 20)
            return ASLEEP
        if self._hobby is not None:
            if now < self._hobby_start:
                return WAKING
            if now < self._hobby_end:
                started, self._hobby_announced = not self._hobby_announced, True
                return Activity("hobby", started=started, hobby=self._hobby)
            self._finished, self._hobby = self._hobby, None
            self._quiet_since = now - max(0.0, nap_after - HOBBY_PAUSE)
        if self._chore is not None:
            if now < self._chore_start:
                return WAKING
            if now < self._chore_end:
                started, self._announced = not self._announced, True
                return Activity("chore", self._chore, started)
            self._chore = None
            # Nothing else to do: doze off again shortly.
            self._quiet_since = now - max(0.0, nap_after - DOZE_AFTER_CHORE)
            self._next_chore = now + every * self.rng.uniform(0.7, 1.3)
        if now < self._wake_until:
            return WAKING
        if chores and available and now >= self._next_chore:
            delay = WAKE_SECONDS if self.asleep else 0.0
            self.asleep = False
            self._begin(self._pick(available), now + delay, CHORE_SECONDS)
            if delay:
                return WAKING
            self._announced = True
            return Activity("chore", self._chore, True)
        if now - self._quiet_since < nap_after:
            self.asleep = False
            return AWAKE
        # Nothing to do: a hobby or two, then a nap, and round again.
        if self.asleep and (now < self._nap_until or not hobbies):
            return ASLEEP
        if hobbies and (not naps or self._since_nap < HOBBIES_PER_NAP):
            delay = WAKE_SECONDS if self.asleep else 0.0
            self.asleep = False
            self._begin_hobby(self._pick_hobby(hobbies), now + delay)
            if delay:
                return WAKING
            self._hobby_announced = True
            return Activity("hobby", started=True, hobby=self._hobby)
        if naps:
            if not self.asleep:
                self._since_nap = 0
                self._nap_until = now + self.rng.uniform(*NAP_SECONDS)
            self.asleep = True
            return ASLEEP
        self.asleep = False
        return AWAKE
