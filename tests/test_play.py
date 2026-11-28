"""Watching the pointer, and karate on files dropped onto Buddy."""

import math

import pytest

from buddy import phrases
from buddy.gaze import BORED_AFTER, Watcher, direction, pixels_for_cm
from buddy.routine import Routine
from buddy.stunts import MAX_NAME, item_name

pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop, QMimeData, QPoint, QPointF, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from buddy.mood import Look  # noqa: E402
from buddy.ui import character  # noqa: E402
from buddy.ui.pet_window import PetWindow  # noqa: E402
from test_ui import controller, emptied, qapp  # noqa: E402,F401  (shared fixtures)


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


# -- gaze logic ---------------------------------------------------------------------

def test_two_centimetres_in_pixels():
    # 1536 logical pixels across a 344 mm wide panel
    assert pixels_for_cm(2, 1536, 344) == pytest.approx(89.3, abs=0.5)
    assert pixels_for_cm(2, 1920, 0) == pytest.approx(75.6, abs=0.5)  # size unknown
    assert pixels_for_cm(2, 1920, 5000) == pytest.approx(75.6, abs=0.5)  # size nonsense


def test_eyes_point_toward_the_pointer_and_never_overshoot():
    assert direction(500, 0, 50) == (1.0, 0.0)
    assert direction(0, -25, 50) == (0.0, -0.5)
    assert math.hypot(*direction(300, 400, 50)) == pytest.approx(1.0)
    assert direction(0, 0, 50) == (0.0, 0.0)


def test_notices_a_moving_pointer_that_comes_close():
    watcher = Watcher()
    assert not watcher.update(200, (0, 0), 80, 0.0)
    assert not watcher.update(120, (50, 0), 80, 0.1)  # still too far
    assert watcher.update(70, (100, 0), 80, 0.2)
    assert watcher.update(90, (80, 0), 80, 0.3)  # small retreat keeps attention
    assert not watcher.update(110, (60, 0), 80, 0.4)


def test_a_resting_pointer_is_ignored():
    watcher = Watcher()
    assert not watcher.update(10, (5, 5), 80, 0.0)  # was already lying there
    assert watcher.update(10, (15, 5), 80, 1.0)
    assert watcher.update(10, (15, 5), 80, 1.0 + BORED_AFTER - 0.1)
    assert not watcher.update(10, (15, 5), 80, 1.0 + BORED_AFTER + 0.1)


def test_rouse_wakes_without_cancelling_a_chore():
    routine = Routine(0.0)
    routine.force("water", 10.0)
    routine.rouse(11.0)
    assert routine.update(11.5, calm=True, idle=0, available=[]).state == "chore"
    routine.force("asleep", 100.0)
    routine.update(100.5, calm=True, idle=0, available=[])
    routine.rouse(101.0)
    assert routine.update(101.5, calm=True, idle=0, available=[]).state == "awake"


# -- in the window -----------------------------------------------------------------

def pet_at(qapp, look=Look("happy", "idle")):
    pet = PetWindow()
    pet.configure(1.0, walk=False, drop_to_floor=True)
    pet.place(400)
    pet.set_look(look)
    pet.show()
    return pet


def test_buddy_wakes_and_watches_a_nearby_pointer(qapp):
    pet = pet_at(qapp, Look("sleepy", "sleep"))
    place = [QPoint(-2000, -2000)]
    pet.pointer = lambda: place[0]
    seen = []
    pet.noticed.connect(lambda: seen.append(1))
    wait(250)
    assert pet.current_animation() == "sleep" and not seen
    edge = pet.pos() + QPoint(character.CENTER_X + character.BODY_RADIUS, character.GROUND - 50)
    near = int(pet.notice_distance() * 0.7)
    for step in range(6):
        place[0] = edge + QPoint(near - step * 3, 0)
        wait(120)
    assert pet.current_animation() == "idle" and seen == [1]
    assert pet._gaze[0] > 0.5  # looking right, at the pointer
    pet.configure(1.0, walk=False, drop_to_floor=True, watch=False)
    wait(500)
    assert pet.current_animation() == "sleep" and abs(pet._gaze[0]) < 0.1
    pet.hide()


@pytest.mark.parametrize("kind", ["open", "wide", "half", "sad"])
def test_gaze_changes_the_drawing(qapp, kind):
    mood = {"open": "content", "wide": "panicked", "half": "sleepy", "sad": "sad"}[kind]

    def draw(gaze):
        image = QImage(character.WIDTH, character.HEIGHT, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        character.paint_buddy(painter, Look(mood, "idle"), 1.0, gaze=gaze)
        painter.end()
        return image

    assert draw((1.0, 0.0)) != draw((-1.0, 0.0))


# -- files dropped on Buddy ---------------------------------------------------------

ALL_ACTIONS = Qt.CopyAction | Qt.MoveAction | Qt.LinkAction


def drag(pet, kind, paths, actions=ALL_ACTIONS, x=150):
    """Deliver a drag the way a real one arrives: through the native window, and
    always entering before it can drop."""
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) if not str(p).startswith("http") else QUrl(str(p))
                  for p in paths])

    def send(event_type):
        position = QPoint(x, 120) if event_type is QDragEnterEvent else QPointF(x, 120)
        # Shift is held: Explorer then *proposes* a move, the dangerous case.
        event = event_type(position, actions, mime, Qt.LeftButton, Qt.ShiftModifier)
        QApplication.sendEvent(pet.windowHandle(), event)
        return event

    if kind is QDropEvent:
        send(QDragEnterEvent)
    return send(kind), mime


@pytest.mark.parametrize("actions,expected", [
    (ALL_ACTIONS, Qt.LinkAction),
    (Qt.CopyAction | Qt.MoveAction, Qt.CopyAction),
])
def test_a_drop_is_never_reported_as_a_move(qapp, tmp_path, actions, expected):
    victim = tmp_path / "report.docx"
    victim.write_text("precious")
    pet = pet_at(qapp)
    got = []
    pet.items_dropped.connect(lambda paths, left: got.append((paths, left)))
    event, _mime = drag(pet, QDropEvent, [victim], actions)
    assert event.isAccepted() and event.dropAction() == expected
    assert got and got[0][1] is False
    assert victim.read_text() == "precious"
    pet.hide()


def test_move_only_drags_and_web_links_are_refused(qapp, tmp_path):
    pet = pet_at(qapp)
    got = []
    pet.items_dropped.connect(lambda *a: got.append(a))
    for url, actions in ((QUrl.fromLocalFile(str(tmp_path / "x")), Qt.MoveAction),
                         (QUrl("https://example.com/a"), ALL_ACTIONS)):
        mime = QMimeData()
        mime.setUrls([url])
        entering = QDragEnterEvent(QPoint(150, 120), actions, mime, Qt.LeftButton, Qt.NoModifier)
        dropping = QDropEvent(QPointF(150, 120), actions, mime, Qt.LeftButton, Qt.NoModifier)
        for event in (entering, dropping):
            pet.event(event)  # even if one somehow arrived, it is turned away
            assert not event.isAccepted() and event.dropAction() == Qt.IgnoreAction
    assert got == []
    pet.hide()


def test_guard_stance_while_a_file_hovers(qapp, tmp_path):
    pet = pet_at(qapp)
    event, _mime = drag(pet, QDragEnterEvent, [tmp_path / "a.txt"], x=40)
    assert event.isAccepted() and event.dropAction() != Qt.MoveAction
    wait(150)
    assert pet.current_animation() == "karate_ready" and pet._mirror
    QApplication.sendEvent(pet.windowHandle(), QDragLeaveEvent())
    wait(250)
    assert pet.current_animation() == "idle"
    pet.hide()


@pytest.mark.parametrize("is_folder", [False, True])
def test_dropped_item_gets_a_karate_move_and_survives(controller, tmp_path, is_folder):
    stuff = tmp_path / "stuff"  # apart from Buddy's own test folder
    stuff.mkdir()
    victim = stuff / ("Holiday" if is_folder else "notes.txt")
    if is_folder:
        victim.mkdir()
        (victim / "inside.txt").write_text("keep me")
    else:
        victim.write_text("keep me")

    def contents():
        return sorted((p.relative_to(stuff).as_posix(), p.is_dir() or p.read_text())
                      for p in stuff.rglob("*"))

    before = contents()
    c = controller()
    drag(c.pet, QDropEvent, [victim])
    wait(200)
    assert c.pet.current_animation() in ("karate_kick", "karate_chop")
    assert c.pet._stunt_prop == ("target_folder" if is_folder else "target_file")
    assert victim.name in c.bubble.text.text()
    assert contents() == before


def test_several_items_are_taken_on_together(controller, tmp_path):
    c = controller()
    drag(c.pet, QDropEvent, [tmp_path / "a", tmp_path / "b", tmp_path / "c"])
    assert "all 3 of you" in c.bubble.text.text()


def test_karate_lines_always_reassure():
    for line in phrases.KARATE_LINES:
        assert "{name}" in line and "(" in line


def test_long_names_are_shortened():
    assert item_name("C:/Users/me/report.docx") == "report.docx"
    assert item_name("C:\\Photos\\") == "Photos"
    assert len(item_name("C:/" + "x" * 90 + ".txt")) == MAX_NAME
