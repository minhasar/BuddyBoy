"""Buddy's selectable colour skins."""

import re

import pytest

from buddy.ui import character

pytest.importorskip("PySide6")

from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402

from buddy.config import DEFAULT_SETTINGS  # noqa: E402
from buddy.mood import Look  # noqa: E402
from buddy.ui.pet_window import PetWindow  # noqa: E402
from buddy.ui.settings_dialog import SettingsDialog  # noqa: E402
from test_ui import controller, emptied, qapp  # noqa: E402,F401  (shared fixtures)

HEX = re.compile(r"#[0-9A-Fa-f]{6}")


def test_every_skin_has_a_label_and_three_colours():
    assert character.DEFAULT_SKIN in character.SKINS
    for label, colors in character.SKINS.values():
        assert label and len(colors) == 3
        assert all(HEX.fullmatch(c) for c in colors)


def test_classic_skin_matches_the_original_look():
    assert character.skin_colors("classic") == character.TINTS["normal"]


def test_unknown_skin_falls_back_to_classic():
    assert character.skin_colors("no-such-skin") == character.skin_colors(character.DEFAULT_SKIN)


def draw(look, skin="classic"):
    image = QImage(character.WIDTH, character.HEIGHT, QImage.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    character.paint_buddy(painter, look, 0.4, skin=skin)
    painter.end()
    return image


def test_skins_change_a_healthy_buddys_colour():
    plain = draw(Look("happy", "idle"), "classic")
    ocean = draw(Look("happy", "idle"), "ocean")
    assert plain != ocean


@pytest.mark.parametrize("skin", list(character.SKINS))
def test_every_skin_renders_without_crashing(skin):
    image = draw(Look("content", "idle"), skin)
    assert not image.isNull()


def test_health_tint_overrides_every_skin():
    """A problem must look the same (recognisably "off-colour") no matter the skin."""
    hot = Look("stressed", "sweating", "fan", "hot")
    classic_hot = draw(hot, "classic")
    for skin in character.SKINS:
        assert draw(hot, skin) == classic_hot


def test_head_icon_follows_the_same_rule():
    # QPixmap has no pixel-content equality of its own; compare via QImage instead.
    assert character.head_icon(skin="ocean").toImage() \
        != character.head_icon(skin="classic").toImage()
    assert character.head_icon(tint="hot", skin="ocean").toImage() \
        == character.head_icon(tint="hot", skin="charcoal").toImage()


def test_render_accepts_a_skin():
    assert not character.render(Look("happy", "idle"), 0.1, skin="gold").isNull()


# -- the pet window ------------------------------------------------------------------

def test_pet_window_stores_and_draws_its_skin(qapp):
    pet = PetWindow()
    pet.configure(1.0, walk=False, drop_to_floor=True, skin="berry")
    assert pet.skin == "berry"
    pixmap = pet.grab()
    assert not pixmap.isNull()
    pet.hide()


# -- the controller -------------------------------------------------------------------

def test_set_skin_updates_pet_tray_and_saves(controller, snap):
    c = controller()
    c.on_snapshot(snap(1.0))
    before_key = c._tray_look
    c.set_skin("sunset")
    assert c.settings["skin"] == "sunset" and c.pet.skin == "sunset"
    assert c.state is c.store.state  # sanity: nothing about state got swapped
    c.refresh_look()
    assert c._tray_look != before_key and c._tray_look[2] == "sunset"


def test_set_skin_ignores_unknown_names(controller):
    c = controller()
    c.set_skin("not-a-real-skin")
    assert c.settings["skin"] == DEFAULT_SETTINGS["skin"]


def test_skin_menu_lists_every_skin_and_checks_the_current_one(controller):
    c = controller()
    c.settings["skin"] = "gold"
    c._fill_menu(c.tray_menu, tray=True)
    skin_menu = next(a.menu() for a in c.tray_menu.actions() if a.text() == "Skin")
    labels = {a.text(): a.isChecked() for a in skin_menu.actions()}
    assert set(labels) == {label for label, _ in character.SKINS.values()}
    assert labels[character.SKINS["gold"][0]] is True
    assert sum(labels.values()) == 1


def test_choosing_from_the_menu_changes_the_skin(controller):
    c = controller()
    c._fill_menu(c.tray_menu, tray=True)
    skin_menu = next(a.menu() for a in c.tray_menu.actions() if a.text() == "Skin")
    ocean_label = character.SKINS["ocean"][0]
    next(a for a in skin_menu.actions() if a.text() == ocean_label).trigger()
    assert c.settings["skin"] == "ocean"


# -- settings dialog ------------------------------------------------------------------

def test_skin_setting_round_trips(qapp, settings):
    settings["skin"] = "charcoal"
    dialog = SettingsDialog(settings, False, None)
    assert dialog.skin_choice.currentData() == "charcoal"
    assert dialog.values() == settings


def test_skin_combo_lists_every_skin(qapp, settings):
    dialog = SettingsDialog(settings, False, None)
    assert dialog.skin_choice.count() == len(character.SKINS)
