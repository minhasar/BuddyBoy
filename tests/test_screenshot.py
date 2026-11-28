"""Screenshots: only on request, never overwriting, Buddy out of the picture.

The real screen is never captured here; `grab_screen` is replaced.
"""

from datetime import datetime

import pytest

from buddy import screenshots

pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from buddy import app as app_module  # noqa: E402
from buddy.demo_data import scene_snapshot  # noqa: E402
from test_ui import controller, emptied, qapp  # noqa: E402,F401  (shared fixtures)

WHEN = datetime(2026, 11, 28, 10, 15, 3)


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(test, limit=6000):
    for _ in range(limit // 50):
        if test():
            return True
        wait(50)
    return False


def test_names_never_overwrite(tmp_path):
    first = screenshots.next_path(tmp_path, WHEN)
    assert first.name == "Screenshot 2026-11-28 101503.png"
    first.write_bytes(b"x")
    second = screenshots.next_path(tmp_path, WHEN)
    second.write_bytes(b"x")
    assert second.name.endswith("(2).png")
    assert screenshots.next_path(tmp_path, WHEN).name.endswith("(3).png")


def test_folder_defaults_to_pictures(tmp_path):
    assert screenshots.folder("", str(tmp_path)) == tmp_path / "Buddy Screenshots"
    assert screenshots.folder(str(tmp_path / "mine"), "ignored") == tmp_path / "mine"


@pytest.fixture
def camera(controller, tmp_path, snap):
    """A controller whose "screen" is a plain test image."""
    c = controller()
    c.settings["screenshot_folder"] = str(tmp_path / "shots")
    c.on_snapshot(snap(1.0))
    c.captures = []

    def grab():
        c.captures.append({"pet": c.pet.windowOpacity(), "bubble": c.bubble.isVisible()
                           and c.bubble.windowOpacity()})
        image = QImage(64, 48, QImage.Format_RGB32)
        image.fill(QColor("#336699"))
        return image

    c.grab_screen = grab
    return c


def saved_files(c):
    return sorted(c.screenshot_folder().glob("*.png"))


def test_nothing_is_captured_unless_asked(camera):
    wait(400)
    assert camera.captures == [] and saved_files(camera) == []


def test_pose_then_capture_without_buddy_then_save(camera):
    camera.say("this bubble must not be in the picture")
    camera.take_screenshot()
    wait(300)
    assert camera.pet.current_animation() == "photo_aim"
    assert camera.captures == []  # still counting down
    assert until(lambda: "Click!" in camera.bubble.text.text())
    assert camera.captures == [{"pet": 0.0, "bubble": False}]
    assert camera.pet.windowOpacity() == 1.0  # back again
    assert camera.pet.current_animation() == "photo_snap"
    files = saved_files(camera)
    assert len(files) == 1 and files[0].name in camera.bubble.text.text()
    assert QImage(str(files[0])).pixelColor(5, 5) == QColor("#336699")


def test_asking_twice_takes_one_picture(camera):
    camera.take_screenshot()
    camera.take_screenshot()
    assert until(lambda: not camera._shooting)
    wait(300)
    assert len(camera.captures) == 1 and len(saved_files(camera)) == 1


def test_bubble_buttons(camera, monkeypatch):
    opened = []
    monkeypatch.setattr(app_module.actions, "open_file",
                        lambda path: (opened.append(("open", path)), (True, ""))[1])
    monkeypatch.setattr(app_module.actions, "show_in_folder",
                        lambda path: (opened.append(("folder", path)), (True, ""))[1])
    camera.take_screenshot()
    assert until(lambda: "Click!" in camera.bubble.text.text())
    path = saved_files(camera)[0]

    def press(label):
        next(b for b in camera.bubble.findChildren(QPushButton)
             if b.text() == label and not b.isHidden()).click()

    assert opened == []
    press("Open")
    assert opened == [("open", path)]
    camera._on_shot_saved(True, str(path))
    press("Copy")
    assert QApplication.clipboard().image().pixelColor(1, 1) == QColor("#336699")
    path.unlink()
    camera._screenshot_action(app_module.actions.open_file, path)
    assert len(opened) == 1 and "isn't there" in camera.bubble.text.text()


def test_failure_is_reported_and_buddy_comes_back(camera):
    camera.grab_screen = lambda: QImage()
    camera.take_screenshot()
    assert until(lambda: "couldn't save" in camera.bubble.text.text())
    assert camera.pet.windowOpacity() == 1.0 and not camera._shooting


def test_hidden_buddy_can_still_take_one(camera):
    camera.pet.hide()
    camera.take_screenshot()
    assert until(lambda: len(saved_files(camera)) == 1 and not camera._shooting)
    assert not camera.pet.isVisible()


def test_demo_never_captures(controller):
    c = controller(demo=True)
    c.grab_screen = lambda: pytest.fail("demo must not look at the screen")
    c.on_snapshot(scene_snapshot(0, 1.0))
    c.take_screenshot()
    assert until(lambda: "Demo mode" in c.bubble.text.text())


def test_menus_offer_it(controller):
    c = controller()
    c._fill_menu(c.tray_menu, tray=True)
    assert "Take a screenshot" in [a.text() for a in c.tray_menu.actions()]
