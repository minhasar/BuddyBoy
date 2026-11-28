"""Tiny synthesised sound cues, so no audio files need to ship with Buddy."""

from __future__ import annotations

import logging
import math
import struct
import wave
from pathlib import Path

log = logging.getLogger(__name__)

RATE = 22050
VOLUME = 0.22

# name -> [(start frequency, end frequency, seconds), ...]; 0 Hz is a pause.
CUES = {
    "alert": [(660, 880, 0.09), (0, 0, 0.03), (880, 990, 0.10)],
    "urgent": [(990, 990, 0.08), (0, 0, 0.05), (990, 990, 0.08), (0, 0, 0.05), (780, 740, 0.16)],
    "celebrate": [(523, 523, 0.08), (659, 659, 0.08), (784, 784, 0.08), (1047, 1090, 0.18)],
    "summary": [(587, 587, 0.12), (880, 880, 0.18)],
    "pet": [(440, 554, 0.09), (554, 494, 0.07), (494, 659, 0.11)],
    "whoop": [(420, 780, 0.12)],
    "boing": [(260, 620, 0.11), (620, 400, 0.10)],
    "thud": [(210, 80, 0.18)],
    "karate": [(500, 950, 0.16), (0, 0, 0.18), (900, 250, 0.07), (170, 70, 0.17)],
    "shutter": [(2400, 1500, 0.03), (0, 0, 0.06), (1300, 600, 0.045)],
}


def synthesize(notes) -> bytes:
    """16-bit mono samples with soft attack and release to avoid clicks."""
    samples = bytearray()
    for start, end, seconds in notes:
        count = int(RATE * seconds)
        phase = 0.0
        for i in range(count):
            if not start:
                samples += b"\x00\x00"
                continue
            frequency = start + (end - start) * i / count
            phase += 2 * math.pi * frequency / RATE
            envelope = min(1.0, i / (RATE * 0.008), (count - i) / (RATE * 0.035))
            samples += struct.pack("<h", int(32767 * VOLUME * envelope * math.sin(phase)))
    return bytes(samples)


class SoundPlayer:
    def __init__(self, work_dir: Path):
        self.folder = work_dir / "sounds"
        self.muted = False

    def _file(self, name: str) -> Path:
        path = self.folder / f"{name}.wav"
        if not path.exists():
            self.folder.mkdir(parents=True, exist_ok=True)
            with wave.open(str(path), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(RATE)
                out.writeframes(synthesize(CUES[name]))
        return path

    def play(self, name: str) -> None:
        if self.muted:
            return
        try:
            import winsound

            winsound.PlaySound(
                str(self._file(name)),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
        except (OSError, RuntimeError) as exc:
            log.info("Could not play %s: %s", name, exc)
