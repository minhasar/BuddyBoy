"""`--demo`: a scripted tour of every reaction using made-up readings.

Nothing on the real machine is measured, saved or deleted.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from buddy.demo_data import SCENES, scene_snapshot

SCENE_SECONDS = 12


class DemoSource(QObject):
    """Stands in for MonitorWorker."""

    scene_changed = Signal(str)

    def __init__(self, on_snapshot):
        super().__init__()
        self.on_snapshot = on_snapshot
        self.attention = False
        self.index = -1
        self._scene_timer = QTimer(self)
        self._scene_timer.timeout.connect(self.next_scene)
        self._sample_timer = QTimer(self)
        self._sample_timer.timeout.connect(self.refresh_now)

    def start(self) -> None:
        self.next_scene()
        self._scene_timer.start(SCENE_SECONDS * 1000)
        self._sample_timer.start(2000)

    def next_scene(self) -> None:
        self.index = (self.index + 1) % len(SCENES)
        self.scene_changed.emit(SCENES[self.index][0])
        self.refresh_now()

    def refresh_now(self) -> None:
        self.on_snapshot(scene_snapshot(max(0, self.index), time.monotonic()))

    def stop(self) -> None:
        self._scene_timer.stop()
        self._sample_timer.stop()
