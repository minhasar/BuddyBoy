from buddy import mood, phrases
from buddy.conditions import CRITICAL, PRIORITY, WARNING, Condition, Evaluator
from buddy.demo_data import SCENES, scene_snapshot
from buddy.models import GB, Drive, RecycleBin

VALUES = {"percent": 50, "drive": "C:", "free": "4.0 GB", "size": "6.2 GB", "items": 9,
          "degrees": 85, "days": 9, "by_size": True, "others": "", "name": "Audio",
          "reason": "not working", "ids": ["x"]}


def cond(kind, severity=WARNING, key=None):
    values = dict(VALUES, app="Excel") if kind == "frozen" else dict(VALUES)
    return Condition(key or kind, kind, severity, kind, values)


def decide(conditions, snap_, now=100.0, **extra):
    return mood.EmotionEngine().decide(conditions, snap_, now, **extra)


def test_healthy_is_happy(snap):
    assert decide([], snap()).mood == mood.HAPPY


def test_idle_user_makes_buddy_sleep(snap):
    look = decide([], snap(idle=900))
    assert (look.mood, look.animation) == (mood.SLEEPY, "sleep")


def test_week_of_health_is_proud(snap):
    assert decide([], snap(), now=1.0, streak_days=7).mood == mood.PROUD


def test_night_idle_yawns_now_and_then(snap):
    busy = snap(cpu=99.0, ram=89.0, drives=(Drive("C:", 500 * GB, 50 * GB),))
    score = mood.wellness_score(busy, [])
    assert 70 <= score < 88  # sanity: the plain "content" band, not happy
    assert decide([], busy, now=123.0, hour=2).animation == "yawn"
    assert decide([], busy, now=123.0, hour=14).animation == "idle"  # daytime: no yawn
    assert decide([], busy, now=100.0, hour=2).animation == "idle"  # outside the window
    assert decide([], busy, now=123.0).animation == "idle"  # no hour given: unchanged


def test_signature_reactions(snap):
    now = 108.0  # outside the panic / stomp part of the cycle
    expected = {
        "recycle": (mood.GROSSED_OUT, "hold_nose", "bin"),
        "disk": (mood.SAD, "bloated", "drive"),
        "cpu": (mood.STRESSED, "sweating", "fan"),
        "ram": (mood.STRESSED, "sick_dizzy", "windows"),
        "battery_low": (mood.SLEEPY, "yawn", "battery"),
        "battery_health": (mood.SAD, "sad_slump", "bandage"),
    }
    for kind, wanted in expected.items():
        look = decide([cond(kind)], snap(), now=now)
        assert (look.mood, look.animation, look.prop) == wanted, kind


def test_critical_panics_but_keeps_the_prop(snap):
    first = decide([cond("disk", CRITICAL)], snap(), now=120.0)
    later = decide([cond("disk", CRITICAL)], snap(), now=127.0)
    assert (first.mood, first.animation, first.prop) == (mood.PANICKED, "panic", "drive")
    assert later.animation == "bloated"


def test_critical_battery_shivers(snap):
    look = decide([cond("battery_low", CRITICAL)], snap(), now=127.0)
    assert (look.animation, look.tint) == ("shivering", "cold")


def test_worst_condition_wins(snap):
    look = decide([cond("recycle"), cond("battery_low", CRITICAL)], snap())
    assert look.focus == "battery_low"


def test_many_warnings_worry(snap):
    look = decide([cond("ram"), cond("recycle"), cond("uptime")], snap(), now=108.0)
    assert look.mood == mood.WORRIED


def test_ignored_problem_stomps_unless_snoozed(snap):
    angry = decide([cond("recycle")], snap(), now=120.0, urgent={"recycle"})
    hushed = decide([cond("recycle")], snap(), now=120.0, urgent={"recycle"}, quiet={"recycle"})
    assert angry.animation == "angry_stomp"
    assert hushed.animation == "hold_nose"


def test_relief_then_back_to_normal(snap):
    engine = mood.EmotionEngine()
    engine.celebrate(100.0)
    assert engine.decide([], snap(), 101.0).animation == "happy_jump"
    assert engine.decide([cond("ram")], snap(), 115.0).mood == mood.RELIEVED
    assert engine.decide([cond("ram", CRITICAL)], snap(), 115.0).mood == mood.PANICKED
    assert engine.decide([], snap(), 130.0).mood == mood.HAPPY


def test_wellness_score_range_and_order(snap):
    healthy = mood.wellness_score(snap(), [])
    warned = mood.wellness_score(snap(), [cond("ram")])
    critical = mood.wellness_score(snap(), [cond("ram", CRITICAL)])
    everything = mood.wellness_score(snap(), [cond(k, CRITICAL) for k in PRIORITY])
    assert 100 >= healthy > warned > critical > everything == 0


def test_every_kind_has_signature_mood_penalty_and_lines():
    for kind in PRIORITY:
        assert kind in mood.SIGNATURES and kind in mood.WARNING_MOODS
        assert kind in mood.PENALTIES and kind in phrases.FIXED_LINES
        for severity in (WARNING, CRITICAL):
            for level in range(3):
                line = phrases.alert_line(cond(kind, severity), level)
                assert line and "{" not in line


def test_spec_bubble_line():
    condition = cond("recycle", CRITICAL)
    assert phrases.alert_line(condition, 0) == "My bin is stuffed with 6.2 GB! Please empty me?"


def test_item_count_bin_line(settings, snap):
    condition = Evaluator().evaluate(snap(recycle=RecycleBin(int(0.1 * GB), 900)), settings)[0]
    assert "900 items" in phrases.alert_line(condition, 0)


def test_demo_scenes_trigger_what_they_claim(settings):
    settings["thresholds"]["cpu"].update(warn_seconds=0, crit_seconds=0)
    settings["check_network"] = True
    settings["frozen_after_seconds"] = 0
    kinds = set()
    for index, (name, _) in enumerate(SCENES):
        conditions = Evaluator().evaluate(scene_snapshot(index, 0.0), settings)
        calm = name in ("healthy", "fixed", "charging again", "a healthy week",
                        "time for a break", "plugged in for days", "being petted", "nap time",
                        "a long drop", "you stepped away", "microphone in use", "camera in use",
                        "new drive plugged in", "taking a photo") \
            or name.startswith(("chore:", "karate:", "hobby:"))
        if calm:
            assert conditions == [], name
        else:
            assert conditions, name
        kinds |= {c.kind for c in conditions}
    assert kinds == set(PRIORITY)
