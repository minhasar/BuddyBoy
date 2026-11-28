"""The "About Buddy" dialog."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from buddy import __version__
from buddy.ui import character

COPYRIGHT_HOLDER = "Maximozzilla"
CONTACT_EMAIL = "maximozzilla@gmail.com"


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About Buddy")
        self.setWindowIcon(QIcon(character.head_icon()))

        picture = QLabel()
        picture.setPixmap(character.head_icon(size=72))
        picture.setAlignment(Qt.AlignCenter)

        title = QLabel("Buddy")
        title.setObjectName("title")
        title.setStyleSheet("font-size: 20px; font-weight: 600;")
        title.setAlignment(Qt.AlignCenter)

        version = QLabel(f"Version {__version__}")
        version.setAlignment(Qt.AlignCenter)
        version.setStyleSheet("color: #6A7A82;")

        blurb = QLabel(
            "A small desktop pet for Windows that watches over your PC's health, "
            "reacts to it, and keeps you company while it does.")
        blurb.setAlignment(Qt.AlignCenter)
        blurb.setWordWrap(True)

        copyright_line = QLabel(f"Copyright (c) {COPYRIGHT_HOLDER}")
        copyright_line.setAlignment(Qt.AlignCenter)

        contact = QLabel(
            f'For suggestions, contact <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>')
        contact.setAlignment(Qt.AlignCenter)
        contact.setOpenExternalLinks(True)
        contact.setTextFormat(Qt.RichText)

        ok = QPushButton("OK")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(ok)
        buttons.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(28, 22, 28, 20)
        layout.addWidget(picture)
        layout.addWidget(title)
        layout.addWidget(version)
        layout.addSpacing(6)
        layout.addWidget(blurb)
        layout.addSpacing(6)
        layout.addWidget(copyright_line)
        layout.addWidget(contact)
        layout.addSpacing(4)
        layout.addLayout(buttons)
        self.setFixedWidth(340)
