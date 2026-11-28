"""The transparent always-on-top window Buddy lives in."""

from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from buddy.gaze import Watcher, direction, pixels_for_cm
from buddy.mood import CONTENT, HAPPY, PROUD, Look
from buddy.petting import PettingDetector
from buddy.ui import character

# Frames per second: calm animations stay cheap.
FPS = {
    "sleep": 6, "idle": 10, "sad_slump": 10, "yawn": 12, "proud": 12, "relieved": 12,
    "hold_nose": 14, "bloated": 14, "sick_dizzy": 16, "sweating": 16,
    "worried_shake": 20, "shivering": 22, "walk": 22, "panic": 22, "angry_stomp": 22,
    "happy_jump": 26, "petted": 18, "giggle": 22, "stretch": 16,
    "dangle": 24, "falling": 30, "land_soft": 28, "land_wobble": 24, "land_splat": 18,
    "sweep": 16, "inspect": 14, "listen": 10, "organize": 14, "write": 16, "water": 14,
    "polish": 18, "karate_ready": 20, "karate_kick": 32, "karate_chop": 32,
    "photo_aim": 20, "photo_snap": 30, "read": 10, "dance": 22, "juggle": 24,
    "exercise": 18, "sip": 12, "blow": 16, "paint": 16, "read_news": 10,
}
WATCHING_FPS = 20  # eyes that lag behind the pointer look broken
READY_SECONDS = 60.0  # a guard stance ends sooner, when the file leaves or lands
WALK_SPEED = 42.0  # pixels per second
GRAVITY = 2600.0
DRAG_THRESHOLD = 5


class PetWindow(QWidget):
    clicked = Signal()
    petted = Signal()
    picked_up = Signal()
    noticed = Signal()  # the pointer came close and caught Buddy's eye
    # paths of files/folders dropped on Buddy, and whether they came from the left
    items_dropped = Signal(list, bool)
    # fall height and sideways carry, each as a share of the usable screen
    landed = Signal(float, float)
    menu_requested = Signal(QPoint)
    hover_changed = Signal(bool)
    hover_moved = Signal()  # the pointer moved while over Buddy, still not pressed
    moved = Signal()

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)  # petting happens with no button held
        self.setCursor(Qt.PointingHandCursor)
        self.setWindowTitle("Buddy")
        self._petting = PettingDetector()
        self.scale = 1.0
        self.walk_enabled = True
        self.drop_to_floor = True
        self._look = Look(CONTENT, "idle")
        self._animation = "idle"
        self._started = time.monotonic()
        self._last_tick = self._started
        self._facing = 0
        self._walk_until = 0.0
        self._next_walk = self._started + random.uniform(15, 40)
        self._position = 0.0  # sub-pixel x while walking
        self._velocity: float | None = None  # not None while falling
        self._press: QPoint | None = None
        self._offset = QPoint()
        self._dragging = False
        self._hovered = False
        self._drag_origin_x = 0
        self._drop_from = 0
        self._travel = 0.0
        self._stunt: str | None = None  # a landing or karate move being acted out
        self._stunt_until = 0.0
        self._stunt_prop: str | None = None
        self._mirror = False
        self.badges: tuple[str, ...] = ()  # camera / microphone in use
        self.art = None  # the picture on the easel while painting
        self.skin = character.DEFAULT_SKIN
        self.topper = character.DEFAULT_TOPPER
        self.watch_enabled = True
        self.watch_cm = 2.0
        self.watcher = Watcher()
        self._gaze = (0.0, 0.0)
        self.pointer = lambda: QCursor.pos()  # replaceable in tests
        self.setAcceptDrops(True)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.resize(character.WIDTH, character.HEIGHT)

    # -- public --------------------------------------------------------------

    def configure(self, scale: float, walk: bool, drop_to_floor: bool,
                  watch: bool = True, watch_cm: float = 2.0,
                  skin: str = character.DEFAULT_SKIN,
                  topper: str = character.DEFAULT_TOPPER) -> None:
        old_center = self.x() + self.width() // 2
        self.scale = max(0.5, min(2.0, float(scale)))
        self.walk_enabled = walk
        self.drop_to_floor = drop_to_floor
        self.watch_enabled = watch
        self.watch_cm = watch_cm
        self.skin = skin
        self.topper = topper
        self.resize(int(character.WIDTH * self.scale), int(character.HEIGHT * self.scale))
        if self.isVisible():
            self.move(old_center - self.width() // 2, self.y())
            self.snap_to_screen()
        self.update()

    def place(self, x: int | None) -> None:
        """Initial position: the remembered x (or bottom right), on the floor."""
        screen = QGuiApplication.primaryScreen()
        if x is not None:
            for candidate in QGuiApplication.screens():
                area = candidate.availableGeometry()
                if area.left() - self.width() // 2 <= x <= area.right():
                    screen = candidate
                    break
        area = screen.availableGeometry()
        if x is None:
            x = area.right() - self.width() - 30
        x = max(area.left(), min(int(x), area.right() - self.width() + 1))
        self.move(x, self._floor(area))

    def set_look(self, look: Look) -> None:
        self._look = look
        if look.animation != "idle":
            self._walk_until = 0.0

    def perform_stunt(self, animation: str, seconds: float, prop: str | None = None,
                      mirror: bool = False) -> None:
        """Play a physical reaction on top of whatever Buddy was feeling."""
        self._stunt = animation
        self._stunt_prop = prop
        self._mirror = mirror
        self._stunt_until = time.monotonic() + seconds
        self._animation = ""  # restart the clock even if it is the same stunt
        self._tick()

    def toss(self) -> None:
        """Lift Buddy to the top of the screen and let go (used by the demo)."""
        area = self.area()
        self.picked_up.emit()
        self.move(self.x(), area.top() + 10)
        self._release(self.x())

    def current_animation(self) -> str:
        return self._animation

    def head_anchor(self) -> QPoint:
        """Screen point just above Buddy's sprout, where the bubble tail goes."""
        return self.mapToGlobal(QPoint(int(character.CENTER_X * self.scale), int(52 * self.scale)))

    def area(self) -> QRect:
        screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    def snap_to_screen(self) -> None:
        """Keep Buddy visible after resolution, taskbar or monitor changes."""
        if self._dragging or self._velocity is not None:
            return
        area = self.area()
        x = max(area.left(), min(self.x(), area.right() - self.width() + 1))
        y = self._floor(area)
        if not self.drop_to_floor:
            y = max(area.top(), min(self.y(), y))
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)
            self.moved.emit()
        if self.isVisible() and QApplication.activePopupWidget() is None:
            self.raise_()

    # -- internals -----------------------------------------------------------

    def _floor(self, area: QRect) -> int:
        return area.bottom() + 1 - int((character.GROUND + 4) * self.scale)

    def _tick(self) -> None:
        now = time.monotonic()
        dt = min(0.2, now - self._last_tick)
        self._last_tick = now

        if self._velocity is not None:
            self._fall(dt)
        if self._stunt and now >= self._stunt_until:
            self._stunt = None

        watching = self._watch(now, dt)

        walking = False
        if self._dragging:
            animation = "dangle"
        elif self._velocity is not None:
            animation = "falling"
        elif self._stunt:
            animation = self._stunt
        elif watching and self._look.animation == "sleep":
            animation = "idle"  # someone is there: open those eyes
        elif self._walking_allowed(now):
            animation, walking = "walk", True
            self._walk(dt)
        else:
            animation = self._look.animation
        if not walking:
            self._facing = 0
        if animation != self._animation:
            self._animation = animation
            self._started = now
        fps = 40 if self._velocity is not None else FPS.get(animation, 12)
        if watching:
            fps = max(fps, WATCHING_FPS)

        interval = int(1000 / fps)
        if interval != self._timer.interval():
            self._timer.setInterval(interval)
        self.update()

    def notice_distance(self) -> float:
        """How close, in pixels, the pointer must come to catch Buddy's eye."""
        screen = self.screen()
        return pixels_for_cm(self.watch_cm, screen.geometry().width(),
                             screen.physicalSize().width())

    def _watch(self, now: float, dt: float) -> bool:
        """Follow a nearby pointer with the eyes."""
        target = (0.0, 0.0)
        watching = False
        if self.watch_enabled and not self._dragging and self._velocity is None:
            pointer = self.pointer()
            local = pointer - self.pos()
            dx = local.x() - character.CENTER_X * self.scale
            body = local.y() - (character.GROUND - 50) * self.scale
            distance = max(0.0, math.hypot(dx, body) - character.BODY_RADIUS * self.scale)
            was_watching = self.watcher.watching
            watching = self.watcher.update(
                distance, (pointer.x(), pointer.y()), self.notice_distance(), now)
            if watching or self._stunt == "karate_ready":
                face = local.y() - (character.GROUND - 58) * self.scale
                target = direction(dx, face, 55 * self.scale)
                if self._stunt == "karate_ready" and self._mirror:
                    target = (-target[0], target[1])  # the drawing is mirrored
            if watching and not was_watching:
                self.noticed.emit()
        else:
            self.watcher.reset()
        ease = min(1.0, dt * 12)  # eyes glide rather than jump
        self._gaze = (self._gaze[0] + (target[0] - self._gaze[0]) * ease,
                      self._gaze[1] + (target[1] - self._gaze[1]) * ease)
        return watching

    def _walking_allowed(self, now: float) -> bool:
        calm = self._look.animation == "idle" and self._look.mood in (HAPPY, CONTENT, PROUD)
        if not (self.walk_enabled and calm) or self._hovered or self._dragging \
                or self._velocity is not None or self.watcher.watching:
            self._walk_until = 0.0
            return False
        if now < self._walk_until:
            return True
        if now >= self._next_walk:
            self._walk_until = now + random.uniform(2.5, 6.0)
            self._next_walk = self._walk_until + random.uniform(20, 70)
            self._facing = random.choice((-1, 1))
            self._position = float(self.x())
            return True
        return False

    def _walk(self, dt: float) -> None:
        area = self.area()
        low, high = area.left(), area.right() - self.width() + 1
        if self._facing == 0:
            self._facing = 1
        self._position += self._facing * WALK_SPEED * self.scale * dt
        if self._position <= low or self._position >= high:
            self._position = max(low, min(self._position, high))
            self._facing *= -1
        self.move(int(self._position), self.y())
        self.moved.emit()

    def _fall(self, dt: float) -> None:
        floor = self._floor(self.area())
        self._velocity += GRAVITY * dt
        y = self.y() + self._velocity * dt
        if y >= floor:
            y = floor
            self._velocity = -self._velocity * 0.28 if self._velocity > 450 else None
        self.move(self.x(), int(y))
        self.moved.emit()
        if self._velocity is None:
            self._report_landing(floor - self._drop_from)

    def _release(self, x: int) -> None:
        """Let go of Buddy at the current height."""
        area = self.area()
        self.move(max(area.left(), min(x, area.right() - self.width() + 1)),
                  max(area.top(), min(self.y(), self._floor(area))))
        self._drop_from = self.y()
        if self.drop_to_floor:
            self._velocity = 0.0
        else:
            self._report_landing(0)
        self.moved.emit()

    def _report_landing(self, fallen: float) -> None:
        area = self.area()
        travel, self._travel = self._travel, 0.0
        self.landed.emit(max(0.0, fallen) / max(1, area.height()), travel)

    # -- Qt events -----------------------------------------------------------

    def showEvent(self, event):
        self._last_tick = time.monotonic()
        self._timer.start(100)
        super().showEvent(event)

    def hideEvent(self, event):
        self._timer.stop()  # no work at all while hidden
        super().hideEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.scale(self.scale, self.scale)
        look = self._look
        mirror = False
        if self._animation and self._animation != look.animation:
            prop, mood = look.prop, look.mood
            if self._animation == self._stunt:
                prop = self._stunt_prop or (prop if prop in character.WORN else None)
                mirror = self._mirror
            elif self._animation == "idle":  # woken by the pointer
                prop, mood = None, CONTENT
            # Scenery stays behind while Buddy is being thrown around.
            elif self._animation != "walk" and prop not in character.WORN:
                prop = None
            look = Look(mood, self._animation, prop, look.tint)
        character.paint_buddy(painter, look, time.monotonic() - self._started, self._facing,
                              gaze=self._gaze, mirror=mirror, badges=self.badges, art=self.art,
                              skin=self.skin, topper=self.topper)
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press = event.globalPosition().toPoint()
            self._offset = self._press - self.pos()
            self._velocity = None

    def mouseMoveEvent(self, event):
        if self._press is None:
            x = event.position().x() / self.scale
            y = event.position().y() / self.scale
            if character.on_body(x, y) and self._petting.feed(x, time.monotonic()):
                self.petted.emit()
            if self._hovered:
                self.hover_moved.emit()
            return
        point = event.globalPosition().toPoint()
        if not self._dragging and (point - self._press).manhattanLength() > DRAG_THRESHOLD:
            self._dragging = True
            self._drag_origin_x = self.x()
            self._stunt = None
            self.hover_changed.emit(False)
            self.picked_up.emit()
            self._tick()  # dangle at once, not at the next frame
        if self._dragging:
            self.move(point - self._offset)
            self.moved.emit()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self._press is None:
            return
        self._press = None
        if not self._dragging:
            self.clicked.emit()
            return
        self._dragging = False
        self._travel = abs(self.x() - self._drag_origin_x) / max(1, self.area().width())
        self._release(self.x())

    # -- files dropped on Buddy -------------------------------------------------
    # Buddy only play-fights: nothing is opened, moved or deleted. A drop must
    # never be reported as a "move", or Windows Explorer would delete the original.

    @staticmethod
    def _safe_drop_action(event):
        """A harmless way to accept this drag, or None to refuse it."""
        if not any(url.isLocalFile() for url in event.mimeData().urls()):
            return None
        for action in (Qt.LinkAction, Qt.CopyAction):
            if event.possibleActions() & action:
                return action
        return None

    def _answer_drag(self, event) -> bool:
        action = self._safe_drop_action(event)
        if action is None:
            event.setDropAction(Qt.IgnoreAction)
            event.ignore()
            return False
        event.setDropAction(action)
        event.accept()
        return True

    def _from_left(self, event) -> bool:
        return event.position().x() < character.CENTER_X * self.scale

    def dragEnterEvent(self, event):
        if self._answer_drag(event):
            self.perform_stunt("karate_ready", READY_SECONDS, mirror=self._from_left(event))

    def dragMoveEvent(self, event):
        if self._answer_drag(event) and self._stunt == "karate_ready":
            self._mirror = self._from_left(event)

    def dragLeaveEvent(self, event):
        if self._stunt == "karate_ready":
            self._stunt = None

    def dropEvent(self, event):
        if not self._answer_drag(event):
            return
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        self.items_dropped.emit(paths, self._from_left(event))

    def contextMenuEvent(self, event):
        self.menu_requested.emit(event.globalPos())

    def enterEvent(self, event):
        self._hovered = True
        self.hover_changed.emit(True)

    def leaveEvent(self, event):
        self._petting.reset()
        self._hovered = False
        self.hover_changed.emit(False)
