from buddy import seasons
from buddy.ui.character import SKINS


def test_season_for_month_covers_the_year():
    assert seasons.season_for_month(1) == "winter"
    assert seasons.season_for_month(4) == "spring"
    assert seasons.season_for_month(7) == "summer"
    assert seasons.season_for_month(10) == "autumn"
    assert seasons.season_for_month(12) == "winter"  # December wraps to winter


def test_every_month_has_a_season_and_a_real_skin():
    for month in range(1, 13):
        season = seasons.season_for_month(month)
        assert season in ("winter", "spring", "summer", "autumn")
        assert seasons.seasonal_skin(month) in SKINS
