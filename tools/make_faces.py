"""Draws the mood faces as 15x15 PNGs into src/images/ (stdlib only).

Run from the project folder: python3 tools/make_faces.py
"""
import struct
import sys
import zlib
from pathlib import Path

SIZE = 15
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "src/images")

# Face color per mood (1 Awful .. 5 Great); "none" is today before anything is logged.
COLORS = {
    1: (255, 59, 48),
    2: (255, 138, 0),
    3: (255, 208, 0),
    4: (155, 224, 0),
    5: (0, 210, 106),
    "none": (90, 90, 100),
}
INK = (0, 0, 0)
TEAR = (60, 160, 255)

# Features drawn over the disc: (x, y) pixels. Eyes are 2x2 unless a face draws its own.
EYES = [(4, 5), (5, 5), (4, 6), (5, 6), (9, 5), (10, 5), (9, 6), (10, 6)]


def row(y, *xs):
    return [(x, y) for x in xs]


def span(y, x0, x1):
    return [(x, y) for x in range(x0, x1 + 1)]


FEATURES = {
    # Sad brows lifted toward the middle, a deep frown and a tear.
    1: EYES + row(3, 3, 11) + row(2, 4, 10) + span(9, 5, 9) + row(10, 4, 10) + row(11, 3, 11),
    2: EYES + span(10, 5, 9) + row(11, 4, 10),
    3: EYES + span(10, 4, 10),
    4: EYES + row(9, 3, 11) + row(10, 4, 10) + span(11, 5, 9),
    # Happy squint (^ ^) and a wide open grin.
    5: row(5, 3, 5, 9, 11) + row(4, 4, 10) + span(9, 3, 11) + span(10, 4, 10) + span(11, 5, 9),
    # A question mark.
    "none": span(3, 6, 8) + row(4, 5, 9) + row(5, 9) + row(6, 8) + row(7, 7) + row(8, 7) + row(10, 7),
}
EXTRA = {1: [((11, 7), TEAR), ((11, 8), TEAR), ((10, 8), TEAR)]}


def png(pixels):
    raw = b"".join(b"\x00" + b"".join(bytes(p) for p in line) for line in pixels)
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    header = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def face(mood):
    c = (SIZE - 1) / 2
    pixels = [[(0, 0, 0, 0)] * SIZE for _ in range(SIZE)]
    for y in range(SIZE):
        for x in range(SIZE):
            if (x - c) ** 2 + (y - c) ** 2 <= (c + 0.4) ** 2:
                pixels[y][x] = (*COLORS[mood], 255)
    for x, y in FEATURES[mood]:
        pixels[y][x] = (*(INK if mood != "none" else (255, 255, 255)), 255)
    for (x, y), color in EXTRA.get(mood, []):
        pixels[y][x] = (*color, 255)
    return pixels


OUT.mkdir(parents=True, exist_ok=True)
for mood in COLORS:
    (OUT / f"mood_{mood}.png").write_bytes(png(face(mood)))
    print(OUT / f"mood_{mood}.png")
