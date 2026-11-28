"""Create assets/buddy.ico from the vector artwork (for the .exe)."""

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from buddy.ui import character  # noqa: E402

SIZES = (16, 24, 32, 48, 64, 128, 256)


def png_bytes(size: int) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    character.head_icon("happy", size=size).save(buffer, "PNG")
    return bytes(buffer.data())


def main() -> None:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    images = [png_bytes(size) for size in SIZES]
    # ICO container: header, one directory entry per image, then the PNG data.
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries = b""
    for size, data in zip(SIZES, images):
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    target = ROOT / "assets" / "buddy.ico"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(header + entries + b"".join(images))
    print(f"Wrote {target}")
    app.quit()


if __name__ == "__main__":
    main()
