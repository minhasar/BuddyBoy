"""The About Buddy dialog."""

import pytest

from buddy import __version__

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QLabel  # noqa: E402

from buddy import app as app_module  # noqa: E402
from buddy.ui.about import CONTACT_EMAIL, COPYRIGHT_HOLDER, AboutDialog  # noqa: E402
from test_ui import controller, emptied, qapp  # noqa: E402,F401  (shared fixtures)


def test_about_dialog_shows_version_copyright_and_contact(qapp):
    dialog = AboutDialog()
    text = "\n".join(label.text() for label in dialog.findChildren(QLabel))
    assert __version__ in text
    assert COPYRIGHT_HOLDER in text
    assert CONTACT_EMAIL in text
    dialog.close()


def test_about_dialog_has_a_working_ok_button(qapp):
    from PySide6.QtWidgets import QPushButton

    dialog = AboutDialog()
    ok = next(b for b in dialog.findChildren(QPushButton) if b.text() == "OK")
    ok.click()
    assert dialog.result() == AboutDialog.Accepted


def test_about_menu_item_opens_the_dialog(controller, monkeypatch):
    opened = []
    monkeypatch.setattr(app_module, "AboutDialog",
                        lambda *a: type("Fake", (), {"exec": lambda self: opened.append(1)})())
    c = controller()
    c.open_about()
    assert opened == [1]


def test_about_is_in_the_menu(controller):
    c = controller()
    c._fill_menu(c.tray_menu, tray=True)
    assert "About Buddy" in [a.text() for a in c.tray_menu.actions()]
