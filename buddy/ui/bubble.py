"""Speech bubble with quick-action and snooze buttons."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout

from buddy.ui import theme

TEXT_WIDTH = 224
TAIL = 12


class Bubble(theme.Popup):
    body_clicked = Signal(QPoint)

    def __init__(self):
        super().__init__()
        self._anchor = QPoint()
        self._area: QRect | None = None
        self._tail_x = 0.0
        self._tail_up = False
        self._urgent = False
        self.has_actions = False  # holds buttons the user may still want

        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setFixedWidth(TEXT_WIDTH)
        self.text.setAttribute(Qt.WA_TransparentForMouseEvents)
        close = QPushButton("×")
        close.setObjectName("close")
        close.setCursor(Qt.PointingHandCursor)
        close.setToolTip("Dismiss")
        close.clicked.connect(self.hide)

        top = QHBoxLayout()
        top.addWidget(self.text, 1)
        top.addWidget(close, 0, Qt.AlignTop)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(6)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(15, 11, 11, 12 + TAIL)
        self.layout_.setSpacing(8)
        self.layout_.addLayout(top)
        self.layout_.addLayout(self.buttons)
        self.setCursor(Qt.PointingHandCursor)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._expire)

    def show_message(
        self,
        text: str,
        actions: list[tuple[str, Callable[[], None]]] = (),
        snooze: Callable[[str], None] | None = None,
        urgent: bool = False,
        seconds: float = 12,
    ) -> None:
        """`snooze` is called with "hour" or "today"."""
        self._urgent = urgent
        self.has_actions = bool(actions) or snooze is not None
        self.text.setText(text)
        self.text.setStyleSheet("font-weight: 600;" if urgent else "")
        self._clear_buttons()
        for label, callback in actions:
            button = QPushButton(label)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, c=callback: (self.hide(), c()))
            self.buttons.addWidget(button)
        if snooze is not None:
            button = QPushButton("Snooze…")
            button.setCursor(Qt.PointingHandCursor)
            menu = QMenu(button)
            for label, key in (("For 1 hour", "hour"), ("For the rest of today", "today")):
                menu.addAction(label, lambda k=key: (self.hide(), snooze(k)))
            button.setMenu(menu)
            self.buttons.addWidget(button)
        self.buttons.addStretch(1)
        self.text.setMinimumHeight(0)  # otherwise a long message's height sticks
        self.text.setMinimumHeight(self.text.heightForWidth(TEXT_WIDTH))
        self.layout_.invalidate()
        self.layout_.activate()
        self.resize(self.layout_.totalSizeHint())
        self._position()
        self.show()
        self.raise_()
        self.update()
        self._timer.start(int(seconds * 1000))

    def follow(self, anchor: QPoint, area: QRect) -> None:
        self._anchor = anchor
        self._area = area
        if self.isVisible():
            self._position()

    def _clear_buttons(self) -> None:
        while self.buttons.count():
            item = self.buttons.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def _position(self) -> None:
        area = self._area or self.screen().availableGeometry()
        width, height = self.width(), self.height()
        x = max(area.left() + 4, min(self._anchor.x() - width // 2, area.right() - width - 4))
        y = self._anchor.y() - height
        tail_up = y < area.top()
        if tail_up:  # no room overhead: hang below Buddy instead
            y = self._anchor.y() + 140
        if tail_up != self._tail_up:
            self._tail_up = tail_up
            top, bottom = (11 + TAIL, 12) if tail_up else (11, 12 + TAIL)
            self.layout_.setContentsMargins(15, top, 11, bottom)
        self._tail_x = self._anchor.x() - x
        self.move(x, y)
        self.update()

    def _expire(self) -> None:
        menu_open = any(m.isVisible() for m in self.findChildren(QMenu))
        if self.underMouse() or menu_open:
            self._timer.start(3000)  # still being read
        else:
            self.hide()

    def paintEvent(self, _event):
        painter = QPainter(self)
        top = TAIL if self._tail_up else 1
        rect = QRectF(1, top, self.width() - 2, self.height() - TAIL - 2)
        theme.paint_card(painter, rect, theme.URGENT if self._urgent else theme.EDGE,
                         self._tail_x, self._tail_up, TAIL - 1)
        painter.end()

    def mouseReleaseEvent(self, event):
        if event.button() in (Qt.LeftButton, Qt.RightButton):
            self.body_clicked.emit(event.globalPosition().toPoint())
