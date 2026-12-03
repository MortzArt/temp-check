#!/usr/bin/env python3
"""
Draws the motion of Temp Check's mood faces: one animation file for the front display, 72x16 at 25 fps.

    src/animations/moods.anim
        idle_1 .. idle_5     loops     the face at rest, on the home screen and in the picker
        enter_1 .. enter_5   one-shot  the face popping in when the wheel lands on that mood; ends on idle_N's frame 0
        saved_1 .. saved_5   one-shot  the face's answer to being saved; ends on idle_N's frame 0
        none                 loop      the grey "?" face, before today is logged
        ask                  loop      the "?" face calling for attention at reminder time; starts on none's frame 0
    tools/sheets/            every section enlarged, as sheets and GIFs, to look at without a bar (not committed)

Nothing is read from disk to draw: every pixel is computed here and the one random part (the confetti) uses a fixed
seed, so two runs give identical files. The faces are the ones of tools/make_faces.py, pixel for pixel, at the same
spot: x 1..15, y 0..14. The script compares its resting frames with src/images/mood_*.png to prove it.

Everything is drawn in x 0..17; from x 18 on every frame is transparent, that is where the app writes its words.
Pixels are fully opaque or fully transparent, in a small set of flat colours.

Run it from anywhere with the project's Python (3.14 + Pillow):

    ../../.tools/venv/bin/python tools/make_motion.py

The file is packed with the firmware's own encoder (scripts/seq2anim.py). FIRMWARE points at a copy of
busybar-firmware; without it the copy in <busybar>/.tools is used.
"""

import hashlib
import json
import os
import random
import struct
import sys
import tempfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
APP = HERE.parent
FIRMWARE = Path(os.environ.get("FIRMWARE", Path(__file__).resolve().parents[3] / ".tools/busybar-firmware"))
SHEETS = HERE / "sheets"
TARGET = APP / "src/animations/moods.anim"

W, H = 72, 16
FPS = 25
TEXT_X = 18  # from this column on nothing is ever lit
BUDGET = 70_000  # bytes

SIZE = 15  # the face's diameter at rest
HOME_X, HOME_Y = 1, 0  # its top left corner at rest
FLOOR = HOME_Y + SIZE  # the line it stands on: squashes keep their feet here


def rgb(hex_color):
    """An opaque colour from '#RRGGBB'."""
    red, green, blue = bytes.fromhex(hex_color.lstrip("#"))
    return (red, green, blue, 255)


SKIN = {1: rgb("#FF3B30"), 2: rgb("#FF8A00"), 3: rgb("#FFD000"), 4: rgb("#9BE000"), 5: rgb("#00D26A"), 0: rgb("#5A5A64")}
INK = rgb("#000000")  # eyes and mouths: LEDs switched off, but opaque, so nothing shows through a face
WHITE = rgb("#FFFFFF")
TEAR = rgb("#3CA0FF")
CREAM = rgb("#FFF2A6")
GOLD = rgb("#FFD000")
BLUSH = rgb("#FFB8D8")
ASK_SKIN = rgb("#7C7C8A")  # the "?" face lit up while it calls
CONFETTI = [rgb("#FFFFFF"), rgb("#FFE040"), rgb("#FF5FA8"), rgb("#40D0FF"), rgb("#FF9A30"), rgb("#C080FF")]


class Bitmap:
    """One frame, kept as its lit pixels: {(x, y): colour}. Everything else is transparent."""

    def __init__(self):
        self.lit = {}

    def plot(self, x, y, colour):
        """Lights one pixel; off the display nothing happens (that is how things clip at the edges)."""
        if 0 <= x < W and 0 <= y < H:
            self.lit[(x, y)] = colour

    def picture(self):
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        for at, colour in self.lit.items():
            im.putpixel(at, colour)
        return im

    def __eq__(self, other):
        return self.lit == other.lit


# ------------------------------------------------------------------------------------------------------ the faces
#
# A face is a disc of its mood's colour with features on top. Features are lists of (x, y) in the 15x15 grid of the
# resting face, exactly the pixels of tools/make_faces.py.


def span(y, x0, x1):
    return [(x, y) for x in range(x0, x1 + 1)]


def at(y, *xs):
    return [(x, y) for x in xs]


def block(x, y):
    return [(x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)]


EYE_L, EYE_R = (4, 5), (9, 5)  # the top left corner of each 2x2 eye


def eye(kind, corner):
    """One eye: open (2x2), shut (its lower line), arc (shut and smiling), peak (the ^ of Great)."""
    x, y = corner
    if kind == "open":
        return block(x, y)
    if kind == "shut":
        return [(x, y + 1), (x + 1, y + 1)]
    if kind == "arc":
        return [(x - 1, y + 1), (x, y), (x + 1, y), (x + 2, y + 1)]
    if kind == "peak":
        centre = x if corner == EYE_L else x + 1  # Great's ^ ^ sit one pixel further apart than the square eyes
        return [(centre - 1, y), (centre, y - 1), (centre + 1, y)]
    raise ValueError(kind)


MOUTH = {
    "deep_frown": span(9, 5, 9) + at(10, 4, 10) + at(11, 3, 11),  # Awful
    "frown": span(10, 5, 9) + at(11, 4, 10),  # Bad
    "flat": span(10, 4, 10),  # Okay
    "smile": at(9, 3, 11) + at(10, 4, 10) + span(11, 5, 9),  # Good
    "grin": span(9, 3, 11) + span(10, 4, 10) + span(11, 5, 9),  # Great: wide open
    "soft": span(10, 5, 9),  # a short straight line: a frown let go
    "pleased": at(9, 3, 11) + span(10, 4, 10),  # the straight mouth with its corners turned up
    "laugh": span(9, 3, 11) + span(10, 3, 11) + span(11, 4, 10) + span(12, 5, 9),  # the grin, a row deeper
}
BROWS = {"sad": at(3, 3, 11) + at(2, 4, 10), "eased": at(3, 3, 4, 10, 11)}
REST = {  # each mood's resting look
    1: dict(eyes="open", mouth="deep_frown", brows="sad"),
    2: dict(eyes="open", mouth="frown"),
    3: dict(eyes="open", mouth="flat"),
    4: dict(eyes="open", mouth="smile"),
    5: dict(eyes="peak", mouth="grin"),
}
TEAR_REST = [(11, 7), (11, 8), (10, 8)]

# The question mark of the "?" face, leaning: 0 is upright; 1 and 2 lean right, -1 and -2 left (top first, dot last).
QUESTION = {
    0: span(3, 6, 8) + at(4, 5, 9) + at(5, 9) + at(6, 8) + at(7, 7) + at(8, 7) + at(10, 7),
    1: span(3, 7, 9) + at(4, 6, 10) + at(5, 10) + at(6, 9) + at(7, 8) + at(8, 7) + at(10, 7),
    2: span(3, 7, 9) + at(4, 6, 10) + at(5, 10) + at(6, 9) + at(7, 8) + at(8, 7) + at(10, 6),
    -1: span(3, 5, 7) + at(4, 4, 8) + at(5, 8) + at(6, 7) + at(7, 7) + at(8, 7) + at(10, 7),
    -2: span(3, 5, 7) + at(4, 4, 8) + at(5, 8) + at(6, 7) + at(7, 7) + at(8, 7) + at(10, 8),
}


def disc(w, h, left, top):
    """The pixels of a w x h ellipse; 15x15 is the disc of make_faces.py."""
    cx, cy, rx, ry = left + w / 2, top + h / 2, w / 2 - 0.1, h / 2 - 0.1
    return {
        (x, y)
        for y in range(top, top + h)
        for x in range(left, left + w)
        if ((x + 0.5 - cx) / rx) ** 2 + ((y + 0.5 - cy) / ry) ** 2 <= 1
    }


def moved(cells, size, scaled, start):
    """
    Where a feature goes when the face is `scaled` px across instead of `size`: it keeps its shape, pixel for pixel,
    and only its middle moves, in proportion. Scaling the pixels themselves would merge a frown's two rows into a line.
    Returns the offset that turns grid coordinates into display coordinates along one axis.
    """
    middle = (min(cells) + max(cells) + 1) / 2
    return round(start + scaled / 2 + (middle - size / 2) * scaled / size - middle)


def face(
    mood,
    w=SIZE,
    h=SIZE,
    dx=0,
    dy=0,
    eyes=None,
    mouth=None,
    brows=None,
    look=(0, 0),
    nod=0,
    mouth_dx=0,
    tear=TEAR_REST,
    lean=0,
    skin=None,
    mark=WHITE,
    bare=False,
    over=(),
):
    """
    One frame with a face in it.

    w, h    the disc's size; it stays centred on the resting face and keeps its feet on the floor
    dx, dy  moves the whole face
    eyes    a kind of eye() for both, or a pair (left, right); look moves them, nod moves every feature down
    tear    Awful's tear, as grid pixels (it may leave the disc), or None
    lean    the "?" face: which QUESTION to draw, in the colour `mark`
    bare    no features at all (the first frame of a pop-in is too small for them)
    over    (x, y, colour) display pixels drawn last: sparkles, confetti, the heart
    """
    frame = Bitmap()
    left = HOME_X + (SIZE - w) // 2 + dx
    top = FLOOR - h + dy
    shape = disc(w, h, left, top)
    for x, y in shape:
        frame.plot(x, y, skin or SKIN[mood])

    def put(cells, colour, clip=True):
        ox = moved([x for x, _ in cells], SIZE, w, left)
        oy = moved([y for _, y in cells], SIZE, h, top)
        for x, y in cells:
            if not clip or (x + ox, y + oy) in shape:
                frame.plot(x + ox, y + oy, colour)

    if not bare:
        if mood == 0:
            put([(x, y + nod) for x, y in QUESTION[lean]], mark)
        else:
            rest = REST[mood]
            kinds = eyes or rest["eyes"]
            kinds = (kinds, kinds) if isinstance(kinds, str) else kinds
            pair = []
            for kind, corner in zip(kinds, (EYE_L, EYE_R)):
                pair += [(x + look[0], y + look[1] + nod) for x, y in eye(kind, corner)]
            put(pair, INK)
            put([(x + mouth_dx, y + nod) for x, y in MOUTH[mouth or rest["mouth"]]], INK)
            arch = BROWS.get(brows if brows is not None else rest.get("brows", ""))
            if arch:
                put([(x, y + nod) for x, y in arch], INK)
            if mood == 1 and tear:
                put([(x, y + nod) for x, y in tear], TEAR, clip=False)
    for x, y, colour in over:
        frame.plot(x, y, colour)
    return frame


class Reel:
    """A section being built: frames in order, each pose held for a number of frames."""

    def __init__(self, mood):
        self.mood, self.frames = mood, []

    def add(self, count=1, **pose):
        self.frames += [face(self.mood, **pose)] * count
        return self

    def each(self, poses):
        for pose in poses:
            self.add(**pose)
        return self


def blink(reel, count=4, **pose):
    return reel.add(count, eyes="shut", **pose)


# ------------------------------------------------------------------------------------------------------- effects


def twinkle(x, y, size, core=WHITE, arm=CREAM):
    """A sparkle centred on x, y: 0 a point, 1 a small plus, 2 a tall star, -1 a fading point."""
    if size < 0:
        return [(x, y, arm)]
    cells = [(x, y, core)]
    if size >= 1:
        cells += [(x - 1, y, arm), (x + 1, y, arm), (x, y - 1, arm), (x, y + 1, arm)]
    if size >= 2:
        cells += [(x, y - 2, arm), (x, y + 2, arm)]
    return cells


def twinkling(x, y, start, sizes=(0, 0, 1, 1, 2, 2, 1, 1, 0, -1), **colours):
    """{frame: pixels} of a sparkle that opens and closes, one size per frame from `start`."""
    return {start + i: twinkle(x, y, size, **colours) for i, size in enumerate(sizes)}


def overlay(*layers):
    """Merges {frame: pixels} layers into one."""
    out = {}
    for layer in layers:
        for frame, cells in layer.items():
            out.setdefault(frame, []).extend(cells)
    return out


HEART = [".p.p.", "pwppp", "ppppp", ".ppp.", "..p.."]


def heart(x, y, art=HEART):
    """A pale heart with its top left corner at x, y, ringed with unlit pixels so it stands off the red face."""
    cells, body = [], set()
    for j, row in enumerate(art):
        for i, key in enumerate(row):
            if key != ".":
                body.add((x + i, y + j))
                cells.append((x + i, y + j, WHITE if key == "w" else BLUSH))
    ring = {(bx + ox, by + oy) for bx, by in body for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1))} - body
    return [(rx, ry, INK) for rx, ry in sorted(ring) if rx < TEXT_X] + cells


def confetti(first, last, seed=5, count=16):
    """{frame: pixels} of paper bits thrown up from under the face at `first`, all landed or gone by `last`."""
    rng = random.Random(seed)
    bits = []
    for i in range(count):
        side = -1 if i % 2 else 1
        bits.append(
            dict(
                x=8.5 + side * rng.uniform(0.5, 3.0),
                y=13.0,
                vx=side * rng.uniform(0.25, 1.15),
                vy=-rng.uniform(1.5, 2.9),
                colour=CONFETTI[i % len(CONFETTI)],
                life=rng.randint(13, last - first),
            )
        )
    frames = {}
    for age in range(last - first + 1):
        cells = []
        for bit in bits:
            if age < bit["life"] and bit["y"] < H:
                cells.append((min(TEXT_X - 1, max(0, round(bit["x"]))), round(bit["y"]), bit["colour"]))
            bit["x"] += bit["vx"]
            bit["y"] += bit["vy"]
            bit["vy"] += 0.3
            bit["vx"] *= 0.93
            if not 0 <= bit["x"] <= TEXT_X - 1:  # the words' side is a wall
                bit["vx"] = -bit["vx"]
                bit["x"] = min(TEXT_X - 1.0, max(0.0, bit["x"]))
        frames[first + age] = cells
    return frames


# ------------------------------------------------------------------------------------------------- the sections
#
# Every loop opens with a still hold of the resting face and closes on it, so the one-shots that end on a loop's
# first frame join it without a seam, however late the app swaps the section.


def idle(mood):
    r = Reel(mood)
    if mood == 1:
        # Awful: the tear lets go, rolls down the cheek, drips off the chin; a hard blink; a new tear wells up.
        r.add(14)
        blink(r)
        r.add(10)
        roll = [
            ([(11, 8), (11, 9)], 5),
            ([(12, 9), (12, 10)], 5),
            ([(12, 10), (12, 11)], 4),
            ([(12, 11), (12, 12)], 4),
            ([(12, 12), (12, 13)], 2),
            ([(12, 13), (12, 14)], 1),
            ([(12, 14), (12, 15)], 1),
            ([(12, 15)], 1),
        ]
        for tear, count in roll:
            r.add(count, tear=tear)
        r.add(6, tear=None)
        blink(r, 5, tear=None)
        r.add(10, tear=None)
        r.add(6, tear=[(11, 7)])
        r.add(6, tear=[(11, 7), (11, 8)])
        r.add(16)
    elif mood == 2:
        # Bad: a blink, then a sigh: a small breath in, and the whole face sinks a pixel with heavy lids.
        r.add(16)
        blink(r)
        r.add(22)
        r.add(6, nod=-1)
        r.add(1)
        r.add(2, nod=1, eyes="shut")
        r.add(22, dy=1, eyes="shut")
        r.add(2, nod=1, eyes="shut")
        r.add(25)
    elif mood == 3:
        # Okay: a blink, a look to the left, a shorter look to the right, another blink.
        r.add(12)
        blink(r)
        r.add(18)
        r.add(18, look=(-1, 0))
        r.add(6)
        r.add(14, look=(1, 0))
        r.add(10)
        blink(r)
        r.add(14)
    elif mood == 4:
        # Good: a blink, a pleased wiggle of the head (eyes one way, smile the other), a quick double blink.
        r.add(18)
        blink(r)
        r.add(22)
        r.add(6, look=(-1, 0), mouth_dx=1)
        r.add(2)
        r.add(6, look=(1, 0), mouth_dx=-1)
        r.add(2)
        r.add(4, look=(-1, 0), mouth_dx=1)
        r.add(12)
        blink(r, 3)
        r.add(2)
        blink(r, 3)
        r.add(15)
    elif mood == 5:
        # Great: two soft bounces and three sparkles around it.
        fx = overlay(twinkling(16, 2, 26), twinkling(16, 11, 47, sizes=(0, 0, 1, 1, 0, -1)), twinkling(1, 13, 78, sizes=(0, 0, 1, 1, 1, 0, -1)))
        bounce = [dict(nod=1)] * 2 + [dict(dy=1)] * 3 + [dict(nod=1)] + [dict(nod=-1)] * 2
        poses = [{}] * 14 + bounce + [{}] * 38 + bounce + [{}] * 32
        r.each({**pose, "over": fx.get(i, ())} for i, pose in enumerate(poses))
    return r.frames


def enter(mood):
    """The pop-in: a blob of the mood's colour swells, overshoots tall, lands in a squash and settles."""
    r = Reel(mood)
    r.add(w=9, h=9, dy=-3, bare=True)
    r.add(w=13, h=13, dy=-1)
    r.add(w=13, h=16, dy=1)
    r.add(w=15, h=15)
    r.add(2, w=17, h=13)
    r.add(nod=-1)
    r.add()
    return r.frames


def saved(mood):
    r = Reel(mood)
    if mood == 1:
        # Awful: a heart floats up, rests against the wet cheek, and drifts on. The eyes find it, shut while it is
        # there (the tear is gone, brow and mouth let go), then follow it out.
        path = [(13, 15), (13, 13), (13, 11), (13, 10), (13, 9), (13, 8), (13, 7)]  # up from the floor
        path += [(12, 6)] * 3 + [(12, 5)] * 3  # against the cheek
        path += [(12, 4), (13, 3), (13, 2), (13, 0), (13, -1), (13, -2), (13, -3), (13, -4), (13, -5)]  # and away
        for i in range(34):
            pose = {}
            if 2 <= i < 2 + len(path):
                pose["over"] = heart(*path[i - 2])
            if 4 <= i < 9:
                pose.update(look=(1, 1))
            elif 9 <= i < 16:
                pose.update(eyes="shut")
            elif 16 <= i < 22:
                pose.update(look=(1, -1))
            if 9 <= i < 28:
                pose.update(tear=None, brows="eased", mouth="frown")
            if 11 <= i < 26:
                pose.update(brows="", mouth="soft")
            if 28 <= i < 30:
                pose.update(tear=[(11, 7)])
            elif 30 <= i < 32:
                pose.update(tear=[(11, 7), (11, 8)])
            r.add(**pose)
    elif mood == 2:
        # Bad: two slow nods with the eyes shut, the frown let go for a moment.
        r.add(2)
        r.add(2, nod=1, eyes="shut")
        r.add(7, nod=1, dy=1, eyes="shut")
        r.add(2, nod=1, eyes="shut", mouth="soft")
        r.add(4, eyes="shut", mouth="soft")
        r.add(2, nod=1, eyes="shut", mouth="soft")
        r.add(4, nod=1, dy=1, eyes="shut", mouth="soft")
        r.add(2, nod=1, eyes="shut", mouth="soft")
        r.add(5, mouth="soft")
        r.add(4)
    elif mood == 3:
        # Okay: a firm nod, then a wink with the corners of the mouth turned up and a glint beside the eye.
        fx = twinkling(16, 3, 13, sizes=(0, 1, 1, 2, 2, 1, 1, 0, -1))
        poses = [{}] + [dict(nod=-1)] * 2 + [dict(nod=1)] + [dict(nod=1, dy=1)] * 4 + [dict(nod=1)] + [{}] + [dict(nod=-1)] * 2
        poses += [dict(eyes=("open", "shut"), mouth="pleased")] * 12 + [dict(mouth="pleased")] * 3 + [{}] * 7
        r.each({**pose, "over": fx.get(i, ())} for i, pose in enumerate(poses))
    elif mood == 4:
        # Good: two happy nods with smiling eyes and a sparkle at the top right.
        fx = overlay(twinkling(16, 2, 9), twinkling(0, 12, 17, sizes=(0, 1, 1, 0, -1)))
        happy = dict(eyes="arc")
        poses = [dict(nod=-1)] * 2 + [dict(nod=1, **happy)] + [dict(nod=1, dy=1, **happy)] * 4 + [dict(nod=1, **happy)]
        poses += [happy] + [dict(nod=-1, **happy)] * 3 + [dict(nod=1, **happy)] + [dict(nod=1, dy=1, **happy)] * 3
        poses += [dict(nod=1, **happy)] + [happy] + [dict(nod=-1, **happy)] * 3 + [happy] * 4 + [{}] * 8
        r.each({**pose, "over": fx.get(i, ())} for i, pose in enumerate(poses))
    elif mood == 5:
        # Great: a crouch, a jump out of the top of the display, confetti, a landing and a small second hop.
        fx = overlay(confetti(4, 27), twinkling(16, 2, 13, sizes=(0, 1, 2, 2, 1, 0, -1)), twinkling(0, 3, 16, sizes=(0, 1, 1, 0, -1)))
        poses = [{}] + [dict(w=17, h=13)] * 2 + [dict(w=17, h=12)]
        poses += [dict(w=13, h=16, dy=-1, mouth="laugh")]
        poses += [dict(dy=d, mouth="laugh") for d in (-3, -5, -6, -6, -5, -3)]
        poses += [dict(w=13, h=16, dy=0, mouth="laugh")] + [dict(w=17, h=13, mouth="laugh")] * 2
        poses += [dict(mouth="laugh", dy=d) for d in (0, -2, -3, -2, 0)] + [dict(w=17, h=14)] + [dict(mouth="laugh")] * 2 + [dict(nod=-1)] * 2
        poses += [{}] * 10
        r.each({**pose, "over": fx.get(i, ())} for i, pose in enumerate(poses))
    return r.frames


def none():
    """The "?" face: the question mark leans to one side, then to the other, its dot following late."""
    r = Reel(0)
    r.add(12)
    r.add(2, lean=1)
    r.add(14, lean=2)
    r.add(2, lean=1)
    r.add(6)
    r.add(2, lean=-1)
    r.add(14, lean=-2)
    r.add(2, lean=-1)
    r.add(10)
    return r.frames


def rays(phase):
    """Short strokes off the top corners of the "?" face, like a bell being rung."""
    marks = [[(1, 1), (0, 0), (16, 1), (17, 0)], [(0, 3), (2, 0), (17, 3), (15, 0)]][phase]
    return [(x, y, GOLD) for x, y in marks]


def ask():
    """The "?" face rings: a crouch, a hop, a landing, a quick shake with the question mark lit up; then a breath."""
    r = Reel(0)
    lit_up = dict(skin=ASK_SKIN, mark=GOLD)
    r.add(2)
    r.add(2, w=17, h=13)
    r.add(w=13, h=16, **lit_up)
    r.add(dy=-2, **lit_up)
    r.add(2, dy=-3, **lit_up)
    r.add(dy=-2, **lit_up)
    r.add(2, w=17, h=13, **lit_up)
    for i, shift in enumerate((-1, 1, -1, 1)):
        r.add(2, dx=shift, lean=2 if shift > 0 else -2, over=rays(i % 2), **lit_up)
    r.add(2, mark=GOLD)
    r.add(10)
    return r.frames


ONE_SHOT = ("enter_", "saved_")


def sections():
    named = [(f"idle_{m}", idle(m)) for m in range(1, 6)]
    named += [(f"enter_{m}", enter(m)) for m in range(1, 6)]
    named += [(f"saved_{m}", saved(m)) for m in range(1, 6)]
    named += [("none", none()), ("ask", ask())]
    return named


# ----------------------------------------------------------------------------------------------------- the contract

LENGTHS = {"idle_": (50, 100), "enter_": (6, 10), "saved_": (30, 40), "none": (50, 75), "ask": (25, 38)}


def check(named):
    """Everything the app relies on; any slip stops the script before a file is written."""
    by_name = dict(named)
    expected = [f"{kind}_{m}" for kind in ("idle", "enter", "saved") for m in range(1, 6)] + ["none", "ask"]
    assert [name for name, _ in named] == expected, "section names"
    for name, part in named:
        low, high = next(span for prefix, span in LENGTHS.items() if name.startswith(prefix))
        assert low <= len(part) <= high, f"{name}: {len(part)} frames, wanted {low}..{high}"
        for i, frame in enumerate(part):
            assert frame.lit, f"{name} frame {i} is empty"
            for (x, y), colour in frame.lit.items():
                assert x < TEXT_X, f"{name} frame {i} lights ({x}, {y}), where the words go"
                assert colour[3] == 255, f"{name} frame {i}: a half transparent pixel"
                assert colour == INK or max(colour[:3]) >= 96, f"{name} frame {i}: {colour} is too dim to see"
        if not name.startswith(ONE_SHOT):
            assert part[-1] == part[0], f"{name} does not close its loop"
    for m in range(1, 6):
        first = by_name[f"idle_{m}"][0]
        assert by_name[f"idle_{m}"][:10] == [first] * 10, f"idle_{m} must open with a still hold"
        assert by_name[f"enter_{m}"][-1] == first, f"enter_{m} must end on idle_{m}'s first frame"
        assert by_name[f"saved_{m}"][-1] == first, f"saved_{m} must end on idle_{m}'s first frame"
    assert by_name["ask"][0] == by_name["none"][0], "ask must start on none's first frame"

    # The resting faces are the pictures of make_faces.py, at x 1, y 0.
    for key, name in [(1, "idle_1"), (2, "idle_2"), (3, "idle_3"), (4, "idle_4"), (5, "idle_5"), ("none", "none")]:
        source = APP / f"src/images/mood_{key}.png"
        if not source.exists():
            continue
        old = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        old.paste(Image.open(source).convert("RGBA"), (HOME_X, HOME_Y))
        assert by_name[name][0].picture().tobytes() == old.tobytes(), f"{name} frame 0 is not {source.name}"


# ----------------------------------------------------------------------------------------------------- output


def encode(frames, parts, target):
    """Packs frames and their (name, first, last) sections with the firmware's encoder; returns the size in bytes."""
    scripts = FIRMWARE / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    try:
        from seq2anim import BSBAnimConverter
    except ImportError as problem:
        raise SystemExit(f"Cannot import seq2anim from {scripts}: {problem}. Point FIRMWARE at a busybar-firmware checkout.")
    meta = {"fps": FPS, "color_mode": "argb8888", "sections": [{"name": n, "start": a, "end": b} for n, a, b in parts]}
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="temp-check-frames-") as scratch:
        folder = Path(scratch)
        (folder / "meta.json").write_text(json.dumps(meta))
        for index, frame in enumerate(frames):
            frame.picture().save(folder / f"frame_{index}.png")
        BSBAnimConverter().convert_dir(folder, target)
    return target.stat().st_size


def read_back(target, frame_count, parts):
    """Reads the packed file's header and section table and checks them against what was meant."""
    data = target.read_bytes()
    head = "<8s BBBB HHBB II II"
    sig, _flags, width, height, mode, _mm, _mp, fps, _pad, _sl, _fl, section_count, frames = struct.unpack_from(head, data)
    assert (sig, width, height, mode, fps, frames) == (b"bicycle1", W, H, 2, FPS, frame_count)
    found, offset = [], struct.calcsize(head)
    for _ in range(section_count):
        start, end, _offs = struct.unpack_from("<III", data, offset)
        stop = data.index(b"\0", offset + 12)
        found.append((data[offset + 12 : stop].decode(), start, end))
        offset = stop + 1
    assert found == [("default", 0, frame_count - 1)] + parts, found  # the encoder adds "default" itself


GUTTER = 4
GROUND = (40, 40, 60)
WINDOW = (0, 0, 20, H)  # the part of the display the review sheets show


def tile(frame, zoom=1, window=None):
    """A frame as it looks on the unlit display, optionally cut to a window and enlarged."""
    lit = frame.picture()
    seen = Image.new("RGB", lit.size, (0, 0, 0))
    seen.paste(lit, mask=lit)
    if window:
        seen = seen.crop(window)
    return seen.resize((seen.width * zoom, seen.height * zoom), Image.NEAREST) if zoom != 1 else seen


def contact_sheet(frames, target, zoom=6, columns=FPS, window=None):
    """A section as one picture: its frames in reading order, `columns` to a line (25 is a line per second)."""
    tiles = [tile(frame, zoom, window) for frame in frames]
    step_x, step_y = tiles[0].width + GUTTER, tiles[0].height + GUTTER
    board = Image.new("RGB", (columns * step_x, -(-len(tiles) // columns) * step_y), GROUND)
    for index, picture in enumerate(tiles):
        line, column = divmod(index, columns)
        board.paste(picture, (column * step_x, line * step_y))
    board.save(target)


def distance_sheet(named, target):
    """Every section at 1x and 2x, a line each: how it reads from across the room."""
    longest = max(len(part) for _, part in named)
    step = WINDOW[2] + 1
    board = Image.new("RGB", (longest * step * 2, len(named) * (H * 3 + 6)), GROUND)
    for line, (_, part) in enumerate(named):
        y = line * (H * 3 + 6)
        for i, frame in enumerate(part):
            board.paste(tile(frame, 1, WINDOW), (i * step, y))
            if i * step * 2 < board.width:
                board.paste(tile(frame, 2, WINDOW), (i * step * 2, y + H + 2))
    board.save(target)


def changes(part, loop):
    """How many pixels change from each frame to the next, as one compact line ('.' is a still frame)."""
    pairs = list(zip(part, part[1:])) + ([(part[-1], part[0])] if loop else [])
    counts = [sum(1 for at in set(a.lit) | set(b.lit) if a.lit.get(at) != b.lit.get(at)) for a, b in pairs]
    return "".join("." if n == 0 else "abcdefghijklmnopqrstuvwxyz"[min(25, (n - 1) // 4)] for n in counts)


def main():
    named = sections()
    check(named)

    frames, parts = [], []
    for name, part in named:
        parts.append((name, len(frames), len(frames) + len(part) - 1))
        frames += part
    size = encode(frames, parts, TARGET)
    read_back(TARGET, len(frames), parts)
    assert size < BUDGET, f"{TARGET.name} is {size} bytes, over the budget of {BUDGET}"

    digest = hashlib.sha256(TARGET.read_bytes()).hexdigest()[:16]
    print(f"{TARGET.relative_to(APP)}: {W}x{H}, {FPS} fps, {len(frames)} frames, {size} bytes, sha256 {digest}")
    with tempfile.TemporaryDirectory(prefix="temp-check-size-") as scratch:
        for (name, first, last), (_, part) in zip(parts, named):
            once = name.startswith(ONE_SHOT)
            alone = encode(part, [], Path(scratch) / f"{name}.anim")
            print(f"  {name:<8} frames {first:>3}..{last:<3} {len(part):>3} frames {len(part) * 1000 // FPS:>5} ms  {'one-shot' if once else 'loop':<8} ~{alone:>5} bytes  {changes(part, not once)}")

    # Sheets: whole frames at 6x, a line per second; the face's corner alone, 12 to a line; everything at 1x and 2x;
    # and each section as a GIF at its real speed.
    SHEETS.mkdir(parents=True, exist_ok=True)
    for name, part in named:
        contact_sheet(part, SHEETS / f"moods-{name}.png")
        contact_sheet(part, SHEETS / f"review-{name}.png", zoom=6, columns=12, window=WINDOW)
        moving = [tile(frame, 8, WINDOW) for frame in part]
        moving[0].save(SHEETS / f"moods-{name}.gif", save_all=True, append_images=moving[1:], duration=1000 // FPS, loop=0)
    distance_sheet(named, SHEETS / "review-distance.png")
    contact_sheet([part[0] for _, part in named], SHEETS / "review-first-frames.png", zoom=8, columns=17, window=WINDOW)


if __name__ == "__main__":
    main()
