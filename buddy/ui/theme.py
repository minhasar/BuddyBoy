"""Shared look for the little pop-up windows."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

PAPER = QColor("#FFFDF8")
INK = "#24343A"
MUTED = "#6A7A82"
EDGE = QColor("#2C7565")
URGENT = QColor("#D7263D")
WARN = QColor("#E8930C")
GOOD = QColor("#3BAF8F")

STYLE = f"""
QLabel {{ color: {INK}; font-family: 'Segoe UI'; font-size: 13px; background: transparent; }}
QLabel#title {{ font-size: 15px; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; font-size: 12px; }}
QPushButton {{ color: {INK}; background: #E4F6F0; border: 1px solid #8FCDBB;
  border-radius: 9px; padding: 4px 10px; font-family: 'Segoe UI'; font-size: 12px; }}
QPushButton:hover {{ background: #CDEFE4; }}
QPushButton#close {{ background: transparent; border: none; color: {MUTED};
  font-size: 16px; padding: 0 2px; }}
QPushButton#close:hover {{ color: {INK}; }}
QPushButton::menu-indicator {{ width: 0px; }}
QMenu {{ background: #FFFDF8; color: {INK}; border: 1px solid #8FCDBB; padding: 4px; }}
QMenu::item {{ padding: 5px 18px; border-radius: 5px; }}
QMenu::item:selected {{ background: #CDEFE4; }}
"""


class Popup(QWidget):
    """Frameless, translucent, on-top window that never grabs focus on show."""

    def __init__(self, extra_flags: Qt.WindowType = Qt.WindowType(0)):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.NoDropShadowWindowHint | extra_flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet(STYLE)


def paint_card(painter: QPainter, rect: QRectF, edge: QColor = EDGE, tail_x: float | None = None,
               tail_up: bool = False, tail: float = 11.0) -> None:
    """Rounded card, optionally with a speech tail on its bottom (or top) edge."""
    painter.setRenderHint(QPainter.Antialiasing, True)
    path = QPainterPath()
    path.addRoundedRect(rect, 14, 14)
    if tail_x is not None:
        x = max(rect.left() + 22, min(tail_x, rect.right() - 22))
        y = rect.top() if tail_up else rect.bottom()
        direction = -1 if tail_up else 1
        arrow = QPainterPath()
        arrow.moveTo(x - 10, y - direction * 1.5)
        arrow.lineTo(x, y + direction * tail)
        arrow.lineTo(x + 10, y - direction * 1.5)
        arrow.closeSubpath()
        path = path.united(arrow)
    painter.setPen(QPen(edge, 2))
    painter.setBrush(PAPER)
    painter.drawPath(path)
