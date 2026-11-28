"""Hobbies, paintings, and the weather. No test touches the internet."""

import json
import random
import time

import pytest

from buddy import phrases, weather
from buddy.routine import HOBBIES, HOBBY_SECONDS, PAINT_SECONDS, Routine

pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402

from buddy import app as app_module  # noqa: E402
from buddy.ui import art  # noqa: E402
from buddy.ui.settings_dialog import SettingsDialog  # noqa: E402
from test_ui import controller, emptied, qapp  # noqa: E402,F401  (shared fixtures)

T = 1_000_000.0
FUN = ["read", "dance", "tea"]


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(test, limit=5000):
    for _ in range(limit // 50):
        if test():
            return True
        wait(50)
    return False


def live(routine, seconds, hobbies=FUN, **options):
    options.setdefault("chores", False)
    options.setdefault("nap_after", 20)
    return [routine.update(T + at, calm=True, idle=0, available=[], hobbies=hobbies, **options)
            for at in range(seconds)]


# -- the routine -------------------------------------------------------------------

def test_quiet_time_mixes_hobbies_and_naps():
    history = live(Routine(T, random.Random(3)), 900)
    states = [a.state for a in history]
    assert states[:20] == ["awake"] * 20 and states[20] == "hobby"
    assert {"hobby", "asleep", "waking"} <= set(states)
    started = [a.hobby for a in history if a.started]
    assert set(started) == set(FUN)
    assert all(a != b for a, b in zip(started, started[1:]))
    assert states.count("hobby") > 100 and states.count("asleep") > 100


def test_each_hobby_finishes_once():
    history = live(Routine(T, random.Random(1)), 400)
    finished = [a.finished for a in history if a.finished]
    started = [a.hobby for a in history if a.started]
    assert finished and finished == started[:len(finished)]


def test_two_hobbies_before_each_nap():
    states = [a.state for a in live(Routine(T, random.Random(2)), 120)]
    first_nap = states.index("asleep")
    assert states[:first_nap].count("hobby") == 2 * int(HOBBY_SECONDS)


def test_without_naps_hobbies_simply_continue():
    states = [a.state for a in live(Routine(T), 300, naps=False)]
    assert "asleep" not in states and states.count("hobby") > 150


def test_interrupted_hobby_is_not_finished():
    routine = Routine(T)
    routine.force("paint", T)
    routine.update(T + 1, calm=True, idle=0, available=[])
    routine.poke(T + 5)
    later = live(routine, 60, hobbies=[])
    assert not any(a.finished for a in later)


def test_trouble_and_absence_end_hobbies():
    for options in ({"calm": False, "idle": 0}, {"calm": True, "idle": 900}):
        routine = Routine(T)
        live(routine, 25)
        after = routine.update(T + 25, available=[], hobbies=FUN, **options)
        assert after.state != "hobby" and after.finished is None


def test_asked_for_hobby_runs_even_if_you_are_still():
    routine = Routine(T)
    routine.force("tea", T)
    activity = routine.update(T + 1, calm=True, idle=900, available=[], hobbies=[])
    assert (activity.state, activity.hobby) == ("hobby", "tea")


def test_painting_takes_longer():
    routine = Routine(T)
    routine.force("paint", T)
    done = [a.finished for a in live(routine, int(PAINT_SECONDS) + 3, hobbies=[])]
    assert done.count("paint") == 1 and done.index("paint") >= PAINT_SECONDS


# -- paintings ---------------------------------------------------------------------

def test_paintings_vary_and_cover_every_style(qapp):
    seen = {}
    for seed in range(24):
        image, title = art.create(seed)
        assert (image.width(), image.height()) == (art.WIDTH, art.HEIGHT) and title
        seen[title.split()[1]] = image
    assert len(seen) >= 6
    assert art.create(5)[0] == art.create(5)[0] != art.create(6)[0]


@pytest.fixture
def painter(controller, tmp_path, snap):
    c = controller()
    c.settings.update(paintings_folder=str(tmp_path / "art"), chattiness="chatty")
    c.on_snapshot(snap(1.0))
    c.bubble.hide()
    return c


def paint_to_the_end(c):
    c.do_hobby("paint")
    assert c.look.animation == "paint" and c.pet.art is not None
    c.routine._hobby_end = time.time()  # skip to the last brush stroke
    c.refresh_look()


def saved(c):
    return sorted(c.paintings_folder().glob("Painting *.png"))


def test_finished_painting_is_saved_and_shown(painter):
    paint_to_the_end(painter)
    assert until(lambda: "I painted" in painter.bubble.text.text())
    assert len(saved(painter)) == 1 and painter.pet.art is None
    assert QImage(str(saved(painter)[0])).width() == art.WIDTH
    assert painter.state["paintings"]["count"] == 1


def test_interrupted_painting_leaves_no_file(painter):
    painter.do_hobby("paint")
    painter.routine.poke(time.time())
    painter.refresh_look()
    wait(400)
    assert painter.pet.art is None and saved(painter) == []


def test_daily_limit_stops_buddy_painting_unasked(painter):
    painter.settings["paintings_per_day"] = 1
    assert "paint" in painter._available_hobbies(time.time())
    paint_to_the_end(painter)
    assert "paint" not in painter._available_hobbies(time.time())
    painter.state["paintings"]["date"] = "2000-01-01"
    assert "paint" in painter._available_hobbies(time.time())


def test_demo_painting_saves_nothing(controller, tmp_path):
    c = controller(demo=True)
    c.settings["paintings_folder"] = str(tmp_path / "art")
    c.pet.art, c._painting = art.create(1)
    c._finish_painting()
    wait(300)
    assert not (tmp_path / "art").exists() and "Demo mode" in c.bubble.text.text()


def test_hobbies_are_in_the_menu(painter):
    painter._fill_menu(painter.tray_menu, tray=True)
    activities = next(a.menu() for a in painter.tray_menu.actions() if a.text() == "Activities")
    assert len([a for a in activities.actions() if a.text()]) == len(HOBBIES) + 1


# -- weather -------------------------------------------------------------------------

GEO = {"results": [{"name": "Springfield", "latitude": 10.5, "longitude": 20.25}]}
FORECAST = {
    "current": {"temperature_2m": 30.6, "weather_code": 2},
    "daily": {"weather_code": [3, 95], "temperature_2m_max": [41.2, 33.0],
              "temperature_2m_min": [27.4, 26.0], "precipitation_probability_max": [15, 80],
              "wind_speed_10m_max": [20.0, 61.0]},
}
NEWS = """<?xml version="1.0"?><rss><channel>
<item><title>Football results are in - Daily Bugle</title>
  <link>https://news.google.com/a</link><source>Daily Bugle</source></item>
<item><title>Storm warning issued for the coast - Weather Wire</title>
  <link>https://news.google.com/b</link><source>Weather Wire</source></item>
<item><title>Springfield braces for ‘record’ heat — ☀ stay inside - The Post</title>
  <link>https://news.google.com/c</link><source>The Post</source></item>
<item><title>Rain expected</title><link>https://evil.example/steal</link></item>
</channel></rss>""".encode("utf-8")


def fake_download(asked=None):
    def download(url):
        if asked is not None:
            asked.append(url)
        if "geocoding" in url:
            return json.dumps(GEO).encode()
        if "api.open-meteo" in url:
            return json.dumps(FORECAST).encode()
        return NEWS
    return download


def test_fetch_builds_a_report():
    asked = []
    report = weather.fetch(" Springfield ", fake_download(asked))
    assert (report.city, report.temperature, report.high, report.low) == \
        ("Springfield", 31, 41, 27)
    assert report.events == ("extreme heat today", "thunderstorms tomorrow",
                             "strong winds tomorrow")
    assert [h.source for h in report.headlines] == ["The Post", "Weather Wire"]
    assert len(asked) == 3 and all(url.startswith("https://") for url in asked)


def test_headlines_are_cleaned_and_links_checked():
    report = weather.fetch("Springfield", fake_download())
    title = report.headlines[0].title
    assert title == "Springfield braces for 'record' heat - stay inside"
    assert all(h.link.startswith(weather.NEWS_LINK_PREFIX) for h in report.headlines)
    assert weather.parse_headlines(b"<not xml", "x") == ()
    assert len(weather.plain_text("w" * 500)) == 140


@pytest.mark.parametrize("title,about", [
    ("Heavy rainfall floods roads", True), ("Sandstorms expected", True),
    ("Windy weekend ahead", True), ("Train strike hits the theatre", False),
    ("Thousands visit the new window gallery", False),
])
def test_only_weather_headlines(title, about):
    xml = (f"<rss><channel><item><title>{title}</title>"
           f"<link>https://news.google.com/x</link></item></channel></rss>").encode()
    assert bool(weather.parse_headlines(xml, "Springfield")) is about


def test_forecast_survives_without_news():
    def download(url):
        if "news.google" in url:
            raise weather.WeatherError("blocked")
        return fake_download()(url)

    assert weather.fetch("Springfield", download).headlines == ()


@pytest.mark.parametrize("reply", [b"{}", b"not json", b'{"results": []}'])
def test_unknown_city_or_bad_reply_is_explained(reply):
    with pytest.raises(weather.WeatherError):
        weather.fetch("Nowhere", lambda url: reply)


def test_weather_line_reads_well():
    report = weather.fetch("Springfield", fake_download())
    line = phrases.weather_line(report, report.headlines[0])
    assert line.startswith("Springfield now: 31°C and partly cloudy. Today 27 to 41°C")
    assert "15% chance of rain" in line and "Heads up: extreme heat today" in line
    assert "(The Post)" in line


def test_nothing_is_fetched_without_a_city(painter):
    painter.fetch_weather = lambda city: pytest.fail("no city, no internet")
    painter._maybe_fetch_weather(time.time())
    painter.do_hobby("weather")
    wait(100)
    assert "Settings" in painter.bubble.text.text()


def test_weather_is_mentioned_once_then_rests(painter):
    painter.settings.update(weather_city="Springfield", chattiness="normal")
    asked = []
    painter.fetch_weather = lambda city: (asked.append(city),
                                          weather.fetch(city, fake_download()))[1]
    painter._maybe_fetch_weather(time.time())
    assert until(lambda: painter.weather is not None)
    painter._maybe_fetch_weather(time.time())  # still fresh: no second request
    assert asked == ["Springfield"] and not painter.bubble.isVisible()
    assert "weather" in painter._available_hobbies(time.time())
    painter.routine.force("weather", time.time())
    painter.refresh_look()
    assert painter.look.animation == "read_news"
    assert "Springfield now" in painter.bubble.text.text()
    assert "weather" not in painter._available_hobbies(time.time())


def test_read_more_opens_only_on_request(painter, monkeypatch):
    opened = []
    monkeypatch.setattr(app_module.actions, "open_link",
                        lambda url: (opened.append(url), (True, ""))[1])
    painter.settings["weather_city"] = "Springfield"
    painter.fetch_weather = lambda city: weather.fetch(city, fake_download())
    painter.do_hobby("weather")
    assert until(lambda: "Springfield now" in painter.bubble.text.text())
    assert opened == []
    painter.open_news("https://evil.example/")
    painter.open_news("https://news.google.com/c")
    assert opened == ["https://news.google.com/c"]


def test_fetch_failure_is_only_voiced_when_asked(painter):
    def fail(city):
        raise weather.WeatherError("I couldn't reach the internet for the weather.")

    painter.settings["weather_city"] = "Springfield"
    painter.fetch_weather = fail
    painter._maybe_fetch_weather(time.time())
    wait(300)
    assert not painter.bubble.isVisible() or "internet" not in painter.bubble.text.text()
    painter.do_hobby("weather")
    assert until(lambda: "internet" in painter.bubble.text.text())


def test_quiet_buddy_keeps_the_news_to_themselves(painter):
    painter.settings.update(weather_city="Springfield", chattiness="quiet")
    painter.weather = weather.fetch("Springfield", fake_download())
    painter._weather_at = time.time()
    assert "weather" not in painter._available_hobbies(time.time())


def test_new_settings_round_trip(qapp, settings):
    settings.update(weather_city="Springfield", painting=False, paintings_per_day=7)
    dialog = SettingsDialog(settings, False, None)
    assert dialog.values() == settings
    assert not dialog.numbers["paintings_per_day"].isEnabled()
