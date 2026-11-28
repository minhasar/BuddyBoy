from buddy.conditions import CRITICAL, WARNING, Evaluator
from buddy.models import GB, Battery, BatteryHealth, Drive, RecycleBin, Temperature


def found(conditions):
    return {c.key: c.severity for c in conditions}


def test_healthy_machine_has_no_conditions(settings, snap):
    assert Evaluator().evaluate(snap(), settings) == []


def test_cpu_must_stay_high_for_sixty_seconds(settings, snap):
    evaluator = Evaluator()
    for at in range(0, 55, 5):
        assert evaluator.evaluate(snap(at, cpu=90.0), settings) == []
    assert found(evaluator.evaluate(snap(60, cpu=90.0), settings)) == {"cpu": WARNING}


def test_cpu_critical_after_two_minutes(settings, snap):
    evaluator = Evaluator()
    levels = {at: found(evaluator.evaluate(snap(at, cpu=99.0), settings)).get("cpu", 0)
              for at in range(0, 130, 5)}
    assert levels[55] == 0
    assert levels[60] == WARNING
    assert levels[115] == WARNING
    assert levels[120] == CRITICAL


def test_cpu_spike_resets_the_timer(settings, snap):
    evaluator = Evaluator()
    for at in range(0, 50, 5):
        evaluator.evaluate(snap(at, cpu=90.0), settings)
    evaluator.evaluate(snap(50, cpu=20.0), settings)
    assert evaluator.evaluate(snap(65, cpu=90.0), settings) == []


def test_cpu_streak_does_not_survive_sleep(settings, snap):
    evaluator = Evaluator()
    evaluator.evaluate(snap(0, cpu=90.0), settings)
    assert evaluator.evaluate(snap(3600, cpu=90.0), settings) == []


def test_ram_thresholds_and_hysteresis(settings, snap):
    settings["ram_total_alerts"] = True
    evaluator = Evaluator()
    assert evaluator.evaluate(snap(ram=80.0), settings) == []  # "above", not "at"
    assert found(evaluator.evaluate(snap(ram=81.0), settings)) == {"ram": WARNING}
    assert found(evaluator.evaluate(snap(ram=79.0), settings)) == {"ram": WARNING}
    assert evaluator.evaluate(snap(ram=77.0), settings) == []
    assert found(evaluator.evaluate(snap(ram=93.0), settings)) == {"ram": CRITICAL}


def test_every_drive_is_checked(settings, snap):
    drives = (Drive("C:", 100 * GB, 50 * GB), Drive("D:", 100 * GB, 10 * GB),
              Drive("E:", 100 * GB, 3 * GB))
    result = found(Evaluator().evaluate(snap(drives=drives), settings))
    assert result == {"disk:D:": WARNING, "disk:E:": CRITICAL}


def test_removed_drive_is_not_reported_as_fixed(settings, snap):
    evaluator = Evaluator()
    full = Drive("E:", 100 * GB, 1 * GB)
    evaluator.evaluate(snap(drives=(full,)), settings)
    evaluator.evaluate(snap(drives=(Drive("C:", 100 * GB, 60 * GB),)), settings)
    assert evaluator.vanished == {"disk:E:"}


def test_battery_low_only_when_not_charging(settings, snap):
    evaluator = Evaluator()
    assert found(evaluator.evaluate(snap(battery=Battery(15, False, False)), settings)) \
        == {"battery_low": WARNING}
    assert found(evaluator.evaluate(snap(battery=Battery(8, False, False)), settings)) \
        == {"battery_low": CRITICAL}
    assert evaluator.evaluate(snap(battery=Battery(8, True, True)), settings) == []


def test_battery_health(settings, snap):
    def health(full):
        battery = Battery(90, True, False, BatteryHealth(1000, full))
        return found(Evaluator().evaluate(snap(battery=battery), settings))

    assert health(800) == {}
    assert health(650) == {"battery_health": WARNING}
    assert health(400) == {"battery_health": CRITICAL}


def test_recycle_bin_by_size_or_count(settings, snap):
    def level(size, items):
        data = snap(recycle=RecycleBin(int(size * GB), items))
        return found(Evaluator().evaluate(data, settings)).get("recycle", 0)

    assert level(1.9, 500) == 0
    assert level(2.1, 3) == WARNING
    assert level(0.1, 501) == WARNING
    assert level(10.5, 3) == CRITICAL


def test_temperature_and_uptime(settings, snap):
    data = snap(temperature=Temperature(91, "x"), uptime=8 * 86400)
    assert found(Evaluator().evaluate(data, settings)) \
        == {"temperature": CRITICAL, "uptime": WARNING}


def test_optional_checks_can_be_switched_off(settings, snap):
    settings["check_uptime"] = False
    data = snap(uptime=30 * 86400, online=False)
    assert Evaluator().evaluate(data, settings) == []
    settings["check_network"] = True
    assert found(Evaluator().evaluate(data, settings)) == {"network": WARNING}


def test_missing_reading_keeps_the_problem_open(settings, snap):
    settings["ram_total_alerts"] = True
    evaluator = Evaluator()
    evaluator.evaluate(snap(recycle=RecycleBin(20 * GB, 1), ram=95.0), settings)
    result = found(evaluator.evaluate(snap(recycle=None, ram=None), settings))
    assert result == {"recycle": CRITICAL, "ram": CRITICAL}


def test_worst_condition_comes_first(settings, snap):
    settings["ram_total_alerts"] = True
    data = snap(ram=85.0, recycle=RecycleBin(20 * GB, 1))
    assert [c.kind for c in Evaluator().evaluate(data, settings)] == ["recycle", "ram"]
