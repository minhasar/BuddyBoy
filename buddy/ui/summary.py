"""The once-a-day report card."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from buddy.ui import character, theme

MAX_LINES = 8


class SummaryPopup(theme.Popup):
    def __init__(self):
        super().__init__()
        self.picture = QLabel()
        self.title = QLabel()
        self.title.setObjectName("title")
        self.body = QLabel()
        self.body.setObjectName("muted")
        self.body.setWordWrap(True)
        self.body.setFixedWidth(270)
        ok = QPushButton("OK")
        ok.setCursor(Qt.PointingHandCursor)
        ok.clicked.connect(self.hide)

        header = QHBoxLayout()
        header.addWidget(self.picture)
        header.addWidget(self.title, 1)
        footer = QHBoxLayout()
        footer.addStretch(1)
        footer.addWidget(ok)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(16, 14, 16, 14)
        self.layout_.addLayout(header)
        self.layout_.addWidget(self.body)
        self.layout_.addLayout(footer)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_summary(self, title: str, lines: list[str], healthy: bool) -> None:
        self.picture.setPixmap(character.head_icon("proud" if healthy else "worried", size=44))
        self.title.setText(title)
        shown = lines[:MAX_LINES]
        if len(lines) > MAX_LINES:
            shown.append(f"...and {len(lines) - MAX_LINES} more")
        self.body.setText("\n".join(shown))
        self.body.setMinimumHeight(0)
        self.body.setMinimumHeight(self.body.heightForWidth(270))
        self.layout_.activate()
        self.resize(self.layout_.totalSizeHint())
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - self.width() - 14, area.bottom() - self.height() - 14)
        self.show()
        self.raise_()
        self._timer.start(45_000)

    def paintEvent(self, _event):
        painter = QPainter(self)
        theme.paint_card(painter, QRectF(1, 1, self.width() - 2, self.height() - 2))
        painter.end()
