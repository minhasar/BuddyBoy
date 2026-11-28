"""Weather and weather headlines for the city you choose.

The only data sent out is that city name (and its coordinates), to:
  * Open-Meteo (open-meteo.com) for the forecast, CC BY 4.0
  * Google News for headlines, as an RSS search
Nothing is fetched until a city is entered in Settings.

Windows' own HTTP component is used: it honours the system proxy and adds far
less memory than Python's networking libraries.
"""

from __future__ import annotations

import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import quote_plus

GEOCODE_URL = ("https://geocoding-api.open-meteo.com/v1/search"
               "?name={name}&count=1&language=en&format=json")
FORECAST_URL = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                "&current=temperature_2m,weather_code"
                "&daily=weather_code,temperature_2m_max,temperature_2m_min,"
                "precipitation_probability_max,wind_speed_10m_max"
                "&timezone=auto&forecast_days=2")
NEWS_URL = "https://news.google.com/rss/search?q={query}&hl=en&gl=US&ceid=US:en"
NEWS_LINK_PREFIX = "https://news.google.com/"
MAX_BYTES = 3_000_000
HEAT_CELSIUS = 40
WIND_KMH = 50

WEATHER_WORDS = re.compile(  # whole words: "train" is not rain, nor "theatre" heat
    r"\b(weather|rain(s|y|fall|storms?)?|storms?|stormy|thunder(storms?)?|flood(s|ed|ing)?|"
    r"heat(wave)?s?|temperatures?|fog(gy)?|wind(s|y)?|dust(storms?)?|sandstorms?|"
    r"snow(y|fall|storms?)?|cyclones?|hurricanes?|typhoons?|tornado(es|s)?|forecasts?|"
    r"humid(ity)?|cold|hail(storms?)?|drought|monsoon|wildfires?)\b", re.IGNORECASE)


class WeatherError(Exception):
    """The message is meant to be shown to the user."""


@dataclass(frozen=True)
class Headline:
    title: str
    source: str
    link: str


@dataclass(frozen=True)
class Report:
    city: str
    temperature: int
    sky: str
    high: int
    low: int
    rain_chance: int | None
    events: tuple[str, ...]
    headlines: tuple[Headline, ...] = ()


def plain_text(text: str, limit: int = 140) -> str:
    """Outside text, made safe to draw: ordinary punctuation and Latin letters
    only (rare symbols would load large fallback fonts), and not too long."""
    swaps = {0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2013: "-", 0x2014: "-",
             0x2026: "...", 0x00A0: " "}
    text = unicodedata.normalize("NFKC", str(text)).translate(swaps)
    text = "".join(c for c in text if 32 <= ord(c) < 0x250)
    text = " ".join(text.split()).replace("<", "(").replace(">", ")")
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def describe(code: int) -> str:
    if code == 0:
        return "clear"
    if code in (1, 2):
        return "partly cloudy"
    if code == 3:
        return "cloudy"
    if code in (45, 48):
        return "foggy"
    if 51 <= code <= 57:
        return "drizzly"
    if 61 <= code <= 67:
        return "rainy"
    if 71 <= code <= 77 or code in (85, 86):
        return "snowy"
    if 80 <= code <= 82:
        return "showery"
    if code >= 95:
        return "stormy"
    return "mixed"


def notable(code: int, high: float, wind: float) -> list[str]:
    events = []
    if code >= 95:
        events.append("thunderstorms")
    elif code in (65, 67, 82):
        events.append("heavy rain")
    elif code in (73, 75, 86):
        events.append("heavy snow")
    elif code in (45, 48):
        events.append("fog")
    if high >= HEAT_CELSIUS:
        events.append("extreme heat")
    if wind >= WIND_KMH:
        events.append("strong winds")
    return events


def parse_place(data: dict) -> tuple[str, float, float]:
    try:
        first = data["results"][0]
        return plain_text(first["name"], 40), float(first["latitude"]), float(first["longitude"])
    except (KeyError, IndexError, TypeError, ValueError):
        raise WeatherError("I couldn't find that city. Check the spelling in Settings.") from None


def parse_forecast(city: str, data: dict) -> Report:
    try:
        current, daily = data["current"], data["daily"]
        events: list[str] = []
        for day, when in enumerate(("today", "tomorrow")):
            if day >= len(daily["weather_code"]):
                break
            for event in notable(int(daily["weather_code"][day]),
                                 float(daily["temperature_2m_max"][day]),
                                 float(daily["wind_speed_10m_max"][day])):
                events.append(f"{event} {when}")
        chance = daily.get("precipitation_probability_max", [None])[0]
        return Report(
            city=city,
            temperature=round(float(current["temperature_2m"])),
            sky=describe(int(current["weather_code"])),
            high=round(float(daily["temperature_2m_max"][0])),
            low=round(float(daily["temperature_2m_min"][0])),
            rain_chance=None if chance is None else int(chance),
            events=tuple(events),
        )
    except (KeyError, IndexError, TypeError, ValueError):
        raise WeatherError("The weather service sent something I couldn't read.") from None


def parse_headlines(xml: bytes, city: str, limit: int = 5) -> tuple[Headline, ...]:
    """Headlines that mention the city or the weather; anything odd is skipped."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return ()
    found = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        source = (item.findtext("source") or "").strip()
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3]
        lowered = title.lower()
        if not (WEATHER_WORDS.search(title) and link.startswith(NEWS_LINK_PREFIX)):
            continue
        headline = Headline(plain_text(title), plain_text(source, 40) or "news", link)
        if city.lower() in lowered:
            found.insert(sum(city.lower() in h.title.lower() for h in found), headline)
        else:
            found.append(headline)
    return tuple(found[:limit])


def _download(url: str) -> bytes:
    import pythoncom
    import win32com.client

    try:
        request = win32com.client.Dispatch("WinHttp.WinHttpRequest.5.1")
        request.SetTimeouts(8000, 8000, 8000, 12000)  # resolve, connect, send, receive
        request.Open("GET", url, False)
        request.SetRequestHeader("User-Agent", "DesktopPet/1.0")
        request.Send()
        if request.Status != 200:
            raise WeatherError(f"The news service answered with error {request.Status}.")
        body = bytes(request.ResponseBody)
    except pythoncom.com_error:
        raise WeatherError("I couldn't reach the internet for the weather.") from None
    if len(body) > MAX_BYTES:
        raise WeatherError("The reply was far too large, so I ignored it.")
    return body


def _json(body: bytes) -> dict:
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise WeatherError("The weather service sent something I couldn't read.") from None


def fetch(city: str, download=_download) -> Report:
    """Blocking: call from a background thread with COM initialised."""
    name, latitude, longitude = parse_place(
        _json(download(GEOCODE_URL.format(name=quote_plus(city.strip())))))
    report = parse_forecast(name, _json(download(
        FORECAST_URL.format(lat=round(latitude, 3), lon=round(longitude, 3)))))
    try:
        news = parse_headlines(download(NEWS_URL.format(
            query=quote_plus(f'"{name}" weather when:3d'))), name)
    except WeatherError:
        news = ()  # the forecast is still worth having
    return Report(**{**report.__dict__, "headlines": news})
