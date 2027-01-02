"""Draws docs/img/pi.png: what the Whisplay screen shows, made by the board's own drawing code (no Pi needed).

python pi/make_renders.py [folder with DejaVuSans.ttf and DejaVuSans-Bold.ttf]   (the Pi's font; Arial on Windows otherwise)
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "hub"))
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import test_softboard as t  # a fake HAT and the same clock-stopped shots the tests use

sb = t.sb
ImageFont.truetype = t.truetype  # the tests swap in Arial: a picture for the docs wants the Pi's own font
if len(sys.argv) > 1:
    sb.FONTS = os.path.join(sys.argv[1], "DejaVuSans{}.ttf")
link = t.Link()


def shot(rot=0, **state):
    """The picture as the user sees it: the glass is always 240x280, a turned layout is drawn turned."""
    raw = np.frombuffer(t.shoot(link, rot=rot, dim=2, **state), ">u2").astype(np.uint16)
    px = np.stack([(raw >> 11) << 3, ((raw >> 5) & 63) << 2, (raw & 31) << 3], -1).astype(np.uint8)
    return Image.fromarray(px.reshape(280, 240, 3)).rotate(-90 * rot, expand=True)


def face(state, title, body, mouth=0):
    return dict(face=(state, title, body, "14:05", "0", "Gbab"), mouth=mouth)


def menu(sel, ask=False):
    return dict(menu=t.menu(sel, ask))


SAY = "Le soleil se lève à 8 h"
rows = [[(n, shot(**s)) for n, s in (
    ("Idle", face("idle", "Raoul", "listening to you")), ("Listening", face("listen", "Raoul", "Listening")),
    ("Thinking", face("think", "Raoul", "one moment...")), ("Speaking", face("speak", "Raoul", SAY, 5)),
    ("Done", face("done", "Raoul", "Done")), ("Problem", face("oops", "Raoul", "Not turned off")))],
    [(n, shot(**s)) for n, s in (
        ("Menu: volume", menu(0)), ("Menu: screen", menu(1)), ("Landscape (90 / 270)", dict(rot=1, **face("speak", "Raoul", SAY, 5))),
        ("Landscape menu", dict(rot=1, **menu(2))), ("Turn off: sure?", menu(3, True)))]]
row = []
for name in ("raoul", "bip", "fantine", "grognon", "hulotte", "pik"):
    t.wear(link, b"" if name == "raoul" else t.package(name))
    row.append((name.capitalize(), shot(**face("speak", name.capitalize(), "Bonjour !", 4))))
rows.append(row)

W, GAP, CAP = 1600, 20, 36
font, head = ImageFont.truetype(sb.FONTS.format(""), 20), ImageFont.truetype(sb.FONTS.format("-Bold"), 40)
height = lambda row: max(i.height for _, i in row)
sheet = Image.new("RGB", (W, 100 + sum(height(r) + CAP + 24 for r in rows)), (16, 16, 20))
d = ImageDraw.Draw(sheet)
d.text((30, 24), "Raoul on a Raspberry Pi Zero 2 W + PiSugar Whisplay HAT", font=head, fill=(255, 255, 255))
y = 100
for row in rows:
    x = (W - sum(i.width for _, i in row) - GAP * (len(row) - 1)) // 2
    for name, img in row:
        sheet.paste(img, (x, y))
        d.text((x + img.width // 2, y + img.height + 8), name, font=font, fill=(200, 200, 210), anchor="mt")
        x += img.width + GAP
    y += height(row) + CAP + 24
out = os.path.join(HERE, "..", "docs", "img", "pi.png")
sheet.save(out, optimize=True)
print(os.path.normpath(out), sheet.size)
