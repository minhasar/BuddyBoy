"""Naps, chores, drops, personality lines and the per-app memory alert."""

import os
import random
import sys

import psutil
import pytest

from buddy import mood, phrases
from buddy.conditions import CRITICAL, WARNING, Evaluator
from buddy.models import GB, Battery, BatteryHealth, Culprit, Temperature
from buddy.monitors import processes
from buddy.routine import (CHORES, CHORE_SECONDS, WAKE_SECONDS, Routine, chore_values)
from buddy.stunts import LANDINGS, DropMemory, classify_drop

T = 1_000_000.0
ALL = list(CHORES)


def step(routine, at, calm=True, idle=0.0, available=ALL, **options):
    return routine.update(T + at, calm=calm, idle=idle, available=available, **options)


def day(routine, seconds, **options):
    """One update per second; returns what Buddy was doing each time."""
    return [step(routine, at, **options) for at in range(seconds)]


# -- naps and chores ---------------------------------------------------------------

def test_dozes_off_when_there_is_nothing_to_do():
    states = [a.state for a in day(Routine(T), 35, nap_after=20, chores=False)]
    assert states[:20] == ["awake"] * 20
    assert set(states[20:]) == {"asleep"}


def test_naps_can_be_switched_off():
    assert {a.state for a in day(Routine(T), 200, naps=False, chores=False)} == {"awake"}


def test_wakes_for_a_chore_then_goes_back_to_sleep():
    history = day(Routine(T, random.Random(1)), 100, nap_after=30)
    states = [a.state for a in history]
    assert states[39] == "asleep"
    assert states[40:42] == ["waking", "waking"]
    assert states[44] == "chore"
    assert sum(a.started for a in history) == 1  # narrated once
    assert states[-1] == "asleep"


def test_every_chore_gets_a_turn():
    routine = Routine(T, random.Random(2))
    done = [a.chore for a in day(routine, 4000, every=60) if a.started]
    assert set(done[:len(ALL)]) == set(ALL)
    assert all(a != b for a, b in zip(done, done[1:]))


def test_only_possible_chores_are_chosen(snap):
    available = [c for c in CHORES if chore_values(c, snap()) is not None]
    assert "temperature" not in available and "battery" not in available
    done = {a.chore for a in day(Routine(T), 2000, every=60, available=available) if a.started}
    assert done == set(available)


def test_a_problem_ends_naps_and_chores():
    routine = Routine(T)
    day(routine, 70, nap_after=30)
    assert step(routine, 71, calm=False).state == "awake"
    assert not routine.asleep
    assert step(routine, 72).state == "awake"  # stays up for a while afterwards


def test_sleeps_while_you_are_away_without_doing_chores():
    history = [step(Routine(T), at, idle=600) for at in range(0, 900, 5)]
    assert {a.state for a in history} == {"asleep"}


def test_poke_wakes_with_a_stretch():
    routine = Routine(T)
    day(routine, 30, nap_after=20, chores=False)
    routine.poke(T + 30)
    assert step(routine, 31, chores=False).state == "waking"
    assert step(routine, 31 + WAKE_SECONDS, chores=False).state == "awake"


def test_forced_chore_for_the_demo():
    routine = Routine(T)
    routine.force("water", T)
    first = step(routine, 0.1, chores=False)
    assert (first.state, first.chore, first.started) == ("chore", "water", True)
    assert step(routine, CHORE_SECONDS + 1, chores=False).state == "awake"


def test_engine_acts_out_the_routine(snap):
    routine = Routine(T)
    routine.force("bin", T)
    engine = mood.EmotionEngine()
    look = engine.decide([], snap(), T, activity=step(routine, 0.1))
    assert (look.animation, look.prop) == ("sweep", "broom")
    routine.force("asleep", T)
    assert engine.decide([], snap(), T, activity=step(routine, 0.1)).animation == "sleep"


def test_chore_lines_quote_real_readings_and_never_claim_changes(snap):
    data = snap(temperature=Temperature(51.4, "x"),
                battery=Battery(77, False, False, BatteryHealth(100, 81, None)))
    for chore in CHORES:
        values = chore_values(chore, data)
        assert values is not None, chore
        for seed in range(8):
            line = phrases.chore_line(chore, values, random.Random(seed))
            assert "{" not in line
            assert not any(word in line.lower() for word in ("deleted", "cleared", "freed"))
    assert chore_values("battery", data)["health_note"] == ", health 81%"


@pytest.mark.parametrize("hour,part", [(7, "morning"), (13, "afternoon"), (19, "evening"),
                                       (23, "night"), (3, "night")])
def test_greeting_follows_the_clock(hour, part):
    assert phrases.greeting(hour) in phrases.GREETINGS[part]


# -- drops ------------------------------------------------------------------------

def test_drop_height_sets_the_reaction():
    assert [classify_drop(h) for h in (0.0, 0.1, 0.3, 0.7)] == [None, "small", "medium", "high"]
    assert classify_drop(0.0, travel=0.5) == "moved"


def test_repeated_big_drops_make_buddy_cross():
    memory = DropMemory()
    assert [memory.react(0.6, t) for t in (0, 20, 40, 60)] == ["high", "high", "grumpy", "high"]
    assert memory.react(0.6, 1000) == "high"


def test_every_reaction_has_lines_and_known_animations():
    for kind in ("small", "medium", "high", "grumpy", "moved"):
        assert phrases.drop_line(kind)
    for animation, seconds, _ in LANDINGS.values():
        assert animation in mood.ANIMATIONS and seconds > 0


# -- one app using too much memory ---------------------------------------------------

def hog(size, name="Chrome"):
    return Culprit(name, size=int(size * GB))


def ram(evaluator, settings, snapshot):
    return {c.key: c for c in evaluator.evaluate(snapshot, settings)}.get("ram")


def test_alert_only_when_one_app_passes_5_gb(settings, snap):
    evaluator = Evaluator()
    assert ram(evaluator, settings, snap(ram=99.0, top_app=hog(4.9))) is None
    assert ram(evaluator, settings, snap(ram=30.0, top_app=hog(5.0))) is None  # "more than"
    condition = ram(evaluator, settings, snap(ram=30.0, top_app=hog(5.4)))
    assert condition.severity == WARNING
    for level in range(3):
        line = phrases.alert_line(condition, level)
        assert "Chrome" in line and "5.4 GB" in line


def test_app_alert_has_hysteresis_and_clears(settings, snap):
    evaluator = Evaluator()
    ram(evaluator, settings, snap(top_app=hog(5.2)))
    assert ram(evaluator, settings, snap(top_app=hog(4.9))) is not None
    assert ram(evaluator, settings, snap(top_app=None)) is not None  # not measured
    assert ram(evaluator, settings, snap(top_app=hog(4.0))) is None


def test_app_limit_is_adjustable(settings, snap):
    settings["thresholds"]["ram_app_gb"]["warn"] = 8.0
    assert ram(Evaluator(), settings, snap(top_app=hog(6))) is None


def test_total_memory_alerts_are_opt_in(settings, snap):
    settings["ram_total_alerts"] = True
    condition = ram(Evaluator(), settings, snap(ram=95.0, top_app=hog(2)))
    assert condition.severity == CRITICAL and "app" not in condition.values


def fake(pid, name, size):
    return processes.Process(pid, name, int(size * GB), 0.0)


def test_biggest_app_adds_up_its_processes(monkeypatch):
    running = [fake(1, "chrome.exe", 3), fake(2, "chrome.exe", 2.5), fake(3, "devenv.exe", 4)]
    monkeypatch.setattr(processes, "list_processes", lambda: running)
    assert processes.biggest_app() == Culprit("Chrome", size=int(5.5 * GB))


def test_shared_host_processes_are_not_added_up(monkeypatch):
    running = [fake(n, "svchost.exe", 2) for n in range(1, 6)]
    monkeypatch.setattr(processes, "list_processes", lambda: running)
    assert processes.biggest_app().size == 2 * GB


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_process_list_agrees_with_psutil():
    ballast = bytearray(80 * 1024 ** 2)  # make this process's memory stand out
    me = psutil.Process()
    listed = {p.pid: p for p in processes.list_processes()}[os.getpid()]
    info = me.memory_full_info()
    times = me.cpu_times()
    assert listed.name.lower() == me.name().lower()
    assert listed.memory == pytest.approx(info.uss, rel=0.1)
    assert listed.cpu_seconds == pytest.approx(times.user + times.system, abs=0.5)
    assert len(ballast)
