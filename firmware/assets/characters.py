"""The five other characters: the same 16 animations as Raoul, with their own bodies, mouths and big moments.

    python characters.py        writes ../../hub/characters/<key>.bin.z, which the hub sends to a board on demand
    python characters.py sheet  also writes preview-characters.png

Who they are (voice, manner, what they say) is in hub/characters.py; the format is make_mascot.py's.
"""
import math
import struct
import sys
import zlib
from pathlib import Path

from PIL import Image

import critter as c
import make_mascot as m

W_, DARK = c.WHITE, (34, 22, 18)
OUT_DIR = Path(__file__).parents[2] / "hub" / "characters"
ORIGINAL, ORIGINAL_MOUTH, BASE = c.critter, m.mouth, dict(m.DRAW)


def bip(p, dx=0, dy=0, eyes="open", look=0, arms=(0, 0), legs=0, squash=0, shadow=True):
    """A small robot: screen face, antenna, everything square and exact."""
    body, shade, light, glass, led = (132, 196, 204), (72, 128, 142), (188, 232, 236), (22, 34, 44), (110, 255, 224)
    x, y, h = 24 + dx, 34 + dy + squash * 3.4, 50 - squash * 3.4
    if shadow: p.oval(60 + dx, 103, 36, 5, (0, 0, 0, 60))
    for i, lx in enumerate((14, 46)):
        lift = 5 if legs and (i + legs) % 2 else 0
        p.box(x + lx, y + h - 4, 12, 16 - lift, shade, 1)
        p.box(x + lx - 3, y + h + 8 - lift, 18, 5, body, 2)
    for side, ax in enumerate((x - 13, x + 73)):
        ay = y + 20 + arms[side] * 3.4
        p.box(ax + 3, ay, 7, 14, shade, 2); p.disc(ax + 6.5, ay + 16, 6, body)
    p.line([(x + 36, y), (x + 36, y - 11)], shade, 3); p.disc(x + 36, y - 14, 5, led if eyes != "closed" else shade)
    p.box(x, y, 72, h, shade, 5); p.box(x, y, 72, h - 6, body, 5)
    p.box(x + 6, y + 3, 60, 4, light + (170,), 2)
    for bx in (x - 4, x + 70): p.box(bx, y + 14, 6, 14, shade, 2)
    p.box(x + 8, y + 8, 56, h - 16, glass, 5)
    for ex in (x + 22 + look * 3.4, x + 50 + look * 3.4):
        ey = y + 13
        if eyes == "open": p.box(ex - 5, ey, 10, 13, led, 1.5)
        elif eyes == "closed": p.box(ex - 6, ey + 8, 12, 3, led, 1)
        elif eyes == "happy": p.line([(ex - 6, ey + 10), (ex, ey + 3), (ex + 6, ey + 10)], led, 3)
        elif eyes == "wide": p.box(ex - 7, ey - 2, 14, 17, led, 2); p.box(ex - 3 + look, ey + 3, 6, 7, glass, 1)
        else: p.line([(ex - 5, ey + 2), (ex + 5, ey + 12)], led, 3); p.line([(ex + 5, ey + 2), (ex - 5, ey + 12)], led, 3)

def hulotte(p, dx=0, dy=0, eyes="open", look=0, arms=(0, 0), legs=0, squash=0, shadow=True):
    """A tawny owl: round, big eyes, moves little and slowly."""
    body, shade, light, face, beak, eye = (150, 116, 190), (104, 76, 146), (186, 158, 218), (240, 232, 214), (255, 180, 60), (40, 26, 48)
    x, y, h = 24 + dx, 34 + dy + squash * 3.4, 58 - squash * 3.4
    if shadow: p.oval(60 + dx, 103, 36, 5, (0, 0, 0, 60))
    for i, fx in enumerate((x + 22, x + 50)):
        lift = 5 if legs and (i + legs) % 2 else 0
        for t in (-6, 0, 6): p.box(fx + t - 2, y + h - 3 - lift, 5, 12, beak, 2)
    for side, ax in enumerate((x - 9, x + 61)):
        ay = y + 20 + arms[side] * 4.2
        p.oval(ax + 10, ay + 14, 11, 20, shade)
    for sx, tip in ((x + 4, x + 2), (x + 48, x + 70)):
        p.poly([(sx, y + 16), (tip, y - 10), (sx + 20, y + 4)], body)
    p.box(x + 2, y, 68, h, shade, 30); p.box(x + 2, y, 68, h - 5, body, 30)
    for row, n in ((0, 3), (1, 2)):
        for i in range(n):
            cx = x + 36 - (n - 1) * 7 + i * 14
            p.arc(cx, y + 43 + row * 6, 5, 4, 20, 160, light, 2)
    for cx in (x + 21, x + 51): p.disc(cx, y + 19, 17, face)
    for ex in (x + 21 + look * 2.4, x + 51 + look * 2.4):
        ey = y + 19
        if eyes == "open": p.disc(ex, ey, 9, eye); p.disc(ex - 3, ey - 3, 3, c.WHITE)
        elif eyes == "closed": p.arc(ex, ey - 2, 9, 7, 20, 160, eye, 3)
        elif eyes == "happy": p.arc(ex, ey + 4, 8, 8, 200, 340, eye, 3)
        elif eyes == "wide": p.disc(ex, ey, 13, beak); p.disc(ex + look, ey, 8, eye); p.disc(ex + look - 2, ey - 3, 2.5, c.WHITE)
        else: p.line([(ex - 6, ey - 6), (ex + 6, ey + 6)], eye, 3); p.line([(ex + 6, ey - 6), (ex - 6, ey + 6)], eye, 3)
    p.poly([(x + 31, y + 28), (x + 41, y + 28), (x + 36, y + 37)], beak)

def bip_mouth(p, level, dy=0):
    y = 34 + dy + 37
    for i, k in enumerate((-2, -1, 0, 1, 2)):   # an equaliser that rises with the voice
        h = 2 + max(0, level - abs(k) * 1.5) * 0.8
        p.box(60 + k * 6 - 2, y - h / 2, 4, h, (110, 255, 224), 1)

def owl_mouth(p, level, dy=0):
    y, gap = 34 + dy + 29, level * 1.0         # the beak opens
    if level < 1: return
    p.poly([(55, y + 4), (65, y + 4), (60, y + 7 + gap)], (210, 130, 40))
    p.poly([(54, y - 1), (66, y - 1), (60, y + 5)], (255, 180, 60))

def eye_pair(p, x, y, eyes, look, ink, white, gap=(20, 52)):
    for i, ex in enumerate((x + gap[0] + look * 3, x + gap[1] + look * 3)):
        if eyes == "closed": p.arc(ex, y - 2, 8, 6, 20, 160, ink, 3)
        elif eyes == "happy": p.arc(ex, y + 4, 7, 8, 200, 340, ink, 3)
        elif eyes == "dizzy": p.line([(ex - 5, y - 5), (ex + 5, y + 5)], ink, 3); p.line([(ex + 5, y - 5), (ex - 5, y + 5)], ink, 3)
        else:
            r = 10 if eyes == "wide" else 8
            p.disc(ex, y, r, white); p.disc(ex + look, y, r * 0.55, ink); p.disc(ex + look - 2, y - 2, 1.8, W_)
            if eyes == "lid": p.box(ex - r - 1, y - r - 1, 2 * r + 2, r + 1, (92, 96, 112), 1); p.line([(ex - r, y), (ex + r, y)], ink, 2.4)
            if eyes == "angry": p.line([(ex - r - 1, y - r - 3 + i * 7), (ex + r + 1, y - r + 4 - i * 7)], ink, 4)

# ---- Grognon, a cat who has seen it all ----
def grognon(p, dx=0, dy=0, eyes="open", look=0, arms=(0, 0), legs=0, squash=0, shadow=True):
    body, shade, belly, pink = (92, 96, 112), (60, 62, 76), (190, 192, 204), (240, 140, 160)
    x, y, h = 24 + dx, 36 + dy + squash * 3.4, 52 - squash * 3.4
    eyes = "lid" if eyes == "open" else eyes
    if shadow: p.oval(60 + dx, 103, 40, 5, (0, 0, 0, 60))
    swing = math.sin(dy + dx + arms[0]) * 3
    p.line([(x + 66, y + h - 8), (x + 84, y + h - 16), (x + 82 + swing, y + 14)], shade, 8)
    for i, lx in enumerate((8, 24, 40, 56)):
        p.box(x + lx, y + h - 5, 9, 17 - (5 if legs and (i + legs) % 2 else 0), shade, 4)
    for side, ax in enumerate((x - 6, x + 66)): p.box(ax, y + 30 + arms[side] * 3.4, 12, 13, shade, 6)
    for tip, a, b in ((x + 2, x + 4, x + 28), (x + 70, x + 44, x + 68)):
        p.poly([(a, y + 14), (tip, y - 13), (b, y + 4)], body); p.poly([(a + 6, y + 8), (tip + (4 if tip < 60 else -4), y - 5), (b - 6, y + 5)], pink)
    p.box(x, y, 72, h, shade, 22); p.box(x, y, 72, h - 6, body, 22)
    p.oval(x + 36, y + h - 13, 20, 9, belly)
    eye_pair(p, x, y + 19, eyes, look, DARK, (255, 214, 64))
    p.poly([(x + 32, y + 27), (x + 40, y + 27), (x + 36, y + 31)], pink)
    for s_ in (-1, 1):
        for k in (-3, 3): p.line([(x + 36 + s_ * 20, y + 31 + k / 2), (x + 36 + s_ * 40, y + 30 + k * 1.6)], belly, 1.4)

def g_done(p, f):   # unimpressed: looks at you and pushes your mug off the desk
    grognon(p, dx=-10, look=1 if f < 6 else 0, arms=(0, (0, 1, 2, 2, 2, 2, 1, 0)[f]))
    x = 80 + (0, 2, 5, 9, 13, 16, 18, 18)[f]; y = 68 + (0, 0, 0, 2, 12, 28, 38, 38)[f]
    if f < 6: p.box(x, y, 17, 19, (236, 238, 244), 4); p.arc(x + 17, y + 9, 5, 6, 270, 90, (236, 238, 244), 3)
    else:
        for k, (ox, oy) in enumerate(((-6, 6), (6, 10), (16, 3), (2, -2))):
            p.poly([(x + ox, y + oy), (x + ox + 9, y + oy + 2), (x + ox + 3, y + oy + 9)], (236, 238, 244))

def g_oops(p, f):   # told you so
    grognon(p, eyes="closed" if f < 4 else "lid", look=0 if f < 4 else 1)
    for i in range(3):
        if f % 8 > i + 2: p.disc(94 + i * 9, 58 - i * 9, 4 + i * 2, (190, 192, 204, 200))

# ---- Sergent Pik, a cactus who runs your day like a drill ----
def pik(p, dx=0, dy=0, eyes="open", look=0, arms=(0, 0), legs=0, squash=0, shadow=True):
    green, dark, hat, gold, pot = (86, 172, 96), (52, 120, 66), (70, 84, 56), (255, 214, 64), (196, 98, 62)
    x, y = 24 + dx, 34 + dy + squash * 3.4
    eyes = "angry" if eyes == "open" else eyes
    if shadow: p.oval(60 + dx, 105, 38, 5, (0, 0, 0, 60))
    for side, (ax, ex) in enumerate(((x + 6, x - 8), (x + 56, x + 70))):
        ay = y + 30 + arms[side] * 4.6
        p.line([(ax + 6, y + 34), (ex + 4, y + 34), (ex + 4, ay - 8)], dark, 11)
    p.box(x + 12, y - 2, 48, 62, dark, 24); p.box(x + 14, y - 2, 42, 58, green, 21)
    for sx, sy in ((19, 8), (50, 34), (22, 46), (46, 52), (17, 30), (52, 14)): p.line([(x + sx, y + sy), (x + sx + 4, y + sy - 3)], W_, 1.4)
    p.box(x + 16, y + 54 - (3 if legs == 1 else 0), 40, 16, pot, 3); p.box(x + 12, y + 52 - (3 if legs == 1 else 0), 48, 7, (226, 124, 82), 3)
    p.box(x + 14, y - 8, 44, 13, hat, 6); p.box(x + 4, y + 2, 64, 6, hat, 3); p.disc(x + 36, y - 2, 4, gold)
    eye_pair(p, x, y + 19, eyes, look, DARK, W_, gap=(26, 46))

def pik_mouth(p, level, dy=0):
    y = 34 + dy + 36
    if level < 1: p.line([(52, y), (68, y)], DARK, 3)
    else: p.box(52 - level * 0.4, y - 1 - level * 0.6, 16 + level * 0.8, 3 + level * 1.7, DARK, 3); p.box(54, y - level * 0.6, 12, 2, W_, 1)

def p_ask(p, f):   # blows the whistle, the screen flashes red
    if f % 4 < 2: p.box(0, 0, 120, 120, (255, 60, 50, 120), 14)
    pik(p, dy=-(5 if f % 4 < 2 else 0), eyes="angry", arms=(2, -6))
    p.disc(62, 72, 7, (190, 196, 208)); p.box(64, 66, 16, 8, (190, 196, 208), 2)
    for i in range(3):
        if (f + i) % 2: p.line([(84 + i * 3, 64 - i * 9), (98 + i * 6, 60 - i * 14)], c.YELLOW, 3)

def p_idle(p, f):   # push-ups, counted
    down = (0, 1, 2, 2, 1, 0, 0, 0)[f]
    pik(p, dy=down * 4, arms=(down, down), eyes="closed" if down == 2 else "open")
    for i in range(f // 2 + 1): p.box(6 + i * 8, 8, 4, 16, c.YELLOW, 1)

def p_done(p, f):   # salute and a medal slams in
    pik(p, arms=(0, -7), eyes="happy")
    s_ = (0, 0, 2.2, 1.6, 1.15, 1, 1, 1)[f]
    if s_:
        p.poly([(90, 40), (104, 66), (96, 68)], c.RED); p.poly([(116, 40), (102, 66), (110, 68)], c.BLUE)
        p.disc(103, 72, 13 * s_, (214, 160, 30)); p.disc(103, 72, 10 * s_, c.YELLOW)
        pts = [(103 + math.cos(-math.pi / 2 + k * math.pi / 5) * (7 if k % 2 == 0 else 3) * s_, 72 + math.sin(-math.pi / 2 + k * math.pi / 5) * (7 if k % 2 == 0 else 3) * s_) for k in range(10)]
        p.poly(pts, W_)

# ---- Fantine, a ghost and a total drama queen ----
def fantine(p, dx=0, dy=0, eyes="open", look=0, arms=(0, 0), legs=0, squash=0, shadow=True):
    body, shade, bow, ink = (244, 240, 255), (192, 180, 232), (255, 90, 160), (50, 36, 80)
    x, y, h = 24 + dx, 30 + dy + squash * 3.4, 58 - squash * 3.4
    if shadow: p.oval(60 + dx, 105, 30, 4, (0, 0, 0, 50))
    for side, ax in enumerate((x - 4, x + 62)):
        p.oval(ax + 7, y + 36 + arms[side] * 4.4, 11, 8, shade)
    p.box(x + 6, y, 60, h, body, 29)
    for i in range(4): p.disc(x + 14 + i * 15, y + h - 6 + (4 if (i + legs) % 2 else 0), 8.4, body)
    p.box(x + 9, y + 30, 6, h - 34, shade + (120,), 3)
    p.poly([(x + 52, y + 4), (x + 68, y - 6), (x + 66, y + 14)], bow); p.poly([(x + 52, y + 4), (x + 36, y - 7), (x + 39, y + 12)], bow); p.disc(x + 52, y + 4, 5, (214, 56, 124))
    eye_pair(p, x, y + 22, eyes, look, ink, W_, gap=(24, 48))
    for ex in (x + 24 + look * 3, x + 48 + look * 3):
        if eyes in ("open", "wide"):
            for k in (-1, 0, 1): p.line([(ex + k * 5, y + 13 - (3 if eyes == "wide" else 1)), (ex + k * 8, y + 8 - (3 if eyes == "wide" else 1))], ink, 1.8)
    for cx in (x + 16, x + 56): p.oval(cx, y + 33, 5, 3, c.PINK + (120,))

def d_oops(p, f):   # faints, floods the floor
    tip = (0, 1, 2, 3, 3, 3, 3, 3)[f]
    fantine(p, dx=tip * 5, dy=tip * 6, squash=tip, eyes="dizzy" if f > 2 else "wide", arms=(-5, -5) if f < 3 else (1, 1), shadow=False)
    p.oval(60, 108, 20 + f * 6, 4 + f * 0.6, (90, 170, 255, 170))
    for i in range(6):
        t = (f * 14 + i * 23) % 60
        for s_ in (-1, 1): p.disc(60 + s_ * (22 + t * 0.55), 52 + t * t / 55 + tip * 6, 3.2, c.BLUE)

def d_done(p, f):   # takes a bow under the spotlight, roses rain
    p.poly([(46, 0), (74, 0), (116, 110), (4, 110)], (255, 236, 150, 70))
    bowing = (0, 2, 4, 5, 5, 4, 2, 0)[f]
    fantine(p, dy=bowing * 2, squash=bowing * 0.6, eyes="happy", arms=(-4, -4) if bowing < 3 else (3, 3))
    for i in range(7):
        x, y = (i * 41 + 7) % 110 + 4, (i * 29 + f * 15) % 112
        p.disc(x, y, 4, c.RED); p.disc(x, y, 1.6, (255, 170, 170)); p.line([(x, y + 4), (x - 3, y + 11)], c.GREEN, 1.6)

def d_ask(p, f):   # cannot bear the wait: shakes and grows
    fantine(p, dx=(-6, 6)[f % 2], dy=-(6 if f % 4 < 2 else 0), eyes="wide", arms=(-5, -5))
    for i, (x, y) in enumerate(((10, 20), (108, 24))):
        if (f + i) % 2: p.box(x - 4, y - 14, 8, 20, c.YELLOW, 4); p.disc(x, y + 14, 4.5, c.YELLOW)


# key: body, mouth, the animations it replaces
CAST = {
    "bip": (bip, bip_mouth, {}),
    "hulotte": (hulotte, owl_mouth, {}),
    "grognon": (grognon, ORIGINAL_MOUTH, {"done": g_done, "oops": g_oops}),
    "pik": (pik, pik_mouth, {"ask": p_ask, "idle": p_idle, "done": p_done}),
    "fantine": (fantine, ORIGINAL_MOUTH, {"oops": d_oops, "done": d_done, "ask": d_ask}),
}


def frame(key, anim, f):
    body, mouth, own = CAST[key]
    c.critter, m.mouth = body, mouth
    p = c.Pen()
    own.get(anim, BASE[anim])(p, f)
    return p.done()


def lean(img):
    """Coarser colour and alpha: a quarter smaller, and the screen cannot show the difference much."""
    r, g, b, a = img.split()
    q = lambda ch, s: ch.point(lambda v: v >> s << s)
    return Image.merge("RGBA", (q(r, 3), q(g, 2), q(b, 3), a.point(lambda v: (v + 16) // 32 * 32 if v < 240 else 255)))


def blob(key):
    frames = [m.rle(lean(frame(key, a, f))) for a in m.ORDER for f in range(m.FRAMES)]
    offs = [4 + 4 * (len(frames) + 1)]
    for b in frames:
        offs.append(offs[-1] + len(b))
    return struct.pack("<BBH", len(m.ORDER), m.FRAMES, m.OUT) + struct.pack(f"<{len(offs)}I", *offs) + b"".join(frames)


def main():
    OUT_DIR.mkdir(exist_ok=True)
    for key in CAST:
        data = blob(key)
        packed = zlib.compress(data, 9)
        (OUT_DIR / f"{key}.bin.z").write_bytes(packed)
        print(f"{key}: {len(data) // 1024} KB on the board, {len(packed) // 1024} KB here")
    if "sheet" in sys.argv:
        sheet = Image.new("RGBA", (m.OUT * 8, m.OUT * len(CAST) * len(m.ORDER)), (14, 17, 22, 255))
        for k, key in enumerate(CAST):
            for row, anim in enumerate(m.ORDER):
                for f in range(8):
                    sheet.alpha_composite(frame(key, anim, f), (f * m.OUT, (k * len(m.ORDER) + row) * m.OUT))
        sheet.convert("RGB").resize((sheet.width // 3, sheet.height // 3), Image.LANCZOS).save(Path(__file__).parent / "preview-characters.png")


if __name__ == "__main__":
    main()
