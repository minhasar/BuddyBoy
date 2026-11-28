"""The controller's side of checking for and applying updates.

`updater.check` / `updater.start_update` are always replaced here: no test
runs git for real, reaches GitHub, or actually restarts anything.
"""

import os
import time

import pytest

from buddy import updater

pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from buddy import app as app_module  # noqa: E402
from test_ui import answer_dialog, controller, emptied, qapp  # noqa: E402,F401


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(test, limit=5000):
    for _ in range(limit // 50):
        if test():
            return True
        wait(50)
    return False


def release(version="2.0.0"):
    return updater.Release(version, f"https://example/{version}.zip", f"{version}.zip", None)


def test_up_to_date(controller, monkeypatch):
    c = controller()
    monkeypatch.setattr(updater, "check", lambda: updater.UpdateCheck("1.0.0", "1.0.0", False, release("1.0.0")))
    c.check_for_updates()
    assert until(lambda: c._update_state == "idle" and "latest version" in c.bubble.text.text())


def test_update_available_then_cancelled(controller, monkeypatch):
    c = controller()
    monkeypatch.setattr(
        updater, "check",
        lambda: updater.UpdateCheck("1.0.0", "2.0.0", True, release("2.0.0")))
    started = []
    monkeypatch.setattr(updater, "start_update", lambda *a: started.append(1))
    c.check_for_updates()
    assert until(lambda: c._update_state == "available")
    assert "2.0.0" in c.bubble.text.text()

    answer_dialog(lambda box: QTest.keyClick(box, Qt.Key_Escape))
    c.apply_update()
    wait(300)
    assert started == [] and c._update_state == "available"


def test_update_available_then_applied(controller, monkeypatch):
    c = controller()
    monkeypatch.setattr(
        updater, "check",
        lambda: updater.UpdateCheck("1.0.0", "2.0.0", True, release("2.0.0")))
    started = []
    monkeypatch.setattr(updater, "start_update",
                        lambda release, work_dir, pid: started.append(pid))
    quit_calls = []
    monkeypatch.setattr(c.app, "quit", lambda: quit_calls.append(1))
    c.check_for_updates()
    assert until(lambda: c._update_state == "available")

    def press_update(box):
        next(b for b in box.buttons() if b.text() == "Update now").click()

    answer_dialog(press_update)
    c.apply_update()
    assert until(lambda: started)
    assert started == [os.getpid()]
    assert c._update_state == "applying"
    assert until(lambda: quit_calls)


def test_check_reports_a_problem(controller, monkeypatch):
    c = controller()
    monkeypatch.setattr(
        updater, "check", lambda: (_ for _ in ()).throw(updater.UpdateError("no internet")))
    c.check_for_updates()
    assert until(lambda: c._update_state == "idle" and "no internet" in c.bubble.text.text())


def test_cannot_check_twice_at_once(controller, monkeypatch):
    c = controller()
    calls = []

    def slow_check():
        calls.append(1)
        time.sleep(0.3)
        return updater.UpdateCheck("1.0.0", "1.0.0", False, release("1.0.0"))

    monkeypatch.setattr(updater, "check", slow_check)
    c.check_for_updates()
    c.check_for_updates()  # still checking: must be ignored
    wait(600)
    assert len(calls) == 1


def test_demo_never_checks_for_real(controller, monkeypatch):
    c = controller(demo=True)
    monkeypatch.setattr(updater, "check", lambda: pytest.fail("demo must not check"))
    c.check_for_updates()
    wait(100)
    assert "only checked for real" in c.bubble.text.text()


def test_menu_label_changes_with_state(controller):
    c = controller()
    c._fill_menu(c.tray_menu, tray=True)
    assert "Check for updates" in [a.text() for a in c.tray_menu.actions()]
    c._update_state = "available"
    c._fill_menu(c.tray_menu, tray=True)
    labels = [a.text() for a in c.tray_menu.actions()]
    assert any("Update available" in label for label in labels)
