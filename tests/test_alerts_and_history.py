from datetime import datetime

from buddy.alerts import AlertManager
from buddy.conditions import CRITICAL, WARNING, Condition
from buddy.config import Store
from buddy.history import History

COOLDOWN = 900.0
T = 1_000_000.0


def cond(key="recycle", severity=WARNING):
    return Condition(key, key.split(":")[0], severity, key)


def test_alert_then_cooldown_then_escalation():
    alerts = AlertManager()
    first, _ = alerts.update([cond()], T, COOLDOWN)
    assert first.level == 0
    assert alerts.update([cond()], T + 600, COOLDOWN)[0] is None
    assert alerts.update([cond()], T + 901, COOLDOWN)[0].level == 1
    assert alerts.urgent_keys() == set()
    assert alerts.update([cond()], T + 1802, COOLDOWN)[0].level == 2
    assert alerts.urgent_keys() == {"recycle"}  # now Buddy starts stomping
    assert alerts.update([cond()], T + 2703, COOLDOWN)[0].level == 2
    # backs off after being ignored four times
    assert alerts.update([cond()], T + 3604, COOLDOWN)[0] is None
    assert alerts.update([cond()], T + 4504, COOLDOWN)[0] is not None


def test_only_one_bubble_per_gap_worst_first():
    alerts = AlertManager()
    both = [cond("recycle"), cond("ram", CRITICAL)]
    assert alerts.update(both, T, COOLDOWN)[0].condition.key == "ram"
    assert alerts.update(both, T + 5, COOLDOWN)[0] is None
    assert alerts.update(both, T + 50, COOLDOWN)[0].condition.key == "recycle"


def test_getting_worse_speaks_immediately():
    alerts = AlertManager()
    alerts.update([cond()], T, COOLDOWN)
    alert, _ = alerts.update([cond(severity=CRITICAL)], T + 15, COOLDOWN)
    assert alert.condition.severity == CRITICAL and alert.level == 0


def test_fixed_is_reported_once():
    alerts = AlertManager()
    alerts.update([cond()], T, COOLDOWN)
    _, fixed = alerts.update([], T + 5, COOLDOWN)
    assert [c.key for c in fixed] == ["recycle"]
    assert alerts.update([], T + 10, COOLDOWN)[1] == []


def test_bouncing_reading_must_settle_before_celebrating():
    alerts = AlertManager()
    alerts.update([cond("ram")], T, COOLDOWN)
    assert alerts.update([], T + 5, COOLDOWN)[1] == []
    assert alerts.update([cond("ram")], T + 10, COOLDOWN) == (None, [])  # no repeat bubble
    alerts.update([], T + 15, COOLDOWN)
    assert [c.key for c in alerts.update([], T + 36, COOLDOWN)[1]] == ["ram"]


def test_forgotten_condition_is_not_celebrated():
    alerts = AlertManager()
    alerts.update([cond("disk:E:")], T, COOLDOWN)
    alerts.forget({"disk:E:"})
    assert alerts.update([], T + 60, COOLDOWN)[1] == []


def test_snooze_silences_until_it_expires():
    alerts = AlertManager()
    alerts.snooze("recycle", T + 3600, WARNING)
    assert alerts.update([cond()], T, COOLDOWN)[0] is None
    assert alerts.quiet_keys(T) == {"recycle"}
    assert alerts.update([cond()], T + 3601, COOLDOWN)[0] is not None
    assert alerts.snoozes == {}


def test_worsening_breaks_a_warning_snooze_but_not_snooze_all():
    alerts = AlertManager()
    alerts.snooze("recycle", T + 3600, WARNING)
    assert alerts.update([cond(severity=CRITICAL)], T, COOLDOWN)[0] is not None
    alerts = AlertManager()
    alerts.snooze("all", T + 3600)
    assert alerts.update([cond(severity=CRITICAL)], T, COOLDOWN)[0] is None


def test_quiet_holds_alerts_without_counting_them():
    alerts = AlertManager()
    assert alerts.update([cond()], T, COOLDOWN, quiet=True)[0] is None
    assert alerts.update([cond()], T + 5, COOLDOWN)[0].level == 0


def test_hidden_mode_only_lets_critical_through():
    alerts = AlertManager()
    both = [cond("ram", CRITICAL), cond("recycle")]
    assert alerts.update(both, T, COOLDOWN, min_severity=CRITICAL)[0].condition.key == "ram"
    assert alerts.update(both, T + 60, COOLDOWN, min_severity=CRITICAL)[0] is None
    assert alerts.tracks["recycle"].shows == 0


def day(d, hour=12, minute=0):
    return datetime(2026, 11, d, hour, minute)


def test_streak_grows_over_healthy_days_and_resets():
    state = Store.in_memory().state
    history = History(state)
    for d in range(1, 9):
        history.record([], day(d), 3600)
    assert state["streak_days"] == 7
    history.record([cond()], day(8, 13), 5)
    assert state["streak_days"] == 0
    history.record([], day(9), 3600)
    assert state["streak_days"] == 0


def test_barely_observed_day_does_not_count():
    state = Store.in_memory().state
    history = History(state)
    history.record([], day(1), 120)
    history.record([], day(2), 120)
    assert state["streak_days"] == 0


def test_summary_text_and_timing():
    history = History(Store.in_memory().state)
    history.record([], day(1, 9), 120)
    assert history.summary()[0] == "All healthy today!"
    assert not history.summary_due(day(1, 17, 59), "18:00")
    assert history.summary_due(day(1, 18, 0), "18:00")
    history.mark_summary_shown(day(1, 18, 0))
    assert not history.summary_due(day(1, 19), "18:00")
    history.record([cond("recycle"), cond("ram"), cond("disk:C:", CRITICAL)], day(1, 20), 5)
    history.record([cond("ram")], day(1, 21), 5)  # repeats are not recounted
    title, lines = history.summary()
    assert title == "3 warnings today"
    assert "(critical)" in lines[0]
