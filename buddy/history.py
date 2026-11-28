"""Daily warning log, healthy streak and the daily summary.

Pure logic operating on the saved-state dictionary.
"""

from __future__ import annotations

from datetime import datetime

from buddy.conditions import CRITICAL, Condition

# A day only counts toward the streak if Buddy watched it for at least this long.
MIN_OBSERVED_SECONDS = 30 * 60


class History:
    def __init__(self, state: dict):
        self.state = state

    def roll_over(self, now: datetime) -> None:
        today = self.state["today"]
        date = now.date().isoformat()
        if today.get("date") == date:
            return
        if (today.get("date") and not today.get("warnings")
                and today.get("observed_seconds", 0) >= MIN_OBSERVED_SECONDS):
            self.state["streak_days"] += 1
        self.state["today"] = {"date": date, "warnings": {}, "observed_seconds": 0}

    def record(self, conditions: list[Condition], now: datetime, elapsed: float) -> None:
        self.roll_over(now)
        today = self.state["today"]
        today["observed_seconds"] = today.get("observed_seconds", 0) + int(round(max(0.0, elapsed)))
        warnings = today.setdefault("warnings", {})
        for condition in conditions:
            old = warnings.get(condition.key)
            if old is None or condition.severity > old["severity"]:
                warnings[condition.key] = {
                    "severity": condition.severity,
                    "label": condition.label,
                    "time": now.strftime("%H:%M"),
                }
        if conditions:
            self.state["streak_days"] = 0

    def summary_due(self, now: datetime, at: str) -> bool:
        self.roll_over(now)
        if self.state["summary_shown_date"] == now.date().isoformat():
            return False
        if self.state["today"]["observed_seconds"] < 60:
            return False
        try:
            hour, minute = (int(part) for part in at.split(":", 1))
        except ValueError:
            hour, minute = 18, 0
        return (now.hour, now.minute) >= (hour, minute)

    def mark_summary_shown(self, now: datetime) -> None:
        self.state["summary_shown_date"] = now.date().isoformat()

    def summary(self) -> tuple[str, list[str]]:
        warnings = self.state["today"].get("warnings", {})
        if not warnings:
            lines = ["Nothing went wrong while I was watching."]
            streak = self.state["streak_days"]
            if streak:
                lines.append(f"Healthy streak before today: {streak} day{'s' if streak != 1 else ''}.")
            return "All healthy today!", lines
        count = len(warnings)
        lines = []
        for item in sorted(warnings.values(), key=lambda w: (-w["severity"], w["time"])):
            tag = " (critical)" if item["severity"] == CRITICAL else ""
            lines.append(f"{item['time']}  {item['label']}{tag}")
        return f"{count} warning{'s' if count != 1 else ''} today", lines
