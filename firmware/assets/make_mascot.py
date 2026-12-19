"""Raoul's mascot: the Plant-a-seed critter (critter.py) drawn at 150 px, plus Raoul's own animations.

Writes mascot.bin (embedded in the firmware) and preview.png. Format: u8 animations, u8 frames, u16 size,
u32 offset per frame (+ end), then runs of [count, rgb565 hi, rgb565 lo, alpha].
The "speak" frames are not a time line: frame 0..7 is how wide the mouth is open.
"""
import math
import struct
from pathlib import Path

from PIL import Image

import critter as c

OUT, FRAMES = 150, 8
c.S = 5  # draw at 600 px, shrink to 150
c.Pen.done = lambda self: self.img.resize((OUT, OUT), Image.LANCZOS)
HERE = Path(__file__).parent
MOUTH, TONGUE, BAND = (60, 24, 20), (240, 110, 120), (70, 78, 98)


def mouth(p, level, dy=0):
    y = 34 + dy + 36
    if level < 1:
        p.arc(60, y - 4, 7, 5, 25, 155, MOUTH, 2.6)
        return
    ry = 1.5 + level * 1.15
    p.oval(60, y, 5 + level * 0.55, ry, MOUTH)
    if level > 3:
        p.oval(60, y + ry * 0.5, 4, ry * 0.35, TONGUE)


def headphones(p, dy):
    p.arc(60, 46 + dy, 43, 30, 188, 352, BAND, 5)
    for x in (16, 92):
        p.box(x, 40 + dy, 12, 24, BAND, 5)
        p.box(x + (2 if x < 60 else 4), 44 + dy, 6, 16, c.BLUE, 3)


def speak(p, f):
    c.critter(p, dy=0, eyes="happy" if f >= 6 else "open", arms=(-(f // 3), -(f // 4)))
    mouth(p, f)


def listen(p, f):
    dy = 2 if f % 4 < 2 else 0
    c.critter(p, dy=dy, eyes="wide", arms=(1, -4))
    headphones(p, dy)
    mouth(p, 0, dy)


def look(p, f):
    c.critter(p, eyes="closed" if f == 6 else "open", arms=(3, 3), dy=-4)
    p.box(33, 60, 54, 34, c.DARK, 8)  # a camera held in front
    p.box(42, 54, 18, 9, c.DARK, 3)
    p.disc(60, 77, 13, c.GREY)
    p.disc(60, 77, 9, c.EYE)
    p.disc(56, 73, 3, c.WHITE)
    p.disc(79, 66, 3, c.RED if f % 4 < 2 else c.SHADE)
    if f == 6:  # flash
        for a in range(0, 360, 45):
            r = math.radians(a)
            p.line([(79 + math.cos(r) * 7, 66 + math.sin(r) * 7), (79 + math.cos(r) * 17, 66 + math.sin(r) * 17)],
                   c.YELLOW, 3)


def wave(p, f):
    lift = (-4, -7, -9, -7, -4, -7, -9, -7)[f]
    c.critter(p, eyes="happy", arms=(0, lift), dy=0 if f % 4 < 2 else -3)
    mouth(p, 3)
    for i, r in enumerate((9, 15)):
        p.arc(104, 40, r, r, 300, 40, c.YELLOW + ((255, 150)[i],), 2.4)


ORDER = ["sleep", "idle", "think", "type", "read", "search", "run", "web", "agents", "ask", "done", "oops",
         "listen", "speak", "look", "wave"]
DRAW = {**{k: v[0] for k, v in c.DRAW.items()}, "listen": listen, "speak": speak, "look": look, "wave": wave}


def rle(img):
    px = bytearray()
    out, prev, n = bytearray(), None, 0
    for r, g, b, a in img.getdata():
        v = (r >> 3) << 11 | (g >> 2) << 5 | b >> 3
        cur = bytes((v >> 8, v & 255, a)) if a else b"\0\0\0"
        if cur == prev and n < 255:
            n += 1
        else:
            if n:
                out += bytes((n,)) + prev
            prev, n = cur, 1
    return out + bytes((n,)) + prev


def main():
    blobs = []
    sheet = Image.new("RGBA", (OUT * FRAMES, OUT * len(ORDER)), (14, 17, 22, 255))
    for row, name in enumerate(ORDER):
        for f in range(FRAMES):
            p = c.Pen()
            DRAW[name](p, f)
            img = p.done()
            blobs.append(rle(img))
            sheet.alpha_composite(img, (f * OUT, row * OUT))
    offs, at = [], 4 + 4 * (len(blobs) + 1)
    for b in blobs:
        offs.append(at)
        at += len(b)
    offs.append(at)
    data = struct.pack("<BBH", len(ORDER), FRAMES, OUT) + struct.pack(f"<{len(offs)}I", *offs) + b"".join(blobs)
    (HERE / "mascot.bin").write_bytes(data)
    (HERE.parents[1] / "firmware_core2" / "assets" / "mascot.bin").write_bytes(data)  # the Core2 embeds its own copy
    sheet.convert("RGB").resize((OUT * FRAMES // 2, OUT * len(ORDER) // 2), Image.LANCZOS).save(HERE / "preview.png")
    print(f"{len(data) // 1024} KB")


if __name__ == "__main__":
    main()
