"""Entry point and the controller that wires monitors, emotions and windows together."""

from __future__ import annotations

import argparse
import logging
import os
import random
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCursor, QGuiApplication, QIcon, QImage
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from buddy import (config, mood as moods, phrases, reminders as reminders_module, screenshots,
                   seasons, updater, weather)
from buddy.alerts import Alert, AlertManager
from buddy.conditions import CRITICAL, Condition, Evaluator
from buddy.demo_data import (DEMO_CHORES, DEMO_CULPRITS, DEMO_HOBBIES, DEMO_NUDGES,
                             DEMO_WEATHER)
from buddy.history import History
from buddy.models import Snapshot, fmt_size
from buddy.mood import SIGNATURES, EmotionEngine, Look, wellness_score
from buddy.monitors import processes, recycle
from buddy.monitors.worker import MonitorWorker
from buddy.notices import QUIET_AFTER, Notice, NoticeBoard
from buddy.nudges import BatteryCare, BreakTimer, Nudge
from buddy.routine import CHORES, HOBBIES, Routine, chore_values
from buddy.stunts import (KARATE_MOVES, KARATE_SECONDS, LANDINGS, DropMemory,
                          item_name)
from buddy.ui import art, character, theme
from buddy.ui.about import AboutDialog
from buddy.ui.bubble import Bubble
from buddy.ui.dashboard import Dashboard, build_rows
from buddy.ui.pet_window import PetWindow
from buddy.ui.reminder_dialog import ReminderDialog
from buddy.ui.settings_dialog import SettingsDialog
from buddy.ui.summary import SummaryPopup
from buddy.winutil import actions, autostart, fullscreen, instance
from buddy.winutil.sound import SoundPlayer

log = logging.getLogger("buddy")

DASHBOARD_IDLE_MS = 3000  # the pointer must rest on Buddy, unmoving, this long
HELD_MS = 3500  # dangling longer than this earns a remark
SHOT_AIM_MS = 1900  # the "3, 2, 1" before a screenshot
SHOT_SETTLE_MS = 220  # time for Buddy to disappear from the screen before capturing
SHOT_SNAP_SECONDS = 3.2
WEATHER_REFRESH = 3 * 3600  # fetch again after this long
WEATHER_RETRY = 30 * 60  # ... or this long after a failure
WEATHER_STALE = 6 * 3600  # too old to pass on
WEATHER_REPEAT = 3600  # mention it at most this often unasked
TICKLE_CLICKS = 5  # this many clicks within TICKLE_WINDOW earns a little dance
TICKLE_WINDOW = 4.0
HOBBY_MENU = [
    ("paint", "Paint a picture"), ("weather", "Weather and news"), ("read", "Read a book"),
    ("dance", "Dance"), ("ball", "Juggle"), ("exercise", "Exercise"), ("tea", "Have tea"),
    ("bubbles", "Blow bubbles"),
]


class BuddyController(QObject):
    # Signals carry results from background threads back to the UI thread.
    snapshot_ready = Signal(object)
    action_finished = Signal(str, bool, str)
    culprit_found = Signal(int, object)
    shot_saved = Signal(bool, str)
    weather_ready = Signal(object, str, bool)  # report or None, problem, asked for
    painting_saved = Signal(bool, str, str)  # ok, path, title
    update_checked = Signal(object, str)  # UpdateCheck or None, problem (empty if none)

    def __init__(self, app: QApplication, demo: bool = False):
        super().__init__()
        self.app = app
        self.demo = demo
        self.work_dir = config.data_dir()
        self.store = config.Store.in_memory() if demo else config.Store.load()
        self.snapshot: Snapshot | None = None
        self.conditions: list[Condition] = []
        self.look = Look(moods.CONTENT, "idle")
        self.dnd = False
        self._full_screen = False
        self._last_sample: float | None = None
        self._emptying = False
        self._greeted = False
        self._settings_dialog: SettingsDialog | None = None
        self._update_state = "idle"  # "idle", "checking", "available" or "applying"
        self._update_info: updater.UpdateCheck | None = None
        self._lookup: tuple | None = None  # a bubble waiting to learn the culprit
        self._lookup_count = 0
        self._shooting = False  # a screenshot is being posed for, taken or saved
        self._shot_hidden: list = []
        self.weather: weather.Report | None = None
        self.fetch_weather = weather.fetch
        self._weather_at = self._weather_due = self._weather_told = 0.0
        self._weather_busy = False
        self._headline = 0  # which headline to mention next
        self._painting: str | None = None  # title of the picture on the easel
        self._asked_hobby: str | None = None  # chosen from the menu: always narrated
        self._pets: list[float] = []
        self._clicks: list[float] = []
        self._last_pet_line = self._last_pet_sound = 0.0
        self._time_bucket = phrases.time_of_day(datetime.now().hour)
        self.find_culprit = processes.find

        if demo:
            self.store.settings["thresholds"]["cpu"].update(warn_seconds=0, crit_seconds=0)
            self.store.settings["check_network"] = True
            # The tour schedules its own chores and naps.
            self.store.settings.update(chores=False, naps=False, chattiness="chatty",
                                       hobbies=False,
                                       frozen_after_seconds=0)
            self.alerts = AlertManager(self.state["snoozes"], gap=0, settle={})
        else:
            self.alerts = AlertManager(self.state["snoozes"])
        self.evaluator = Evaluator()
        self.engine = EmotionEngine()
        self.history = History(self.state)
        self.breaks = BreakTimer()
        self.battery_care = BatteryCare(self.state["battery_care"])
        self.routine = Routine(time.time())
        self.drops = DropMemory()
        self.notices = NoticeBoard(quiet_after=0 if demo else QUIET_AFTER)
        self.sound = SoundPlayer(self.work_dir)

        self.pet = PetWindow()
        self.bubble = Bubble()
        self.dashboard = Dashboard()
        self.summary_popup = SummaryPopup()
        self.tray = QSystemTrayIcon(QIcon(character.head_icon()), self)
        self.tray_menu = QMenu()
        self.tray_menu.setStyleSheet(theme.STYLE)
        self.tray_menu.aboutToShow.connect(lambda: self._fill_menu(self.tray_menu, tray=True))
        self._fill_menu(self.tray_menu, tray=True)
        self.tray.setContextMenu(self.tray_menu)
        self._tray_look: tuple = ()

        self.pet.clicked.connect(self._pet_clicked)
        self.pet.petted.connect(self.pet_buddy)
        self.pet.picked_up.connect(self._picked_up)
        self.pet.landed.connect(self._landed)
        self.pet.noticed.connect(self._noticed)
        self.pet.items_dropped.connect(self._items_dropped)
        self.culprit_found.connect(self._on_culprit)
        self.shot_saved.connect(self._on_shot_saved)
        self.weather_ready.connect(self._on_weather)
        self.painting_saved.connect(self._on_painting_saved)
        self.update_checked.connect(self._on_update_checked)
        self.pet.menu_requested.connect(self.show_menu)
        self.pet.hover_changed.connect(self._hover_changed)
        self.pet.hover_moved.connect(self._hover_moved)
        self.pet.moved.connect(self._pet_moved)
        self.bubble.body_clicked.connect(self.show_menu)
        self.tray.activated.connect(self._tray_activated)
        self.snapshot_ready.connect(self.on_snapshot)
        self.action_finished.connect(self._on_action_finished)

        self._hover_timer = self._timer(DASHBOARD_IDLE_MS, self._show_dashboard, start=False)
        self._hover_timer.setSingleShot(True)
        self._held_timer = self._timer(HELD_MS, self._held_too_long, start=False)
        self._held_timer.setSingleShot(True)
        self._mood_timer = self._timer(1000, self.refresh_look)
        self._dnd_timer = self._timer(2000, self._check_surroundings)
        self._chores_timer = self._timer(30_000, self._chores)
        self._reminder_timer = self._timer(15_000, self._check_reminders)

        if demo:
            from buddy.demo import DemoSource

            self.monitor = DemoSource(self.on_snapshot)
            self.monitor.scene_changed.connect(self._demo_scene)
        else:
            self.monitor = MonitorWorker(
                lambda: self.store.settings, self.snapshot_ready.emit, self.work_dir)

    def _timer(self, interval, slot, start=True) -> QTimer:
        timer = QTimer(self)
        timer.setInterval(interval)
        timer.timeout.connect(slot)
        if start:
            timer.start()
        return timer

    @property
    def settings(self) -> dict:
        return self.store.settings

    @property
    def state(self) -> dict:
        return self.store.state

    # -- life cycle -----------------------------------------------------------

    def start(self) -> None:
        self._apply_settings()
        self.pet.place(self.state["position_x"])
        self.tray.show()
        if self.state["visible"]:
            self.pet.show()
        self.monitor.start()
        self._check_reminders()  # catch up on anything due while Buddy was closed

    def shutdown(self) -> None:
        self.monitor.stop()
        self.state["position_x"] = self.pet.x()
        self.store.save()
        self.tray.hide()

    def _effective_skin(self) -> str:
        """The settings "skin", unless the seasons are put in charge of it."""
        if self.settings["seasonal_skin"]:
            return seasons.seasonal_skin(datetime.now().month)
        return self.settings["skin"]

    def _apply_settings(self) -> None:
        s = self.settings
        self.pet.configure(s["scale"], s["walk"], s["drop_to_floor"],
                           s["watch_pointer"], s["watch_distance_cm"],
                           self._effective_skin(), s["topper"])
        self.sound.muted = not s["sound"]

    # -- monitoring -------------------------------------------------------------

    def on_snapshot(self, snap: Snapshot) -> None:
        now = time.time()
        elapsed = 0.0
        if self._last_sample is not None:
            elapsed = min(60.0, snap.monotonic - self._last_sample)
        self._last_sample = snap.monotonic
        self.snapshot = snap
        self.conditions = self.evaluator.evaluate(snap, self.settings)
        self.alerts.forget(self.evaluator.vanished)
        self.history.record(self.conditions, datetime.now(), elapsed)
        # Check storage and the bin more often while they are the problem.
        self.monitor.attention = any(c.kind in ("disk", "recycle") for c in self.conditions)

        hidden = not self.pet.isVisible()
        # A Buddy you have hidden only interrupts for critical problems.
        alert, fixed = self.alerts.update(
            self.conditions, now, self.settings["alert_cooldown_minutes"] * 60,
            quiet=self.dnd, min_severity=CRITICAL if hidden else 0)
        if fixed:
            self._celebrate(fixed)
        if alert and hidden:
            self._notify_in_tray(alert)
        elif alert:
            self._show_alert(alert)
        self.battery_care.update(snap.battery, now)
        came_back = self.breaks.update(
            snap.idle, now, self.settings["break_length_minutes"] * 60)
        self._watch_for_news(snap, now)
        if not (alert or fixed or hidden or self.dnd):
            if not self._deliver_notice(now):
                if came_back and not self.conditions:
                    self.say(phrases.welcome_back_line(), seconds=6)
                else:
                    self._maybe_nudge(snap, now)
        self.refresh_look()
        if self.dashboard.isVisible():
            self._update_dashboard()
        if not self._greeted and not self.demo:
            self._greeted = True
            quiet_start = not (self.conditions or self.dnd or hidden or self.bubble.isVisible())
            if quiet_start and self.settings["chattiness"] != "quiet":
                self.say(phrases.greeting(datetime.now().hour), seconds=7)
        elif not self.demo:
            self._announce_time_of_day(hidden)

    def _announce_time_of_day(self, hidden: bool) -> None:
        """A fresh greeting as the day moves from morning to night, and on."""
        bucket = phrases.time_of_day(datetime.now().hour)
        if bucket == self._time_bucket:
            return
        self._time_bucket = bucket
        quiet = self.conditions or self.dnd or hidden or self.bubble.isVisible()
        if not quiet and self.settings["chattiness"] != "quiet":
            self.say(phrases.greeting(datetime.now().hour), seconds=7)

    def refresh_look(self) -> None:
        now = time.time()
        activity = self._routine_step(now)
        self.look = self.engine.decide(
            self.conditions, self.snapshot, now,
            streak_days=self.state["streak_days"],
            urgent=self.alerts.urgent_keys(),
            quiet=self.alerts.quiet_keys(now),
            activity=activity, hour=datetime.now().hour)
        self.pet.set_look(self.look)
        skin = self._effective_skin()
        if skin != self.pet.skin:
            self.pet.skin = skin
            self.pet.update()
        if activity.finished == "paint":
            self._finish_painting()
        elif self._painting and activity.hobby != "paint" \
                and activity.state not in ("waking",):
            self._painting = self.pet.art = None  # interrupted: nothing is saved
        if activity.started:
            if activity.state == "chore" and self.look.prop == CHORES[activity.chore][1]:
                self._narrate(activity.chore)
            elif activity.state == "hobby" and self.look.prop == HOBBIES[activity.hobby][1]:
                self._start_hobby(activity.hobby)
        score = wellness_score(self.snapshot, self.conditions)
        tip = f"Buddy: {self.look.mood}, wellness {score}/100"
        if self.snapshot and self.snapshot.cpu is not None:
            tip += f"\nCPU {self.snapshot.cpu:.0f}%  RAM {self.snapshot.ram or 0:.0f}%"
        if tip != self.tray.toolTip():
            self.tray.setToolTip(tip)
        key = (self.look.mood, self.look.tint, skin, self.settings["topper"])
        if key != self._tray_look:
            self._tray_look = key
            mood, tint, skin, topper = key
            self.tray.setIcon(QIcon(character.head_icon(mood, tint, skin=skin, topper=topper)))

    # -- everyday life ------------------------------------------------------------

    def _routine_step(self, now: float):
        s = self.settings
        snap = self.snapshot
        calm = (snap is not None and not self.conditions
                and wellness_score(snap, []) >= 70)
        available = [chore for chore in CHORES if chore_values(chore, snap) is not None]
        return self.routine.update(
            now, calm=calm, idle=snap.idle if snap else 0.0, available=available,
            chores=s["chores"], every=s["chore_minutes"] * 60,
            naps=s["naps"], nap_after=s["nap_after_seconds"],
            hobbies=self._available_hobbies(now))

    # -- hobbies --------------------------------------------------------------------

    def _available_hobbies(self, now: float) -> list[str]:
        """What Buddy may start on their own right now."""
        s = self.settings
        if not s["hobbies"] or self.dnd or not self.pet.isVisible():
            return []
        result = []
        for hobby in HOBBIES:
            if hobby == "paint" and not (s["painting"] and self._paintings_left()):
                continue
            if hobby == "weather" and not (
                    self.weather and s["chattiness"] != "quiet"
                    and now - self._weather_at < WEATHER_STALE
                    and now - self._weather_told >= WEATHER_REPEAT):
                continue
            result.append(hobby)
        return result

    def do_hobby(self, hobby: str) -> None:
        """Chosen from the menu."""
        if self.conditions:
            self.say("Let's sort out what's bothering me first!", seconds=5)
            return
        if hobby == "weather" and not self.demo:
            if not self.settings["weather_city"]:
                self.say("Tell me your city under Settings > Personality first.")
                return
            if not (self.weather and time.time() - self._weather_at < WEATHER_STALE):
                self.say("Fetching the weather...", seconds=5)
                self._request_weather(asked=True)
                return
        self._asked_hobby = hobby
        self.engine.interrupt()
        self.routine.force(hobby, time.time())
        self.refresh_look()

    def _start_hobby(self, hobby: str) -> None:
        asked, self._asked_hobby = self._asked_hobby == hobby, None
        if hobby == "paint":
            self.pet.art, self._painting = art.create()
        if hobby == "weather":
            self._tell_weather(asked)
            return
        chattiness = self.settings["chattiness"]
        if chattiness == "chatty" or asked or (chattiness == "normal" and random.random() < 0.4):
            self._chatter(phrases.hobby_line(hobby), seconds=6)

    def _paintings_left(self) -> bool:
        record = self.state["paintings"]
        return record["date"] != datetime.now().date().isoformat() \
            or record["count"] < self.settings["paintings_per_day"]

    def paintings_folder(self):
        return screenshots.folder(
            self.settings["paintings_folder"],
            QStandardPaths.writableLocation(QStandardPaths.PicturesLocation), "Buddy Paintings")

    def _finish_painting(self) -> None:
        image, title, self.pet.art, self._painting = self.pet.art, self._painting, None, None
        if image is None or title is None:
            return
        if self.demo:
            self._chatter(f"I painted \"{title}\"! (Demo mode: not saved.)")
            return
        today = datetime.now().date().isoformat()
        record = self.state["paintings"]
        if record["date"] != today:
            record.update(date=today, count=0)
        record["count"] += 1
        self.store.save()
        directory = self.paintings_folder()

        def save():
            try:
                directory.mkdir(parents=True, exist_ok=True)
                path = screenshots.next_path(directory, datetime.now(), "Painting")
                ok = image.save(str(path), "PNG")
            except OSError:
                log.exception("Could not save the painting")
                ok, path = False, directory
            self.painting_saved.emit(ok, str(path), title)

        threading.Thread(target=save, name="buddy-painting", daemon=True).start()

    def _on_painting_saved(self, ok: bool, saved: str, title: str) -> None:
        if self.settings["chattiness"] == "quiet" or self.dnd or not self.pet.isVisible():
            return
        if not ok:
            self._chatter("I finished a painting but couldn't save it.")
            return
        if self.bubble.isVisible() and self.bubble.has_actions:
            return
        path = Path(saved)
        self.bubble.show_message(
            f"I painted \"{title}\"! It's in {path.parent.name}.",
            actions=[("Look", lambda: self._screenshot_action(actions.open_file, path)),
                     ("Show folder",
                      lambda: self._screenshot_action(actions.show_in_folder, path))],
            seconds=12)
        self._place_bubble()

    # -- weather --------------------------------------------------------------------

    def _maybe_fetch_weather(self, now: float) -> None:
        if self.demo or not self.settings["weather_city"] or not self.settings["hobbies"]:
            return
        if now >= self._weather_due and self.pet.isVisible() and not self.dnd:
            self._request_weather()

    def _request_weather(self, asked: bool = False) -> None:
        if self._weather_busy:
            return
        self._weather_busy = True
        self._weather_due = time.time() + WEATHER_RETRY
        city, fetch = self.settings["weather_city"], self.fetch_weather

        def work():
            import pythoncom

            pythoncom.CoInitialize()
            try:
                report, problem = fetch(city), ""
            except weather.WeatherError as exc:
                report, problem = None, str(exc)
            except Exception:
                log.exception("Weather fetch failed")
                report, problem = None, "Something went wrong fetching the weather."
            finally:
                pythoncom.CoUninitialize()
            self.weather_ready.emit(report, problem, asked)

        threading.Thread(target=work, name="buddy-weather", daemon=True).start()

    def _on_weather(self, report, problem: str, asked: bool) -> None:
        self._weather_busy = False
        if report is None:
            log.info("No weather: %s", problem)
            if asked:
                self.say(problem)
            return
        now = time.time()
        self.weather, self._weather_at = report, now
        self._weather_due = now + WEATHER_REFRESH
        if asked:
            self.do_hobby("weather")

    def _tell_weather(self, asked: bool) -> None:
        report = DEMO_WEATHER if self.demo else self.weather
        if report is None or (self.settings["chattiness"] == "quiet" and not asked):
            return
        headline = None
        if report.headlines:
            headline = report.headlines[self._headline % len(report.headlines)]
            self._headline += 1
        self._weather_told = time.time()
        busy = self.bubble.isVisible() and self.bubble.has_actions
        if self.dnd or not self.pet.isVisible() or (busy and not asked):
            return
        buttons = []
        if headline is not None:
            buttons = [("Read more", lambda: self.open_news(headline.link))]
        self.bubble.show_message(phrases.weather_line(report, headline), actions=buttons,
                                 seconds=18)
        self._place_bubble()

    def open_news(self, link: str) -> None:
        if self.demo:
            self.say("Demo mode: that story is made up.", seconds=4)
        elif link.startswith(weather.NEWS_LINK_PREFIX):
            ok, message = actions.open_link(link)
            if not ok:
                self.say(message)

    def _chatter(self, text: str, seconds: float = 6) -> None:
        """Small talk: only on screen, and never over a bubble that has buttons."""
        busy = self.bubble.isVisible() and self.bubble.has_actions
        if self.pet.isVisible() and not self.dnd and not busy and self._lookup is None:
            self.bubble.show_message(text, seconds=seconds)
            self._place_bubble()

    def _narrate(self, chore: str) -> None:
        chattiness = self.settings["chattiness"]
        if chattiness == "quiet" or (chattiness != "chatty" and random.random() > 0.5):
            return
        values = chore_values(chore, self.snapshot)
        if values is not None:
            self._chatter(phrases.chore_line(chore, values), seconds=7)

    def _noticed(self) -> None:
        """The pointer came close: Buddy stays up to watch it."""
        self.routine.rouse(time.time())
        self.refresh_look()

    def _items_dropped(self, paths: list, from_left: bool) -> None:
        """Play-fight whatever was dropped. The items themselves are never touched."""
        if not paths:
            return
        # Looking up "is it a folder?" picks the picture; skip slow network shares.
        folder = not paths[0].startswith(("//", "\\\\")) and os.path.isdir(paths[0])
        name = item_name(paths[0]) if len(paths) == 1 else f"all {len(paths)} of you"
        self._karate(name, folder, from_left)

    def _karate(self, name: str, folder: bool, from_left: bool, move: str | None = None):
        self.routine.poke(time.time())
        self.engine.interrupt()
        self.refresh_look()
        self.pet.perform_stunt(
            move or random.choice(KARATE_MOVES), KARATE_SECONDS,
            "target_folder" if folder else "target_file", mirror=from_left)
        if not self.dnd:
            self.sound.play("karate")
        self._chatter(phrases.karate_line(name), seconds=6)

    # -- screenshots ----------------------------------------------------------------

    def take_screenshot(self) -> None:
        """Only ever runs because you asked. Buddy poses, steps out of the picture,
        takes it and saves it on this computer."""
        if self._shooting:
            return
        self._shooting = True
        self._lookup = None
        self.dashboard.hide()
        self.bubble.hide()
        self.routine.poke(time.time())
        self.engine.interrupt()
        self.refresh_look()
        if self.pet.isVisible():
            self.pet.perform_stunt("photo_aim", SHOT_AIM_MS / 1000 + 2, "photo_camera")
            QTimer.singleShot(SHOT_AIM_MS, self._clear_the_view)
        else:
            QTimer.singleShot(SHOT_SETTLE_MS * 2, self._clear_the_view)  # let the menu close

    def _clear_the_view(self) -> None:
        windows = (self.pet, self.bubble, self.dashboard, self.summary_popup)
        self._shot_hidden = [w for w in windows if w.isVisible()]
        for window in self._shot_hidden:
            window.setWindowOpacity(0.0)  # keeps them alive, unlike hide()
        QTimer.singleShot(SHOT_SETTLE_MS, self._capture)

    def grab_screen(self) -> QImage:
        """The whole of the screen Buddy is on."""
        screen = QGuiApplication.screenAt(self.pet.geometry().center()) \
            or QGuiApplication.primaryScreen()
        return screen.grabWindow(0).toImage()

    def screenshot_folder(self):
        return screenshots.folder(
            self.settings["screenshot_folder"],
            QStandardPaths.writableLocation(QStandardPaths.PicturesLocation))

    def _capture(self) -> None:
        image = None
        try:
            if not self.demo:
                image = self.grab_screen()
        finally:
            for window in self._shot_hidden:
                window.setWindowOpacity(1.0)
            self._shot_hidden = []
        if self.pet.isVisible():
            self.pet.perform_stunt("photo_snap", SHOT_SNAP_SECONDS, "photo_camera")
        self.sound.play("shutter")
        if self.demo:
            self._shooting = False
            self._chatter("Click! (Demo mode: no picture was saved.)")
            return
        if image is None or image.isNull():
            self.shot_saved.emit(False, "")
            return
        directory = self.screenshot_folder()

        def save():
            try:
                directory.mkdir(parents=True, exist_ok=True)
                path = screenshots.next_path(directory, datetime.now())
                ok = image.save(str(path), "PNG")
            except OSError:
                log.exception("Could not save the screenshot")
                ok, path = False, directory
            self.shot_saved.emit(ok, str(path))

        threading.Thread(target=save, name="buddy-screenshot", daemon=True).start()

    def _on_shot_saved(self, ok: bool, saved: str) -> None:
        self._shooting = False
        if not ok:
            self.say("Sorry, I couldn't save that picture.")
            return
        path = Path(saved)
        self._show_picture(f"Click! Saved \"{path.name}\" in {path.parent.name}.", path)

    def _show_picture(self, text: str, path: Path) -> None:
        """A bubble with things to do with a saved screenshot."""
        if not self.pet.isVisible() or self.dnd:
            self.say(text)
            return
        self.bubble.show_message(
            text,
            actions=[("Open", lambda: self._screenshot_action(actions.open_file, path)),
                     ("Show folder",
                      lambda: self._screenshot_action(actions.show_in_folder, path)),
                     ("Copy", lambda: self.copy_screenshot(path))],
            seconds=15)
        self._place_bubble()

    def _screenshot_action(self, action, path: Path) -> None:
        if not path.exists():
            self.say("That picture isn't there anymore.")
            return
        ok, message = action(path)
        if not ok:
            self.say(message)

    def copy_screenshot(self, path: Path) -> None:
        image = QImage(str(path))
        if image.isNull():
            self.say("That picture isn't there anymore.")
            return
        QGuiApplication.clipboard().setImage(image)
        self.say("Copied. Paste it wherever you like.", seconds=4)

    def _picked_up(self) -> None:
        self._hover_timer.stop()
        self.dashboard.hide()
        self.routine.poke(time.time())
        self._held_timer.start()
        if not self.dnd:
            self.sound.play("whoop")

    def _held_too_long(self) -> None:
        if self.pet.current_animation() == "dangle":
            self._chatter(phrases.drop_line("held"), seconds=5)

    def _landed(self, height: float, travel: float) -> None:
        self._held_timer.stop()
        now = time.time()
        self.routine.poke(now)
        kind = self.drops.react(height, now, travel)
        if kind is None:
            self.refresh_look()
            return
        if kind in LANDINGS:
            animation, seconds, cue = LANDINGS[kind]
            self.pet.perform_stunt(animation, seconds)
            if not self.dnd:
                self.sound.play(cue)
        self.refresh_look()
        self._chatter(phrases.drop_line(kind), seconds=5)

    # -- speaking ---------------------------------------------------------------

    def _problem_actions(self, condition: Condition) -> list:
        task = ("Task Manager", lambda: self.run_action("taskmgr", condition.key))
        table = {
            "cpu": [task],
            "ram": [task],
            "temperature": [task],
            "disk": [("Storage settings", lambda: self.run_action("storage", condition.key))],
            "recycle": [("Empty Bin…", self.empty_recycle_bin)],
            "battery_health": [("Battery report",
                                lambda: self.run_action("battery", condition.key))],
            "network": [("Network settings",
                         lambda: self.run_action("network", condition.key))],
            "frozen": [task],
            "device": [("Device Manager", lambda: self.run_action("devices", condition.key)),
                       ("Ignore", lambda: self.ignore_devices(condition.values["ids"]))],
        }
        return table.get(condition.kind, [])

    # -- news: camera, microphone, drives ------------------------------------------

    def _watch_for_news(self, snap: Snapshot, now: float) -> None:
        s = self.settings
        if s["watch_camera_mic"]:
            self.notices.media(snap.media, now, s["ignored_media_apps"])
            ignored = s["ignored_media_apps"]
            self.pet.badges = tuple(sorted(
                {use.device for use in snap.media or () if use.app not in ignored}))
        else:
            self.notices.media((), now)
            self.pet.badges = ()
        if s["watch_new_drives"]:
            self.notices.drives(snap.volumes, now)
        else:
            self.notices.forget_drives()

    def _deliver_notice(self, now: float) -> bool:
        """Say one piece of news, unless that would cover buttons still in use."""
        if self.bubble.isVisible() and self.bubble.has_actions:
            return False  # it stays pending until the bubble is gone
        while True:
            notice = self.notices.next(now)
            if notice is None:
                return False
            topic = "media" if notice.kind == "media" else "drive"
            self.notices.done(notice)
            if not self.alerts.muted(f"nudge:{topic}", now):
                self._show_notice(notice, now)
                return True

    def _show_notice(self, notice: Notice, now: float) -> None:
        values = notice.values
        buttons = []
        if notice.kind == "media":
            app, device = values["app"], values["device"]
            look = Look(moods.UNEASY, "inspect", device)
            buttons = [("Privacy settings", lambda: self.run_action(f"privacy:{device}")),
                       ("Ignore app", lambda: self.ignore_media_app(app))]
        elif notice.kind == "drive_added":
            look = Look(moods.HAPPY, "happy_jump", "usb")
            buttons = [("Open drive", lambda: self.run_action(f"drive:{values['letter']}"))]
        else:
            look = Look(moods.CONTENT, "idle")
        self.alerts.spoke(now)
        self.engine.interrupt()
        self.routine.poke(now)
        self.engine.act(look, now, 7)
        snooze = None
        if buttons:
            topic = "media" if notice.kind == "media" else "drive"
            snooze = lambda span: self.snooze(f"nudge:{topic}", span)
        self.bubble.show_message(
            phrases.notice_line(notice.kind, values), actions=buttons, snooze=snooze,
            seconds=16 if buttons else 6)
        self._place_bubble()
        self.sound.play("alert" if notice.kind == "media" else "summary")

    def ignore_media_app(self, app: str) -> None:
        if app not in self.settings["ignored_media_apps"]:
            self.settings["ignored_media_apps"].append(app)
        self.store.save()
        if self.snapshot:
            self._watch_for_news(self.snapshot, time.time())
        self.say(f"Okay, I won't mention {app} using them again.", seconds=5)

    def ignore_devices(self, ids: list) -> None:
        known = self.settings["ignored_devices"]
        known.extend(i for i in ids if i not in known)
        self.store.save()
        # Ignoring is not fixing: drop the problem without a celebration.
        self.alerts.forget({"device"})
        self.evaluator.active.pop("device", None)
        self.conditions = [c for c in self.conditions if c.key != "device"]
        self.say("Okay, I'll stop mentioning it.", seconds=5)
        self.refresh_look()

    def _needs_lookup(self, condition: Condition) -> bool:
        """Per-app memory alerts already know their app."""
        return (condition.kind in ("cpu", "ram") and "app" not in condition.values
                and self.settings["name_culprit"])

    def _speak_about(self, condition: Condition, level: int, show) -> None:
        """Call `show(text)`, first finding the app responsible if that applies."""
        self._lookup = None  # a newer message replaces any still being prepared
        if not self._needs_lookup(condition):
            show(phrases.alert_line(condition, level))
            return
        self._lookup_count += 1
        ticket = self._lookup_count
        self._lookup = (ticket, condition, level, show)
        if self.demo:  # never inspects the real machine
            self._on_culprit(ticket, DEMO_CULPRITS[condition.kind])
            return
        find = self.find_culprit

        def run():
            try:
                culprit = find(condition.kind)
            except Exception:
                log.exception("Could not look through the running programs")
                culprit = None
            self.culprit_found.emit(ticket, culprit)

        threading.Thread(target=run, name="buddy-culprit", daemon=True).start()

    def _on_culprit(self, ticket: int, culprit) -> None:
        if self._lookup is None or self._lookup[0] != ticket:
            return
        _, condition, level, show = self._lookup
        self._lookup = None
        show(phrases.alert_line(condition, level, culprit=culprit))

    def _still_wanted(self, condition: Condition) -> bool:
        """Things may have changed while the culprit was being looked up."""
        current = next((c for c in self.conditions if c.key == condition.key), None)
        return (current is not None and not self.dnd
                and not self.alerts.is_snoozed(current, time.time()))

    def _show_alert(self, alert: Alert) -> None:
        condition = alert.condition
        urgent = condition.severity == CRITICAL or alert.level >= 2

        def show(text):
            if not (self._still_wanted(condition) and self.pet.isVisible()):
                return
            self.engine.interrupt()
            self.routine.poke(time.time())
            self.bubble.show_message(
                text,
                actions=self._problem_actions(condition),
                snooze=lambda span: self.snooze(condition.key, span, condition.severity),
                urgent=urgent,
                seconds=22 if urgent else 14)
            self._place_bubble()
            self.sound.play("urgent" if urgent else "alert")

        self._speak_about(condition, alert.level, show)

    def _maybe_nudge(self, snap: Snapshot, now: float) -> None:
        """Break and battery-care reminders wait for a quiet moment."""
        if any(c.severity == CRITICAL for c in self.conditions) or not self.alerts.can_speak(now):
            return
        candidates = []
        if self.settings["battery_care"]:
            candidates.append(self.battery_care.due(
                now, self.settings["battery_care_hours"] * 3600))
        if self.settings["break_reminders"]:
            candidates.append(self.breaks.due(
                now, self.settings["break_after_minutes"] * 60, snap.idle))
        for nudge in candidates:
            if nudge and not self.alerts.muted(f"nudge:{nudge.key}", now):
                self._show_nudge(nudge, now)
                return

    def _show_nudge(self, nudge: Nudge, now: float) -> None:
        if nudge.key == "break":
            self.breaks.shown(now)
            look = Look(moods.CONTENT, "stretch")
            buttons = [("I'm on it", lambda: self.breaks.restart(time.time()))]
        else:
            self.battery_care.shown(now)
            look = Look(moods.CONTENT, "idle", "full_battery")
            buttons = [("Battery report", lambda: self.run_action("battery"))]
        self.alerts.spoke(now)
        self.engine.interrupt()
        self.routine.poke(now)
        self.engine.act(look, now, 12)
        key = f"nudge:{nudge.key}"
        self.bubble.show_message(
            phrases.nudge_line(nudge.key, nudge.values), actions=buttons,
            snooze=lambda span: self.snooze(key, span), seconds=20)
        self._place_bubble()
        self.sound.play("summary")

    # -- petting ------------------------------------------------------------

    def pet_buddy(self) -> None:
        now = time.time()
        self._hover_timer.stop()
        self.dashboard.hide()
        self._pets = [t for t in self._pets if now - t < 20] + [now]
        worst = self.conditions[0] if self.conditions else None
        if worst is not None and worst.severity == CRITICAL:
            reaction = "critical"  # no time for cuddles: Buddy keeps panicking
        else:
            if len(self._pets) >= 3:
                reaction, look = "giggle", Look(moods.HAPPY, "giggle")
            elif self.look.animation == "sleep" or (
                    self.look.animation == "petted" and self.look.mood == moods.SLEEPY):
                reaction, look = "asleep", Look(moods.SLEEPY, "petted")
            elif worst is not None:
                _, prop, tint = SIGNATURES[worst.kind]
                reaction, look = "troubled", Look(moods.CONTENT, "petted", prop, tint)
            else:
                reaction, look = "happy", Look(moods.HAPPY, "petted")
            self.engine.act(look, now, 4)
        if reaction != "asleep":  # a gentle first stroke lets Buddy sleep on
            self.routine.poke(now)
        self.refresh_look()
        if self.dnd:
            return
        # Never talk over a bubble whose buttons are still waiting for you.
        busy = self.bubble.isVisible() and self.bubble.has_actions
        if not busy and now - self._last_pet_line >= 8:
            self._last_pet_line = now
            self.say(phrases.pet_line(reaction, worst.label if worst else ""), seconds=4)
        if now - self._last_pet_sound >= 3:
            self._last_pet_sound = now
            self.sound.play("pet")

    def _celebrate(self, fixed: list[Condition]) -> None:
        self.routine.poke(time.time())
        self.engine.celebrate(time.time())
        if self.dnd or not self.pet.isVisible():
            return
        self.bubble.show_message(phrases.fixed_line(fixed[0].kind), seconds=8)
        self._place_bubble()
        self.sound.play("celebrate")

    def _notify_in_tray(self, alert: Alert) -> None:
        def show(text):
            if self._still_wanted(alert.condition):
                self.tray.showMessage("Buddy needs you", text, QSystemTrayIcon.Warning, 10_000)
                self.sound.play("urgent")

        self._speak_about(alert.condition, alert.level, show)

    def say(self, text: str, seconds: float = 8) -> None:
        if self.pet.isVisible() and not self.dnd:
            self.bubble.show_message(text, seconds=seconds)
            self._place_bubble()
        else:
            self.tray.showMessage("Buddy", text, QSystemTrayIcon.Information, 6000)

    def snooze(self, key: str, span: str, severity: int = CRITICAL) -> None:
        now = datetime.now()
        if span == "hour":
            until = now + timedelta(hours=1)
        else:
            until = datetime.combine(now.date() + timedelta(days=1), datetime.min.time())
        self.alerts.snooze(key, until.timestamp(), severity)
        self.store.save()
        when = "for an hour" if span == "hour" else "until tomorrow"
        self.say(f"Okay, I'll hush {when}.", seconds=4)
        self.refresh_look()

    def resume_alerts(self) -> None:
        self.alerts.clear_snoozes()
        self.store.save()
        self.say("I'm listening again!", seconds=4)

    # -- user actions -------------------------------------------------------------

    def run_action(self, name: str, condition_key: str | None = None) -> None:
        if condition_key:
            self.alerts.acknowledge(condition_key, time.time())
        if name == "battery":
            self.say("Writing the battery report...", seconds=5)
            self._in_background("battery", lambda: actions.show_battery_report(self.work_dir))
            return
        target, _, detail = name.partition(":")
        if target == "drive" and self.demo:
            self.say("Demo mode: that drive is only pretend.")
            return
        if target == "privacy":
            ok, message = actions.open_privacy_settings(detail)
        elif target == "drive":
            ok, message = actions.open_drive(detail)
        else:
            opener = {"taskmgr": actions.open_task_manager,
                      "storage": actions.open_storage_settings,
                      "network": actions.open_network_settings,
                      "devices": actions.open_device_manager}[target]
            ok, message = opener()
        if not ok:
            self.say(message)

    def empty_recycle_bin(self) -> None:
        """The only destructive thing Buddy can do, and only after a clear yes."""
        if self._emptying:
            return
        if self.demo:
            self.say("Demo mode: I won't touch your real Recycle Bin.")
            return
        info = recycle.query()
        if info is not None and info.items == 0:
            self.say("My bin is already empty!")
            self.monitor.refresh_now()
            return
        self._emptying = True  # also stops a second dialog stacking up
        confirmed = False
        try:
            confirmed = self._confirm_empty(info)
        finally:
            self._emptying = confirmed
        if not confirmed:
            return
        self.say("Taking out the rubbish...", seconds=5)

        def work():
            import pythoncom

            pythoncom.CoInitialize()
            try:
                return recycle.empty()
            finally:
                pythoncom.CoUninitialize()

        self._in_background("empty", work)

    def _confirm_empty(self, info) -> bool:
        what = "everything" if info is None else \
            f"{info.items} item{'s' if info.items != 1 else ''} ({fmt_size(info.size)})"
        box = QMessageBox(QMessageBox.Warning, "Empty Recycle Bin?",
                          f"Permanently delete {what} from the Recycle Bin on all drives?")
        box.setInformativeText("This cannot be undone.")
        box.setWindowIcon(QIcon(character.head_icon()))
        box.setWindowFlag(Qt.WindowStaysOnTopHint)
        yes = box.addButton("Empty Recycle Bin", QMessageBox.DestructiveRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(cancel)  # pressing Enter must not delete anything
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is yes

    def _in_background(self, name: str, work) -> None:
        def run():
            try:
                ok, message = work()
            except Exception as exc:
                log.exception("Action %s failed", name)
                ok, message = False, f"That didn't work: {exc}"
            self.action_finished.emit(name, ok, message)

        threading.Thread(target=run, name=f"buddy-{name}", daemon=True).start()

    def _on_action_finished(self, name: str, ok: bool, message: str) -> None:
        if name == "empty":
            self._emptying = False
            self.monitor.refresh_now()  # so the celebration happens right away
            if ok and not any(c.kind == "recycle" for c in self.conditions):
                self._celebrate_tidy()
        if not ok:
            self.say(message)

    def _celebrate_tidy(self) -> None:
        """Thanks for emptying a bin that wasn't bothering Buddy yet."""
        self.engine.celebrate(time.time())
        self.say(phrases.fixed_line("recycle"))
        self.sound.play("celebrate")

    # -- menus ---------------------------------------------------------------

    def _fill_menu(self, menu: QMenu, tray: bool) -> None:
        for old in menu.findChildren(QMenu, options=Qt.FindDirectChildrenOnly):
            old.deleteLater()  # clear() alone would leave old submenus behind
        menu.clear()

        def add(label, slot, checked: bool | None = None, enabled: bool = True) -> QAction:
            action = menu.addAction(label)
            if checked is not None:
                action.setCheckable(True)
                action.setChecked(checked)
            action.setEnabled(enabled)
            action.triggered.connect(lambda _=False: slot())
            return action

        if tray:
            visible = self.pet.isVisible()
            add("Hide Buddy" if visible else "Show Buddy", self.toggle_visible)
            menu.addSeparator()
        play = menu.addMenu("Activities")
        for hobby, label in HOBBY_MENU:
            play.addAction(label, lambda h=hobby: self.do_hobby(h))
        play.addSeparator()
        play.addAction("Open Buddy's paintings", self.open_paintings)
        skin_menu = menu.addMenu("Skin")
        if self.settings["seasonal_skin"]:
            skin_menu.setEnabled(False)
            skin_menu.setTitle("Skin (follows the seasons)")
        for key, (label, _colors) in character.SKINS.items():
            skin_action = skin_menu.addAction(label)
            skin_action.setCheckable(True)
            skin_action.setChecked(self.settings["skin"] == key)
            skin_action.triggered.connect(lambda _=False, k=key: self.set_skin(k))
        topper_menu = menu.addMenu("Topper")
        for key, (label, _draw) in character.TOPPERS.items():
            topper_action = topper_menu.addAction(label)
            topper_action.setCheckable(True)
            topper_action.setChecked(self.settings["topper"] == key)
            topper_action.triggered.connect(lambda _=False, k=key: self.set_topper(k))
        add("Take a screenshot", self.take_screenshot, enabled=not self._shooting)
        add("Empty Recycle Bin…", self.empty_recycle_bin, enabled=not self._emptying)
        menu.addSeparator()
        snooze = menu.addMenu("Snooze alerts")
        snooze.addAction("For 1 hour", lambda: self.snooze("all", "hour"))
        snooze.addAction("For the rest of today", lambda: self.snooze("all", "today"))
        resume = snooze.addAction("Resume alerts", self.resume_alerts)
        resume.setEnabled(bool(self.state["snoozes"]))
        add("Mute sounds", self.toggle_mute, checked=not self.settings["sound"])
        add("Remind me to…", self.open_reminders)
        menu.addSeparator()
        add("Settings…", self.open_settings)
        add("About Buddy", self.open_about)
        add(self._update_menu_label(), self._update_menu_clicked,
           enabled=self._update_state not in ("checking", "applying"))
        if not tray:
            add("Hide Buddy", self.toggle_visible)
        add("Quit", self.app.quit)

    def show_menu(self, where: QPoint | None = None) -> None:
        self.routine.poke(time.time())
        self._hover_timer.stop()
        self.dashboard.hide()
        menu = QMenu(self.pet)
        menu.setStyleSheet(theme.STYLE)
        self._fill_menu(menu, tray=False)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(where or QCursor.pos())

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            if not self.pet.isVisible():
                self.toggle_visible()
            else:
                self._pet_clicked()

    def toggle_visible(self) -> None:
        show = not self.pet.isVisible()
        self.state["visible"] = show
        if show:
            # Asking to see Buddy beats auto-hide until the next check.
            self.dnd = self._full_screen = False
            self.pet.show()
            self.pet.snap_to_screen()
        else:
            self._hide_windows()
        self.store.save()

    def toggle_mute(self) -> None:
        self.settings["sound"] = not self.settings["sound"]
        self.sound.muted = not self.settings["sound"]
        self.store.save()

    def set_skin(self, name: str) -> None:
        if name not in character.SKINS or name == self.settings["skin"]:
            return
        self.settings["skin"] = name
        self.pet.skin = name
        self.pet.update()
        self._tray_look = ()  # force the tray icon to redraw with the new colours
        self.refresh_look()
        self.store.save()

    def set_topper(self, name: str) -> None:
        if name not in character.TOPPERS or name == self.settings["topper"]:
            return
        self.settings["topper"] = name
        self.pet.topper = name
        self.pet.update()
        self._tray_look = ()
        self.refresh_look()
        self.store.save()

    def open_about(self) -> None:
        AboutDialog(None).exec()

    # -- "remind me to..." ---------------------------------------------------------

    def add_reminder(self, text: str, when: float) -> list[dict]:
        self.state["reminders"] = reminders_module.add(self.state["reminders"], text, when)
        self.store.save()
        return self.state["reminders"]

    def remove_reminder(self, reminder_id: str) -> list[dict]:
        self.state["reminders"] = reminders_module.remove(self.state["reminders"], reminder_id)
        self.store.save()
        return self.state["reminders"]

    def open_reminders(self) -> None:
        dialog = ReminderDialog(self.state["reminders"], self.add_reminder,
                                self.remove_reminder, None)
        dialog.exec()

    def _check_reminders(self) -> None:
        now = time.time()
        due = reminders_module.due(self.state["reminders"], now)
        if not due:
            return
        due_ids = {r["id"] for r in due}
        self.state["reminders"] = [r for r in self.state["reminders"] if r["id"] not in due_ids]
        self.store.save()
        for reminder in due:
            self._announce_reminder(reminder)

    def _announce_reminder(self, reminder: dict) -> None:
        now = time.time()
        self.routine.poke(now)
        self.engine.interrupt()
        self.engine.act(Look(moods.HAPPY, "happy_jump"), now, 6)
        self.refresh_look()
        self.say(f"Reminder: {reminder['text']}", seconds=12)
        if self.pet.isVisible() and not self.dnd:
            self.sound.play("summary")

    # -- checking GitHub for a newer released version ----------------------------------

    def _update_menu_label(self) -> str:
        return {
            "checking": "Checking for updates…",
            "available": "Update available - click to install",
            "applying": "Updating… Buddy will restart",
        }.get(self._update_state, "Check for updates")

    def _update_menu_clicked(self) -> None:
        if self._update_state == "available":
            self.apply_update()
        else:
            self.check_for_updates()

    def check_for_updates(self) -> None:
        if self._update_state in ("checking", "applying") or self.demo:
            if self.demo:
                self.say("Demo mode: updates are only checked for real.")
            return
        self._update_state = "checking"

        def work():
            try:
                result, problem = updater.check(), ""
            except updater.UpdateError as exc:
                result, problem = None, str(exc)
            except Exception:
                log.exception("Update check failed")
                result, problem = None, "something went wrong checking for updates."
            self.update_checked.emit(result, problem)

        threading.Thread(target=work, name="buddy-update-check", daemon=True).start()

    def _on_update_checked(self, result, problem: str) -> None:
        if problem:
            self._update_state = "idle"
            self.say(f"Couldn't check for updates: {problem}")
            return
        self._update_info = result
        if result.available:
            self._update_state = "available"
            self.say(f"An update is ready (version {result.latest}). Right-click me and "
                    "choose \"Update available\" to install it.", seconds=12)
        else:
            self._update_state = "idle"
            self.say("I'm already running the latest version!", seconds=5)

    def apply_update(self) -> None:
        if self._update_state != "available" or self._update_info is None:
            return
        box = QMessageBox(QMessageBox.Question, "Update Buddy?",
                          f"Download and install version {self._update_info.latest} now?")
        box.setInformativeText("Buddy will close for a minute while this happens, then "
                              "reopen on its own.")
        box.setWindowIcon(QIcon(character.head_icon()))
        box.setWindowFlag(Qt.WindowStaysOnTopHint)
        yes = box.addButton("Update now", QMessageBox.AcceptRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        if box.clickedButton() is not yes:
            return
        self._update_state = "applying"
        self.say("Updating... see you in a minute!", seconds=8)
        try:
            updater.start_update(self._update_info.release, self.work_dir, os.getpid())
        except (OSError, updater.UpdateError) as exc:
            self._update_state = "available"
            self.say(f"Couldn't start the update: {exc}")
            return
        self.state["position_x"] = self.pet.x()
        self.store.save()
        QTimer.singleShot(1200, self.app.quit)  # let the bubble above actually show first

    def open_settings(self) -> None:
        if self._settings_dialog is not None:
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        blocked = autostart.unsupported_reason()
        if self.demo:
            blocked = "Not available in demo mode."
        was_on = autostart.is_enabled()
        dialog = SettingsDialog(self.settings, was_on, blocked)
        dialog.setWindowIcon(QIcon(character.head_icon()))
        self._settings_dialog = dialog
        try:
            if dialog.exec() != SettingsDialog.Accepted:
                return
            new = dialog.result_settings
            thresholds_changed = new["thresholds"] != self.settings["thresholds"]
            if new["weather_city"] != self.settings["weather_city"]:
                self.weather, self._weather_due, self._weather_told = None, 0.0, 0.0
            self.store.settings = new
            if blocked is None and dialog.autostart.isChecked() != was_on:
                try:
                    autostart.set_enabled(dialog.autostart.isChecked())
                except OSError as exc:
                    QMessageBox.warning(None, "Buddy", f"Could not change start-up: {exc}")
            if thresholds_changed:
                # New limits are not the user "fixing" anything.
                self.evaluator.reset()
                self.alerts.forget()
                self.bubble.hide()
            self._apply_settings()
            self.store.save()
            self.monitor.refresh_now()
        finally:
            self._settings_dialog = None
            dialog.deleteLater()

    def open_paintings(self) -> None:
        directory = self.paintings_folder()
        if not directory.is_dir():
            self.say("I haven't finished a painting yet.", seconds=5)
            return
        ok, message = actions.open_file(directory)
        if not ok:
            self.say(message)

    def show_summary(self) -> None:
        self.history.roll_over(datetime.now())
        title, lines = self.history.summary()
        self.summary_popup.show_summary(title, lines, not self.state["today"]["warnings"])

    # -- pet interaction ----------------------------------------------------------

    def _pet_clicked(self) -> None:
        self._hover_timer.stop()
        was_asleep = self.look.animation == "sleep"
        self.routine.poke(time.time())
        self.refresh_look()
        score = wellness_score(self.snapshot, self.conditions)
        if not self.conditions:
            self._lookup = None
            now = time.time()
            self._clicks = [t for t in self._clicks if now - t < TICKLE_WINDOW] + [now]
            if not was_asleep and len(self._clicks) >= TICKLE_CLICKS:
                self._clicks = []
                self.engine.act(Look(moods.HAPPY, "dance"), now, 3)
                self.refresh_look()
                self.bubble.show_message(phrases.tickle_line(), seconds=4)
                self._place_bubble()
                self.sound.play("pet")
                return
            line = phrases.wake_line() if was_asleep else \
                phrases.status_line(score, [], self.state["streak_days"])
            self.bubble.show_message(line, seconds=6)
            self._place_bubble()
            return
        condition = self.conditions[0]
        self.alerts.acknowledge(condition.key, time.time())

        def show(text):
            self.bubble.show_message(
                text,
                actions=self._problem_actions(condition),
                snooze=lambda span: self.snooze(condition.key, span, condition.severity),
                urgent=condition.severity == CRITICAL)
            self._place_bubble()

        if self._needs_lookup(condition):
            self.bubble.show_message("Let me see what's going on...", seconds=5)
            self._place_bubble()
        self._speak_about(condition, 0, show)

    def _hover_changed(self, inside: bool) -> None:
        if inside:
            self._hover_timer.start()
        else:
            self._hover_timer.stop()
            self.dashboard.hide()

    def _hover_moved(self) -> None:
        """Any movement resets the idle countdown, so the dashboard only shows
        once the pointer has genuinely come to rest on Buddy."""
        if not self.dashboard.isVisible():
            self._hover_timer.start()

    def _update_dashboard(self) -> None:
        self.dashboard.set_data(build_rows(self.snapshot, self.conditions),
                                wellness_score(self.snapshot, self.conditions), self.look.mood)

    def _show_dashboard(self) -> None:
        if QApplication.activePopupWidget() is not None or not self.pet.isVisible():
            return
        self._update_dashboard()
        self.dashboard.show_beside(self.pet.geometry(), self.pet.area())

    def _place_bubble(self) -> None:
        self.bubble.follow(self.pet.head_anchor(), self.pet.area())

    def _pet_moved(self) -> None:
        if self.bubble.isVisible():
            self._place_bubble()
        self.dashboard.hide()
        self.state["position_x"] = self.pet.x()

    # -- housekeeping ---------------------------------------------------------------

    def _hide_windows(self) -> None:
        self._hover_timer.stop()
        for window in (self.pet, self.bubble, self.dashboard):
            window.hide()

    def _check_surroundings(self) -> None:
        full_screen = False
        if self.settings["auto_dnd"]:
            try:
                full_screen = fullscreen.is_busy()
            except OSError:
                log.exception("Full-screen check failed")
        busy = full_screen
        if busy == self.dnd and full_screen == self._full_screen:
            return
        self.dnd = busy
        self._full_screen = full_screen
        if busy:
            self.bubble.hide()
            self.summary_popup.hide()
        # Full screen hides Buddy altogether; manual DND only silences.
        if full_screen:
            self._hide_windows()
        elif self.state["visible"] and not self.pet.isVisible():
            self.pet.show()
            self.pet.snap_to_screen()

    def _chores(self) -> None:
        now = datetime.now()
        if (self.settings["daily_summary"] and not self.dnd and not self.demo
                and self.history.summary_due(now, self.settings["daily_summary_time"])):
            self.history.mark_summary_shown(now)
            self.show_summary()
            self.sound.play("summary")
        if self.pet.isVisible():
            self.pet.snap_to_screen()
        self._maybe_fetch_weather(time.time())
        self.store.save()

    def _demo_scene(self, name: str) -> None:
        log.info("Demo scene: %s", name)
        self.tray.setToolTip(f"Buddy demo: {name}")
        if name == "a healthy week":
            self.state["streak_days"] = 7
            self.state["today"]["warnings"] = {}
            self.engine.interrupt()
        elif name in DEMO_NUDGES:
            self._show_nudge(DEMO_NUDGES[name], time.time())
        elif name == "being petted":
            self.engine.interrupt()
            self._pets.clear()
            self._last_pet_line = 0.0
            self.pet_buddy()
            # ... and a few strokes later Buddy gets the giggles.
            QTimer.singleShot(4000, self.pet_buddy)
            QTimer.singleShot(5500, self.pet_buddy)
        elif name in DEMO_CHORES:
            self.engine.interrupt()
            self.routine.force(DEMO_CHORES[name], time.time(), 11)
        elif name == "karate: a file":  # no real file is involved
            self._karate("report.docx", False, False, "karate_kick")
        elif name == "karate: a folder":
            self._karate("Old Photos", True, True, "karate_chop")
        elif name in DEMO_HOBBIES:
            self.engine.interrupt()
            # short enough for a painting to finish within its scene
            self._asked_hobby = DEMO_HOBBIES[name]
            self.routine.force(DEMO_HOBBIES[name], time.time(), 11)
        elif name == "taking a photo":
            self.take_screenshot()
        elif name == "a long drop":
            self.engine.interrupt()
            self.routine.poke(time.time())
            self.pet.toss()


def _setup_logging(verbose: bool) -> None:
    from logging.handlers import RotatingFileHandler

    handlers: list[logging.Handler] = [RotatingFileHandler(
        config.data_dir() / "buddy.log", maxBytes=200_000, backupCount=1, encoding="utf-8")]
    if sys.stderr is not None:  # absent under pythonw and the windowed exe
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.excepthook = lambda *info: log.error("Unhandled error", exc_info=info)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="buddy", description="A pet that watches your PC's health.")
    parser.add_argument("--demo", action="store_true",
                        help="tour every reaction with made-up readings")
    parser.add_argument("--check", action="store_true",
                        help="print one set of readings and exit (changes nothing)")
    parser.add_argument("--verbose", action="store_true", help="detailed log")
    args = parser.parse_args(argv)

    if args.check:
        from buddy.check import run_check

        return run_check()

    _setup_logging(args.verbose)
    lock = instance.acquire("Local\\BuddyDesktopPetDemo" if args.demo else "Local\\BuddyDesktopPet")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Buddy")
    app.setQuitOnLastWindowClosed(False)  # closing a dialog must not end Buddy
    if lock is None:
        QMessageBox.information(None, "Buddy", "Buddy is already running. Look in the tray.")
        return 0
    controller = BuddyController(app, demo=args.demo)
    app.aboutToQuit.connect(controller.shutdown)
    app.commitDataRequest.connect(lambda _manager: controller.store.save())
    controller.start()
    return app.exec()
