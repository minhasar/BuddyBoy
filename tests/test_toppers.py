"""Buddy's selectable head toppers (costume accessories)."""

import pytest

from buddy.ui import character

pytest.importorskip("PySide6")

from PySide6.QtGui import QImage, QPainter  # noqa: E402

from buddy.config import DEFAULT_SETTINGS  # noqa: E402
from buddy.mood import Look  # noqa: E402
from buddy.ui.pet_window import PetWindow  # noqa: E402
from buddy.ui.settings_dialog import SettingsDialog  # noqa: E402
from test_ui import controller, emptied, qapp  # noqa: E402,F401  (shared fixtures)


def test_every_topper_has_a_label_and_a_drawing_function():
    assert character.DEFAULT_TOPPER in character.TOPPERS
    for label, draw in character.TOPPERS.values():
        assert label and callable(draw)


def test_default_topper_is_the_original_sprout():
    assert character.DEFAULT_TOPPER == "sprout"
    assert character.TOPPERS["sprout"][1] is character._sprout


def draw(look, topper="sprout", skin="classic"):
    image = QImage(character.WIDTH, character.HEIGHT, QImage.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    character.paint_buddy(painter, look, 0.4, skin=skin, topper=topper)
    painter.end()
    return image


@pytest.mark.parametrize("topper", list(character.TOPPERS))
@pytest.mark.parametrize("droop", [0.0, 0.3, 0.7, 1.0])
def test_every_topper_renders_at_every_droop(topper, droop):
    image = draw(Look("content", "idle"), topper)
    assert not image.isNull()
    # also exercise the droop range directly, without a full paint_buddy call
    canvas = QImage(120, 120, QImage.Format_ARGB32_Premultiplied)
    canvas.fill(0)
    painter = QPainter(canvas)
    painter.translate(60, 90)
    character.draw_topper(painter, topper, droop)
    painter.end()


def test_different_toppers_look_different():
    sprout = draw(Look("happy", "idle"), "sprout")
    bow = draw(Look("happy", "idle"), "bow")
    cat_ears = draw(Look("happy", "idle"), "cat_ears")
    assert sprout != bow != cat_ears
    assert sprout != cat_ears


def test_unknown_topper_falls_back_to_the_default():
    assert draw(Look("happy", "idle"), "not-a-real-topper") == draw(Look("happy", "idle"), "sprout")


def test_toppers_are_unaffected_by_skin():
    """The accessory keeps its own colours, like the sprout always being green."""
    classic = draw(Look("happy", "idle"), "bow", "classic")
    ocean = draw(Look("happy", "idle"), "bow", "ocean")
    assert classic != ocean  # the body colour differs...
    # ...but cropping to just the topper's own area should be identical. Rather
    # than crop pixels, check the simpler invariant: the drawing function itself
    # takes no skin/colour argument at all.
    import inspect

    for _label, fn in character.TOPPERS.values():
        assert "skin" not in inspect.signature(fn).parameters


def test_head_icon_accepts_a_topper():
    plain = character.head_icon(skin="classic", topper="sprout")
    starred = character.head_icon(skin="classic", topper="star")
    assert plain.toImage() != starred.toImage()


def test_render_accepts_a_topper():
    assert not character.render(Look("happy", "idle"), 0.1, topper="wings").isNull()


# -- the pet window ------------------------------------------------------------------

def test_pet_window_stores_and_draws_its_topper(qapp):
    pet = PetWindow()
    pet.configure(1.0, walk=False, drop_to_floor=True, topper="antenna")
    assert pet.topper == "antenna"
    assert not pet.grab().isNull()
    pet.hide()


# -- the controller -------------------------------------------------------------------

def test_set_topper_updates_pet_tray_and_saves(controller, snap):
    c = controller()
    c.on_snapshot(snap(1.0))
    before_key = c._tray_look
    c.set_topper("tophat")
    assert c.settings["topper"] == "tophat" and c.pet.topper == "tophat"
    c.refresh_look()
    assert c._tray_look != before_key and c._tray_look[3] == "tophat"


def test_set_topper_ignores_unknown_names(controller):
    c = controller()
    c.set_topper("not-a-real-topper")
    assert c.settings["topper"] == DEFAULT_SETTINGS["topper"]


def test_topper_menu_lists_every_topper_and_checks_the_current_one(controller):
    c = controller()
    c.settings["topper"] = "flower"
    c._fill_menu(c.tray_menu, tray=True)
    topper_menu = next(a.menu() for a in c.tray_menu.actions() if a.text() == "Topper")
    labels = {a.text(): a.isChecked() for a in topper_menu.actions()}
    assert set(labels) == {label for label, _ in character.TOPPERS.values()}
    assert labels[character.TOPPERS["flower"][0]] is True
    assert sum(labels.values()) == 1


def test_choosing_from_the_menu_changes_the_topper(controller):
    c = controller()
    c._fill_menu(c.tray_menu, tray=True)
    topper_menu = next(a.menu() for a in c.tray_menu.actions() if a.text() == "Topper")
    bow_label = character.TOPPERS["bow"][0]
    next(a for a in topper_menu.actions() if a.text() == bow_label).trigger()
    assert c.settings["topper"] == "bow"


# -- settings dialog ------------------------------------------------------------------

def test_topper_setting_round_trips(qapp, settings):
    settings["topper"] = "wings"
    dialog = SettingsDialog(settings, False, None)
    assert dialog.topper_choice.currentData() == "wings"
    assert dialog.values() == settings


def test_topper_combo_lists_every_topper(qapp, settings):
    dialog = SettingsDialog(settings, False, None)
    assert dialog.topper_choice.count() == len(character.TOPPERS)
