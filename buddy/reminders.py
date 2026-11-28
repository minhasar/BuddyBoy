"""Personal "remind me to..." reminders: pure logic, no Qt.

Stored as plain dicts (JSON-friendly, same as the rest of Store.state):
{"id": str, "text": str, "when": float epoch seconds}.
"""

from __future__ import annotations

import uuid


def add(reminders: list[dict], text: str, when: float) -> list[dict]:
    """Returns a new list, due-soonest first, with the reminder appended."""
    entry = {"id": uuid.uuid4().hex, "text": text, "when": when}
    return sorted([*reminders, entry], key=lambda r: r["when"])


def remove(reminders: list[dict], reminder_id: str) -> list[dict]:
    return [r for r in reminders if r["id"] != reminder_id]


def due(reminders: list[dict], now: float) -> list[dict]:
    """Reminders whose time has come, due-soonest first."""
    return sorted((r for r in reminders if r["when"] <= now), key=lambda r: r["when"])
