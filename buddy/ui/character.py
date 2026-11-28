"""Buddy, drawn entirely with vectors.

`pose_for` turns (animation, mood, time) into a `Pose`; `paint_buddy` draws
that pose plus any props on a logical canvas of WIDTH x HEIGHT.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen,
                           QPixmap, QRadialGradient)

from buddy.mood import Look

WIDTH = 220
HEIGHT = 186
GROUND = 178  # y coordinate of the floor Buddy stands on
CENTER_X = 110
BODY_Y = -48  # body centre, relative to the floor

TINTS = {  # highlight, body, outline
    "normal": ("#C4F5E4", "#6FD3B6", "#2C7565"),
    "hot": ("#FFD6C2", "#F79274", "#A3412D"),
    "pale": ("#F1F7F5", "#C6DBD6", "#718E88"),
    "green": ("#E2F5B5", "#A8D267", "#587A2C"),
    "cold": ("#E1EEFF", "#9DC1EE", "#3D6497"),
}

# Buddy's everyday colour, picked in Settings. Only used while nothing is wrong
# with the PC - a health tint above (hot, pale, ...) always takes over instead,
# so a sick or overheated Buddy looks the same no matter which skin is chosen.
SKINS = {  # key -> label, (highlight, body, outline)
    "classic": ("Classic (mint)", TINTS["normal"]),
    "ocean": ("Ocean (blue)", ("#C9E6FF", "#5FA8E0", "#1F4E78")),
    "berry": ("Berry (purple)", ("#F0D9FF", "#B07CD9", "#5A3B82")),
    "sunset": ("Sunset (orange)", ("#FFE3C2", "#F5A35C", "#9A4E1E")),
    "charcoal": ("Charcoal (grey)", ("#E6E8EA", "#8C949B", "#3A4047")),
    "gold": ("Honey (gold)", ("#FFF3C2", "#F2C94C", "#8A6D1A")),
}
DEFAULT_SKIN = "classic"


def skin_colors(skin: str) -> tuple[str, str, str]:
    return SKINS.get(skin, SKINS[DEFAULT_SKIN])[1]

INK = QColor("#24343A")
CHEEK = QColor(255, 122, 140, 120)
WATER = QColor("#6EC6FF")
WHITE = QColor("#FFFFFF")


@dataclass(frozen=True)
class Pose:
    dx: float = 0.0
    dy: float = 0.0
    sx: float = 1.0
    sy: float = 1.0
    tilt: float = 0.0
    belly: float = 1.0
    eyes: str = "open"
    mouth: str = "smile"
    mouth_open: float = 1.0
    brows: str | None = None
    cheeks: str = "rosy"
    left_hand: tuple[float, float] = (-49, 16)
    right_hand: tuple[float, float] = (49, 16)
    left_foot: tuple[float, float] = (-18, 0)
    right_foot: tuple[float, float] = (18, 0)
    droop: float = 0.0  # 0 = perky sprout, 1 = wilted
    pointing: bool = False
    kick: tuple[float, float] | None = None  # where a kicking foot reaches
    effects: tuple[str, ...] = ()


# mood -> (eyes, mouth, brows, sprout droop)
FACES = {
    "happy": ("open", "grin", None, 0.0),
    "content": ("open", "smile", None, 0.1),
    "uneasy": ("open", "flat", "worried", 0.3),
    "worried": ("open", "wavy", "worried", 0.45),
    "stressed": ("wide", "grimace", "worried", 0.3),
    "panicked": ("wide", "scream", "worried", 0.2),
    "sad": ("sad", "frown", "sad", 0.9),
    "grossed-out": ("squint", "grimace", "angry", 0.5),
    "sleepy": ("half", "flat", None, 0.65),
    "relieved": ("happy", "smile", None, 0.05),
    "proud": ("happy", "smug", None, 0.0),
}


def pose_for(animation: str, mood: str, t: float) -> Pose:
    eyes, mouth, brows, droop = FACES.get(mood, FACES["content"])
    base = Pose(eyes=eyes, mouth=mouth, brows=brows, droop=droop)
    s = math.sin
    pi = math.pi

    if animation == "walk":
        step = s(t * 7)
        return replace(
            base, dy=-abs(step) * 5, tilt=step * 4, droop=droop + step * 0.1,
            left_foot=(-18, -max(0.0, step) * 9), right_foot=(18, -max(0.0, -step) * 9),
            left_hand=(-49, 16 + step * 9), right_hand=(49, 16 - step * 9))

    if animation == "sleep":
        breath = s(t * 1.4)
        return replace(
            base, sx=1.08 - 0.012 * breath, sy=0.89 + 0.03 * breath, eyes="closed", mouth="o",
            mouth_open=0.6 + 0.3 * breath, brows=None, droop=0.95,
            left_hand=(-44, 27), right_hand=(44, 27), effects=("zzz",))

    if animation == "happy_jump":
        p = (t % 0.9) / 0.9
        if 0.16 < p < 0.84:
            air = s(pi * (p - 0.16) / 0.68)
            dy, sx, sy = -36 * air, 0.95, 1.07
        else:
            dy, sx, sy = 0.0, 1.12, 0.86
        return replace(
            base, dy=dy, sx=sx, sy=sy, eyes="happy", mouth="grin", brows=None, droop=0.0,
            left_hand=(-47, -28), right_hand=(47, -28), effects=("sparkles",))

    if animation == "sad_slump":
        breath = s(t * 1.5)
        return replace(
            base, sx=1.08, sy=0.89 + 0.012 * breath, tilt=-3, eyes="sad", mouth="frown",
            brows="sad", droop=1.0, left_hand=(-41, 33), right_hand=(41, 33),
            effects=("tear",))

    if animation == "angry_stomp":
        side = int(t / 0.34) % 2
        q = (t % 0.34) / 0.34
        lift = s(pi * min(1.0, q / 0.8)) * 15
        impact = q > 0.8
        return replace(
            base, dx=s(t * 60) * 2.5 if impact else 0.0, dy=2.0 if impact else -1.0,
            sy=0.95 if impact else 1.0, tilt=(-5 if side else 5),
            eyes="open", mouth="grimace", brows="angry", droop=0.0,
            left_foot=(-19, -lift if side == 0 else 0), right_foot=(19, -lift if side else 0),
            left_hand=(-52, -2 + s(t * 18) * 5), right_hand=(52, -2 - s(t * 18) * 5),
            effects=("puffs",))

    if animation == "worried_shake":
        wring = s(t * 9) * 3
        return replace(
            base, dx=s(t * 22) * 2.4, eyes="open" if mood != "panicked" else "wide",
            mouth="wavy", brows="worried", droop=0.5,
            left_hand=(-8 + wring, 25), right_hand=(8 + wring, 25), effects=("sweat1",))

    if animation == "sick_dizzy":
        sway = s(t * 2.3)
        return replace(
            base, tilt=sway * 11, dx=sway * 5, eyes="spiral", mouth="wavy", brows="worried",
            droop=0.6, left_hand=(-51, 18 + sway * 8), right_hand=(51, 18 - sway * 8),
            effects=("stars",))

    if animation == "sweating":
        pant = s(t * 6.5)
        return replace(
            base, sx=1.0 - 0.015 * pant, sy=1.0 + 0.028 * pant, eyes="half", mouth="pant",
            mouth_open=0.75 + 0.25 * pant, brows="worried", droop=0.55,
            left_hand=(-47, 22), right_hand=(50 + s(t * 11) * 5, -6 + math.cos(t * 11) * 6),
            effects=("sweat",))

    if animation == "shivering":
        return replace(
            base, dx=s(t * 55) * 2.2, sx=0.95, sy=0.97, eyes="squint", mouth="grimace",
            brows="worried", droop=0.75, left_hand=(17, 17), right_hand=(-17, 24),
            effects=("shiver",))

    if animation == "panic":
        flail = s(t * 17)
        return replace(
            base, dx=s(t * 25) * 5, dy=-abs(s(t * 12)) * 8, eyes="wide", mouth="scream",
            brows="worried", droop=0.15,
            left_hand=(-52, -22 + flail * 19), right_hand=(52, -22 - flail * 19),
            left_foot=(-18, -max(0.0, flail) * 8), right_foot=(18, -max(0.0, -flail) * 8),
            effects=("exclaim", "sweat"))

    if animation == "relieved":
        breath = s(t * 2.1)
        return replace(
            base, sx=1.0 - 0.03 * breath, sy=1.0 + 0.055 * breath, eyes="closed", mouth="smile",
            brows=None, droop=0.15, left_hand=(-21, -25), right_hand=(47, 22),
            effects=("sigh",))

    if animation == "proud":
        return replace(
            base, sx=1.04, sy=1.04 + 0.012 * s(t * 2), tilt=s(t * 1.3) * 4, eyes="happy",
            mouth="smug", brows=None, droop=0.0, left_hand=(-37, 22), right_hand=(37, 22),
            effects=("sparkles",))

    if animation == "yawn":
        cycle = t % 5.0
        amount = s(pi * cycle / 2.2) if cycle < 2.2 else 0.0
        yawning = amount > 0.15
        return replace(
            base, sx=1.04, sy=0.93 + 0.08 * amount + 0.01 * s(t * 1.6), tilt=s(t * 0.9) * 5,
            eyes="closed" if yawning else "half", mouth="yawn" if yawning else "flat",
            mouth_open=amount, brows=None, droop=0.9,
            left_hand=(-43, 30), right_hand=(15, 15) if yawning else (43, 30))

    if animation == "petted":
        nuzzle = s(t * 5)
        return replace(
            base, tilt=s(t * 3.2) * 7, dx=s(t * 3.2) * 3, sx=1.05 - 0.015 * nuzzle,
            sy=0.95 + 0.025 * nuzzle, eyes="happy", mouth="smile", brows=None, cheeks="puffed",
            droop=0.05, left_hand=(-31, 17), right_hand=(31, 17), effects=("hearts",))

    if animation == "giggle":
        bounce = abs(s(t * 11))
        return replace(
            base, dx=s(t * 19) * 3.5, dy=-bounce * 7, tilt=s(t * 9) * 9, sx=1.03 - 0.03 * bounce,
            sy=0.95 + 0.07 * bounce, eyes="squint", mouth="grin", brows=None, cheeks="puffed",
            droop=0.0, left_hand=(-20, 24 + s(t * 17) * 4), right_hand=(20, 24 - s(t * 17) * 4),
            effects=("hearts", "laugh"))

    if animation == "stretch":
        cycle = t % 4.0
        reach = s(pi * cycle / 3.0) if cycle < 3.0 else 0.0
        return replace(
            base, sx=1.0 - 0.08 * reach, sy=1.0 + 0.13 * reach, tilt=s(t * 1.6) * 10 * reach,
            eyes="closed" if reach > 0.3 else "open",
            mouth="yawn" if reach > 0.85 else "smile", mouth_open=0.6, brows=None, droop=0.1,
            left_hand=(-49 + 7 * reach, 16 - 68 * reach),
            right_hand=(49 - 7 * reach, 16 - 68 * reach),
            effects=("sparkles",) if reach > 0.7 else ())

    # -- picked up and dropped ----------------------------------------------

    if animation == "dangle":
        swing = s(t * 3.4)
        kick = s(t * 11)
        return replace(
            base, tilt=swing * 10, dx=swing * 4, dy=-3, sx=0.93, sy=1.09, eyes="wide",
            mouth="o", brows="worried", droop=0.35, left_hand=(-53, -4 + kick * 7),
            right_hand=(53, -4 - kick * 7), left_foot=(-13, 3 + kick * 5),
            right_foot=(13, 3 - kick * 5))

    if animation == "falling":
        flap = s(t * 24)
        return replace(
            base, sx=0.9, sy=1.12, eyes="wide", mouth="scream", brows="worried", droop=0.0,
            left_hand=(-47 + flap * 4, -36), right_hand=(47 - flap * 4, -36),
            left_foot=(-15, 3), right_foot=(15, 3), effects=("speed",))

    if animation == "land_soft":
        bounce = math.exp(-4.2 * t) * math.cos(t * 15)
        return replace(
            base, sx=1.0 + 0.2 * bounce, sy=1.0 - 0.24 * bounce, eyes="happy", mouth="grin",
            brows=None, droop=0.1, left_hand=(-52, 2), right_hand=(52, 2), effects=("sparkles",))

    if animation == "land_wobble":
        fade = math.exp(-1.3 * t)
        wobble = s(t * 9.5) * fade
        squash = math.exp(-5 * t)
        return replace(
            base, tilt=wobble * 19, dx=wobble * 9, sx=1.0 + 0.28 * squash, sy=1.0 - 0.28 * squash,
            eyes="squint" if t < 0.7 else "open", mouth="wavy", brows="worried", droop=0.5,
            left_hand=(-55, 4 - wobble * 28), right_hand=(55, 4 + wobble * 28),
            effects=("sweat1", "dust") if t < 0.7 else ("sweat1",))

    if animation == "land_splat":
        up = min(1.0, max(0.0, (t - 1.5) / 0.9))  # 0 = flat, 1 = back on their feet
        sway = s(t * 4) * up
        return replace(
            base, sx=1.45 - 0.42 * up, sy=0.55 + 0.42 * up, tilt=sway * 9, eyes="spiral",
            mouth="wavy", brows="worried", droop=1.0 - 0.4 * up,
            left_hand=(-55, 31 - 12 * up), right_hand=(55, 31 - 12 * up),
            effects=("stars", "dust") if t < 0.7 else ("stars",))

    # -- karate ---------------------------------------------------------------

    if animation == "karate_ready":
        bounce = s(t * 7)
        return replace(
            base, sx=1.06 - 0.015 * bounce, sy=0.92 + 0.025 * bounce, eyes="open", mouth="flat",
            brows="angry", droop=0.0, left_hand=(-27, 13), right_hand=(46, -14 + bounce * 3),
            left_foot=(-27, 0), right_foot=(27, 0))

    if animation in ("karate_kick", "karate_chop"):
        guard = replace(base, eyes="open", mouth="flat", brows="angry", droop=0.0,
                        left_hand=(-28, 10), right_hand=(40, -8), left_foot=(-25, 0),
                        right_foot=(25, 0))
        if t >= 1.35:  # pleased with that
            return replace(
                guard, sy=0.97 + 0.02 * s(t * 5), eyes="happy", mouth="smug", brows=None,
                left_hand=(-37, 22), right_hand=(37, 22), effects=("sparkles",))
        if animation == "karate_kick":
            if t < 0.28:
                return replace(guard, sx=1.13, sy=0.82, tilt=-6)
            reach = min(1.0, (t - 0.28) / 0.14)
            hop = s(pi * min(1.0, (t - 0.28) / 1.07))
            return replace(
                guard, dx=17 * reach, dy=-15 * hop, tilt=-21 * reach, sy=1.04,
                mouth="scream", left_hand=(-55, -17), right_hand=(-6, 17), right_foot=(20, 0),
                kick=(26 + 38 * reach, -8 - 25 * reach), effects=("hiyah", "impact"))
        if t < 0.34:
            return replace(guard, tilt=-11, dx=-5, sy=1.08, right_hand=(34, -53))
        swing = min(1.0, (t - 0.34) / 0.16)
        return replace(
            guard, tilt=-11 + 27 * swing, dx=-5 + 19 * swing, sy=1.08 - 0.15 * swing,
            mouth="scream", left_hand=(-45, 17),
            right_hand=(34 + 31 * swing, -53 + 67 * swing), effects=("hiyah", "impact", "slash"))

    # -- taking a screenshot --------------------------------------------------

    if animation == "photo_aim":
        steady = s(t * 5)
        return replace(
            base, tilt=-4 + steady * 1.2, sy=1.0 + 0.01 * steady, eyes="open", mouth="smile",
            brows=None, droop=0.0, left_hand=(-23, 19), right_hand=(31, 17),
            left_foot=(-23, 0), right_foot=(23, 0), effects=("countdown",))

    if animation == "photo_snap":
        if t < 0.55:  # the shutter fires
            kick = max(0.0, 1 - t / 0.55)
            return replace(
                base, dx=-5 * kick, tilt=-9 * kick, sy=1.0 - 0.07 * kick, eyes="happy",
                mouth="grin", brows=None, droop=0.0, left_hand=(-23, 19), right_hand=(31, 17),
                effects=("flash",))
        return replace(  # lower the camera and admire the result
            base, tilt=s(t * 3) * 3, sy=1.0 + 0.02 * s(t * 4), eyes="happy", mouth="grin",
            brows=None, droop=0.0, left_hand=(-27, 28), right_hand=(25, 28),
            effects=("photo", "sparkles"))

    # -- hobbies --------------------------------------------------------------

    if animation == "read":
        turning = (t % 5.0) > 4.4
        return replace(
            base, tilt=s(t * 0.9) * 2, eyes="happy" if (t % 9.0) > 7.6 else "half",
            mouth="smile", brows=None, droop=0.15, left_hand=(-28, 31),
            right_hand=(28 - (22 if turning else 0), 31 - (12 if turning else 0)))

    if animation == "dance":
        beat = s(t * 6.0)
        return replace(
            base, tilt=beat * 13, dx=beat * 8, dy=-abs(s(t * 6.0)) * 9, sy=1.0 + 0.05 * abs(beat),
            eyes="happy", mouth="grin", brows=None, droop=0.0,
            left_hand=(-52, -8 - beat * 28), right_hand=(52, -8 + beat * 28),
            left_foot=(-19, -max(0.0, beat) * 11), right_foot=(19, -max(0.0, -beat) * 11),
            effects=("notes",))

    if animation == "juggle":
        toss = s(t * 7.0)
        return replace(
            base, tilt=s(t * 3.5) * 3, eyes="open", mouth="smile" if toss > 0 else "o",
            mouth_open=0.7, brows=None, droop=0.1, left_hand=(-47, 5 + toss * 9),
            right_hand=(47, 5 - toss * 9))

    if animation == "exercise":
        lift = (s(t * 3.2) + 1) / 2
        return replace(
            base, sy=0.94 + 0.1 * lift, sx=1.05 - 0.06 * lift,
            eyes="squint" if lift > 0.72 else "open",
            mouth="grimace" if lift > 0.6 else "flat", brows="angry", droop=0.2,
            left_hand=(-52, 22 - 56 * lift), right_hand=(52, 22 - 56 * lift),
            left_foot=(-24, 0), right_foot=(24, 0), effects=("sweat1",))

    if animation == "sip":
        phase = t % 4.5
        drinking = 1.6 < phase < 3.1
        return replace(
            base, tilt=-5 if drinking else s(t) * 2, eyes="closed" if drinking else "happy",
            mouth="o" if drinking else "smile", mouth_open=0.5, brows=None, droop=0.25,
            left_hand=(-44, 24), right_hand=(13, 17) if drinking else (40, 27))

    if animation == "blow":
        puff = (t % 2.6) < 1.5
        return replace(
            base, tilt=5, sy=1.03 if puff else 1.0, eyes="happy" if puff else "open",
            mouth="o" if puff else "smile", mouth_open=0.8, brows=None,
            cheeks="puffed" if puff else "rosy", droop=0.05, left_hand=(-46, 22),
            right_hand=(36, 15))

    if animation == "paint":
        stroke = s(t * 5.2)
        admiring = (t % 8.0) > 6.6
        return replace(
            base, dx=-7, tilt=-5 if admiring else stroke * 3, eyes="happy" if admiring else "open",
            mouth="grin" if admiring else "smile", brows=None, droop=0.05, left_hand=(-45, 18),
            right_hand=(44, 12) if admiring else (52 + stroke * 7, -5 + math.cos(t * 3.1) * 15),
            effects=("sparkles",) if admiring else ())

    if animation == "read_news":
        return replace(
            base, tilt=s(t * 1.1) * 3, eyes="open" if (t % 6.0) > 4.6 else "half",
            mouth="o" if (t % 6.0) > 4.6 else "flat", mouth_open=0.6, brows=None, droop=0.15,
            left_hand=(-33, 30), right_hand=(33, 30))

    # -- chores -------------------------------------------------------------

    if animation == "sweep":
        swing = s(t * 4.2)
        return replace(
            base, tilt=swing * 5, dx=swing * 3, eyes="open", mouth="smile", brows=None,
            droop=0.1, left_hand=(0 + swing * 3, -1 + 30), right_hand=(32 + swing * 8, 36),
            effects=("dust",) if abs(swing) > 0.7 else ())

    if animation == "inspect":
        peer = s(t * 2.2)
        return replace(
            base, tilt=6 + peer * 3, eyes="open", mouth="o", mouth_open=0.6, brows=None,
            droop=0.15, left_hand=(-47, 20), right_hand=(44 + peer * 7, 14 + s(t * 3.1) * 4))

    if animation == "listen":
        return replace(
            base, tilt=9 + s(t * 1.7) * 2, eyes="closed", mouth="smile", brows=None,
            droop=0.2, left_hand=(-44, 22), right_hand=(50, 25 + s(t * 5) * 1.5))

    if animation == "organize":
        lift = (s(t * 3.0) + 1) / 2
        return replace(
            base, tilt=lift * 5, eyes="open", mouth="smile", brows=None, droop=0.1,
            left_hand=(-45, 22), right_hand=(50 - lift * 6, 26 - lift * 40))

    if animation == "write":
        scribble = s(t * 15)
        pause = (t % 3.0) > 2.2  # look up and think
        return replace(
            base, tilt=-3, eyes="open" if pause else "half", mouth="smile" if pause else "flat",
            brows=None, droop=0.15, left_hand=(-23, 31),
            right_hand=(21 + (0 if pause else scribble * 4), 27))

    if animation == "water":
        pour = s(t * 2.0)
        return replace(
            base, tilt=-2 + pour, eyes="happy", mouth="smile", brows=None, droop=0.0,
            left_hand=(-45, 22), right_hand=(44, -33 + pour * 3))

    if animation == "polish":
        angle = t * 5.0
        return replace(
            base, tilt=math.cos(angle) * 4, eyes="happy" if s(angle) > 0 else "open",
            mouth="smile", brows=None, droop=0.05, left_hand=(-45, 22),
            right_hand=(46 + math.cos(angle) * 17, -2 + s(angle) * 19), effects=("sparkles",))

    if animation == "hold_nose":
        return replace(
            base, dx=-7, tilt=-8 + s(t * 2) * 2,
            eyes="squint" if t % 3.0 < 2.2 else "sad", mouth="grimace", brows="angry", droop=0.55,
            left_hand=(-2, 2), right_hand=(63 + s(t * 6) * 3, 6), pointing=True)

    if animation == "bloated":
        gasp = s(t * 4.6)
        return replace(
            base, belly=1.2 + 0.05 * gasp, sy=1.0 + 0.035 * gasp,
            eyes="wide" if gasp > 0 else "half", mouth="o" if gasp > 0.2 else "puff",
            mouth_open=1.0, brows="worried", cheeks="puffed", droop=0.6,
            left_hand=(-37, 25), right_hand=(37, 25), effects=("gasp", "sweat1"))

    # idle
    breath = s(t * 2.1)
    pose = replace(
        base, sx=1.0 - 0.012 * breath, sy=1.0 + 0.024 * breath,
        droop=droop + 0.07 * s(t * 1.3))
    if eyes in ("open", "sad", "wide") and t % 4.3 < 0.16:
        pose = replace(pose, eyes="closed")
    if mood == "happy" and t % 11.0 < 1.6:  # a little wave
        pose = replace(pose, right_hand=(53 + s(t * 14) * 5, -22))
    return pose


# -- drawing helpers ---------------------------------------------------------

def _pen(color, width: float) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def _ellipse(p: QPainter, x, y, rx, ry) -> None:
    p.drawEllipse(QPointF(x, y), rx, ry)


def _curve(p: QPainter, start, control, end) -> None:
    path = QPainterPath(QPointF(*start))
    path.quadTo(QPointF(*control), QPointF(*end))
    p.strokePath(path, p.pen())


def _drop(p: QPainter, x, y, size) -> None:
    path = QPainterPath(QPointF(x, y - size * 1.7))
    path.cubicTo(x + size * 0.5, y - size * 0.8, x + size, y - size * 0.4, x + size, y)
    path.arcTo(QRectF(x - size, y - size, size * 2, size * 2), 0, -180)
    path.cubicTo(x - size, y - size * 0.4, x - size * 0.5, y - size * 0.8, x, y - size * 1.7)
    p.setPen(_pen("#2F8FCF", 1.0))
    p.setBrush(WATER)
    p.drawPath(path)


def _star(p: QPainter, x, y, radius, color="#FFD54A", points=5, inner=0.45) -> None:
    path = QPainterPath()
    for i in range(points * 2):
        r = radius if i % 2 == 0 else radius * inner
        a = -math.pi / 2 + i * math.pi / points
        point = QPointF(x + r * math.cos(a), y + r * math.sin(a))
        if i == 0:
            path.moveTo(point)
        else:
            path.lineTo(point)
    path.closeSubpath()
    p.setPen(_pen("#B98A12", 1.0))
    p.setBrush(QColor(color))
    p.drawPath(path)


def _heart(p: QPainter, x, y, size, alpha: int) -> None:
    path = QPainterPath(QPointF(x, y + size))
    path.cubicTo(x - size * 1.7, y - size * 0.2, x - size * 0.7, y - size * 1.4, x, y - size * 0.45)
    path.cubicTo(x + size * 0.7, y - size * 1.4, x + size * 1.7, y - size * 0.2, x, y + size)
    p.setPen(_pen(QColor(196, 54, 98, alpha), 1.2))
    p.setBrush(QColor(255, 112, 150, alpha))
    p.drawPath(path)


def _text(p: QPainter, x, y, text, size, color, bold=True) -> None:
    font = QFont("Segoe UI")
    font.setPixelSize(max(1, int(size)))
    font.setBold(bold)
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(QPointF(x, y), text)


# -- body parts --------------------------------------------------------------

def _body_path(belly: float) -> QPainterPath:
    wide = 45 * belly
    path = QPainterPath(QPointF(0, -42))
    path.cubicTo(27, -42, 44, -22, wide, 5)
    path.cubicTo(wide + 1, 31, 27 * belly, 42, 0, 42)
    path.cubicTo(-27 * belly, 42, -wide - 1, 31, -wide, 5)
    path.cubicTo(-44, -22, -27, -42, 0, -42)
    return path


def _sprout(p: QPainter, droop: float) -> None:
    droop = max(0.0, min(1.0, droop))
    tip = (3 + 21 * droop, -60 + 20 * droop)
    p.setPen(_pen("#3E8B45", 3.4))
    p.setBrush(Qt.NoBrush)
    _curve(p, (0, -40), (-2 + 6 * droop, -58 - 4 * droop), tip)
    for angle, length in ((-35 + 105 * droop, 15), (-150 + 215 * droop, 12)):
        p.save()
        p.translate(*tip)
        p.rotate(angle)
        leaf = QPainterPath(QPointF(0, 0))
        leaf.quadTo(length * 0.5, -length * 0.55, length, 0)
        leaf.quadTo(length * 0.5, length * 0.55, 0, 0)
        p.setPen(_pen("#3E8B45", 1.4))
        p.setBrush(QColor("#8FCF5B" if droop < 0.7 else "#B7C46A"))
        p.drawPath(leaf)
        p.restore()


# -- toppers: what sits on Buddy's head, chosen in Settings like a costume ----------
# Each one keeps its own colours regardless of skin, the way the sprout is always
# green, and all respond to `droop` (0 perky, 1 wilted/sad) the same way the
# sprout wilts, so moods still read the same whichever one is picked.

def _topper_cat_ears(p: QPainter, droop: float) -> None:
    droop = max(0.0, min(1.0, droop))
    fold = droop * 0.6  # a sad or sick cat flattens its ears back
    for side in (-1, 1):
        base = QPointF(side * 15, -35)
        tip = QPointF(side * (27 - 9 * fold), -37 - 22 * (1 - fold))
        inner = QPointF(side * 8, -34)
        ear = QPainterPath(base)
        ear.lineTo(tip)
        ear.lineTo(inner)
        ear.closeSubpath()
        p.setPen(_pen("#8A5A3C", 1.6))
        p.setBrush(QColor("#A9714B"))
        p.drawPath(ear)
        pad = QPainterPath(QPointF(side * 12.5, -35))
        pad.lineTo(QPointF(side * (23 - 7 * fold), -37 - 15 * (1 - fold)))
        pad.lineTo(QPointF(side * 9, -34.5))
        pad.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#F3BFCB"))
        p.drawPath(pad)


def _topper_flower(p: QPainter, droop: float) -> None:
    droop = max(0.0, min(1.0, droop))
    tip = (3 + 21 * droop, -58 + 18 * droop)
    p.setPen(_pen("#3E8B45", 3.2))
    p.setBrush(Qt.NoBrush)
    _curve(p, (0, -40), (-2 + 6 * droop, -56 - 4 * droop), tip)
    petal = QColor("#FF8FB3" if droop < 0.7 else "#D9A7BD")
    for i in range(6):
        p.save()
        p.translate(*tip)
        p.rotate(i * 60)
        p.setPen(_pen("#C94F79" if droop < 0.7 else "#A9798D", 1.0))
        p.setBrush(petal)
        p.drawEllipse(QRectF(-4, -10, 8, 9))
        p.restore()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FFD54A"))
    p.drawEllipse(QPointF(*tip), 5, 5)


def _topper_antenna(p: QPainter, droop: float) -> None:
    droop = max(0.0, min(1.0, droop))
    tip = (10 * droop, -66 + 14 * droop)
    p.setPen(_pen("#6B7780", 3.0))
    p.setBrush(Qt.NoBrush)
    _curve(p, (0, -40), (2 * droop, -58), tip)
    p.setPen(_pen("#46525C", 1.2))
    p.setBrush(QColor("#4CE0FF" if droop < 0.6 else "#9BBFC7"))
    p.drawEllipse(QPointF(*tip), 6, 6)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 200))
    p.drawEllipse(QPointF(tip[0] - 1.6, tip[1] - 1.6), 2, 2)


def _topper_bow(p: QPainter, droop: float) -> None:
    droop = max(0.0, min(1.0, droop))
    p.save()
    p.translate(0, -40 + 4 * droop)
    p.rotate(-12 * droop)
    for side in (-1, 1):
        loop = QPainterPath(QPointF(0, 0))
        loop.cubicTo(side * 2, -10, side * 16, -12, side * 17, 0)
        loop.cubicTo(side * 16, 10, side * 2, 8, 0, 0)
        p.setPen(_pen("#B5495B", 1.6))
        p.setBrush(QColor("#FF7A96"))
        p.drawPath(loop)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#B5495B"))
    p.drawEllipse(QPointF(0, 0), 4, 4)
    p.restore()


def _topper_wings(p: QPainter, droop: float) -> None:
    droop = max(0.0, min(1.0, droop))
    spread = 1.0 - droop * 0.7  # tired wings droop and fold in
    # Drawn before the body fill, like every other topper, so the anchor has
    # to sit above the body's own silhouette or it gets painted over.
    for side in (-1, 1):
        p.save()
        p.translate(side * 23, -38)
        p.rotate(side * -34 * spread)
        wing = QPainterPath(QPointF(0, 0))
        wing.cubicTo(side * 20, -12, side * 29, 0, side * 21, 19)
        wing.cubicTo(side * 11, 13, side * 3, 7, 0, 0)
        p.setPen(_pen("#C9CBE5", 1.4))
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawPath(wing)
        p.setPen(_pen("#D9DCF2", 1.0))
        p.drawLine(QPointF(side * 4, 2), QPointF(side * 17, 14))
        p.drawLine(QPointF(side * 8, -4), QPointF(side * 23, 2))
        p.restore()


def _topper_star(p: QPainter, droop: float) -> None:
    droop = max(0.0, min(1.0, droop))
    tip = (4 * droop, -56 + 10 * droop)
    p.setPen(_pen("#8A6D1A", 2.6))
    p.setBrush(Qt.NoBrush)
    _curve(p, (0, -40), (2 * droop, -50), tip)
    _star(p, tip[0], tip[1], 9, "#FFD54A" if droop < 0.7 else "#D8BD73")


def _topper_tophat(p: QPainter, droop: float) -> None:
    droop = max(0.0, min(1.0, droop))
    p.save()
    p.translate(0, -40)
    p.rotate(-18 * droop)
    p.setPen(_pen("#2A2A2E", 1.6))
    p.setBrush(QColor("#343438"))
    p.drawRect(QRectF(-10, -22, 20, 20))
    p.drawRoundedRect(QRectF(-16, -3, 32, 6), 3, 3)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#B5495B"))
    p.drawRect(QRectF(-10, -9, 20, 4))
    p.restore()


# key -> (label, drawing function)
TOPPERS = {
    "sprout": ("Sprout", _sprout),
    "cat_ears": ("Cat ears", _topper_cat_ears),
    "flower": ("Flower", _topper_flower),
    "antenna": ("Antenna", _topper_antenna),
    "bow": ("Bow", _topper_bow),
    "wings": ("Wings", _topper_wings),
    "star": ("Star", _topper_star),
    "tophat": ("Top hat", _topper_tophat),
}
DEFAULT_TOPPER = "sprout"


def draw_topper(p: QPainter, topper: str, droop: float) -> None:
    TOPPERS.get(topper, TOPPERS[DEFAULT_TOPPER])[1](p, droop)


def _foot(p: QPainter, offset, colors) -> None:
    x, y = offset
    p.setPen(_pen(colors[2], 2.2))
    p.setBrush(QColor(colors[1]).darker(108))
    _ellipse(p, x, y - 6, 12.5, 7)


def _arm(p: QPainter, side: int, hand, belly: float, colors, pointing: bool) -> None:
    shoulder = QPointF(side * 36 * belly, 7)
    target = QPointF(*hand)
    elbow = QPointF((shoulder.x() + target.x()) / 2 + side * 6,
                    (shoulder.y() + target.y()) / 2 + 6)
    path = QPainterPath(shoulder)
    path.quadTo(elbow, target)
    p.setBrush(Qt.NoBrush)
    p.strokePath(path, _pen(colors[2], 13))
    p.strokePath(path, _pen(colors[1], 8.6))
    if pointing:
        tip = QPointF(target.x() + 13, target.y() + 3)
        p.setPen(_pen(colors[2], 8))
        p.drawLine(target, tip)
        p.setPen(_pen(colors[1], 4.4))
        p.drawLine(target, tip)
    p.setPen(_pen(colors[2], 2.2))
    p.setBrush(QColor(colors[1]))
    _ellipse(p, target.x(), target.y(), 7.2, 7.2)


def _eye(p: QPainter, x: float, side: int, kind: str, t: float, lid_color: str,
         gaze: tuple[float, float] = (0.0, 0.0)) -> None:
    y = -9.0
    if kind in ("open", "sad", "half"):
        x += gaze[0] * 3.4
        y += gaze[1] * 3.0
    if kind in ("open", "sad"):
        p.setPen(Qt.NoPen)
        p.setBrush(INK)
        _ellipse(p, x, y, 6.3, 8.2)
        p.setBrush(WHITE)
        _ellipse(p, x + 2.1, y - 3.2, 2.5, 2.9)
        if kind == "sad":
            _ellipse(p, x - 2.2, y + 3.4, 1.5, 1.5)
    elif kind == "wide":
        p.setPen(_pen(INK, 1.8))
        p.setBrush(WHITE)
        _ellipse(p, x, y, 9.6, 10.6)
        p.setPen(Qt.NoPen)
        p.setBrush(INK)
        _ellipse(p, x + math.sin(t * 19) * 0.9 + gaze[0] * 4.4, y + 0.5 + gaze[1] * 4.8,
                 3.6, 3.9)
    elif kind == "half":
        p.setPen(Qt.NoPen)
        p.setBrush(INK)
        p.drawChord(QRectF(x - 6.3, y - 7, 12.6, 14), 180 * 16, 180 * 16)
        p.setPen(_pen(INK, 2.6))
        p.drawLine(QPointF(x - 7.5, y), QPointF(x + 7.5, y))
    elif kind == "happy":
        p.setPen(_pen(INK, 3.2))
        _curve(p, (x - 7, y + 3), (x, y - 11), (x + 7, y + 3))
    elif kind == "closed":
        p.setPen(_pen(INK, 3.0))
        _curve(p, (x - 7, y - 1), (x, y + 7), (x + 7, y - 1))
    elif kind == "squint":
        p.setPen(_pen(INK, 3.2))
        p.setBrush(Qt.NoBrush)
        path = QPainterPath(QPointF(x + side * 6, y - 6))
        path.lineTo(x - side * 5, y)
        path.lineTo(x + side * 6, y + 6)
        p.drawPath(path)
    elif kind == "spiral":
        p.setPen(Qt.NoPen)
        p.setBrush(WHITE)
        _ellipse(p, x, y, 9.5, 9.5)
        path = QPainterPath(QPointF(x, y))
        for i in range(1, 40):
            a = i * 0.42 + t * 7 * side
            r = i * 0.23
            path.lineTo(x + r * math.cos(a), y + r * math.sin(a))
        p.setBrush(Qt.NoBrush)
        p.strokePath(path, _pen(INK, 1.8))


def _brows(p: QPainter, kind: str) -> None:
    outer_y, inner_y = {"worried": (-21, -27), "sad": (-20, -25), "angry": (-27, -19)}[kind]
    p.setPen(_pen(INK, 2.8))
    for side in (-1, 1):
        p.drawLine(QPointF(side * 23, outer_y), QPointF(side * 9, inner_y))


def _mouth(p: QPainter, kind: str, amount: float) -> None:
    dark = QColor("#6B2737")
    tongue = QColor("#FF8C9E")
    p.setBrush(Qt.NoBrush)
    p.setPen(_pen(INK, 2.8))
    if kind == "smile":
        _curve(p, (-9, 8), (0, 18), (9, 8))
    elif kind == "smug":
        _curve(p, (-9, 10), (3, 19), (11, 6))
    elif kind == "flat":
        p.drawLine(QPointF(-7, 12), QPointF(7, 12))
    elif kind == "frown":
        _curve(p, (-9, 16), (0, 5), (9, 16))
    elif kind == "wavy":
        path = QPainterPath(QPointF(-11, 12))
        for i in range(1, 23):
            x = -11 + i
            path.lineTo(x, 12 + 2.6 * math.sin(i * 0.86))
        p.drawPath(path)
    elif kind == "grin":
        path = QPainterPath(QPointF(-11, 7))
        path.quadTo(0, 28, 11, 7)
        path.closeSubpath()
        p.setBrush(dark)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(tongue)
        _ellipse(p, 0, 15, 4.6, 2.2)
    elif kind in ("o", "scream", "yawn", "puff"):
        rx, ry = {"o": (4.2, 5.4), "scream": (8.5, 11), "yawn": (9, 12), "puff": (2.6, 2.6)}[kind]
        if kind in ("o", "yawn"):
            ry *= max(0.25, amount)
        p.setBrush(dark)
        _ellipse(p, 0, 14, rx, ry)
        if kind in ("scream", "yawn") and ry > 5:
            p.setPen(Qt.NoPen)
            p.setBrush(tongue)
            _ellipse(p, 0, 14 + ry * 0.55, rx * 0.55, ry * 0.28)
    elif kind == "pant":
        p.setBrush(dark)
        _ellipse(p, 0, 12, 8, 6.5)
        p.setPen(_pen("#B84A66", 1.4))
        p.setBrush(tongue)
        p.drawRoundedRect(QRectF(-4.5, 13, 9, 7 + 6 * amount), 4.5, 4.5)
    elif kind == "grimace":
        p.setBrush(WHITE)
        p.drawRoundedRect(QRectF(-11, 8, 22, 10), 4.5, 4.5)
        p.setPen(_pen(INK, 1.3))
        p.drawLine(QPointF(-11, 13), QPointF(11, 13))
        for x in (-5.5, 0, 5.5):
            p.drawLine(QPointF(x, 8.5), QPointF(x, 17.5))


def _bandage(p: QPainter) -> None:
    p.save()
    p.translate(22, -27)
    for angle in (32, -32):
        p.save()
        p.rotate(angle)
        p.setPen(_pen("#B98B5E", 1.3))
        p.setBrush(QColor("#F2CFA0"))
        p.drawRoundedRect(QRectF(-13, -4.5, 26, 9), 4.5, 4.5)
        p.restore()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#E3B67F"))
    p.drawRoundedRect(QRectF(-4.5, -4.5, 9, 9), 2, 2)
    p.restore()


def _hand_fan(p: QPainter, hand, t: float) -> None:
    p.save()
    p.translate(*hand)
    p.rotate(25 + math.sin(t * 11) * 28)
    p.setPen(_pen("#C2559A", 1.3))
    for i in range(5):
        p.setBrush(QColor("#FFB1DC" if i % 2 else "#FF8FCB"))
        p.drawPie(QRectF(-27, -34, 54, 54), (40 + i * 20) * 16, 20 * 16)
    p.setPen(_pen("#8A5A33", 3))
    p.drawLine(QPointF(0, -5), QPointF(0, 5))
    p.restore()


def _medal(p: QPainter) -> None:
    p.setPen(_pen("#C0392B", 3.4))
    p.drawLine(QPointF(-8, 19), QPointF(0, 28))
    p.drawLine(QPointF(8, 19), QPointF(0, 28))
    p.setPen(_pen("#B98A12", 1.6))
    p.setBrush(QColor("#FFD54A"))
    _ellipse(p, 0, 31, 7.5, 7.5)
    _star(p, 0, 31, 4.5, "#FFF1B0")


# -- props beside Buddy (canvas coordinates) ----------------------------------

def _prop_bin(p: QPainter, t: float) -> None:
    left, top, right = 167, GROUND - 40, 207
    # rubbish spilling over the top
    for x, y, r, color in ((176, top - 4, 8, "#F4F1E8"), (190, top - 7, 9, "#D9D2C3"),
                           (200, top - 2, 6.5, "#F4F1E8"), (184, top - 13, 6, "#C9A66B"),
                           (212, GROUND - 4, 4.5, "#F4F1E8")):
        p.setPen(_pen("#8D867A", 1.2))
        p.setBrush(QColor(color))
        _ellipse(p, x, y, r, r * 0.85)
    p.setPen(_pen("#E2B100", 4))
    _curve(p, (194, top - 6), (209, top - 20), (212, top - 4))
    can = QPainterPath(QPointF(left, top))
    can.lineTo(right, top)
    can.lineTo(right - 5, GROUND)
    can.lineTo(left + 5, GROUND)
    can.closeSubpath()
    p.setPen(_pen("#4D5F69", 2))
    p.setBrush(QColor("#8FA6B2"))
    p.drawPath(can)
    p.setPen(_pen("#5D727D", 2))
    for x in (178, 187, 196):
        p.drawLine(QPointF(x, top + 7), QPointF(x, GROUND - 6))
    p.setPen(_pen("#4D5F69", 2))
    p.setBrush(QColor("#A8BCC6"))
    p.drawRoundedRect(QRectF(left - 2, top - 2, right - left + 4, 5), 2, 2)
    # stink lines and a fly
    p.setPen(_pen(QColor(104, 140, 40, 190), 2.2))
    for i, x in enumerate((172, 189, 205)):
        rise = (t * 12 + i * 7) % 20
        base = top - 18 - rise
        path = QPainterPath(QPointF(x, base))
        path.cubicTo(x + 6, base - 6, x - 6, base - 12, x, base - 18)
        p.strokePath(path, p.pen())
    fx, fy = 186 + math.cos(t * 3.4) * 24, top - 30 + math.sin(t * 6.1) * 11
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 220))
    _ellipse(p, fx - 3, fy - 3, 3, 2)
    _ellipse(p, fx + 3, fy - 3, 3, 2)
    p.setBrush(INK)
    _ellipse(p, fx, fy, 2.6, 2.2)


def _prop_drive(p: QPainter, t: float) -> None:
    box = QRectF(172, GROUND - 30, 44, 28)
    p.setPen(_pen("#46525C", 2))
    p.setBrush(QColor("#D5DCE2"))
    p.drawRoundedRect(box, 5, 5)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FFFFFF"))
    p.drawRoundedRect(QRectF(177, GROUND - 24, 34, 8), 3, 3)
    p.setBrush(QColor("#E5484D"))
    p.drawRoundedRect(QRectF(177, GROUND - 24, 32, 8), 3, 3)
    p.setBrush(QColor("#E5484D" if t % 1.0 < 0.5 else "#7A2B2E"))
    _ellipse(p, 208, GROUND - 9, 2.6, 2.6)
    _text(p, 177, GROUND - 6, "FULL", 9, "#46525C")


def _prop_thermometer(p: QPainter, t: float) -> None:
    x = 31
    p.setPen(_pen("#5B6770", 2))
    p.setBrush(WHITE)
    p.drawRoundedRect(QRectF(x - 5, GROUND - 66, 10, 52), 5, 5)
    _ellipse(p, x, GROUND - 13, 10, 10)
    level = 40 + math.sin(t * 3) * 3
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#E5484D"))
    _ellipse(p, x, GROUND - 13, 7, 7)
    p.drawRoundedRect(QRectF(x - 2.5, GROUND - 18 - level, 5, level + 4), 2.5, 2.5)


def _prop_clock(p: QPainter, t: float) -> None:
    x, y = 30, GROUND - 22
    ring = math.sin(t * 40) * 2 if t % 3.0 < 0.5 else 0
    p.setPen(_pen("#46525C", 2.2))
    p.setBrush(QColor("#FF8F6B"))
    _ellipse(p, x - 12 + ring, y - 15, 6.5, 6.5)
    _ellipse(p, x + 12 + ring, y - 15, 6.5, 6.5)
    p.setBrush(WHITE)
    _ellipse(p, x + ring, y, 17, 17)
    p.drawLine(QPointF(x + ring, y), QPointF(x + ring, y - 11))
    a = t * 1.5
    p.drawLine(QPointF(x + ring, y), QPointF(x + ring + 8 * math.cos(a), y + 8 * math.sin(a)))
    p.drawLine(QPointF(x - 9, y + 15), QPointF(x - 13, y + 21))
    p.drawLine(QPointF(x + 9, y + 15), QPointF(x + 13, y + 21))


def _prop_battery(p: QPainter, t: float) -> None:
    x, y = 166, 62 + math.sin(t * 2) * 3
    p.setPen(_pen("#37444C", 2.2))
    p.setBrush(WHITE)
    p.drawRoundedRect(QRectF(x, y, 34, 18), 4, 4)
    p.setBrush(QColor("#37444C"))
    p.drawRoundedRect(QRectF(x + 35, y + 5, 4, 8), 1.5, 1.5)
    if t % 1.2 < 0.75:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#E5484D"))
        p.drawRoundedRect(QRectF(x + 3.5, y + 3.5, 7, 11), 1.5, 1.5)


def _prop_full_battery(p: QPainter, t: float) -> None:
    x, y = 164, 62 + math.sin(t * 2) * 3
    p.setPen(_pen("#37444C", 2.2))
    p.setBrush(WHITE)
    p.drawRoundedRect(QRectF(x, y, 34, 18), 4, 4)
    p.setBrush(QColor("#37444C"))
    p.drawRoundedRect(QRectF(x + 35, y + 5, 4, 8), 1.5, 1.5)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#4CBB6C"))
    p.drawRoundedRect(QRectF(x + 3.5, y + 3.5, 27, 11), 1.5, 1.5)
    # the charger still attached
    p.setPen(_pen("#37444C", 2.4))
    _curve(p, (x + 17, y + 19), (x + 18, y + 42), (x + 42, y + 34))
    p.setBrush(QColor("#A8BCC6"))
    p.drawRoundedRect(QRectF(x + 40, y + 28, 11, 12), 2.5, 2.5)


def _headband(p: QPainter, t: float) -> None:
    flutter = math.sin(t * 13) * 4
    p.setBrush(Qt.NoBrush)
    p.setPen(_pen("#B3202F", 5))
    _curve(p, (-37, -22), (-50, -26 + flutter), (-60, -18 + flutter))
    _curve(p, (-37, -22), (-48, -16 - flutter), (-55, -6 - flutter))
    band = QPainterPath(QPointF(-36.5, -22))
    band.quadTo(0, -35, 36.5, -22)
    p.strokePath(band, _pen("#B3202F", 9))
    p.strokePath(band, _pen("#E5384A", 6))
    p.setPen(Qt.NoPen)
    p.setBrush(WHITE)
    _ellipse(p, 0, -28.5, 3, 3)


IMPACT = 0.42  # seconds into a karate move when the blow lands


def _flying_item(p: QPainter, t: float, folder: bool) -> None:
    """A picture of what was dropped, getting sent flying. The real one is untouched."""
    x, y, angle, opacity = 188.0, GROUND - 64 + math.sin(t * 28) * 1.5, 0.0, 1.0
    if t > IMPACT:
        q = t - IMPACT
        x += q * 55
        y += -190 * q + 150 * q * q
        angle = q * 640
        opacity = max(0.0, 1.0 - q / 0.9)
    if opacity <= 0:
        return
    p.save()
    p.setOpacity(p.opacity() * opacity)
    p.translate(x, y)
    p.rotate(angle)
    if folder:
        p.setPen(_pen("#A9791B", 1.8))
        p.setBrush(QColor("#E0A82E"))
        p.drawRoundedRect(QRectF(-17, -15, 15, 8), 2, 2)
        p.drawRoundedRect(QRectF(-17, -11, 34, 25), 3, 3)
        p.setBrush(QColor("#FFD25E"))
        p.drawRoundedRect(QRectF(-17, -5, 34, 19), 3, 3)
    else:
        sheet = QPainterPath(QPointF(-13, -17))
        sheet.lineTo(5, -17)
        sheet.lineTo(13, -9)
        sheet.lineTo(13, 17)
        sheet.lineTo(-13, 17)
        sheet.closeSubpath()
        p.setPen(_pen("#5D727D", 1.8))
        p.setBrush(WHITE)
        p.drawPath(sheet)
        p.drawLine(QPointF(5, -17), QPointF(5, -9))
        p.drawLine(QPointF(5, -9), QPointF(13, -9))
        p.setPen(_pen("#7FA8D8", 2))
        for line in (-3, 3, 9):
            p.drawLine(QPointF(-8, line), QPointF(8, line))
    p.restore()


def _prop_frozen(p: QPainter, t: float) -> None:
    """An app window iced over."""
    box = QRectF(172, GROUND - 44, 42, 34)
    p.setPen(_pen("#3D6497", 2))
    p.setBrush(QColor("#E8F4FF"))
    p.drawRoundedRect(box, 5, 5)
    p.setBrush(QColor("#9DC1EE"))
    p.drawRect(QRectF(box.left() + 1, box.top() + 1, box.width() - 2, 8))
    x, y = box.center().x(), box.center().y() + 4
    spin = t * 0.8
    p.setPen(_pen("#4A86C5", 2.2))
    for i in range(3):
        a = spin + i * math.pi / 3
        dx, dy = 10 * math.cos(a), 10 * math.sin(a)
        p.drawLine(QPointF(x - dx, y - dy), QPointF(x + dx, y + dy))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#BFE0FF"))
    for i, length in enumerate((9, 14, 7, 11)):
        left = box.left() + 3 + i * 10
        icicle = QPainterPath(QPointF(left, box.bottom()))
        icicle.lineTo(left + 6, box.bottom())
        icicle.lineTo(left + 3, box.bottom() + length)
        p.drawPath(icicle)


def _prop_device(p: QPainter, t: float) -> None:
    """A gadget with a warning sign."""
    p.setBrush(Qt.NoBrush)
    p.setPen(_pen("#46525C", 3))
    _curve(p, (188, GROUND - 14), (170, GROUND + 2), (160, GROUND - 6))
    p.setPen(_pen("#46525C", 2))
    p.setBrush(QColor("#D5DCE2"))
    p.drawRoundedRect(QRectF(180, GROUND - 30, 32, 22), 5, 5)
    p.setBrush(QColor("#8A9AA3"))
    p.drawEllipse(QPointF(190, GROUND - 19), 3.5, 3.5)
    p.drawEllipse(QPointF(202, GROUND - 19), 3.5, 3.5)
    y = GROUND - 48 + math.sin(t * 4) * 2
    sign = QPainterPath(QPointF(196, y - 15))
    sign.lineTo(212, y + 12)
    sign.lineTo(180, y + 12)
    sign.closeSubpath()
    p.setPen(_pen("#8A6300", 2.2))
    p.setBrush(QColor("#FFC83D"))
    p.drawPath(sign)
    _text(p, 193.5, y + 9, "!", 18, "#4A3500")


def _prop_usb(p: QPainter, t: float) -> None:
    p.save()
    p.translate(190, GROUND - 40 + math.sin(t * 5) * 4)
    p.rotate(-25)
    p.setPen(_pen("#46525C", 2))
    p.setBrush(QColor("#C6D0D6"))
    p.drawRect(QRectF(-7, -26, 14, 13))
    p.setBrush(QColor("#4A86C5"))
    p.drawRoundedRect(QRectF(-12, -14, 24, 36), 6, 6)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#46525C"))
    p.drawRect(QRectF(-4, -22, 3, 4))
    p.drawRect(QRectF(2, -22, 3, 4))
    p.restore()
    _star(p, 207, GROUND - 74, 4 + 3 * abs(math.sin(t * 4)), "#FFE57A", points=4, inner=0.3)


def _microphone(p: QPainter, x: float, y: float, size: float, color) -> None:
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(x - size * 0.26, y - size * 0.62, size * 0.52, size * 0.82),
                      size * 0.26, size * 0.26)
    p.setBrush(Qt.NoBrush)
    p.setPen(_pen(color, size * 0.13))
    p.drawArc(QRectF(x - size * 0.45, y - size * 0.4, size * 0.9, size * 0.8), 180 * 16, 180 * 16)
    p.drawLine(QPointF(x, y + size * 0.4), QPointF(x, y + size * 0.62))


def _camera(p: QPainter, x: float, y: float, size: float, color) -> None:
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(x - size * 0.62, y - size * 0.38, size * 0.84, size * 0.76),
                      size * 0.14, size * 0.14)
    lens = QPainterPath(QPointF(x + size * 0.22, y - size * 0.04))
    lens.lineTo(x + size * 0.65, y - size * 0.34)
    lens.lineTo(x + size * 0.65, y + size * 0.34)
    lens.closeSubpath()
    p.drawPath(lens)


MEDIA_ICONS = {"microphone": _microphone, "camera": _camera}


def _badges(p: QPainter, badges, t: float) -> None:
    """A steady reminder beside Buddy's head while the camera or microphone is on.

    Kept below the speech bubble's tail so it stays visible while Buddy talks.
    """
    for index, device in enumerate(sorted(badges)):
        x, y = 40 - index * 6, 73 + index * 30
        glow = 2.5 * abs(math.sin(t * 2.5))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(229, 72, 77, 80))
        _ellipse(p, x, y, 14 + glow, 14 + glow)
        p.setBrush(QColor("#D7263D"))
        _ellipse(p, x, y, 13, 13)
        MEDIA_ICONS[device](p, x, y, 13, "#FFFFFF")


def _prop_wifi(p: QPainter, t: float) -> None:
    x, y = 174, 80 + math.sin(t * 2) * 3
    p.setBrush(Qt.NoBrush)
    p.setPen(_pen("#7B8A94", 3.4))
    for r in (8, 16, 24):
        p.drawArc(QRectF(x - r, y - r, r * 2, r * 2), 45 * 16, 90 * 16)
    _ellipse(p, x, y, 1.5, 1.5)
    _text(p, x + 15, y + 4, "?", 24, "#E5484D")


def _prop_windows(p: QPainter, t: float) -> None:
    """Too many things juggled above Buddy's head."""
    for i, color in enumerate(("#7FB3FF", "#FFC15E", "#C79BFF")):
        a = t * 2.4 + i * 2.1
        x = CENTER_X + math.cos(a) * 56
        y = 56 + math.sin(a) * 13
        p.setPen(_pen("#46525C", 1.6))
        p.setBrush(WHITE)
        p.drawRoundedRect(QRectF(x - 11, y - 8, 22, 17), 3, 3)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRect(QRectF(x - 10, y - 7, 20, 5))


# -- chore scenery (canvas coordinates) ---------------------------------------

def _prop_tidy_bin(p: QPainter, t: float) -> None:
    left, top, right = 183, GROUND - 32, 213
    can = QPainterPath(QPointF(left, top))
    can.lineTo(right, top)
    can.lineTo(right - 4, GROUND)
    can.lineTo(left + 4, GROUND)
    can.closeSubpath()
    p.setPen(_pen("#4D5F69", 2))
    p.setBrush(QColor("#8FA6B2"))
    p.drawPath(can)
    p.setBrush(QColor("#A8BCC6"))
    p.drawRoundedRect(QRectF(left - 2, top - 5, right - left + 4, 6), 3, 3)
    p.drawRoundedRect(QRectF(left + 10, top - 9, 10, 4), 2, 2)


def _prop_tidy_drive(p: QPainter, t: float) -> None:
    p.setPen(_pen("#46525C", 2))
    p.setBrush(QColor("#D5DCE2"))
    p.drawRoundedRect(QRectF(172, GROUND - 30, 44, 28), 5, 5)
    p.setPen(Qt.NoPen)
    p.setBrush(WHITE)
    p.drawRoundedRect(QRectF(177, GROUND - 24, 34, 8), 3, 3)
    p.setBrush(QColor("#4CBB6C"))
    p.drawRoundedRect(QRectF(177, GROUND - 24, 20, 8), 3, 3)
    p.setBrush(QColor("#4CBB6C"))
    _ellipse(p, 208, GROUND - 9, 2.6, 2.6)
    _text(p, 177, GROUND - 6, "OK", 9, "#46525C")


def _prop_chip(p: QPainter, t: float) -> None:
    box = QRectF(175, GROUND - 40, 32, 32)
    p.setPen(_pen("#6B7780", 3))
    for i in range(4):
        step = 6 + i * 7
        p.drawLine(QPointF(box.left() + step, box.top() - 5), QPointF(box.left() + step, box.bottom() + 5))
        p.drawLine(QPointF(box.left() - 5, box.top() + step), QPointF(box.right() + 5, box.top() + step))
    p.setPen(_pen("#1F2B31", 2))
    p.setBrush(QColor("#3C4B54"))
    p.drawRoundedRect(box, 5, 5)
    beat = 1.0 + 0.35 * max(0.0, math.sin(t * 5))
    y = box.center().y()
    path = QPainterPath(QPointF(box.left() + 4, y))
    for dx, dy in ((9, 0), (12, -8 * beat), (17, 8 * beat), (20, 0), (24, 0)):
        path.lineTo(box.left() + dx, y + dy)
    p.setBrush(Qt.NoBrush)
    p.strokePath(path, _pen("#6FE3A4", 2))


def _block(p: QPainter, x: float, y: float, color: str) -> None:
    p.setPen(_pen("#46525C", 1.8))
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(x - 10, y - 7, 20, 14), 3, 3)


def _prop_blocks(p: QPainter, t: float) -> None:
    stack = 1 + int(t / 2.1) % 4
    for i, color in enumerate(("#7FB3FF", "#FFC15E", "#C79BFF", "#8FD98F")[:stack]):
        _block(p, 192 + (i % 2) * 2, GROUND - 8 - i * 14, color)


# -- things held in Buddy's hands (body coordinates) --------------------------

def _held_broom(p: QPainter, pose: Pose, t: float) -> None:
    upper, lower = QPointF(*pose.left_hand), QPointF(*pose.right_hand)
    along = lower - upper
    head = lower + along * 0.55
    p.setPen(_pen("#8A5A33", 4))
    p.drawLine(upper - along * 0.5, head)
    bristles = QPainterPath(head + QPointF(-3, -5))
    bristles.lineTo(head + QPointF(5, -5))
    bristles.lineTo(head + QPointF(19, 8))
    bristles.lineTo(head + QPointF(-3, 12))
    bristles.closeSubpath()
    p.setPen(_pen("#A9791B", 1.6))
    p.setBrush(QColor("#F1C453"))
    p.drawPath(bristles)
    p.setPen(_pen("#6B7780", 1.8))
    for hand in (upper, lower):  # fingers over the handle
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(hand, 4, 4)


def _held_magnifier(p: QPainter, pose: Pose, t: float) -> None:
    x, y = pose.right_hand
    p.setPen(_pen("#8A5A33", 4.5))
    p.drawLine(QPointF(x, y), QPointF(x + 9, y - 8))
    p.setPen(_pen("#46525C", 3))
    p.setBrush(QColor(190, 228, 255, 150))
    _ellipse(p, x + 17, y - 16, 12, 12)
    p.setPen(_pen(WHITE, 2.4))
    _curve(p, (x + 10, y - 17), (x + 11, y - 24), (x + 18, y - 24))


def _held_stethoscope(p: QPainter, pose: Pose, t: float) -> None:
    x, y = pose.right_hand
    tube = _pen("#37444C", 3.2)
    p.setBrush(Qt.NoBrush)
    for side in (-1, 1):
        path = QPainterPath(QPointF(side * 33, -19))
        path.cubicTo(side * 40, 12, side * 16, 36, 4, 32)
        p.strokePath(path, tube)
    path = QPainterPath(QPointF(4, 32))
    path.cubicTo(24, 46, x - 4, y + 18, x + 9, y + 3)
    p.strokePath(path, tube)
    p.setPen(_pen("#37444C", 2.2))
    p.setBrush(QColor("#C6D0D6"))
    _ellipse(p, x + 11, y + 2, 7, 7)


def _held_block(p: QPainter, pose: Pose, t: float) -> None:
    x, y = pose.right_hand
    _block(p, x + 9, y - 5, "#FF9DB5")


def _held_clipboard(p: QPainter, pose: Pose, t: float) -> None:
    p.setPen(_pen("#8A5A33", 2))
    p.setBrush(QColor("#C99A68"))
    p.drawRoundedRect(QRectF(-17, 20, 31, 30), 4, 4)
    p.setPen(Qt.NoPen)
    p.setBrush(WHITE)
    p.drawRect(QRectF(-13, 25, 23, 22))
    p.setBrush(QColor("#6B7780"))
    p.drawRoundedRect(QRectF(-7, 18, 11, 5), 2, 2)
    p.setPen(_pen("#8A9AA3", 1.4))
    for i in range(int(t * 1.6) % 4 + 1):
        p.drawLine(QPointF(-10, 29 + i * 5), QPointF(7 - (i % 2) * 5, 29 + i * 5))
    x, y = pose.right_hand
    p.setPen(_pen("#E8A100", 3.2))
    p.drawLine(QPointF(x - 9, y + 8), QPointF(x + 5, y - 7))
    for hand in (pose.left_hand, pose.right_hand):
        p.setPen(_pen("#2C7565", 1.8))
        p.setBrush(QColor(255, 255, 255, 0))
        _ellipse(p, hand[0], hand[1], 4, 4)


def _held_watering_can(p: QPainter, pose: Pose, t: float) -> None:
    x, y = pose.right_hand
    p.setBrush(Qt.NoBrush)
    p.setPen(_pen("#2F7E9E", 3))
    _curve(p, (x - 3, y - 3), (x - 12, y - 33), (x - 25, y - 21))
    spout = QPointF(x - 38, y - 35)
    p.setPen(_pen("#2F7E9E", 6))
    p.drawLine(QPointF(x - 27, y - 14), spout)
    p.setPen(_pen("#2F7E9E", 2.2))
    p.setBrush(QColor("#6CC2E0"))
    p.drawRoundedRect(QRectF(x - 29, y - 22, 24, 21), 5, 5)
    for i in range(3):
        q = (t * 1.5 + i / 3) % 1.0
        _drop(p, spout.x() - 4 - q * 12, spout.y() + 4 + q * q * 24, 2.6)


def _held_cloth(p: QPainter, pose: Pose, t: float) -> None:
    x, y = pose.right_hand
    path = QPainterPath(QPointF(x - 10, y - 8))
    path.quadTo(x, y - 14, x + 12, y - 9)
    path.quadTo(x + 16, y + 2, x + 9, y + 11)
    path.quadTo(x, y + 6, x - 11, y + 10)
    path.quadTo(x - 7, y, x - 10, y - 8)
    p.setPen(_pen("#4A86C5", 1.8))
    p.setBrush(QColor("#A9D4FF"))
    p.drawPath(path)


def _held_photo_camera(p: QPainter, pose: Pose, t: float) -> None:
    """Held between both hands: eyes peeking over while aiming, lower afterwards."""
    (lx, ly), (rx, ry) = pose.left_hand, pose.right_hand
    x, y = (lx + rx) / 2, (ly + ry) / 2 - 6
    p.setPen(_pen("#1F2B31", 2.2))
    p.setBrush(QColor("#3C4B54"))
    # viewfinder hump, centred so it sits between the eyes
    p.drawRoundedRect(QRectF(x - 11, y - 20, 15, 9), 3, 3)
    p.setBrush(QColor("#E5484D"))
    p.drawRoundedRect(QRectF(x + 12, y - 19, 10, 6), 2, 2)  # shutter button
    p.setBrush(QColor("#56707E"))
    p.drawRoundedRect(QRectF(x - 26, y - 14, 52, 33), 7, 7)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#C6D0D6"))
    p.drawRect(QRectF(x - 24, y - 9, 48, 5))
    p.setPen(_pen("#1F2B31", 2))
    p.setBrush(QColor("#C6D0D6"))
    _ellipse(p, x + 2, y + 4, 13.5, 13.5)
    p.setBrush(QColor("#233A55"))
    _ellipse(p, x + 2, y + 4, 9, 9)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 215))
    glint = math.sin(t * 6) * 1.2
    _ellipse(p, x - 1 + glint, y + 1, 2.8, 2.8)
    p.setBrush(QColor("#FFF3B0"))
    p.drawRoundedRect(QRectF(x - 22, y - 11, 9, 7), 2, 2)  # flash
    for hand in ((lx, ly), (rx, ry)):  # fingers wrapped around the sides
        p.setPen(_pen("#2C7565", 1.8))
        p.setBrush(QColor("#6FD3B6"))
        _ellipse(p, hand[0], hand[1], 5.4, 5.4)


def _photo_flash(p: QPainter, t: float, cx: float) -> None:
    fade = max(0.0, 1 - t / 0.5)
    if fade <= 0:
        return
    x, y = cx - 14, GROUND - 42  # the camera's flash window
    glow = QRadialGradient(QPointF(x, y), 95)
    glow.setColorAt(0.0, QColor(255, 255, 255, int(235 * fade)))
    glow.setColorAt(0.5, QColor(255, 250, 215, int(150 * fade)))
    glow.setColorAt(1.0, QColor(255, 250, 215, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(glow))
    _ellipse(p, x, y, 95, 95)
    p.save()
    p.setOpacity(p.opacity() * fade)  # fades the star's outline along with its fill
    _star(p, x, y, 20 + 46 * (1 - fade), "#FFF496", points=8, inner=0.28)
    p.restore()


def _photo_print(p: QPainter, t: float) -> None:
    """The print slides out and is held up."""
    out = min(1.0, max(0.0, (t - 0.55) / 0.6))
    x = 150 + 37 * out
    y = GROUND - 40 - 48 * out + math.sin(t * 3) * 2 * out
    p.save()
    p.translate(x, y)
    p.rotate(-4 + 15 * out)
    p.setPen(_pen("#5D727D", 1.6))
    p.setBrush(WHITE)
    p.drawRoundedRect(QRectF(-19, -22, 38, 44), 3, 3)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#9FD4FF"))
    p.drawRect(QRectF(-15, -18, 30, 29))
    p.setBrush(QColor("#FFD54A"))
    _ellipse(p, 7, -10, 5, 5)
    for color, left, peak, right in (("#5FB36B", -15, -5, 6), ("#4A9A58", -4, 7, 15)):
        hill = QPainterPath(QPointF(left, 11))
        hill.lineTo(peak, -3)
        hill.lineTo(right, 11)
        p.setBrush(QColor(color))
        p.drawPath(hill)
    p.restore()


# -- hobbies ------------------------------------------------------------------

def _held_book(p: QPainter, pose: Pose, t: float) -> None:
    for side in (-1, 1):
        page = QPainterPath(QPointF(0, 22))
        page.quadTo(side * 14, 15, side * 30, 20)
        page.lineTo(side * 30, 43)
        page.quadTo(side * 14, 39, 0, 46)
        page.closeSubpath()
        p.setPen(_pen("#2F5D8A", 2.4))
        p.setBrush(QColor("#FFFDF4"))
        p.drawPath(page)
        p.setPen(_pen("#9AA9B4", 1.2))
        for line in range(3):
            y = 27 + line * 5
            p.drawLine(QPointF(side * 6, y), QPointF(side * 24, y - 2))
    if (t % 5.0) > 4.4:  # a page in mid-turn
        q = ((t % 5.0) - 4.4) / 0.6
        x = 28 - 56 * q
        flip = QPainterPath(QPointF(0, 22))
        flip.quadTo(x * 0.5, 8, x, 18)
        flip.lineTo(x * 0.9, 38)
        flip.quadTo(x * 0.4, 32, 0, 46)
        p.setPen(_pen("#9AA9B4", 1.4))
        p.setBrush(WHITE)
        p.drawPath(flip)
    for hand in (pose.left_hand, pose.right_hand):
        p.setPen(_pen("#2C7565", 1.8))
        p.setBrush(QColor("#6FD3B6"))
        _ellipse(p, hand[0], hand[1], 5, 5)


def _held_newspaper(p: QPainter, pose: Pose, t: float) -> None:
    p.setPen(_pen("#5D6B73", 2))
    p.setBrush(QColor("#F3F1E8"))
    p.drawRoundedRect(QRectF(-34, 21, 68, 30), 2, 2)
    p.drawLine(QPointF(0, 22), QPointF(0, 50))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#38474F"))
    p.drawRect(QRectF(-29, 25, 24, 4))
    p.setBrush(QColor("#FFC83D"))
    _ellipse(p, 11, 31, 5, 5)
    p.setBrush(QColor("#9DC1EE"))
    for x, y, r in ((18, 34, 5), (23, 32, 4.5), (25, 36, 4)):
        _ellipse(p, x, y, r, r * 0.75)
    p.setPen(_pen("#9AA2A6", 1.3))
    for line in range(3):
        y = 34 + line * 5
        p.drawLine(QPointF(-29, y), QPointF(-6, y))
        p.drawLine(QPointF(6, y + 7), QPointF(28, y + 7)) if line < 2 else None
    for hand in (pose.left_hand, pose.right_hand):
        p.setPen(_pen("#2C7565", 1.8))
        p.setBrush(QColor("#6FD3B6"))
        _ellipse(p, hand[0], hand[1], 5.2, 5.2)


def _held_dumbbells(p: QPainter, pose: Pose, t: float) -> None:
    for x, y in (pose.left_hand, pose.right_hand):
        p.setPen(_pen("#4D5A62", 4))
        p.drawLine(QPointF(x - 13, y), QPointF(x + 13, y))
        p.setPen(_pen("#263238", 1.8))
        p.setBrush(QColor("#6B7A83"))
        for dx in (-17, 11):
            p.drawRoundedRect(QRectF(x + dx, y - 10, 6, 20), 2.5, 2.5)
        p.setPen(_pen("#2C7565", 1.8))
        p.setBrush(QColor("#6FD3B6"))
        _ellipse(p, x, y, 5, 5)


def _held_teacup(p: QPainter, pose: Pose, t: float) -> None:
    x, y = pose.right_hand
    x -= 6
    p.setBrush(Qt.NoBrush)
    p.setPen(_pen("#B5495B", 3))
    p.drawArc(QRectF(x + 6, y - 10, 11, 11), -100 * 16, 200 * 16)
    cup = QPainterPath(QPointF(x - 11, y - 13))
    cup.lineTo(x + 11, y - 13)
    cup.quadTo(x + 10, y + 5, x, y + 5)
    cup.quadTo(x - 10, y + 5, x - 11, y - 13)
    p.setPen(_pen("#B5495B", 2))
    p.setBrush(QColor("#FF8A9B"))
    p.drawPath(cup)
    p.setBrush(Qt.NoBrush)
    for i, offset in enumerate((-4, 5)):
        rise = (t * 9 + i * 5) % 14
        path = QPainterPath(QPointF(x + offset, y - 16 - rise * 0.5))
        path.cubicTo(x + offset + 5, y - 22 - rise, x + offset - 5, y - 27 - rise,
                     x + offset, y - 32 - rise)
        p.strokePath(path, _pen(QColor(140, 160, 170, int(210 - rise * 11)), 2))


def _held_wand(p: QPainter, pose: Pose, t: float) -> None:
    x, y = pose.right_hand
    p.setPen(_pen("#7A4FB5", 3.2))
    p.drawLine(QPointF(x, y), QPointF(x - 9, y - 1))
    p.setBrush(QColor(180, 225, 255, 70))
    p.drawEllipse(QPointF(x - 15, y - 1), 6.5, 8)


def _held_brush(p: QPainter, pose: Pose, t: float) -> None:
    x, y = pose.right_hand
    p.setPen(_pen("#8A5A33", 3.4))
    p.drawLine(QPointF(x - 4, y + 4), QPointF(x + 13, y - 8))
    tip = ("#E5484D", "#4A86C5", "#F1C40F", "#4CBB6C")[int(t / 1.7) % 4]
    p.setPen(_pen(tip, 6.5))
    p.drawLine(QPointF(x + 14, y - 9), QPointF(x + 17, y - 11))


def _beret(p: QPainter) -> None:
    p.save()
    p.translate(-14, -36)
    p.rotate(-18)
    p.setPen(_pen("#7E1F2B", 1.8))
    p.setBrush(QColor("#C0394B"))
    _ellipse(p, 0, 0, 25, 11)
    p.drawLine(QPointF(0, -11), QPointF(2, -17))
    p.restore()


def _prop_speaker(p: QPainter, t: float) -> None:
    pulse = 1 + 0.12 * abs(math.sin(t * 6))
    p.setPen(_pen("#2D2F45", 2))
    p.setBrush(QColor("#5C5F85"))
    p.drawRoundedRect(QRectF(180, GROUND - 36, 32, 34), 6, 6)
    p.setBrush(QColor("#C9CBE5"))
    _ellipse(p, 196, GROUND - 14, 9 * pulse, 9 * pulse)
    _ellipse(p, 196, GROUND - 29, 3.5 * pulse, 3.5 * pulse)


def _prop_balls(p: QPainter, t: float) -> None:
    for i, color in enumerate(("#E5484D", "#4A86C5", "#F1C40F")):
        q = (t * 0.9 + i / 3) % 2.0  # first half: left to right, then back
        along = q if q < 1 else 2 - q
        x = CENTER_X - 47 + 94 * along
        y = GROUND - 55 - math.sin(math.pi * along) * (95 if q < 1 else 62)
        p.setPen(_pen(QColor(color).darker(140), 1.8))
        p.setBrush(QColor(color))
        _ellipse(p, x, y, 8, 8)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 170))
        _ellipse(p, x - 2.5, y - 2.5, 2.4, 2.4)


def _prop_bubbles(p: QPainter, t: float) -> None:
    for i in range(6):
        q = (t * 0.34 + i / 6) % 1.0
        x = CENTER_X + 26 + q * 72 + math.sin(q * 11 + i * 2) * 8
        y = GROUND - 38 - q * 96 + math.cos(q * 9 + i) * 6
        r = 3.5 + 8 * q + (i % 3)
        alpha = int(235 * min(1.0, (1 - q) * 2.5))
        p.setPen(_pen(QColor(74, 134, 197, alpha), 1.5))
        p.setBrush(QColor(190, 230, 255, alpha // 3))
        _ellipse(p, x, y, r, r)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, alpha))
        _ellipse(p, x - r * 0.35, y - r * 0.35, r * 0.22, r * 0.22)


EASEL_CANVAS = QRectF(164, GROUND - 82, 52, 39)


def _prop_easel(p: QPainter, t: float, art: QImage | None = None) -> None:
    """The canvas shows the picture that is really being painted, filling in."""
    p.setPen(_pen("#8A5A33", 3.4))
    for foot_x in (170, 210):
        p.drawLine(QPointF(190, GROUND - 92), QPointF(foot_x, GROUND))
    p.drawLine(QPointF(190, GROUND - 40), QPointF(200, GROUND - 4))
    p.setPen(_pen("#5D4326", 2.2))
    p.setBrush(WHITE)
    p.drawRect(EASEL_CANVAS)
    progress = min(1.0, t / 19.0)
    inner = EASEL_CANVAS.adjusted(2, 2, -2, -2)
    p.save()
    reveal = QPainterPath()
    strips = 6
    for strip in range(strips):  # filled in zig-zag brush strokes
        share = min(1.0, max(0.0, progress * strips - strip))
        width = inner.width() * share
        left = inner.left() if strip % 2 == 0 else inner.right() - width
        reveal.addRect(QRectF(left, inner.top() + strip * inner.height() / strips,
                              width, inner.height() / strips + 0.6))
    p.setClipPath(reveal)
    if art is not None and not art.isNull():
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawImage(inner, art)
    else:  # a stand-in picture
        p.fillRect(inner, QColor("#9FD4FF"))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFD54A"))
        _ellipse(p, 203, inner.top() + 9, 6, 6)
        p.setBrush(QColor("#5FB36B"))
        _ellipse(p, 180, inner.bottom() + 4, 22, 16)
        _ellipse(p, 207, inner.bottom() + 6, 20, 14)
    p.restore()
    p.setPen(_pen("#8A5A33", 4))
    p.drawLine(QPointF(160, GROUND - 40), QPointF(219, GROUND - 40))


PROPS = {
    "speaker": _prop_speaker, "balls": _prop_balls, "wand": _prop_bubbles,
    "easel": _prop_easel,
    "bin": _prop_bin, "drive": _prop_drive, "thermometer": _prop_thermometer,
    "clock": _prop_clock, "battery": _prop_battery, "wifi": _prop_wifi,
    "windows": _prop_windows, "full_battery": _prop_full_battery,
    "broom": _prop_tidy_bin, "magnifier": _prop_tidy_drive, "stethoscope": _prop_chip,
    "blocks": _prop_blocks, "thermo_check": _prop_thermometer,
    "battery_check": _prop_full_battery,
    "target_file": lambda p, t: _flying_item(p, t, False),
    "target_folder": lambda p, t: _flying_item(p, t, True),
    "frozen": _prop_frozen, "device": _prop_device, "usb": _prop_usb,
    "microphone": lambda p, t: _microphone(p, 190, GROUND - 30 + math.sin(t * 3) * 3, 34,
                                           "#46525C"),
    "camera": lambda p, t: _camera(p, 188, GROUND - 30 + math.sin(t * 3) * 3, 32, "#46525C"),
}

HELD = {
    "broom": _held_broom, "magnifier": _held_magnifier, "stethoscope": _held_stethoscope,
    "blocks": _held_block, "thermo_check": _held_clipboard, "battery_check": _held_clipboard,
    "watering_can": _held_watering_can, "cloth": _held_cloth,
    "photo_camera": _held_photo_camera, "book": _held_book, "newspaper": _held_newspaper,
    "dumbbells": _held_dumbbells, "teacup": _held_teacup, "wand": _held_wand,
    "easel": _held_brush,
}

WORN = {"bandage", "medal"}  # props that stay on Buddy while they tumble about
AIRBORNE = {"dangle", "falling"}
KARATE = {"karate_ready", "karate_kick", "karate_chop"}
BODY_RADIUS = 48  # roughly, for judging how near the pointer is


# -- effects around Buddy (canvas coordinates) --------------------------------

def _effects(p: QPainter, effects, t: float, cx: float, head: float) -> None:
    """`cx` is Buddy's horizontal centre, `head` the y of the top of the head."""
    for effect in effects:
        if effect in ("sweat", "sweat1"):
            spots = [(-39, 0.0), (40, 0.45), (-30, 0.75)] if effect == "sweat" else [(37, 0.0)]
            for offset, delay in spots:
                q = (t * 0.85 + delay) % 1.0
                _drop(p, cx + offset * (1 + 0.28 * q), head + 12 + q * 38, 4.6 * (1 - q * 0.35))
        elif effect == "zzz":
            for i in range(3):
                q = (t * 0.33 + i / 3) % 1.0
                color = QColor("#4A6FD0")
                color.setAlphaF(max(0.0, 1.0 - q))
                _text(p, cx + 28 + q * 36, head + 8 - q * 50, "Z", 11 + q * 13, color)
        elif effect == "dust":
            p.setPen(_pen("#A79F90", 1.2))
            p.setBrush(QColor(236, 230, 218, 225))
            spread = (t * 2.6) % 1.0
            for side in (-1, 1):
                x = cx + side * (52 + spread * 14)
                for dx, dy, r in ((0, 0, 5.5), (side * 8, -3, 4), (side * 2, -7, 3)):
                    _ellipse(p, x + dx, GROUND - 5 + dy, r * (1 - spread * 0.4), r * (1 - spread * 0.4))
        elif effect == "notes":
            # drawn as shapes: music symbols would pull in extra fonts
            for i, offset in enumerate((-72, 58, -50, 44)):
                q = (t * 0.7 + i * 0.25) % 1.0
                x = cx + offset + math.sin(q * 8 + i) * 6
                y = head + 36 - q * 58
                color = QColor(("#7A4FB5", "#D7457A", "#2F7E9E", "#E08A1E")[i])
                color.setAlpha(int(255 * min(1.0, (1 - q) * 2)))
                p.setPen(_pen(color, 2.4))
                p.drawLine(QPointF(x + 4, y), QPointF(x + 4, y - 15))
                p.drawLine(QPointF(x + 4, y - 15), QPointF(x + 11, y - 11))
                p.setPen(Qt.NoPen)
                p.setBrush(color)
                _ellipse(p, x, y, 5, 3.8)
        elif effect == "speed":
            p.setPen(_pen(QColor(110, 135, 150, 200), 2.6))
            for i, offset in enumerate((-34, -13, 12, 33)):
                q = (t * 3.2 + i * 0.29) % 1.0
                top = head - 30 - q * 26
                p.drawLine(QPointF(cx + offset, top), QPointF(cx + offset, top - 16))
        elif effect == "hearts":
            for i, offset in enumerate((-44, 46, -22, 30)):
                q = (t * 0.6 + i * 0.25) % 1.0
                sway = math.sin(q * 7 + i) * 5
                _heart(p, cx + offset + sway, head + 22 - q * 52, 5 + 4 * math.sin(math.pi * q),
                       int(255 * min(1.0, (1 - q) * 1.6)))
        elif effect == "laugh":
            for i, offset in enumerate((-82, 56)):
                if (t * 2.2 + i * 0.5) % 1.0 < 0.7:
                    _text(p, cx + offset, head + 40 - i * 14, "ha!", 15, "#C2455F")
        elif effect == "stars":
            for i in range(3):
                a = t * 3.2 + i * 2.1
                _star(p, cx + math.cos(a) * 37, head - 6 + math.sin(a) * 10, 7)
        elif effect == "sparkles":
            for i, (x, y) in enumerate(((-60, 8), (58, -6), (-46, 52), (62, 44))):
                q = (t * 1.1 + i * 0.27) % 1.0
                size = math.sin(math.pi * q) * 8
                if size > 1.5:
                    _star(p, cx + x, head + y, size, "#FFE57A", points=4, inner=0.3)
        elif effect == "tear":
            q = (t * 0.45) % 1.0
            if q < 0.7:
                _drop(p, cx - 20, head + 42 + q * 34, 3.6)
        elif effect == "puffs":
            if t % 0.68 < 0.45:
                for side in (-1, 1):
                    p.setPen(_pen("#98A4AD", 1.4))
                    p.setBrush(QColor(238, 242, 245, 235))
                    for dx, dy, r in ((0, 0, 6), (8, -4, 4.5), (-2, -8, 4)):
                        _ellipse(p, cx + side * (58 + dx), GROUND - 14 + dy, r, r)
            p.setPen(_pen("#D7263D", 3))
            vx, vy = cx + 31, head + 4
            for a, b, c in (((-8, -2), (-2, -2), (-2, -8)), ((2, -8), (2, -2), (8, -2)),
                            ((8, 2), (2, 2), (2, 8)), ((-2, 8), (-2, 2), (-8, 2))):
                p.drawLine(QPointF(vx + a[0], vy + a[1]), QPointF(vx + b[0], vy + b[1]))
                p.drawLine(QPointF(vx + b[0], vy + b[1]), QPointF(vx + c[0], vy + c[1]))
        elif effect == "exclaim":
            if t % 0.6 < 0.42:
                _text(p, cx - 55, head + 2, "!", 26, "#E5484D")
                _text(p, cx + 47, head - 4, "!", 30, "#E5484D")
        elif effect == "shiver":
            p.setPen(_pen("#6E9CD8", 2.4))
            wobble = math.sin(t * 30) * 2
            for side in (-1, 1):
                for i, y in enumerate((22, 42, 62)):
                    x = cx + side * (56 + (i % 2) * 5) + wobble
                    _curve(p, (x, head + y - 6), (x + side * 6, head + y), (x, head + y + 6))
        elif effect == "sigh":
            q = (t * 0.42) % 1.0
            alpha = int(220 * (1 - q))
            p.setPen(_pen(QColor(150, 170, 185, alpha), 1.4))
            p.setBrush(QColor(240, 246, 250, alpha))
            x, y = cx - 48 - q * 24, head + 52 - q * 8
            for dx, dy, r in ((0, 0, 7), (-9, 2, 5), (-3, -6, 5)):
                _ellipse(p, x + dx * (1 + q), y + dy, r * (0.6 + q), r * (0.6 + q))
        elif effect == "gasp":
            q = (t * 1.4) % 1.0
            p.setPen(_pen(QColor(90, 120, 140, int(220 * (1 - q))), 2.2))
            for dy in (-7, 0, 7):
                x = cx - 60 - q * 16
                p.drawLine(QPointF(x, head + 50 + dy), QPointF(x - 9, head + 50 + dy * 1.5))


# -- entry points -------------------------------------------------------------

def on_body(x: float, y: float) -> bool:
    """Is this point (canvas coordinates) over Buddy rather than beside them?"""
    return ((x - CENTER_X) / 60) ** 2 + ((y - (GROUND - 52)) / 62) ** 2 <= 1.0


def _impact(p: QPainter, t: float, slash: bool) -> None:
    """The moment of contact, beside Buddy (mirrored along with them)."""
    if slash and t < 0.75:
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen(QColor(80, 150, 220, int(230 * max(0.0, 1 - (t - 0.34) / 0.41))), 4))
        _curve(p, (150, 66), (208, 88), (194, 150))
        _curve(p, (146, 82), (188, 100), (180, 142))
    q = t - IMPACT
    if 0 <= q < 0.32:
        _star(p, 176, GROUND - 62, 14 + q * 55, "#FFE14D", points=9, inner=0.5)
        _star(p, 176, GROUND - 62, 7 + q * 25, "#FFFFFF", points=9, inner=0.5)


def paint_buddy(p: QPainter, look: Look, t: float, facing: int = 0,
                gaze: tuple[float, float] = (0.0, 0.0), mirror: bool = False,
                badges: tuple[str, ...] = (), art: QImage | None = None,
                skin: str = DEFAULT_SKIN, topper: str = DEFAULT_TOPPER) -> None:
    """Draw one frame.

    `facing` (-1, 0, 1) turns the face while walking, `gaze` (each -1 to 1)
    aims the eyes, `mirror` flips the whole scene to act toward the left,
    `badges` names devices ("camera", "microphone") that are in use, `skin`
    is Buddy's everyday colour (a health tint below overrides it when active),
    and `topper` is what sits on Buddy's head (sprout, cat ears, a bow, ...).
    """
    pose = pose_for(look.animation, look.mood, t)
    colors = skin_colors(skin) if look.tint == "normal" else TINTS.get(look.tint, TINTS["normal"])
    p.setRenderHint(QPainter.Antialiasing, True)
    p.save()
    if mirror:
        p.translate(CENTER_X * 2, 0)
        p.scale(-1, 1)

    # Practically invisible, but it makes the whole area catch the mouse so
    # hovering does not flicker in the gaps between arms and body.
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 1))
    _ellipse(p, CENTER_X, GROUND - 50, 60, 54)

    if look.animation not in AIRBORNE:
        height = max(0.0, -pose.dy)
        shadow = 46 * pose.belly * (1 - height / 90)
        p.setBrush(QColor(0, 0, 0, int(55 * (1 - height / 60))))
        _ellipse(p, CENTER_X + pose.dx, GROUND, shadow, 5)

    # Some things are juggled or blown in front of Buddy, so they are drawn last.
    if look.prop == "easel":
        _prop_easel(p, t, art)
    elif look.prop in PROPS and look.prop not in ("windows", "balls", "wand"):
        PROPS[look.prop](p, t)

    p.save()
    p.translate(CENTER_X + pose.dx, GROUND + pose.dy)
    p.rotate(pose.tilt + gaze[0] * 3)  # lean in toward whatever is being watched
    for foot in (pose.left_foot,) if pose.kick else (pose.left_foot, pose.right_foot):
        _foot(p, foot, colors)
    p.save()
    p.scale(pose.sx, pose.sy)
    p.translate(0, BODY_Y)

    draw_topper(p, topper, pose.droop)

    gradient = QRadialGradient(QPointF(-14, -18), 78)
    gradient.setColorAt(0.0, QColor(colors[0]))
    gradient.setColorAt(0.75, QColor(colors[1]))
    gradient.setColorAt(1.0, QColor(colors[1]).darker(112))
    p.setPen(_pen(colors[2], 2.6))
    p.setBrush(QBrush(gradient))
    p.drawPath(_body_path(pose.belly))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 80))
    _ellipse(p, 0, 22, 24 * pose.belly, 15)

    p.save()
    p.translate(facing * 7 + gaze[0] * 5, gaze[1] * 3.5)
    if look.tint != "pale":
        p.setPen(Qt.NoPen)
        p.setBrush(CHEEK)
        size = (11, 8) if pose.cheeks == "puffed" else (7.5, 4.5)
        for side in (-1, 1):
            _ellipse(p, side * 27, 5, *size)
    for side in (-1, 1):
        _eye(p, side * 15.5, side, pose.eyes, t, colors[1], gaze)
    if pose.brows:
        _brows(p, pose.brows)
    _mouth(p, pose.mouth, pose.mouth_open)
    p.restore()

    if look.animation in KARATE:
        _headband(p, t)
    if look.animation == "paint":
        _beret(p)
    if look.prop == "bandage":
        _bandage(p)
        p.setPen(_pen("#8FA7C4", 1.8))  # dark circles under tired eyes
        for side in (-1, 1):
            _curve(p, (side * 9, 1), (side * 15, 5), (side * 21, 1))
    if look.prop == "medal":
        _medal(p)

    _arm(p, -1, pose.left_hand, pose.belly, colors, False)
    _arm(p, 1, pose.right_hand, pose.belly, colors, pose.pointing)
    if look.prop == "fan":
        _hand_fan(p, pose.right_hand, t)
    if look.prop in HELD:
        HELD[look.prop](p, pose, t)
    p.restore()  # back to unsquashed coordinates, floor at 0
    if pose.kick:
        hip, foot = QPointF(14, -17), QPointF(*pose.kick)
        p.setPen(_pen(colors[2], 15))
        p.drawLine(hip, foot)
        p.setPen(_pen(colors[1], 10.5))
        p.drawLine(hip, foot)
        p.setPen(_pen(colors[2], 2.2))
        p.setBrush(QColor(colors[1]).darker(108))
        _ellipse(p, foot.x() + 3, foot.y(), 9, 13)
    p.restore()

    if look.prop in ("windows", "balls", "wand"):
        PROPS[look.prop](p, t)
    head = GROUND + pose.dy + (BODY_Y - 42) * pose.sy
    _effects(p, pose.effects, t, CENTER_X + pose.dx, head)
    if "impact" in pose.effects:
        _impact(p, t, "slash" in pose.effects)
    p.restore()  # end of mirroring: lettering must read the right way round
    if "photo" in pose.effects:
        _photo_print(p, t)
    if "flash" in pose.effects:
        _photo_flash(p, t, CENTER_X)
        _text(p, CENTER_X - 30, 36 - t * 12, "CLICK!", 21, "#2C4A63")
    if "countdown" in pose.effects and t < 1.9:
        number = str(3 - min(2, int(t / 0.633)))
        size = 30 - (t % 0.633) * 14
        _text(p, CENTER_X - size * 0.28, 40, number, size, "#C0182B")
    if badges:
        _badges(p, badges, t)
    if "hiyah" in pose.effects:
        _text(p, CENTER_X - 36, 36 - math.sin(t * 9) * 3, "HI-YAH!", 21, "#C0182B")


def render(look: Look, t: float, scale: float = 1.0, skin: str = DEFAULT_SKIN,
          topper: str = DEFAULT_TOPPER) -> QPixmap:
    pixmap = QPixmap(int(WIDTH * scale), int(HEIGHT * scale))
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.scale(scale, scale)
    paint_buddy(painter, look, t, skin=skin, topper=topper)
    painter.end()
    return pixmap


def head_icon(mood: str = "content", tint: str = "normal", size: int = 64,
             skin: str = DEFAULT_SKIN, topper: str = DEFAULT_TOPPER) -> QPixmap:
    """A close-up for the tray and window icons."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.scale(size / 100, size / 100)
    p.translate(50, 56)
    p.scale(1.04, 1.0)
    colors = skin_colors(skin) if tint == "normal" else TINTS.get(tint, TINTS["normal"])
    eyes, mouth, brows, droop = FACES.get(mood, FACES["content"])
    draw_topper(p, topper, droop * 0.6)
    p.setPen(_pen(colors[2], 4))
    p.setBrush(QColor(colors[1]))
    p.drawPath(_body_path(1.0))
    p.translate(0, 3)
    p.scale(1.2, 1.2)
    for side in (-1, 1):
        _eye(p, side * 15.5, side, eyes, 0.0, colors[1])
    if brows:
        _brows(p, brows)
    _mouth(p, mouth, 1.0)
    p.end()
    return pixmap
