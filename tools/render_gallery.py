"""Render every reaction into one PNG, handy when changing the artwork.

    python tools/render_gallery.py [output.png] [--time 0.4]
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from buddy.mood import ANIMATIONS, SIGNATURES, WARNING_MOODS, Look  # noqa: E402
from buddy.routine import CHORES, HOBBIES  # noqa: E402
from buddy.ui import character  # noqa: E402

LOOKS = [
    ("happy / idle", Look("happy", "idle")),
    ("content / walk", Look("content", "walk")),
    ("sleepy / sleep", Look("sleepy", "sleep")),
    ("happy jump", Look("happy", "happy_jump")),
    ("sad slump", Look("sad", "sad_slump")),
    ("angry stomp", Look("grossed-out", "angry_stomp", "bin", "green")),
    ("worried shake", Look("worried", "worried_shake")),
    ("uneasy / idle", Look("uneasy", "idle")),
    ("panic", Look("panicked", "panic", "drive")),
    ("relieved", Look("relieved", "relieved")),
    ("proud", Look("proud", "proud", "medal")),
    ("shivering (battery crit)", Look("panicked", "shivering", "battery", "cold")),
    ("petted", Look("happy", "petted")),
    ("giggle", Look("happy", "giggle")),
    ("stretch (break time)", Look("content", "stretch")),
    ("battery care", Look("content", "idle", "full_battery")),
    ("picked up", Look("content", "dangle")),
    ("falling", Look("content", "falling")),
    ("small drop", Look("content", "land_soft")),
    ("medium drop", Look("content", "land_wobble")),
    ("big drop", Look("content", "land_splat")),
    ("karate ready", Look("content", "karate_ready")),
    ("karate kick", Look("content", "karate_kick", "target_file")),
    ("karate chop", Look("content", "karate_chop", "target_folder")),
]+ [(f"chore: {chore}", Look("content", animation, prop))
     for chore, (animation, prop) in CHORES.items()] + [
] + [(f"hobby: {hobby}", Look("happy", animation, prop))
     for hobby, (animation, prop) in HOBBIES.items()] + [
    ("photo: aiming", Look("happy", "photo_aim", "photo_camera")),
    ("photo: snap", Look("happy", "photo_snap", "photo_camera")),
    ("news: microphone", Look("uneasy", "inspect", "microphone")),
    ("news: camera", Look("uneasy", "inspect", "camera")),
    ("news: new drive", Look("happy", "happy_jump", "usb")),
] + [(f"{kind}: {sig[0]}", Look(WARNING_MOODS[kind], sig[0], sig[1], sig[2]))
     for kind, sig in SIGNATURES.items()]

COLUMNS = 4


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", nargs="?", default="gallery.png")
    parser.add_argument("--time", type=float, default=0.45)
    parser.add_argument("--skin", default=character.DEFAULT_SKIN, choices=list(character.SKINS))
    parser.add_argument("--topper", default=character.DEFAULT_TOPPER,
                        choices=list(character.TOPPERS))
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--only", default="", help="show labels containing one of these (a,b)")
    args = parser.parse_args()
    app = QApplication.instance() or QApplication(sys.argv[:1])

    missing = set(ANIMATIONS) - {look.animation for _, look in LOOKS}
    if missing:
        print("Not shown:", ", ".join(sorted(missing)))
    looks = [item for item in LOOKS
             if not args.only or any(word in item[0] for word in args.only.split(","))]
    cell_w, cell_h = character.WIDTH + 10, character.HEIGHT + 26
    rows = (len(looks) + COLUMNS - 1) // COLUMNS
    image = QImage(int(cell_w * COLUMNS * args.scale), int(cell_h * rows * args.scale),
                   QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor("#DCE5EA"))
    painter = QPainter(image)
    painter.scale(args.scale, args.scale)
    font = QFont("Segoe UI")
    font.setPixelSize(13)
    for index, (name, look) in enumerate(looks):
        x, y = (index % COLUMNS) * cell_w, (index // COLUMNS) * cell_h
        painter.setFont(font)
        painter.setPen(QColor("#24343A"))
        painter.drawText(QRectF(x, y + character.HEIGHT + 2, cell_w, 18), Qt.AlignCenter, name)
        painter.save()
        painter.translate(x + 5, y)
        character.paint_buddy(painter, look, args.time, skin=args.skin, topper=args.topper)
        painter.restore()
    painter.end()
    image.save(args.output)
    print(f"Wrote {args.output}")
    app.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
