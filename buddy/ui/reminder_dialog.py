"""The "Remind me to..." popup: add a task with a date and time, see what's upcoming."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QDateTimeEdit, QVBoxLayout,
                               QWidget)

from buddy.ui import character


class ReminderDialog(QDialog):
    """`reminders` is today's list; `on_add` and `on_remove` apply at once and
    each return the resulting list, so this dialog never holds its own copy
    of what Buddy actually remembers."""

    def __init__(self, reminders: list[dict], on_add, on_remove, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Remind me to...")
        self.setWindowIcon(QIcon(character.head_icon()))
        self._on_add = on_add
        self._on_remove = on_remove

        self.task = QLineEdit()
        self.task.setPlaceholderText("What should I remind you about?")
        self.task.returnPressed.connect(self._add)
        self.when = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600))
        self.when.setCalendarPopup(True)
        self.when.setMinimumDateTime(QDateTime.currentDateTime())
        self.when.setDisplayFormat("ddd d MMM, HH:mm")
        add_button = QPushButton("Add")
        add_button.setDefault(True)
        add_button.clicked.connect(self._add)

        form = QHBoxLayout()
        form.addWidget(self.task, 1)
        form.addWidget(self.when)
        form.addWidget(add_button)

        self.list = QListWidget()
        self.list.setAlternatingRowColors(True)

        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(close)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.addLayout(form)
        layout.addSpacing(6)
        layout.addWidget(QLabel("Upcoming:"))
        layout.addWidget(self.list)
        layout.addLayout(buttons)
        self.setMinimumWidth(440)
        self.setMinimumHeight(320)

        self._fill(reminders)

    def _fill(self, reminders: list[dict]) -> None:
        self.list.clear()
        if not reminders:
            item = QListWidgetItem("Nothing yet - add one above.")
            item.setFlags(Qt.NoItemFlags)
            self.list.addItem(item)
            return
        for reminder in reminders:
            item = QListWidgetItem()
            self.list.addItem(item)
            when = datetime.fromtimestamp(reminder["when"]).strftime("%a %d %b, %H:%M")
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(6, 2, 6, 2)
            label = QLabel(f"{reminder['text']}\n{when}")
            remove = QPushButton("Remove")
            remove.clicked.connect(lambda _=False, rid=reminder["id"]: self._remove(rid))
            row_layout.addWidget(label, 1)
            row_layout.addWidget(remove)
            item.setSizeHint(row.sizeHint())
            self.list.setItemWidget(item, row)

    def _add(self) -> None:
        text = self.task.text().strip()
        if not text:
            return
        when = self.when.dateTime().toSecsSinceEpoch()
        reminders = self._on_add(text, float(when))
        self.task.clear()
        self.when.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        self._fill(reminders)

    def _remove(self, reminder_id: str) -> None:
        self._fill(self._on_remove(reminder_id))
