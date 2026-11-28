"""The emotion engine: conditions in, mood + animation + wellness score out.

Pure logic: no Qt, no Windows calls.
"""

from __future__ import annotations

from dataclasses import dataclass

from buddy.conditions import CRITICAL, WARNING, Condition, sort_conditions
from buddy.models import GB, Snapshot
from buddy.phrases import time_of_day
from buddy.routine import CHORES, HOBBIES, Activity

HAPPY = "happy"
CONTENT = "content"
UNEASY = "uneasy"
WORRIED = "worried"
STRESSED = "stressed"
PANICKED = "panicked"
SAD = "sad"
GROSSED_OUT = "grossed-out"
SLEEPY = "sleepy"
RELIEVED = "relieved"
PROUD = "proud"

MOODS = [HAPPY, CONTENT, UNEASY, WORRIED, STRESSED, PANICKED, SAD, GROSSED_OUT, SLEEPY, RELIEVED, PROUD]

ANIMATIONS = [
    "idle", "walk", "sleep", "happy_jump", "sad_slump", "angry_stomp", "worried_shake",
    "sick_dizzy", "sweating", "shivering", "panic", "relieved", "proud",
    "yawn", "hold_nose", "bloated", "petted", "giggle", "stretch",
    "dangle", "falling", "land_soft", "land_wobble", "land_splat",
    "sweep", "inspect", "listen", "organize", "write", "water", "polish",
    "karate_ready", "karate_kick", "karate_chop", "photo_aim", "photo_snap",
    "read", "dance", "juggle", "exercise", "sip", "blow", "paint", "read_news",
]

# kind -> (animation, prop, body tint)
SIGNATURES = {
    "cpu": ("sweating", "fan", "hot"),
    "temperature": ("sweating", "thermometer", "hot"),
    "ram": ("sick_dizzy", "windows", "normal"),
    "disk": ("bloated", "drive", "normal"),
    "battery_low": ("yawn", "battery", "normal"),
    "battery_health": ("sad_slump", "bandage", "pale"),
    "recycle": ("hold_nose", "bin", "green"),
    "uptime": ("yawn", "clock", "normal"),
    "network": ("worried_shake", "wifi", "normal"),
    "frozen": ("shivering", "frozen", "cold"),
    "device": ("worried_shake", "device", "normal"),
}

WARNING_MOODS = {
    "cpu": STRESSED,
    "ram": STRESSED,
    "temperature": WORRIED,
    "disk": SAD,
    "battery_health": SAD,
    "battery_low": SLEEPY,
    "recycle": GROSSED_OUT,
    "uptime": UNEASY,
    "network": UNEASY,
    "frozen": WORRIED,
    "device": UNEASY,
}

PENALTIES = {  # kind -> (warning, critical)
    "temperature": (18, 38),
    "battery_low": (15, 32),
    "disk": (16, 34),
    "ram": (14, 28),
    "cpu": (12, 26),
    "battery_health": (10, 22),
    "recycle": (8, 16),
    "uptime": (5, 10),
    "network": (5, 10),
    "frozen": (10, 20),
    "device": (7, 14),
}

IDLE_SLEEP_SECONDS = 300
RELIEF_SECONDS = 20
PROUD_STREAK_DAYS = 7
WORRY_COUNT = 3  # this many warnings at once is worrying whatever they are


@dataclass(frozen=True)
class Look:
    mood: str
    animation: str
    prop: str | None = None
    tint: str = "normal"
    focus: str | None = None  # condition key Buddy is reacting to


def wellness_score(snap: Snapshot | None, conditions: list[Condition]) -> int:
    """0-100: penalties for active problems plus a gentle nudge for near-misses."""
    score = 100.0
    for index, condition in enumerate(sort_conditions(conditions)):
        penalty = PENALTIES[condition.kind][condition.severity - 1]
        # Extra instances of the same trouble count, but a bit less.
        score -= penalty if index == 0 else penalty * 0.8
    if snap is not None:
        kinds = {c.kind for c in conditions}

        def strain(value, start, end, weight):
            return weight * min(1.0, max(0.0, (value - start) / (end - start)))

        if snap.cpu is not None and "cpu" not in kinds:
            score -= strain(snap.cpu, 40, 100, 6)
        if snap.ram is not None and "ram" not in kinds:
            score -= strain(snap.ram, 55, 90, 6)
        if snap.drives and "disk" not in kinds:
            tightest = min(d.free_percent for d in snap.drives)
            score -= strain(40 - tightest, 0, 30, 5)
        if snap.recycle is not None and "recycle" not in kinds:
            score -= strain(snap.recycle.size / GB, 0.25, 2, 3)
        if snap.battery and snap.battery.health and "battery_health" not in kinds:
            score -= strain(95 - snap.battery.health.percent, 0, 30, 4)
    return int(round(min(100.0, max(0.0, score))))


class EmotionEngine:
    def __init__(self):
        self.relief_until = 0.0
        self._act: Look | None = None  # a short performance: petted, stretching...
        self._act_until = 0.0

    def celebrate(self, now: float) -> None:
        self.relief_until = now + RELIEF_SECONDS
        self._act_until = 0.0

    def act(self, look: Look, now: float, seconds: float) -> None:
        self._act, self._act_until = look, now + seconds

    def interrupt(self) -> None:
        """Something needs attention: drop any celebration or performance."""
        self.relief_until = self._act_until = 0.0

    def decide(
        self,
        conditions: list[Condition],
        snap: Snapshot | None,
        now: float,
        *,
        streak_days: int = 0,
        urgent: frozenset[str] | set[str] = frozenset(),
        quiet: frozenset[str] | set[str] = frozenset(),
        activity: Activity | None = None,
        hour: int | None = None,
    ) -> Look:
        """`urgent` = keys ignored long enough to annoy; `quiet` = snoozed keys.

        `hour` (0-23), when given, lets a calm, healthy Buddy look a little
        sleepier late at night - purely cosmetic, never a reason to sleep.
        """
        ordered = sort_conditions(conditions)
        # Snoozed problems still show, but never ahead of ones the user has not hushed.
        ordered.sort(key=lambda c: c.key in quiet)
        worst = ordered[0] if ordered else None
        loud_critical = any(c.severity == CRITICAL and c.key not in quiet for c in ordered)

        if self._act is not None and now < self._act_until and not loud_critical:
            return self._act

        if now < self.relief_until and not loud_critical:
            first_half = now < self.relief_until - RELIEF_SECONDS / 2
            return Look(RELIEVED, "happy_jump" if first_half else "relieved")

        if worst is None:
            return self._healthy_look(snap, now, streak_days, activity, hour)

        animation, prop, tint = SIGNATURES[worst.kind]
        hushed = worst.key in quiet

        if worst.severity == CRITICAL:
            # A long uptime is overdue, not an emergency.
            mood = WORRIED if worst.kind == "uptime" else PANICKED
            if worst.kind == "battery_low":
                animation, tint = "shivering", "cold"
        elif len(ordered) >= WORRY_COUNT:
            mood = WORRIED
        else:
            mood = WARNING_MOODS[worst.kind]

        if not hushed:
            phase = now % 12.0
            if worst.key in urgent and phase < 4.0:
                animation = "angry_stomp"
            elif mood == PANICKED and phase < 5.0:
                animation = "panic"
            elif mood == WORRIED and phase < 3.0:
                animation = "worried_shake"

        return Look(mood, animation, prop, tint, worst.key)

    def _healthy_look(self, snap, now, streak_days, activity, hour=None) -> Look:
        if snap is None:
            return Look(CONTENT, "idle")
        if snap.idle >= IDLE_SLEEP_SECONDS:
            return Look(SLEEPY, "sleep")
        if activity is not None:
            if activity.state == "asleep":
                return Look(SLEEPY, "sleep")
            if activity.state == "waking":
                return Look(SLEEPY, "stretch")
            if activity.state == "chore":
                animation, prop = CHORES[activity.chore]
                return Look(CONTENT, animation, prop)
            if activity.state == "hobby":
                animation, prop = HOBBIES[activity.hobby]
                return Look(HAPPY, animation, prop)
        score = wellness_score(snap, [])
        if streak_days >= PROUD_STREAK_DAYS and score >= 80:
            return Look(PROUD, "proud" if now % 20.0 < 7.0 else "idle", "medal")
        if score >= 88:
            return Look(HAPPY, "happy_jump" if now % 45.0 < 2.4 else "idle")
        if score >= 70:
            if hour is not None and time_of_day(hour) == "night" and now % 30.0 < 5.0:
                return Look(SLEEPY, "yawn")
            return Look(CONTENT, "idle")
        return Look(UNEASY, "idle")
