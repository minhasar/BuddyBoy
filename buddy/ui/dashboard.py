"""The mini dashboard that appears when you hover over Buddy."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter

from buddy.conditions import CRITICAL, Condition
from buddy.models import Snapshot, fmt_duration, fmt_size
from buddy.ui import theme

WIDTH = 272
ROW = 21
BAR_ROW = 28


@dataclass(frozen=True)
class Row:
    label: str
    value: str
    fraction: float | None = None  # bar fill, 0-1
    severity: int = 0


def build_rows(snap: Snapshot | None, conditions: list[Condition]) -> list[Row]:
    if snap is None:
        return [Row("Status", "taking a first look...")]
    level = {c.key: c.severity for c in conditions}
    # A memory problem is either one app's fault or the total's; highlight that row.
    one_app = any(c.key == "ram" and "app" in c.values for c in conditions)
    rows: list[Row] = []
    if snap.cpu is not None:
        rows.append(Row("CPU", f"{snap.cpu:.0f}%", snap.cpu / 100, level.get("cpu", 0)))
    if snap.ram is not None:
        rows.append(Row("Memory", f"{snap.ram:.0f}%  ({fmt_size(snap.ram_used)} of "
                                  f"{fmt_size(snap.ram_total)})",
                        snap.ram / 100, 0 if one_app else level.get("ram", 0)))
    if snap.top_app is not None:
        rows.append(Row("Biggest app", f"{snap.top_app.name}, {fmt_size(snap.top_app.size)}",
                        severity=level.get("ram", 0) if one_app else 0))
    for drive in snap.drives:
        rows.append(Row(f"Disk {drive.name}", f"{fmt_size(drive.free)} free "
                                              f"({drive.free_percent:.0f}%)",
                        1 - drive.free_percent / 100, level.get(f"disk:{drive.name}", 0)))
    battery = snap.battery
    if battery is None:
        rows.append(Row("Battery", "none detected"))
    else:
        state = "charging" if battery.charging else "plugged in" if battery.plugged else "on battery"
        rows.append(Row("Battery", f"{battery.percent:.0f}%, {state}",
                        battery.percent / 100, level.get("battery_low", 0)))
        if battery.health is None:
            rows.append(Row("Battery health", "not reported"))
        else:
            text = f"{battery.health.percent:.0f}%"
            if battery.health.cycles:
                text += f", {battery.health.cycles} cycles"
            rows.append(Row("Battery health", text, severity=level.get("battery_health", 0)))
    if snap.recycle is None:
        rows.append(Row("Recycle Bin", "unknown"))
    else:
        plural = "item" if snap.recycle.items == 1 else "items"
        rows.append(Row("Recycle Bin", f"{fmt_size(snap.recycle.size)}, "
                                       f"{snap.recycle.items} {plural}",
                        severity=level.get("recycle", 0)))
    if snap.temperature is None:
        rows.append(Row("Temperature", "not available"))
    else:
        source = " (board)" if snap.temperature.source == "thermal zone" else ""
        rows.append(Row("Temperature", f"{snap.temperature.celsius:.0f}°C{source}",
                        severity=level.get("temperature", 0)))
    if snap.uptime is not None:
        rows.append(Row("Up for", fmt_duration(snap.uptime), severity=level.get("uptime", 0)))
    if snap.online is not None:
        rows.append(Row("Network", "connected" if snap.online else "offline",
                        severity=level.get("network", 0)))
    # These rows appear only when there is something to say.
    for use in snap.media or ():
        rows.append(Row(use.device.capitalize(), f"in use by {use.app}", severity=1))
    if snap.frozen:
        more = f" +{len(snap.frozen) - 1}" if len(snap.frozen) > 1 else ""
        rows.append(Row("Not responding", snap.frozen[0] + more,
                        severity=level.get("frozen", 0)))
    broken = next((c for c in conditions if c.key == "device"), None)
    if broken:
        count = len(broken.values["ids"])
        rows.append(Row("Devices", f"{count} not working", severity=broken.severity))
    return rows


def _color(severity: int) -> QColor:
    return theme.URGENT if severity == CRITICAL else theme.WARN if severity else theme.GOOD


class Dashboard(theme.Popup):
    def __init__(self):
        super().__init__(Qt.WindowTransparentForInput)
        self.rows: list[Row] = []
        self.score = 100
        self.mood = "content"

    def set_data(self, rows: list[Row], score: int, mood: str) -> None:
        self.rows, self.score, self.mood = rows, score, mood
        height = 64 + sum(BAR_ROW if r.fraction is not None else ROW for r in rows)
        self.resize(WIDTH, height)
        self.update()

    def show_beside(self, pet: QRect, area: QRect) -> None:
        x = pet.left() - self.width() + 24
        if x < area.left():
            x = pet.right() - 24
        x = max(area.left(), min(x, area.right() - self.width()))
        y = max(area.top(), min(pet.bottom() - self.height(), area.bottom() - self.height()))
        self.move(QPoint(x, y))
        self.show()
        self.raise_()

    def paintEvent(self, _event):
        p = QPainter(self)
        theme.paint_card(p, QRectF(1, 1, self.width() - 2, self.height() - 2))
        font = QFont("Segoe UI")

        def text(rect, value, align=Qt.AlignLeft, size=12, bold=False, color=theme.INK):
            font.setPixelSize(size)
            font.setBold(bold)
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(rect, align | Qt.AlignVCenter, value)

        inner = self.width() - 28
        score_color = theme.GOOD if self.score >= 70 else theme.WARN if self.score >= 40 \
            else theme.URGENT
        text(QRectF(14, 9, inner, 22), f"Wellness {self.score}/100", size=15, bold=True)
        text(QRectF(14, 9, inner, 22), self.mood, Qt.AlignRight, color=theme.MUTED)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#E6ECEA"))
        p.drawRoundedRect(QRectF(14, 36, inner, 7), 3.5, 3.5)
        p.setBrush(score_color)
        p.drawRoundedRect(QRectF(14, 36, max(7, inner * self.score / 100), 7), 3.5, 3.5)

        y = 51
        for row in self.rows:
            color = _color(row.severity).darker(115).name() if row.severity else theme.INK
            text(QRectF(14, y, inner, 18), row.label, color=theme.MUTED)
            text(QRectF(14, y, inner, 18), row.value, Qt.AlignRight,
                 bold=bool(row.severity), color=color)
            if row.fraction is None:
                y += ROW
                continue
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#E6ECEA"))
            p.drawRoundedRect(QRectF(14, y + 19, inner, 4), 2, 2)
            p.setBrush(_color(row.severity))
            p.drawRoundedRect(QRectF(14, y + 19, max(4, inner * min(1.0, row.fraction)), 4), 2, 2)
            y += BAR_ROW
        p.end()
