"""Plain data passed from the monitors to the rest of the app."""

from __future__ import annotations

from dataclasses import dataclass, field

GB = 1024 ** 3


@dataclass(frozen=True)
class Drive:
    name: str  # "C:"
    total: int
    free: int

    @property
    def free_percent(self) -> float:
        return 100.0 * self.free / self.total if self.total else 100.0


@dataclass(frozen=True)
class BatteryHealth:
    design_mwh: int
    full_mwh: int
    cycles: int | None = None

    @property
    def percent(self) -> float:
        # New batteries often report slightly more than their design capacity.
        return min(100.0, 100.0 * self.full_mwh / self.design_mwh)


@dataclass(frozen=True)
class Battery:
    percent: float
    plugged: bool
    charging: bool
    health: BatteryHealth | None = None


@dataclass(frozen=True)
class RecycleBin:
    size: int
    items: int


@dataclass(frozen=True)
class Temperature:
    celsius: float
    source: str


@dataclass(frozen=True)
class Culprit:
    """The app behind a CPU or memory problem."""

    name: str
    share: int | None = None  # percent of all CPU
    size: int | None = None  # bytes of memory


@dataclass(frozen=True)
class MediaUse:
    device: str  # "camera" or "microphone"
    app: str


@dataclass(frozen=True)
class DeviceProblem:
    id: str  # Windows' instance id, used to remember "ignore this one"
    name: str
    code: int  # Device Manager's problem code


DEVICE_REASONS = {
    1: "not set up correctly", 10: "cannot start", 12: "short of resources",
    14: "waiting for a restart", 18: "in need of a driver reinstall", 28: "missing its driver",
    31: "not working properly", 37: "unable to start its driver", 39: "using a damaged driver",
    43: "stopped after reporting a problem", 52: "using an unsigned driver",
}


def device_reason(code: int) -> str:
    return DEVICE_REASONS.get(code, f"showing problem code {code}")


@dataclass(frozen=True)
class Volume:
    letter: str  # "E:"
    serial: int  # tells two sticks in the same slot apart
    label: str
    total: int
    free: int
    removable: bool = False


@dataclass(frozen=True)
class Snapshot:
    """One reading of the machine. `None` means "could not be measured"."""

    monotonic: float
    cpu: float | None = None
    ram: float | None = None
    ram_used: int = 0
    ram_total: int = 0
    drives: tuple[Drive, ...] = field(default_factory=tuple)
    battery: Battery | None = None
    recycle: RecycleBin | None = None
    temperature: Temperature | None = None
    uptime: float | None = None  # seconds
    online: bool | None = None
    idle: float = 0.0  # seconds since last keyboard/mouse input
    top_app: Culprit | None = None  # the app using the most memory
    media: tuple[MediaUse, ...] | None = None  # camera and microphone in use
    frozen: tuple[str, ...] | None = None  # apps that are not responding
    devices: tuple[DeviceProblem, ...] | None = None
    volumes: tuple[Volume, ...] | None = None  # drives that are plugged in and readable


def fmt_size(size: float) -> str:
    for unit, factor in (("TB", 1024 ** 4), ("GB", GB), ("MB", 1024 ** 2), ("KB", 1024)):
        if size >= factor:
            value = size / factor
            return f"{value:.0f} {unit}" if value >= 100 else f"{value:.1f} {unit}"
    return f"{int(size)} B"


def fmt_duration(seconds: float) -> str:
    minutes = int(seconds // 60)
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"
