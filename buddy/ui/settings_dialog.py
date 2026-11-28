"""Thresholds and behaviour."""

from __future__ import annotations

import copy

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QGridLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QSpinBox, QTabWidget, QTimeEdit, QVBoxLayout,
                               QWidget)

from buddy.config import DEFAULT_SETTINGS, THRESHOLD_NAMES, validate_thresholds
from buddy.ui import character

# key -> (suffix, minimum, maximum)
THRESHOLD_ROWS = {
    "cpu": (" %", 1, 100),
    "ram_app_gb": (" GB", 0.5, 1000),
    "ram": (" %", 1, 100),
    "disk_free": (" % free", 1, 99),
    "battery_level": (" %", 1, 99),
    "battery_health": (" %", 1, 99),
    "bin_size_gb": (" GB", 0.1, 1000),
    "bin_items": (" items", 1, 1_000_000),
    "temperature": (" °C", 30, 120),
    "uptime_days": (" days", 1, 365),
}

CHECKS = [
    ("sound", "Play sound cues"),
    ("auto_dnd", "Do Not Disturb while a game or full-screen app is in front"),
    ("walk", "Let Buddy wander around"),
    ("drop_to_floor", "Drop back to the bottom of the screen after dragging"),
    ("check_uptime", "Remind me to restart after long uptimes"),
    ("check_network", "Tell me when the network is disconnected"),
    ("include_removable_drives", "Watch USB and other removable drives too"),
    ("daily_summary", "Show a daily summary"),
]

SCALES = [0.75, 1.0, 1.25, 1.5]

WATCH = [
    ("watch_camera_mic", "Tell me when an app uses the camera or microphone", []),
    ("watch_new_drives", "Tell me when a drive is plugged in or removed", []),
    ("watch_frozen_apps", "Warn me when an app stops responding", [
        ("frozen_after_seconds", "Wait this long first", 0, 120, " s"),
    ]),
    ("watch_devices", "Warn me when a device is not working", []),
]

CHATTINESS = [
    ("quiet", "Quiet: speaks up only when it matters"),
    ("normal", "Normal: now and then"),
    ("chatty", "Chatty: narrates every chore"),
]

PERSONALITY = [
    ("chores", "Do little chores while checking on the PC", [
        ("chore_minutes", "About one chore every", 1, 30, " min"),
    ]),
    ("naps", "Nap when there is nothing to do", [
        ("nap_after_seconds", "Doze off after", 20, 900, " s"),
    ]),
    ("watch_pointer", "Watch the mouse pointer when it comes close", [
        ("watch_distance_cm", "Notice it within", 1, 15, " cm"),
    ]),
    ("hobbies", "Enjoy hobbies in quiet moments", []),
    ("painting", "Paint pictures and save them in Pictures", [
        ("paintings_per_day", "At most per day", 1, 20, ""),
    ]),
]

# checkbox key -> (label, [(number key, label, minimum, maximum, suffix)])
CARE = [
    ("name_culprit", "Say which app is using the CPU or memory", []),
    ("break_reminders", "Remind me to take breaks", [
        ("break_after_minutes", "Remind me after", 20, 240, " min"),
        ("break_length_minutes", "Being away this long counts as a break", 1, 30, " min"),
    ]),
    ("battery_care", "Tell me when the battery sits plugged in at full charge", [
        ("battery_care_hours", "Tell me after", 2, 336, " hours"),
    ]),
]


class SettingsDialog(QDialog):
    def __init__(self, settings: dict, autostart: bool, autostart_blocked: str | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Buddy settings")
        self.result_settings: dict | None = None
        self._original = copy.deepcopy(settings)
        self.spins: dict[tuple[str, str], QSpinBox | QDoubleSpinBox] = {}
        self.checks: dict[str, QCheckBox] = {}
        self.numbers: dict[str, QSpinBox] = {}

        tabs = QTabWidget()
        tabs.addTab(self._threshold_tab(), "Thresholds")
        tabs.addTab(self._behaviour_tab(autostart, autostart_blocked), "Behaviour")
        tabs.addTab(self._option_tab(CARE), "Care")
        tabs.addTab(self._personality_tab(), "Personality")
        tabs.addTab(self._watch_tab(), "Watch")

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel
                                   | QDialogButtonBox.RestoreDefaults)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(
            lambda: self._fill(DEFAULT_SETTINGS))

        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(buttons)
        self._fill(settings)

    def _spin(self, minimum, maximum, suffix, decimals=False):
        spin = QDoubleSpinBox() if decimals else QSpinBox()
        if decimals:
            spin.setDecimals(1)
            spin.setSingleStep(0.5)
        spin.setRange(minimum, maximum)
        spin.setSuffix(suffix)
        return spin

    def _threshold_tab(self) -> QWidget:
        page = QWidget()
        grid = QGridLayout(page)
        grid.addWidget(QLabel("<b>Warning</b>"), 0, 1)
        grid.addWidget(QLabel("<b>Critical</b>"), 0, 2)
        row = 1
        for key, (suffix, low, high) in THRESHOLD_ROWS.items():
            grid.addWidget(QLabel(THRESHOLD_NAMES[key]), row, 0)
            for column, level in ((1, "warn"), (2, "crit")):
                if level not in DEFAULT_SETTINGS["thresholds"][key]:
                    continue
                spin = self._spin(low, high, suffix, decimals=key.endswith("_gb"))
                self.spins[(key, level)] = spin
                grid.addWidget(spin, row, column)
            row += 1
            if key == "ram":
                box = self.checks["ram_total_alerts"] = QCheckBox(
                    "    ...also warn about total memory")
                for level in ("warn", "crit"):
                    self.spins[(key, level)].setEnabled(False)
                    box.toggled.connect(self.spins[(key, level)].setEnabled)
                grid.addWidget(box, row, 0, 1, 3)
                row += 1
            if key == "cpu":
                grid.addWidget(QLabel("    ...sustained for"), row, 0)
                for column, level in ((1, "warn_seconds"), (2, "crit_seconds")):
                    spin = self._spin(0, 3600, " s")
                    self.spins[(key, level)] = spin
                    grid.addWidget(spin, row, column)
                row += 1
        note = QLabel("Drive space, battery level and battery health warn when the value "
                      "drops below the limit; everything else when it rises above it.")
        note.setWordWrap(True)
        grid.addWidget(note, row, 0, 1, 3)
        grid.setRowStretch(row + 1, 1)
        return page

    def _behaviour_tab(self, autostart: bool, blocked: str | None) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        for key, label in CHECKS:
            self.checks[key] = QCheckBox(label)
            layout.addWidget(self.checks[key])
        self.autostart = QCheckBox("Start Buddy when Windows starts")
        self.autostart.setChecked(autostart)
        layout.addWidget(self.autostart)
        if blocked:
            self.autostart.setEnabled(False)
            note = QLabel(blocked)
            note.setWordWrap(True)
            note.setEnabled(False)
            layout.addWidget(note)

        form = QFormLayout()
        self.summary_time = QTimeEdit()
        self.summary_time.setDisplayFormat("HH:mm")
        form.addRow("Daily summary at", self.summary_time)
        self.size_choice = QComboBox()  # "size" would hide QWidget.size()
        for scale in SCALES:
            self.size_choice.addItem(f"{int(scale * 100)} %", scale)
        form.addRow("Buddy's size", self.size_choice)
        self.skin_choice = QComboBox()
        for key, (label, _colors) in character.SKINS.items():
            self.skin_choice.addItem(label, key)
        form.addRow("Buddy's skin", self.skin_choice)
        self.topper_choice = QComboBox()
        for key, (label, _draw) in character.TOPPERS.items():
            self.topper_choice.addItem(label, key)
        form.addRow("Buddy's topper", self.topper_choice)
        self.seasonal_skin = self.checks["seasonal_skin"] = QCheckBox(
            "Change skin automatically with the seasons")
        self.seasonal_skin.toggled.connect(lambda on: self.skin_choice.setEnabled(not on))
        form.addRow(self.seasonal_skin)
        self.poll = self._spin(5, 10, " s")
        form.addRow("Check CPU, RAM and battery every", self.poll)
        self.slow = self._spin(1, 30, " min")
        form.addRow("Check drives and Recycle Bin every", self.slow)
        self.cooldown = self._spin(5, 240, " min")
        form.addRow("Repeat an ignored warning after", self.cooldown)
        layout.addLayout(form)
        layout.addStretch(1)
        return page

    def _personality_tab(self) -> QWidget:
        page = self._option_tab(PERSONALITY)
        layout = page.layout()
        self.chattiness = QComboBox()
        for value, label in CHATTINESS:
            self.chattiness.addItem(label, value)
        form = QFormLayout()
        form.addRow("How talkative", self.chattiness)
        self.city = QLineEdit()
        self.city.setPlaceholderText("leave empty for no weather")
        form.addRow("Weather city", self.city)
        layout.insertLayout(layout.count() - 1, form)
        note = QLabel("With a city entered, Buddy sends its name to Open-Meteo and "
                      "Google News to fetch the weather and headlines.")
        note.setWordWrap(True)
        note.setEnabled(False)
        layout.insertWidget(layout.count() - 1, note)
        return page

    def _watch_tab(self) -> QWidget:
        page = self._option_tab(WATCH)
        layout = page.layout()
        self._forget_ignored = False
        count = len(self._original["ignored_media_apps"]) + len(self._original["ignored_devices"])
        self.forget = QPushButton(f"Stop ignoring ({count} ignored)")
        self.forget.setEnabled(count > 0)
        self.forget.clicked.connect(self._forget)
        layout.insertWidget(layout.count() - 1, self.forget, 0, Qt.AlignLeft)
        return page

    def _forget(self) -> None:
        self._forget_ignored = True
        self.forget.setText("Nothing will be ignored after you save")
        self.forget.setEnabled(False)

    def _option_tab(self, options) -> QWidget:
        """Checkboxes, each with the numbers that only matter while it is ticked."""
        page = QWidget()
        layout = QVBoxLayout(page)
        for key, label, numbers in options:
            box = self.checks[key] = QCheckBox(label)
            layout.addWidget(box)
            form = QFormLayout()
            form.setContentsMargins(24, 0, 0, 10)
            for number, text, low, high, suffix in numbers:
                spin = self.numbers[number] = self._spin(low, high, suffix)
                spin.setEnabled(False)  # follows its checkbox, which starts unticked
                box.toggled.connect(spin.setEnabled)
                form.addRow(text, spin)
            layout.addLayout(form)
        layout.addStretch(1)
        return page

    def _fill(self, settings: dict) -> None:
        for key, spin in self.numbers.items():
            spin.setValue(int(settings[key]))
        index = self.chattiness.findData(settings["chattiness"])
        self.chattiness.setCurrentIndex(index if index >= 0 else 1)
        for (key, level), spin in self.spins.items():
            spin.setValue(settings["thresholds"][key][level])
        for key, box in self.checks.items():
            box.setChecked(settings[key])
        self.skin_choice.setEnabled(not settings["seasonal_skin"])
        hour, _, minute = str(settings["daily_summary_time"]).partition(":")
        time = QTime(int(hour or 18), int(minute or 0))
        self.summary_time.setTime(time if time.isValid() else QTime(18, 0))
        index = min(range(len(SCALES)), key=lambda i: abs(SCALES[i] - settings["scale"]))
        self.size_choice.setCurrentIndex(index)
        skin_index = self.skin_choice.findData(settings["skin"])
        self.skin_choice.setCurrentIndex(skin_index if skin_index >= 0 else 0)
        topper_index = self.topper_choice.findData(settings["topper"])
        self.topper_choice.setCurrentIndex(topper_index if topper_index >= 0 else 0)
        self.poll.setValue(int(settings["poll_seconds"]))
        self.slow.setValue(max(1, int(settings["slow_poll_seconds"] // 60)))
        self.cooldown.setValue(int(settings["alert_cooldown_minutes"]))
        # "Restore defaults" should not wipe what you typed in.
        if settings is not DEFAULT_SETTINGS:
            self.city.setText(settings["weather_city"])

    def values(self) -> dict:
        settings = copy.deepcopy(self._original)
        for (key, level), spin in self.spins.items():
            settings["thresholds"][key][level] = spin.value()
        for key, box in self.checks.items():
            settings[key] = box.isChecked()
        for key, spin in self.numbers.items():
            settings[key] = spin.value()
        settings["chattiness"] = self.chattiness.currentData()
        settings["weather_city"] = self.city.text().strip()
        if self._forget_ignored:
            settings["ignored_media_apps"] = []
            settings["ignored_devices"] = []
        settings["daily_summary_time"] = self.summary_time.time().toString("HH:mm")
        settings["scale"] = self.size_choice.currentData()
        settings["skin"] = self.skin_choice.currentData()
        settings["topper"] = self.topper_choice.currentData()
        settings["poll_seconds"] = self.poll.value()
        settings["slow_poll_seconds"] = self.slow.value() * 60
        settings["alert_cooldown_minutes"] = self.cooldown.value()
        return settings

    def _save(self) -> None:
        settings = self.values()
        problems = validate_thresholds(settings["thresholds"])
        if problems:
            QMessageBox.warning(self, "Check the thresholds", "\n".join(problems))
            return
        self.result_settings = settings
        self.accept()
