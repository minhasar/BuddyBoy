"""Made-up readings for `--demo` (no Qt, so it can be tested on its own)."""

from __future__ import annotations

from dataclasses import replace

from buddy.models import (GB, Battery, BatteryHealth, Culprit, DeviceProblem, Drive, MediaUse,
                          RecycleBin, Snapshot, Temperature, Volume)
from buddy.nudges import Nudge
from buddy.weather import Headline, Report

GOOD_HEALTH = BatteryHealth(50000, 46500, 120)

HEALTHY = Snapshot(
    monotonic=0, cpu=12, ram=45, ram_used=7 * GB, ram_total=16 * GB,
    drives=(Drive("C:", 500 * GB, 260 * GB), Drive("D:", 1000 * GB, 640 * GB)),
    battery=Battery(82, False, False, GOOD_HEALTH),
    recycle=RecycleBin(int(0.2 * GB), 12), temperature=Temperature(48, "demo"),
    uptime=5 * 3600, online=True, idle=0, top_app=Culprit("Chrome", size=int(1.2 * GB)),
    media=(), frozen=(), devices=(),
    volumes=(Volume("C:", 1, "Windows", 500 * GB, 260 * GB),
             Volume("D:", 2, "Data", 1000 * GB, 640 * GB)),
)

SCENES: list[tuple[str, dict]] = [
    ("healthy", {}),
    ("busy CPU", {"cpu": 91}),
    ("fixed", {}),
    ("a memory hog", {"ram": 63, "top_app": Culprit("Chrome", size=int(5.8 * GB))}),
    ("full Recycle Bin", {"recycle": RecycleBin(int(6.2 * GB), 843)}),
    ("fixed", {}),
    ("low disk space", {"drives": (Drive("C:", 500 * GB, 41 * GB),)}),
    ("disk critical", {"drives": (Drive("C:", 500 * GB, 11 * GB),)}),
    ("fixed", {}),
    ("low battery", {"battery": Battery(17, False, False, GOOD_HEALTH)}),
    ("battery critical", {"battery": Battery(6, False, False, GOOD_HEALTH)}),
    ("charging again", {"battery": Battery(9, True, True, GOOD_HEALTH)}),
    ("worn battery", {"battery": Battery(70, True, True, BatteryHealth(50000, 29000, 910))}),
    ("overheating", {"temperature": Temperature(93, "demo")}),
    ("long uptime", {"uptime": 9 * 86400}),
    ("offline", {"online": False}),
    ("fixed", {}),
    ("a frozen app", {"frozen": ("Excel",)}),
    ("fixed", {}),
    ("a broken device",
     {"devices": (DeviceProblem("DEMO\\AUDIO", "USB Audio Device", 43),)}),
    ("fixed", {}),
    ("a healthy week", {}),
    ("time for a break", {}),
    ("plugged in for days", {"battery": Battery(100, True, False, GOOD_HEALTH)}),
    ("being petted", {}),
    ("chore: sweeping", {}),
    ("chore: checking drives", {}),
    ("chore: listening to the CPU", {}),
    ("chore: sorting memory", {}),
    ("chore: battery notes", {}),
    ("chore: watering", {}),
    ("chore: polishing", {}),
    ("nap time", {}),
    ("a long drop", {}),
    ("karate: a file", {}),
    ("karate: a folder", {}),
    ("microphone in use", {"media": (MediaUse("microphone", "Teams"),)}),
    ("camera in use", {"media": (MediaUse("camera", "Zoom"),)}),
    ("new drive plugged in",
     {"volumes": HEALTHY.volumes + (Volume("E:", 3, "HOLIDAY", 64 * GB, 51 * GB, True),)}),
    ("taking a photo", {}),
    ("hobby: reading", {}),
    ("hobby: dancing", {}),
    ("hobby: juggling", {}),
    ("hobby: exercise", {}),
    ("hobby: tea time", {}),
    ("hobby: bubbles", {}),
    ("hobby: painting", {}),
    ("hobby: weather news", {}),
    ("you stepped away", {"idle": 900}),
]

DEMO_HOBBIES = {
    "hobby: reading": "read",
    "hobby: dancing": "dance",
    "hobby: juggling": "ball",
    "hobby: exercise": "exercise",
    "hobby: tea time": "tea",
    "hobby: bubbles": "bubbles",
    "hobby: painting": "paint",
    "hobby: weather news": "weather",
}

DEMO_WEATHER = Report(
    city="Demo City", temperature=31, sky="partly cloudy", high=36, low=27, rain_chance=40,
    events=("thunderstorms tomorrow",),
    headlines=(Headline("Pretend storm expected to bring pretend rain", "Demo News",
                        "https://news.google.com/"),),
)

DEMO_CHORES = {
    "chore: sweeping": "bin",
    "chore: checking drives": "drive",
    "chore: listening to the CPU": "cpu",
    "chore: sorting memory": "ram",
    "chore: battery notes": "battery",
    "chore: watering": "water",
    "chore: polishing": "polish",
    "nap time": "asleep",
}

# Scenes that show a reminder or a reaction rather than a reading.
DEMO_NUDGES = {
    "time for a break": Nudge("break", {"minutes": 60}),
    "plugged in for days": Nudge("battery_care", {"duration": "3 days"}),
}

DEMO_CULPRITS = {
    "cpu": Culprit("Chrome", share=64),
    "ram": Culprit("Chrome", size=int(4.2 * GB)),
}


def scene_snapshot(index: int, monotonic: float) -> Snapshot:
    return replace(HEALTHY, monotonic=monotonic, **SCENES[index][1])
