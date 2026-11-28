"""The windows and the controller, run off-screen.

`recycle.empty` is replaced in every test here: the real bin is never touched.
"""

import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QEventLoop, QPoint, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton  # noqa: E402

from buddy import app as app_module  # noqa: E402
from buddy import phrases  # noqa: E402
from buddy.stunts import classify_drop  # noqa: E402
from buddy.demo_data import SCENES, scene_snapshot  # noqa: E402
from buddy.models import (GB, Battery, Culprit, DeviceProblem, MediaUse,  # noqa: E402
                          RecycleBin, Volume)
from buddy.mood import ANIMATIONS, MOODS, Look  # noqa: E402
from buddy.ui import character  # noqa: E402
from buddy.ui.reminder_dialog import ReminderDialog  # noqa: E402
from buddy.ui.settings_dialog import SettingsDialog  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


@pytest.fixture
def emptied(monkeypatch):
    """Records calls instead of deleting anything."""
    calls = []
    monkeypatch.setattr(app_module.recycle, "empty",
                        lambda *a: (calls.append(a), (True, ""))[1])
    monkeypatch.setattr(app_module.recycle, "query", lambda: RecycleBin(3 * GB, 40))
    return calls


@pytest.fixture
def controller(qapp, emptied):
    made = []

    def build(demo=False):
        c = app_module.BuddyController(qapp, demo=demo)
        c.settings["sound"] = False
        c.sound.muted = True
        c.pet.show()
        made.append(c)
        return c

    yield build
    for c in made:
        c.monitor.stop()
        for timer in (c._mood_timer, c._dnd_timer, c._chores_timer, c._reminder_timer,
                     c._hover_timer, c._held_timer):
            timer.stop()
        for window in (c.pet, c.bubble, c.dashboard, c.summary_popup, c.tray):
            window.hide()


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def answer_dialog(press):
    """Run `press(box)` once the confirmation box is up."""
    def poke():
        box = QApplication.activeModalWidget()
        if isinstance(box, QMessageBox):
            press(box)
        else:
            QTimer.singleShot(20, poke)
    QTimer.singleShot(20, poke)


@pytest.mark.parametrize("animation", ANIMATIONS)
def test_every_animation_and_mood_draws(qapp, animation):
    for mood in MOODS:
        for t in (0.0, 0.37, 1.9, 4.8):
            assert not character.render(Look(mood, animation), t).isNull()


@pytest.mark.parametrize("key", [Qt.Key_Return, Qt.Key_Escape])
def test_enter_or_escape_never_empties_the_bin(controller, emptied, key):
    c = controller()
    answer_dialog(lambda box: QTest.keyClick(box, key))
    c.empty_recycle_bin()
    wait(100)
    assert emptied == []
    assert not c._emptying


def test_only_the_explicit_button_empties_the_bin(controller, emptied):
    c = controller()

    def click_yes(box):
        assert "cannot be undone" in box.informativeText()
        assert "40 items" in box.text()
        next(b for b in box.buttons() if b.text() == "Empty Recycle Bin").click()

    answer_dialog(click_yes)
    c.empty_recycle_bin()
    wait(400)
    assert len(emptied) == 1
    assert not c._emptying


def test_demo_mode_cannot_empty_the_bin(controller, emptied):
    c = controller(demo=True)
    c.empty_recycle_bin()
    wait(50)
    assert emptied == []


def test_demo_tour_speaks_and_celebrates(controller):
    c = controller(demo=True)
    said = {}
    for index, (name, _) in enumerate(SCENES):
        c.bubble.hide()
        c._demo_scene(name)
        c.on_snapshot(scene_snapshot(index, index * 12.0))
        said[name] = c.bubble.text.text() if c.bubble.isVisible() else ""
    assert "6.2 GB" in said["full Recycle Bin"]
    assert "17%" in said["low battery"]
    assert "Chrome" in said["a memory hog"] and "5.8 GB" in said["a memory hog"]
    assert all(said[name] for name, _ in SCENES if name not in
               ("healthy", "a healthy week", "nap time", "a long drop", "taking a photo",
                "you stepped away", "fixed"))
    assert "Demo City" in said["hobby: weather news"]
    assert c.history.state["today"] is c.state["today"]


def test_fixing_a_problem_celebrates(controller):
    c = controller(demo=True)
    c.on_snapshot(scene_snapshot(4, 1.0))  # full bin
    c.on_snapshot(scene_snapshot(0, 3.0))  # healthy again
    assert c.look.mood == "relieved"
    assert c.bubble.isVisible()


def test_hidden_buddy_shows_no_bubble(controller):
    c = controller(demo=True)
    c.pet.hide()
    c.bubble.hide()
    c.on_snapshot(scene_snapshot(4, 1.0))
    assert not c.bubble.isVisible()


def test_menus_dashboard_and_summary(controller):
    c = controller(demo=True)
    c.on_snapshot(scene_snapshot(4, 1.0))
    c._fill_menu(c.tray_menu, tray=True)
    labels = [a.text() for a in c.tray_menu.actions()]
    for wanted in ("Hide Buddy", "Settings…", "Quit", "Empty Recycle Bin…"):
        assert wanted in labels
    for unwanted in ("Open Storage settings", "Open Task Manager", "Show battery report",
                     "Today's summary", "Pet Buddy", "Do Not Disturb"):
        assert unwanted not in labels
    c._show_dashboard()
    assert c.dashboard.isVisible() and c.dashboard.height() > 200
    c.show_summary()
    assert c.summary_popup.title.text() == "1 warning today"


def test_cursor_is_a_hand_over_buddy(controller):
    c = controller()
    assert c.pet.cursor().shape() == Qt.PointingHandCursor


def test_dashboard_waits_for_the_pointer_to_rest(controller, monkeypatch):
    monkeypatch.setattr(app_module, "DASHBOARD_IDLE_MS", 150)
    c = controller()
    c._hover_changed(True)
    wait(80)
    assert not c.dashboard.isVisible()  # not yet - under the idle delay
    c._hover_moved()  # movement resets the idle countdown
    wait(80)
    assert not c.dashboard.isVisible()  # would have fired by now if not reset
    wait(100)
    assert c.dashboard.isVisible()  # finally held still long enough


def test_dashboard_is_not_retriggered_once_shown(controller, monkeypatch):
    monkeypatch.setattr(app_module, "DASHBOARD_IDLE_MS", 80)
    c = controller()
    c._hover_changed(True)
    wait(150)
    assert c.dashboard.isVisible()
    c.dashboard.hide()
    c._hover_moved()  # should not immediately reopen it on its own
    wait(50)
    assert not c.dashboard.isVisible()


def test_leaving_hides_the_dashboard_and_resets_the_idle_timer(controller, monkeypatch):
    monkeypatch.setattr(app_module, "DASHBOARD_IDLE_MS", 80)
    c = controller()
    c._hover_changed(True)
    wait(150)
    assert c.dashboard.isVisible()
    c._hover_changed(False)
    assert not c.dashboard.isVisible()


def test_hide_show_and_snooze(controller):
    c = controller(demo=True)
    c.toggle_visible()
    assert not c.pet.isVisible() and c.state["visible"] is False
    c.toggle_visible()
    assert c.pet.isVisible()
    c.snooze("all", "today")
    c.bubble.hide()
    c.on_snapshot(scene_snapshot(4, 1.0))
    assert not c.bubble.isVisible()


def test_bubble_shrinks_again_after_a_long_message(controller):
    c = controller(demo=True)
    c.bubble.show_message("short")
    short = c.bubble.height()
    c.bubble.show_message("a very long message that has to wrap " * 6)
    assert c.bubble.height() > short
    c.bubble.show_message("short")
    assert c.bubble.height() == short


def test_click_drag_and_fall_back_to_the_floor(controller):
    c = controller(demo=True)
    c.pet.configure(1.0, walk=False, drop_to_floor=True)
    c.pet.place(300)
    floor = c.pet.y()
    clicks = []
    c.pet.clicked.connect(lambda: clicks.append(1))
    middle = c.pet.rect().center()
    QTest.mouseClick(c.pet, Qt.LeftButton, pos=middle)
    assert clicks == [1] and c.bubble.isVisible()

    def mouse(kind, local, buttons):
        point = QPointF(local)
        event = QMouseEvent(kind, point, QPointF(c.pet.mapToGlobal(local)), Qt.LeftButton,
                            buttons, Qt.NoModifier)
        QApplication.sendEvent(c.pet, event)

    mouse(QEvent.MouseButtonPress, middle, Qt.LeftButton)
    mouse(QEvent.MouseMove, middle + QPoint(40, -200), Qt.LeftButton)
    assert c.pet.y() < floor - 100
    mouse(QEvent.MouseButtonRelease, middle, Qt.NoButton)
    assert clicks == [1]  # a drag is not a click
    wait(1500)
    assert c.pet.y() == floor


def total_memory_controller(controller):
    c = controller()
    c.settings["ram_total_alerts"] = True
    return c


def test_app_memory_alert_needs_no_extra_lookup(controller, snap):
    c = controller()
    c.find_culprit = lambda kind: pytest.fail("the app is already known")
    c.on_snapshot(snap(1.0, ram=95.0, top_app=Culprit("Chrome", size=4 * GB)))
    assert c.conditions == []
    c.on_snapshot(snap(6.0, ram=40.0, top_app=Culprit("Chrome", size=6 * GB)))
    assert "Chrome" in c.bubble.text.text() and "6.0 GB" in c.bubble.text.text()


def test_microphone_use_is_announced_with_a_badge(controller, snap):
    c = controller()
    c.on_snapshot(snap(1.0, media=()))
    c.bubble.hide()
    c.on_snapshot(snap(6.0, media=(MediaUse("microphone", "Teams"),)))
    assert "Teams" in c.bubble.text.text() and c.bubble.has_actions
    assert c.pet.badges == ("microphone",)
    assert c.state["today"]["warnings"] == {}  # news, not a health problem
    c.ignore_media_app("Teams")
    assert c.pet.badges == () and c.settings["ignored_media_apps"] == ["Teams"]
    c.on_snapshot(snap(11.0, media=()))
    assert c.pet.badges == ()


def test_news_waits_while_buttons_are_on_screen(controller, snap):
    c = controller()
    c.on_snapshot(snap(1.0, volumes=()))
    c.bubble.show_message("busy", actions=[("OK", lambda: None)])
    stick = Volume("E:", 9, "STICK", 32 * GB, 30 * GB, True)
    c.on_snapshot(snap(6.0, volumes=(stick,)))
    assert c.bubble.text.text() == "busy"
    c.bubble.hide()
    c.on_snapshot(snap(11.0, volumes=(stick,)))
    assert "E: (STICK)" in c.bubble.text.text()
    assert c.look.prop == "usb"


def test_open_drive_only_when_pressed(controller, snap, monkeypatch):
    opened = []
    monkeypatch.setattr(app_module.actions, "open_drive",
                        lambda letter: (opened.append(letter), (True, ""))[1])
    c = controller()
    c.on_snapshot(snap(1.0, volumes=()))
    c.bubble.hide()
    c.on_snapshot(snap(6.0, volumes=(Volume("E:", 9, "", GB, GB, True),)))
    assert opened == []
    next(b for b in c.bubble.findChildren(QPushButton) if b.text() == "Open drive").click()
    assert opened == ["E:"]


def test_ignoring_a_device_does_not_celebrate(controller, snap):
    c = controller()
    broken = (DeviceProblem("USB\\1", "USB Audio", 43),)
    c.on_snapshot(snap(1.0, devices=broken))
    assert "USB Audio" in c.bubble.text.text()
    c.ignore_devices(["USB\\1"])
    c.on_snapshot(snap(6.0, devices=broken))
    assert c.conditions == [] and c.look.mood != "relieved"
    assert c.settings["ignored_devices"] == ["USB\\1"]


def test_stop_ignoring_clears_the_lists(qapp, settings):
    settings["ignored_media_apps"] = ["Teams"]
    settings["ignored_devices"] = ["USB\\1"]
    dialog = SettingsDialog(settings, False, None)
    assert dialog.values() == settings and "2 ignored" in dialog.forget.text()
    dialog.forget.click()
    values = dialog.values()
    assert values["ignored_media_apps"] == [] and values["ignored_devices"] == []


def test_alert_waits_for_the_culprit_then_names_it(controller, snap):
    c = total_memory_controller(controller)
    asked = []
    c.find_culprit = lambda kind: (asked.append(kind), Culprit("Chrome", size=5 * GB))[1]
    c.on_snapshot(snap(1.0, ram=85.0, recycle=RecycleBin(0, 0)))
    wait(300)
    assert asked == ["ram"]
    assert "Chrome" in c.bubble.text.text() and "5.0 GB" in c.bubble.text.text()


def test_culprit_lookup_failure_still_alerts(controller, snap):
    c = total_memory_controller(controller)

    def broken(kind):
        raise RuntimeError("no access")

    c.find_culprit = broken
    c.on_snapshot(snap(1.0, ram=85.0))
    wait(300)
    assert c.bubble.isVisible() and "85%" in c.bubble.text.text()


def test_late_culprit_is_dropped_if_the_problem_is_gone(controller, snap):
    c = total_memory_controller(controller)
    c.find_culprit = lambda kind: (time.sleep(0.2), Culprit("Chrome", size=5 * GB))[1]
    c.on_snapshot(snap(1.0, ram=85.0))
    c.conditions = []
    c.bubble.hide()
    wait(500)
    assert not c.bubble.isVisible()


def test_culprit_naming_can_be_switched_off(controller, snap):
    c = total_memory_controller(controller)
    c.settings["name_culprit"] = False
    c.find_culprit = lambda kind: pytest.fail("should not look")
    c.on_snapshot(snap(1.0, ram=85.0))
    assert "85%" in c.bubble.text.text()


def test_petting_reacts_then_giggles(controller, snap):
    c = controller()
    c.on_snapshot(snap(1.0))
    c.bubble.hide()
    c.pet_buddy()
    assert c.look.animation == "petted" and c.bubble.isVisible()
    c.pet_buddy()
    c.pet_buddy()
    assert c.look.animation == "giggle"


def test_petting_does_not_cover_buttons_or_calm_a_crisis(controller):
    c = controller(demo=True)
    c.on_snapshot(scene_snapshot(7, 1.0))  # disk critical
    said = c.bubble.text.text()
    c.pet_buddy()
    assert c.look.animation not in ("petted", "giggle")
    assert c.bubble.text.text() == said


def test_mouse_strokes_pet_buddy(controller):
    c = controller(demo=True)
    c.pet.configure(1.0, walk=False, drop_to_floor=True)
    strokes = []
    c.pet.petted.connect(lambda: strokes.append(1))
    for x in [85, 135, 85, 135, 85, 135]:
        local = QPointF(x, 120)
        event = QMouseEvent(QEvent.MouseMove, local, local, Qt.NoButton, Qt.NoButton,
                            Qt.NoModifier)
        QApplication.sendEvent(c.pet, event)
        wait(40)
    assert strokes == [1]


def test_break_reminder_appears_and_can_be_snoozed(controller, snap):
    c = controller()
    c.on_snapshot(snap(1.0))
    c.breaks.start -= 3700
    c.bubble.hide()
    c.on_snapshot(snap(6.0))
    assert c.bubble.isVisible() and c.look.animation == "stretch"
    c.snooze("nudge:break", "today")
    c.bubble.hide()
    c.breaks.restart(c.breaks.start - 3700)
    c.on_snapshot(snap(11.0))
    assert not c.bubble.isVisible()
    assert c.state["today"]["warnings"] == {}


def test_settings_dialog_round_trip_and_validation(qapp, settings, monkeypatch):
    dialog = SettingsDialog(settings, False, None)
    assert dialog.values() == settings
    dialog.spins[("ram", "warn")].setValue(70)
    dialog._save()
    assert dialog.result_settings["thresholds"]["ram"]["warn"] == 70
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: warned.append(a))
    other = SettingsDialog(settings, False, "blocked")
    other.spins[("disk_free", "crit")].setValue(50)
    other._save()
    assert warned and other.result_settings is None
    assert not other.autostart.isEnabled()


def test_dangles_while_held_then_lands_by_height(controller, monkeypatch):
    c = controller(demo=True)
    c.pet.configure(1.0, walk=False, drop_to_floor=True)
    c.pet.place(300)
    c.on_snapshot(scene_snapshot(0, 1.0))
    c.bubble.hide()
    floor = c.pet.y()
    landings = []
    c.pet.landed.connect(lambda height, travel: landings.append(height))
    middle = c.pet.rect().center()

    def mouse(kind, local, buttons):
        QApplication.sendEvent(c.pet, QMouseEvent(
            kind, QPointF(local), QPointF(c.pet.mapToGlobal(local)), Qt.LeftButton, buttons,
            Qt.NoModifier))

    area = c.pet.area()
    mouse(QEvent.MouseButtonPress, middle, Qt.LeftButton)
    mouse(QEvent.MouseMove, middle + QPoint(0, -(floor - area.top())), Qt.LeftButton)
    wait(100)
    assert c.pet.current_animation() == "dangle"
    height = (floor - c.pet.y()) / area.height()
    mouse(QEvent.MouseButtonRelease, middle, Qt.NoButton)
    wait(60)
    assert c.pet.current_animation() == "falling"
    wait(1600)
    assert landings == [pytest.approx(height, abs=0.02)]
    expected = {"small": "land_soft", "medium": "land_wobble", "high": "land_splat"}
    kind = classify_drop(landings[0])
    assert c.pet.current_animation() == expected[kind]
    assert c.bubble.text.text() in phrases.DROP_LINES[kind]


def test_demo_toss_ends_in_a_splat_or_wobble(controller):
    c = controller(demo=True)
    c.pet.place(300)
    c.pet.toss()
    wait(1800)
    assert c.pet.current_animation() in ("land_splat", "land_wobble")


def test_chore_is_acted_and_narrated_with_real_numbers(controller, snap):
    c = controller()
    c.settings["chattiness"] = "chatty"
    c.on_snapshot(snap(1.0, ram=41.0))
    c.bubble.hide()
    c.routine.force("ram", time.time())
    c.refresh_look()
    assert c.look.animation == "organize"
    assert "41%" in c.bubble.text.text()


def test_quiet_buddy_works_silently(controller, snap):
    c = controller()
    c.settings["chattiness"] = "quiet"
    c.on_snapshot(snap(1.0))
    assert not c.bubble.isVisible()  # no greeting either
    c.routine.force("water", time.time())
    c.refresh_look()
    assert c.look.animation == "water" and not c.bubble.isVisible()


def test_clicking_a_sleeping_buddy_wakes_them(controller, snap):
    c = controller()
    c.on_snapshot(snap(1.0))
    c.routine.force("asleep", time.time())
    c.refresh_look()
    assert c.look.animation == "sleep"
    c._pet_clicked()
    assert c.look.animation == "stretch"
    assert c.bubble.text.text() in phrases.WAKE_LINES


def test_clicking_rapidly_earns_a_little_dance(controller, snap):
    c = controller()
    c.on_snapshot(snap(1.0))
    for _ in range(app_module.TICKLE_CLICKS - 1):
        c._pet_clicked()
    assert c.bubble.text.text() not in phrases.TICKLE_LINES
    c._pet_clicked()
    assert c.bubble.text.text() in phrases.TICKLE_LINES
    assert c.look.animation == "dance"


def test_time_of_day_greeting_repeats_through_the_day(controller, snap, monkeypatch):
    c = controller()
    c.settings["chattiness"] = "chatty"
    c.on_snapshot(snap(1.0))
    c._greeted = True  # the startup greeting, if any, already happened
    c._time_bucket = "afternoon"
    c.bubble.hide()

    from datetime import datetime as real_datetime

    class FakeClock:
        @staticmethod
        def now():
            return real_datetime(2024, 1, 1, 23, 0)

    monkeypatch.setattr(app_module, "datetime", FakeClock)
    c.on_snapshot(snap(2.0))
    assert c._time_bucket == "night"
    assert c.bubble.text.text() in phrases.GREETINGS["night"]


def test_seasonal_skin_overrides_the_chosen_one(controller, monkeypatch):
    c = controller()
    c.settings["skin"] = "classic"
    c.settings["seasonal_skin"] = True

    from datetime import datetime as real_datetime

    class FakeClock:
        @staticmethod
        def now():
            return real_datetime(2024, 1, 15)  # January: winter

    monkeypatch.setattr(app_module, "datetime", FakeClock)
    c.refresh_look()
    assert c.pet.skin == "ocean"


def test_seasonal_skin_disables_the_skin_menu(controller):
    c = controller()
    c.settings["seasonal_skin"] = True
    c._fill_menu(c.tray_menu, tray=True)
    skin_menu = next(m for m in c.tray_menu.findChildren(type(c.tray_menu))
                     if m.title() == "Skin (follows the seasons)")
    assert not skin_menu.isEnabled()


def test_seasonal_skin_off_keeps_the_chosen_one(controller, monkeypatch):
    c = controller()
    c.settings["skin"] = "berry"
    c.settings["seasonal_skin"] = False
    c.refresh_look()
    assert c.pet.skin == "berry"


def test_seasonal_skin_checkbox_disables_manual_skin_choice(qapp, settings):
    dialog = SettingsDialog(settings, False, None)
    assert dialog.skin_choice.isEnabled()
    dialog.seasonal_skin.setChecked(True)
    assert not dialog.skin_choice.isEnabled()
    assert dialog.values()["seasonal_skin"] is True
    dialog.seasonal_skin.setChecked(False)
    assert dialog.skin_choice.isEnabled()


def test_add_and_remove_reminder_round_trip(controller):
    c = controller()
    items = c.add_reminder("water the sprout", time.time() + 3600)
    assert items[0]["text"] == "water the sprout"
    assert c.state["reminders"] == items
    items = c.remove_reminder(items[0]["id"])
    assert items == [] and c.state["reminders"] == []


def test_due_reminder_is_announced_and_cleared(controller):
    c = controller()
    c.add_reminder("stretch", time.time() - 1)
    c._check_reminders()
    assert c.state["reminders"] == []
    assert "stretch" in c.bubble.text.text()
    assert c.look.animation == "happy_jump"


def test_future_reminder_is_left_alone(controller):
    c = controller()
    c.add_reminder("later", time.time() + 3600)
    c._check_reminders()
    assert len(c.state["reminders"]) == 1


def test_reminder_dialog_add_and_remove(qapp, controller):
    c = controller()
    dialog = ReminderDialog(c.state["reminders"], c.add_reminder, c.remove_reminder, None)
    dialog.task.setText("buy milk")
    dialog._add()
    assert c.state["reminders"][0]["text"] == "buy milk"
    assert dialog.list.count() == 1
    dialog._remove(c.state["reminders"][0]["id"])
    assert c.state["reminders"] == []
    assert dialog.list.count() == 1  # the "nothing yet" placeholder row
    dialog.close()
    dialog.deleteLater()
    QApplication.processEvents()


def test_personality_settings_round_trip(qapp, settings):
    settings["chattiness"] = "chatty"
    settings["naps"] = False
    dialog = SettingsDialog(settings, False, None)
    assert dialog.values() == settings
    assert not dialog.numbers["nap_after_seconds"].isEnabled()
    assert not dialog.spins[("ram", "warn")].isEnabled()
    dialog.checks["ram_total_alerts"].setChecked(True)
    assert dialog.spins[("ram", "warn")].isEnabled()


def test_reminder_options_grey_out_with_their_checkbox(qapp, settings):
    settings["battery_care"] = False
    dialog = SettingsDialog(settings, False, None)
    assert not dialog.numbers["battery_care_hours"].isEnabled()
    assert dialog.numbers["break_after_minutes"].isEnabled()
    dialog.checks["battery_care"].setChecked(True)
    assert dialog.numbers["battery_care_hours"].isEnabled()
    assert dialog.values()["battery_care"] is True


def test_greeting_does_not_cover_a_battery_reminder(controller, snap):
    c = controller()
    now = time.time()
    c.state["battery_care"].update(since=now - 72 * 3600, last_seen=now - 60)
    c.on_snapshot(snap(1.0, battery=Battery(100, True, False)))
    assert "3 days" in c.bubble.text.text()
    assert c.look.prop == "full_battery"
