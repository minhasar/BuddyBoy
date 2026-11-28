"""Culprit naming, break and battery-care reminders, and petting detection."""

import random
from types import SimpleNamespace

import pytest

from buddy import phrases
from buddy.alerts import AlertManager
from buddy.conditions import CRITICAL, WARNING, Condition
from buddy.config import Store
from buddy.models import GB, Battery, Culprit
from buddy.monitors import processes
from buddy.mood import EmotionEngine, Look
from buddy.nudges import BatteryCare, BreakTimer
from buddy.petting import PettingDetector

T = 1_000_000.0
HOUR = 3600.0


# -- culprits ------------------------------------------------------------------

def fake_process(pid, name, private=0, cpu=0.0):
    return processes.Process(pid, name, private, cpu)


def test_memory_culprit_adds_up_an_apps_processes(monkeypatch):
    running = [fake_process(10, "chrome.exe", 2 * GB), fake_process(11, "chrome.exe", 3 * GB),
               fake_process(12, "devenv.exe", 4 * GB),
               fake_process(4, "Memory Compression", 20 * GB),
               fake_process(0, "System Idle Process", 20 * GB)]
    monkeypatch.setattr(processes, "list_processes", lambda: running)
    monkeypatch.setattr(processes.psutil, "virtual_memory",
                        lambda: SimpleNamespace(total=16 * GB))
    assert processes.top_by_memory() == Culprit("Chrome", size=5 * GB)


def test_no_culprit_when_nothing_stands_out(monkeypatch):
    running = [fake_process(10, "small.exe", GB // 10)]
    monkeypatch.setattr(processes, "list_processes", lambda: running)
    assert processes.top_by_memory() is None


def test_cpu_culprit_is_a_share_of_the_whole_machine(monkeypatch):
    clock = [0.0]
    samples = iter([
        [fake_process(10, "game.exe", cpu=5.0), fake_process(11, "other.exe", cpu=1.0)],
        [fake_process(10, "game.exe", cpu=7.0), fake_process(11, "other.exe", cpu=1.2),
         fake_process(12, "newcomer.exe", cpu=99.0)],  # no earlier reading: ignored
    ])
    monkeypatch.setattr(processes, "list_processes", lambda: next(samples))
    monkeypatch.setattr(processes.psutil, "cpu_count", lambda: 4)
    monkeypatch.setattr(processes.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(processes.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    assert processes.top_by_cpu(1.0) == Culprit("Game", share=50)


def test_friendly_names():
    assert processes.display_name("msedge.exe") == "Edge"
    assert processes.display_name("obs64.exe") == "Obs64"
    assert processes.display_name("OneDrive.exe") == "OneDrive"


@pytest.mark.parametrize("severity", [WARNING, CRITICAL])
@pytest.mark.parametrize("kind", ["cpu", "ram"])
def test_culprit_lines_name_the_app(kind, severity):
    condition = Condition(kind, kind, severity, kind, {"percent": 93})
    culprit = Culprit("Chrome", share=71, size=int(4.2 * GB))
    for level in range(3):
        for seed in range(6):
            line = phrases.alert_line(condition, level, random.Random(seed), culprit=culprit)
            assert "Chrome" in line and "{" not in line
            assert ("4.2 GB" if kind == "ram" else "71%") in line


# -- breaks ----------------------------------------------------------------------

def work(timer, start, minutes, idle=1.0):
    """Feed one reading every 5 seconds."""
    returned = False
    for second in range(0, int(minutes * 60) + 1, 5):
        returned |= timer.update(idle, start + second, 300)
    return start + int(minutes * 60)


def test_break_reminder_after_an_hour_then_repeats_gently():
    timer = BreakTimer()
    now = work(timer, T, 59)
    assert timer.due(now, HOUR, 1) is None
    now = work(timer, now, 1)
    assert timer.due(now, HOUR, 1).values == {"minutes": 60}
    timer.shown(now)
    now = work(timer, now, 19)
    assert timer.due(now, HOUR, 1) is None
    now = work(timer, now, 1)
    assert timer.due(now, HOUR, 1) is not None


def test_stepping_away_is_a_break_and_earns_a_welcome():
    timer = BreakTimer()
    now = work(timer, T, 60)
    timer.shown(now)
    assert timer.update(400, now + 5, 300) is False  # still away
    assert timer.update(2, now + 10, 300) is True
    assert timer.update(2, now + 15, 300) is False  # only once
    assert timer.due(now + 20, HOUR, 2) is None


def test_short_pauses_do_not_reset_and_absence_is_not_nagged():
    timer = BreakTimer()
    now = work(timer, T, 30)
    timer.update(200, now + 5, 300)  # a 3-minute think
    now = work(timer, now + 10, 30)
    assert timer.due(now, HOUR, 1) is not None
    assert timer.due(now, HOUR, 120) is None


def test_waking_from_sleep_counts_as_rest():
    timer = BreakTimer()
    now = work(timer, T, 55)
    assert timer.update(1, now + 3 * HOUR, 300) is False
    assert timer.due(now + 3 * HOUR, HOUR, 1) is None


# -- battery care ------------------------------------------------------------------

FULL = Battery(100, True, False)


def care():
    return BatteryCare(Store.in_memory().state["battery_care"])


def watch(item, battery, start, hours, step=HOUR):
    for index in range(int(hours * HOUR / step) + 1):
        item.update(battery, start + index * step)
    return start + hours * HOUR


def test_nudge_after_two_days_full_then_daily():
    item = care()
    now = watch(item, FULL, T, 47)
    assert item.due(now, 48 * HOUR) is None
    now = watch(item, FULL, now, 1)
    assert item.due(now, 48 * HOUR).values == {"duration": "2 days"}
    item.shown(now)
    now = watch(item, FULL, now, 23)
    assert item.due(now, 48 * HOUR) is None
    now = watch(item, FULL, now, 1)
    assert item.due(now, 48 * HOUR).values == {"duration": "3 days"}


def test_using_the_battery_ends_the_streak():
    item = care()
    now = watch(item, FULL, T, 30)
    item.update(Battery(70, False, False), now + 60)
    now = watch(item, FULL, now + 120, 30)
    assert item.due(now, 48 * HOUR) is None


def test_brief_unplug_is_ignored_but_a_long_one_is_not():
    item = care()
    now = watch(item, FULL, T, 30)
    item.update(Battery(99, False, False), now + 60)
    assert item.due(now + 60, HOUR) is None  # not while unplugged
    item.update(FULL, now + 300)
    assert item.state["since"] == T
    watch(item, Battery(93, False, False), now + 400, 1, step=600)
    assert item.state["since"] == 0


def test_long_unwatched_gap_restarts_the_count():
    item = care()
    now = watch(item, FULL, T, 30)
    item.update(FULL, now + 30 * HOUR)
    assert item.state["since"] == now + 30 * HOUR


def test_charge_limited_laptop_is_never_nagged():
    item = care()
    now = watch(item, Battery(80, True, False), T, 100)
    assert item.due(now, 48 * HOUR) is None


def test_nudges_respect_snoozes_and_the_bubble_gap():
    alerts = AlertManager()
    alerts.snooze("nudge:break", T + 60)
    assert alerts.muted("nudge:break", T) and not alerts.muted("nudge:battery_care", T)
    assert not alerts.muted("nudge:break", T + 61)
    alerts.snooze("all", T + 60)
    assert alerts.muted("nudge:battery_care", T)
    alerts.spoke(T)
    assert not alerts.can_speak(T + 10) and alerts.can_speak(T + 46)


# -- petting ---------------------------------------------------------------------

def stroke(detector, positions, start=0.0, step=0.1):
    return [detector.feed(x, start + i * step) for i, x in enumerate(positions)]


def test_stroking_back_and_forth_is_petting():
    results = stroke(PettingDetector(), [80, 110, 80, 110, 80, 110])
    assert results.count(True) == 1


def test_crossing_buddy_or_jitter_is_not_petting():
    assert not any(stroke(PettingDetector(), range(40, 200, 10)))
    assert not any(stroke(PettingDetector(), [100, 104, 98, 103, 99, 104, 100, 103]))


def test_slow_or_interrupted_strokes_do_not_count():
    # lazy strokes: a steady sweep taking 1.2 s each way, sampled continuously
    sweep = [80 + 3 * i for i in range(12)] + [116 - 3 * i for i in range(12)]
    assert not any(stroke(PettingDetector(), sweep * 4, step=0.1))
    # resting the mouse between strokes starts the count again
    assert not any(stroke(PettingDetector(), [80, 110, 80, 110, 80, 110], step=1.0))


def test_petting_has_a_cooldown():
    results = stroke(PettingDetector(), [80, 110] * 20)  # four seconds of fuss
    assert 2 <= results.count(True) <= 3


def test_performance_gives_way_to_critical_trouble(snap):
    engine = EmotionEngine()
    engine.act(Look("happy", "petted"), 100.0, 4)
    warning = Condition("ram", "ram", WARNING, "ram")
    critical = Condition("ram", "ram", CRITICAL, "ram")
    assert engine.decide([warning], snap(), 101.0).animation == "petted"
    assert engine.decide([critical], snap(), 101.0).mood == "panicked"
    assert engine.decide([], snap(), 105.0).animation != "petted"
    engine.act(Look("happy", "petted"), 200.0, 4)
    engine.interrupt()
    assert engine.decide([], snap(), 201.0).animation != "petted"
