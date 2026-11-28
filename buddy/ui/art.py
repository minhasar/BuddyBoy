"""Buddy's paintings: random pictures drawn on this computer, no two alike."""

from __future__ import annotations

import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                           QRadialGradient)

WIDTH, HEIGHT = 800, 600

TITLE_WORDS = {
    "hills": (("Quiet", "Golden", "Morning", "Sleepy", "Sunny"), ("Hills", "Valley", "Meadows")),
    "night": (("Starry", "Silver", "Midnight", "Dreaming"), ("Lake", "Sky", "Harbour")),
    "bubbles": (("Happy", "Floating", "Dancing", "Curious"), ("Circles", "Bubbles", "Orbits")),
    "flowers": (("Wild", "Cheerful", "Spring", "Sprouting"), ("Garden", "Blooms", "Field")),
}


def _hsv(rng: random.Random, hue: float, sat: int, val: int, alpha: int = 255) -> QColor:
    return QColor.fromHsv(int(hue + rng.uniform(-8, 8)) % 360, sat, val, alpha)


def _sky(p: QPainter, top: QColor, bottom: QColor, height: float = HEIGHT) -> None:
    gradient = QLinearGradient(0, 0, 0, height)
    gradient.setColorAt(0, top)
    gradient.setColorAt(1, bottom)
    p.fillRect(QRectF(0, 0, WIDTH, height), gradient)


def _ridge(rng: random.Random, base: float, wobble: float) -> QPainterPath:
    path = QPainterPath(QPointF(0, HEIGHT))
    path.lineTo(0, base + rng.uniform(-wobble, wobble))
    x = 0.0
    while x < WIDTH:
        step = rng.uniform(130, 260)
        path.quadTo(x + step / 2, base + rng.uniform(-wobble * 2, wobble),
                    x + step, base + rng.uniform(-wobble, wobble))
        x += step
    path.lineTo(x, HEIGHT)
    path.closeSubpath()
    return path


def _disc(p: QPainter, x: float, y: float, r: float, color: QColor) -> None:
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawEllipse(QPointF(x, y), r, r)


def _hills(p: QPainter, rng: random.Random) -> None:
    sky_hue = rng.choice((200, 215, 25, 280))
    _sky(p, _hsv(rng, sky_hue, 150, 235), _hsv(rng, sky_hue - 170, 90, 255))
    sx, sy = rng.uniform(120, 680), rng.uniform(80, 220)
    glow = QRadialGradient(QPointF(sx, sy), 150)
    glow.setColorAt(0, QColor(255, 236, 150, 220))
    glow.setColorAt(1, QColor(255, 236, 150, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(glow)
    p.drawEllipse(QPointF(sx, sy), 150, 150)
    _disc(p, sx, sy, rng.uniform(34, 58), QColor("#FFE066"))
    for _ in range(rng.randint(2, 5)):
        cx, cy = rng.uniform(40, 760), rng.uniform(40, 200)
        for dx, dy, r in ((0, 0, 28), (30, 8, 22), (-30, 10, 20), (4, 14, 26)):
            _disc(p, cx + dx, cy + dy, r, QColor(255, 255, 255, 210))
    hue = rng.choice((95, 120, 140, 75))
    for index, base in enumerate((330, 400, 480)):
        p.setPen(Qt.NoPen)
        p.setBrush(_hsv(rng, hue, 110 + index * 40, 215 - index * 45))
        p.drawPath(_ridge(rng, base, 45))
    for _ in range(rng.randint(4, 11)):
        x, y = rng.uniform(30, 770), rng.uniform(470, 570)
        p.fillRect(QRectF(x - 4, y - 22, 8, 26), QColor("#6B4A2B"))
        _disc(p, x, y - 40, rng.uniform(18, 30), _hsv(rng, hue + 20, 190, 120))


def _night(p: QPainter, rng: random.Random) -> None:
    _sky(p, QColor("#0B1030"), _hsv(rng, 250, 150, 110))
    for _ in range(rng.randint(130, 220)):
        _disc(p, rng.uniform(0, WIDTH), rng.uniform(0, 400), rng.choice((1, 1, 1.5, 2.2)),
              QColor(255, 255, 230, rng.randint(110, 255)))
    mx, my = rng.uniform(130, 670), rng.uniform(80, 200)
    _disc(p, mx, my, 52, QColor("#FFF4C2"))
    _disc(p, mx + rng.choice((-22, 22)), my - 12, 46, QColor("#1A1E48"))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#141A33"))
    p.drawPath(_ridge(rng, 400, 55))
    water = QLinearGradient(0, 440, 0, HEIGHT)
    water.setColorAt(0, QColor("#1D2A55"))
    water.setColorAt(1, QColor("#0A1126"))
    p.fillRect(QRectF(0, 445, WIDTH, HEIGHT - 445), water)
    for _ in range(70):
        y = rng.uniform(455, 590)
        x = mx + rng.gauss(0, 18 + (y - 445) * 0.35)
        p.setPen(QPen(QColor(255, 244, 194, rng.randint(50, 170)), rng.uniform(1.5, 3.5)))
        p.drawLine(QPointF(x - rng.uniform(5, 28), y), QPointF(x + rng.uniform(5, 28), y))


def _bubbles(p: QPainter, rng: random.Random) -> None:
    base = rng.uniform(0, 360)
    _sky(p, _hsv(rng, base, 40, 250), _hsv(rng, base + 60, 70, 240))
    for _ in range(rng.randint(28, 55)):
        x, y = rng.uniform(0, WIDTH), rng.uniform(0, HEIGHT)
        r = rng.uniform(14, 105) * rng.random() ** 0.5
        hue = base + rng.choice((0, 120, 180, 240))
        _disc(p, x, y, r, _hsv(rng, hue, rng.randint(110, 220), 235, rng.randint(90, 190)))
        if rng.random() < 0.4:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(_hsv(rng, hue + 30, 200, 160, 190), rng.uniform(2, 7)))
            p.drawEllipse(QPointF(x, y), r * 1.25, r * 1.25)
    for _ in range(rng.randint(4, 9)):
        path = QPainterPath(QPointF(rng.uniform(0, WIDTH), rng.uniform(0, HEIGHT)))
        path.cubicTo(*(rng.uniform(0, limit) for limit in (WIDTH, HEIGHT) * 3))
        p.strokePath(path, QPen(_hsv(rng, base + 180, 220, 110, 170), rng.uniform(2, 6),
                                Qt.SolidLine, Qt.RoundCap))


def _flowers(p: QPainter, rng: random.Random) -> None:
    _sky(p, QColor("#BDE6FF"), QColor("#FFF6DA"))
    p.setPen(Qt.NoPen)
    p.setBrush(_hsv(rng, 105, 150, 180))
    p.drawPath(_ridge(rng, 340, 30))
    for y in sorted(rng.uniform(300, 560) for _ in range(rng.randint(26, 48))):
        x = rng.uniform(20, 780)
        size = 8 + (y - 300) * 0.09
        stem = QPainterPath(QPointF(x, y + size * 3.4))
        stem.quadTo(x + rng.uniform(-16, 16), y + size * 1.6, x, y)
        p.strokePath(stem, QPen(QColor("#3E8B45"), max(2.0, size * 0.22)))
        petals = _hsv(rng, rng.choice((0, 30, 50, 285, 330)), 190, 250)
        count = rng.randint(5, 8)
        for i in range(count):
            a = 2 * math.pi * i / count
            _disc(p, x + math.cos(a) * size, y + math.sin(a) * size, size * 0.72, petals)
        _disc(p, x, y, size * 0.62, QColor("#FFD23F"))


STYLES = {"hills": _hills, "night": _night, "bubbles": _bubbles, "flowers": _flowers}


def create(seed: int | None = None) -> tuple[QImage, str]:
    """A new painting and its title."""
    rng = random.Random(seed)
    style = rng.choice(sorted(STYLES))
    image = QImage(WIDTH, HEIGHT, QImage.Format_RGB32)
    image.fill(QColor("#FFFFFF"))
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing, True)
    STYLES[style](p, rng)
    p.setPen(QPen(QColor("#FFFDF4"), 18))
    p.setBrush(Qt.NoBrush)
    p.drawRect(QRectF(0, 0, WIDTH, HEIGHT))
    font = QFont("Segoe UI")
    font.setPixelSize(22)
    font.setItalic(True)
    p.setFont(font)
    box = QRectF(WIDTH - 150, HEIGHT - 50, 126, 30)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 253, 244, 210))
    p.drawRoundedRect(box, 8, 8)
    p.setPen(QColor("#24343A"))
    p.drawText(box, Qt.AlignCenter, "by Buddy")
    p.end()
    adjectives, nouns = TITLE_WORDS[style]
    return image, f"{rng.choice(adjectives)} {rng.choice(nouns)}"
