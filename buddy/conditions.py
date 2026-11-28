"""Turn raw snapshots into problems ("conditions") using the thresholds.

Pure logic: no Qt, no Windows calls.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from buddy.models import GB, Snapshot, device_reason, fmt_size

WARNING = 1
CRITICAL = 2

# Which problem Buddy cares about most when several share a severity.
PRIORITY = [
    "temperature", "battery_low", "disk", "ram", "cpu", "frozen",
    "battery_health", "device", "recycle", "uptime", "network",
]

# How far a value must retreat past a threshold before the problem counts as
# over. Stops Buddy flip-flopping when a reading hovers on the line.
CPU_MARGIN = 5.0
RAM_MARGIN = 2.0
APP_MARGIN = 0.25 * GB
DISK_MARGIN = 0.5
TEMP_MARGIN = 3.0


@dataclass(frozen=True)
class Condition:
    key: str  # unique, e.g. "disk:C:"
    kind: str  # e.g. "disk"
    severity: int
    label: str  # short human description, used in summaries
    values: dict = field(default_factory=dict, compare=False)


def sort_conditions(conditions) -> list[Condition]:
    """Worst first."""
    return sorted(conditions, key=lambda c: (-c.severity, PRIORITY.index(c.kind), c.key))


def _level_above(value, warn, crit, previous, margin) -> int:
    if value > crit or (previous == CRITICAL and value > crit - margin):
        return CRITICAL
    if value > warn or (previous >= WARNING and value > warn - margin):
        return WARNING
    return 0


def _level_below(value, warn, crit, previous, margin) -> int:
    if value < crit or (previous == CRITICAL and value < crit + margin):
        return CRITICAL
    if value < warn or (previous >= WARNING and value < warn + margin):
        return WARNING
    return 0


class Evaluator:
    """Stateful: remembers sustained CPU load and what is currently active."""

    def __init__(self):
        self.active: dict[str, Condition] = {}
        self.vanished: set[str] = set()  # gone because its source disappeared
        self._cpu_since: dict[int, float | None] = {WARNING: None, CRITICAL: None}
        self._last_time: float | None = None
        self._frozen_since: dict[str, float] = {}

    def reset(self) -> None:
        self.__init__()

    def evaluate(self, snap: Snapshot, settings: dict) -> list[Condition]:
        thresholds = settings["thresholds"]
        found: dict[str, Condition] = {}
        self.vanished = set()
        previous = self.active

        def prev_level(key):
            return previous[key].severity if key in previous else 0

        def keep(key):
            """No fresh data: carry the old verdict instead of declaring a fix."""
            if key in previous:
                found[key] = previous[key]

        def add(key, kind, severity, label, **values):
            if severity:
                found[key] = Condition(key, kind, severity, label, values)

        # CPU: must stay high for a while.
        if snap.cpu is None:
            keep("cpu")
        else:
            level = self._cpu_level(snap, thresholds["cpu"], settings["poll_seconds"], prev_level("cpu"))
            add("cpu", "cpu", level, "High CPU load", percent=round(snap.cpu))

        # Memory: one app over its limit. Total usage counts only if asked for.
        app = snap.top_app
        percent = None if snap.ram is None else round(snap.ram)
        app_level = total_level = 0
        if app is not None and app.size is not None:
            limit = thresholds["ram_app_gb"]["warn"] * GB
            margin = APP_MARGIN if prev_level("ram") else 0
            app_level = WARNING if app.size > limit - margin else 0
        if settings["ram_total_alerts"] and snap.ram is not None:
            t = thresholds["ram"]
            total_level = _level_above(
                snap.ram, t["warn"], t["crit"], prev_level("ram"), RAM_MARGIN)
        if total_level > app_level:
            add("ram", "ram", total_level, "Memory nearly full", percent=percent)
        elif app_level:
            add("ram", "ram", app_level, f"{app.name} using a lot of memory",
                app=app.name, size=fmt_size(app.size), percent=percent)
        elif app is None and (snap.ram is None or not settings["ram_total_alerts"]):
            keep("ram")

        if not snap.drives:
            for key in previous:
                if key.startswith("disk:"):
                    keep(key)
        else:
            t = thresholds["disk_free"]
            for drive in snap.drives:
                key = f"disk:{drive.name}"
                level = _level_below(drive.free_percent, t["warn"], t["crit"], prev_level(key), DISK_MARGIN)
                add(key, "disk", level, f"Low space on {drive.name}",
                    drive=drive.name, free=fmt_size(drive.free), percent=_pct(drive.free_percent))
            present = {f"disk:{d.name}" for d in snap.drives}
            self.vanished |= {k for k in previous if k.startswith("disk:") and k not in present}

        battery = snap.battery
        if battery is None:
            self.vanished |= {k for k in ("battery_low", "battery_health") if k in previous}
        else:
            if not battery.charging:
                t = thresholds["battery_level"]
                level = _level_below(battery.percent, t["warn"], t["crit"], prev_level("battery_low"), 0)
                add("battery_low", "battery_low", level, "Battery running low", percent=round(battery.percent))
            if battery.health is None:
                keep("battery_health")
            else:
                t = thresholds["battery_health"]
                health = battery.health.percent
                level = _level_below(health, t["warn"], t["crit"], prev_level("battery_health"), 0)
                add("battery_health", "battery_health", level, "Worn-out battery", percent=round(health))

        if snap.recycle is None:
            keep("recycle")
        else:
            size_t, items_t = thresholds["bin_size_gb"], thresholds["bin_items"]
            size, items = snap.recycle.size, snap.recycle.items
            level = 0
            if size > size_t["crit"] * GB:
                level = CRITICAL
            elif size > size_t["warn"] * GB or items > items_t["warn"]:
                level = WARNING
            add("recycle", "recycle", level, "Full Recycle Bin", size=fmt_size(size), items=items,
                by_size=size > size_t["warn"] * GB)

        if snap.temperature is None:
            keep("temperature")
        else:
            t = thresholds["temperature"]
            value = snap.temperature.celsius
            level = _level_above(value, t["warn"], t["crit"], prev_level("temperature"), TEMP_MARGIN)
            add("temperature", "temperature", level, "Running hot", degrees=round(value))

        if not settings["check_uptime"]:
            self.vanished.add("uptime")
        elif snap.uptime is None:
            keep("uptime")
        else:
            t = thresholds["uptime_days"]
            days = snap.uptime / 86400
            level = _level_above(days, t["warn"], t["crit"], 0, 0)
            add("uptime", "uptime", level, "Restart overdue", days=int(days))

        if not settings["check_network"]:
            self.vanished.add("network")
        elif snap.online is None:
            keep("network")
        else:
            add("network", "network", 0 if snap.online else WARNING, "No network connection")

        if not settings["watch_frozen_apps"]:
            self.vanished.add("frozen")
            self._frozen_since = {}
        elif snap.frozen is None:
            keep("frozen")
        else:
            self._frozen_since = {
                app: self._frozen_since.get(app, snap.monotonic) for app in snap.frozen}
            stuck = [app for app, since in self._frozen_since.items()
                     if snap.monotonic - since >= settings["frozen_after_seconds"]]
            if stuck:
                add("frozen", "frozen", WARNING, f"{stuck[0]} stopped responding",
                    app=stuck[0], others=_others(len(stuck) - 1))

        if not settings["watch_devices"]:
            self.vanished.add("device")
        elif snap.devices is None:
            keep("device")
        else:
            ignored = set(settings["ignored_devices"])
            broken = [d for d in snap.devices if d.id not in ignored]
            if broken:
                add("device", "device", WARNING, "A device is not working",
                    name=broken[0].name, reason=device_reason(broken[0].code),
                    others=_others(len(broken) - 1), ids=[d.id for d in broken])
            elif snap.devices:  # only ignored ones left: not something you "fixed"
                self.vanished.add("device")

        self.active = found
        self.vanished = (self.vanished & set(previous)) - set(found)
        return sort_conditions(found.values())

    def _cpu_level(self, snap, t, poll_seconds, previous) -> int:
        now = snap.monotonic
        # After sleep/hibernate the old streak no longer means anything.
        if self._last_time is not None and now - self._last_time > max(30.0, poll_seconds * 4):
            self._cpu_since = {WARNING: None, CRITICAL: None}
        window = min(poll_seconds, now - self._last_time) if self._last_time is not None else 0
        self._last_time = now

        level = 0
        for severity, name in ((WARNING, "warn"), (CRITICAL, "crit")):
            threshold = t[name]
            if previous >= severity:
                if snap.cpu > threshold - CPU_MARGIN:
                    level = severity
                    if self._cpu_since[severity] is None:
                        self._cpu_since[severity] = now - t[f"{name}_seconds"]
                    continue
                self._cpu_since[severity] = None
            if snap.cpu > threshold:
                if self._cpu_since[severity] is None:
                    # Each reading is an average over the preceding interval.
                    self._cpu_since[severity] = now - window
                if now - self._cpu_since[severity] >= t[f"{name}_seconds"]:
                    level = severity
            else:
                self._cpu_since[severity] = None
        return level


def _others(count: int) -> str:
    return f" (and {count} more)" if count else ""


def _pct(value: float) -> str:
    return f"{value:.1f}" if value < 10 else f"{value:.0f}"
