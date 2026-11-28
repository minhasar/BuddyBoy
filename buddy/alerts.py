"""When Buddy speaks up: cooldowns, escalation, snoozing and "you fixed it".

Pure logic. Times are seconds since the epoch so snoozes survive restarts.
"""

from __future__ import annotations

from dataclasses import dataclass

from buddy.conditions import CRITICAL, Condition, sort_conditions

GLOBAL_GAP = 45.0  # between any two bubbles
CRITICAL_GAP = 10.0  # ... unless something critical is waiting
MAX_LEVEL = 2
BACKOFF_AFTER = 4  # after this many unanswered alerts, halve the frequency
MIN_CRITICAL_COOLDOWN = 120.0
NOTICEABLE_SECONDS = 60.0
# Readings that bounce need to stay good for a bit before we celebrate.
SETTLE_SECONDS = {"cpu": 20.0, "ram": 20.0, "temperature": 20.0, "network": 10.0}


@dataclass
class _Track:
    condition: Condition
    first_seen: float
    shows: int = 0
    last_shown: float = 0.0
    gone_since: float | None = None


@dataclass(frozen=True)
class Alert:
    condition: Condition
    level: int  # 0 gentle, 1 firmer, 2 urgent


class AlertManager:
    def __init__(self, snoozes: dict | None = None, *, gap: float = GLOBAL_GAP,
                 settle: dict | None = None):
        # key -> {"until": epoch, "severity": int}; shared with the saved state.
        self.snoozes = snoozes if snoozes is not None else {}
        self.gap = gap
        self.settle = SETTLE_SECONDS if settle is None else settle
        self.tracks: dict[str, _Track] = {}
        self._last_any = 0.0

    # -- snoozing ---------------------------------------------------------

    def snooze(self, key: str, until: float, severity: int = CRITICAL) -> None:
        """`key` is a condition key, or "all"."""
        self.snoozes[key] = {"until": until, "severity": severity}

    def clear_snoozes(self) -> None:
        self.snoozes.clear()

    def muted(self, key: str, now: float) -> bool:
        """For reminders without a severity: snoozed by name or by "all"."""
        return any(isinstance(entry, dict) and entry.get("until", 0) > now
                   for entry in (self.snoozes.get("all"), self.snoozes.get(key)))

    # -- sharing the voice with other kinds of bubble --------------------------

    def can_speak(self, now: float) -> bool:
        return now - self._last_any >= self.gap

    def spoke(self, now: float) -> None:
        self._last_any = now

    def is_snoozed(self, condition: Condition, now: float) -> bool:
        for key in ("all", condition.key):
            entry = self.snoozes.get(key)
            if not isinstance(entry, dict) or entry.get("until", 0) <= now:
                continue
            # Something that got worse since you snoozed it may speak again.
            if condition.severity <= entry.get("severity", CRITICAL):
                return True
        return False

    def _prune(self, now: float) -> None:
        for key in [k for k, v in self.snoozes.items()
                    if not isinstance(v, dict) or v.get("until", 0) <= now]:
            del self.snoozes[key]

    # -- state used by the emotion engine ----------------------------------

    def urgent_keys(self) -> set[str]:
        return {k for k, t in self.tracks.items() if t.shows > MAX_LEVEL}

    def quiet_keys(self, now: float) -> set[str]:
        return {k for k, t in self.tracks.items() if self.is_snoozed(t.condition, now)}

    def acknowledge(self, key: str, now: float) -> None:
        """The user reacted: start gently again after a full cooldown."""
        track = self.tracks.get(key)
        if track:
            track.shows = 1
            track.last_shown = now

    def forget(self, keys=None) -> None:
        if keys is None:
            self.tracks.clear()
        else:
            for key in keys:
                self.tracks.pop(key, None)

    # -- main step ----------------------------------------------------------

    def update(
        self,
        conditions: list[Condition],
        now: float,
        cooldown_seconds: float,
        quiet: bool = False,
        min_severity: int = 0,
    ) -> tuple[Alert | None, list[Condition]]:
        """Returns (alert to show now or None, problems that were just fixed).

        `quiet` (Do Not Disturb) holds alerts back without counting them, and
        `min_severity` does the same for anything milder.
        """
        self._prune(now)
        current = {c.key: c for c in conditions}
        fixed: list[Condition] = []

        for key, track in list(self.tracks.items()):
            if key in current:
                continue
            if track.gone_since is None:
                track.gone_since = now
            if now - track.gone_since >= self.settle.get(track.condition.kind, 0.0):
                # Celebrate anything Buddy mentioned, or visibly fretted over.
                if track.shows or track.gone_since - track.first_seen >= NOTICEABLE_SECONDS:
                    fixed.append(track.condition)
                del self.tracks[key]

        for key, condition in current.items():
            track = self.tracks.get(key)
            if track is None:
                self.tracks[key] = _Track(condition, first_seen=now)
                continue
            if condition.severity > track.condition.severity:
                track.shows = 0  # worse than before: say so straight away
            track.condition = condition
            track.gone_since = None

        if quiet:
            return None, fixed

        for condition in sort_conditions(current.values()):
            track = self.tracks[condition.key]
            if condition.severity < min_severity or self.is_snoozed(condition, now):
                continue
            fresh_critical = condition.severity == CRITICAL and not track.shows
            gap = min(CRITICAL_GAP, self.gap) if fresh_critical else self.gap
            if now - self._last_any < gap:
                continue
            if track.shows and now - track.last_shown < self._cooldown(track, cooldown_seconds):
                continue
            level = min(track.shows, MAX_LEVEL)
            track.shows += 1
            track.last_shown = now
            self._last_any = now
            return Alert(condition, level), fixed

        return None, fixed

    @staticmethod
    def _cooldown(track: _Track, base: float) -> float:
        if track.condition.severity == CRITICAL:
            base = max(MIN_CRITICAL_COOLDOWN, base / 3)
        if track.shows >= BACKOFF_AFTER:
            base *= 2
        return base
