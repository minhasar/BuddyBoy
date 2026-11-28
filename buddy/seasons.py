"""Which skin matches the time of year - pure logic, no Qt."""

from __future__ import annotations

MONTH_SEASONS = {
    12: "winter", 1: "winter", 2: "winter",
    3: "spring", 4: "spring", 5: "spring",
    6: "summer", 7: "summer", 8: "summer",
    9: "autumn", 10: "autumn", 11: "autumn",
}

# season -> a key from buddy.ui.character.SKINS
SEASON_SKINS = {
    "winter": "ocean",
    "spring": "classic",
    "summer": "sunset",
    "autumn": "gold",
}


def season_for_month(month: int) -> str:
    return MONTH_SEASONS[month]


def seasonal_skin(month: int) -> str:
    return SEASON_SKINS[season_for_month(month)]
