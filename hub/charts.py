"""Charts the hub draws for a whiteboard card: a bar or line chart of at most 12 numbers, 300x120, in the board's
colours, which then travels as an ordinary image block (whiteboard.Card.chart builds it from the brain's chart block).

    im = render("bar", ["Mon", "Tue", "Wed"], [3.5, 7, 4.25], unit="kWh")

The strings and numbers come cleaned by Card.chart (board_text(), finite, clamped); this module only draws.
One series, so no legend; recessive grid; values printed on the marks when there are at most 6 of them.
"""
import math

import whiteboard as WB

W, H = 300, 120
S = 3                           # drawn this many times larger, then scaled down: smooth edges
MAX_POINTS = 12
PAD = 8
C = WB.COLOURS
GRID = (38, 42, 56)             # whiteboard "disc": a grid line, quieter than the text
ZERO = (70, 76, 92)             # whiteboard "bar": the zero line when values go below it
_fonts = {}


def _font(size):
    if size not in _fonts:
        from PIL import ImageFont
        path = WB.montserrat()
        try:
            _fonts[size] = ImageFont.truetype(path, size * S) if path else ImageFont.load_default(size * S)
        except OSError:
            _fonts[size] = ImageFont.load_default(size * S)
    return _fonts[size]


def _width(s, size):
    return _font(size).getlength(s) / S


def _fit(s, width, size):
    """s, cut with "..." to fit width px."""
    if _width(s, size) <= width:
        return s
    while s and _width(s + "...", size) > width:
        s = s[:-1]
    return s.rstrip() + "..." if s else ""


def nice(x, rounded):
    """A 'nice' number near x: 1, 2 or 5 times a power of ten."""
    e = math.floor(math.log10(x))
    f = x / 10 ** e
    if rounded:
        n = 1 if f < 1.5 else 2 if f < 3 else 5 if f < 7 else 10
    else:
        n = 1 if f <= 1 else 2 if f <= 2 else 5 if f <= 5 else 10
    return n * 10 ** e


def scale(lo, hi, ticks=5):
    """(low, high, step) of an axis that holds lo..hi, its ends on whole steps."""
    if hi - lo < 1e-12 * max(1.0, abs(hi), abs(lo)):
        pad = abs(hi) * 0.1 or 1.0
        lo, hi = lo - pad, hi + pad
    step = nice(nice(hi - lo, False) / (ticks - 1), True)
    tidy = lambda x: float(f"{x:.12g}")  # 5.6, not 5.6000000000000005
    return tidy(math.floor(lo / step + 1e-9) * step), tidy(math.ceil(hi / step - 1e-9) * step), step


def _unit_of(top):
    """(divisor, suffix) for numbers as large as top: 12k, 3.4M."""
    for at, div, suf in ((1e12, 1e12, "T"), (1e9, 1e9, "B"), (1e6, 1e6, "M"), (1e4, 1e3, "k")):
        if top >= at:
            return div, suf
    return 1.0, ""


def _plain(x, decimals):
    s = f"{x:.{max(0, decimals)}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def tick_text(v, step, div, suf):
    if abs(v) < step / 1e6:
        return "0"
    decimals = max(0, math.ceil(-math.log10(step / div) - 1e-9))
    return _plain(v / div, min(decimals, 3)) + suf


def value_text(v):
    """A value on its mark: three figures or so, 12k and 2.13M for large ones, 0.012 for small ones."""
    div, suf = _unit_of(abs(v))
    x = v / div
    a = abs(x)
    if a == 0:
        return "0"
    return _plain(x, 0 if a >= 100 else 1 if a >= 10 else 2 if a >= 1 else min(6, 1 - math.floor(math.log10(a)))) + suf


def _blend(a, b, t):
    return tuple(round(a[i] * t + b[i] * (1 - t)) for i in range(3))


def render(kind, labels, values, unit=""):
    """The chart as a 300x120 RGB PIL image. kind is "bar" or "line"; labels and values have the same length (1..12)."""
    from PIL import Image, ImageDraw
    n = len(values)
    im = Image.new("RGB", (W * S, H * S), C["bg"])
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, W * S - 1, H * S - 1], 10 * S, fill=C["card"])
    small, label = 10, 11
    lo, hi = min(values), max(values)
    if kind == "bar":
        lo, hi = min(lo, 0.0), max(hi, 0.0)
    lo, hi, step = scale(lo, hi)
    div, suf = _unit_of(max(abs(lo), abs(hi)))
    ticks = [lo + k * step for k in range(int(round((hi - lo) / step)) + 1)]
    texts = [tick_text(t, step, div, suf) for t in ticks]
    show_values = n <= 6
    top = 20 if (unit or show_values) else 12
    x0 = PAD + max(_width(t, small) for t in texts) + 6
    x1, y0, y1 = W - PAD - 2, top, H - 22
    Y = lambda v: y1 - (v - lo) / (hi - lo) * (y1 - y0)
    for t, s in zip(ticks, texts):
        y = Y(t)
        d.line([x0 * S, y * S, x1 * S, y * S], fill=ZERO if (t == 0 and lo < 0) else GRID, width=S)
        d.text(((x0 - 5) * S, y * S), s, font=_font(small), fill=C["dim"], anchor="rm")
    if unit:
        d.text((PAD * S, 5 * S), _fit(unit, 120, small), font=_font(small), fill=C["dim"], anchor="lt")
    slot = (x1 - x0) / n
    centre = [x0 + slot * (i + 0.5) for i in range(n)]
    base = Y(min(max(0.0, lo), hi))
    out = value_text
    if kind == "bar":
        bw = max(2.0, min(28.0, slot * 0.62, slot - 2))
        for x, v in zip(centre, values):
            top_y, bot_y = sorted((Y(v), base))
            if bot_y - top_y < 1:
                top_y = bot_y - 1  # a zero still shows as a line
            box = [round((x - bw / 2) * S), round(top_y * S), round((x + bw / 2) * S) - 1, round(bot_y * S) - 1]
            r = int(min(4 * S, (box[2] - box[0]) / 2, (box[3] - box[1]) / 2))  # 4 px rounded data end
            up = v >= 0
            if r >= 1:
                d.rounded_rectangle(box, r, fill=C["accent"], corners=(up, up, not up, not up))
            else:
                d.rectangle(box, fill=C["accent"])
            if show_values:
                if up:
                    d.text((x * S, (top_y - 3) * S), out(v), font=_font(label), fill=C["normal"], anchor="ms")
                else:
                    d.text((x * S, (bot_y + 3) * S), out(v), font=_font(label), fill=C["normal"], anchor="mt")
    else:
        pts = [(x * S, Y(v) * S) for x, v in zip(centre, values)]
        if n > 1:
            d.polygon([(pts[0][0], y1 * S)] + pts + [(pts[-1][0], y1 * S)], fill=_blend(C["accent"], C["card"], 0.16))
            d.line(pts, fill=C["accent"], width=2 * S, joint="curve")
        r = 3.5 * S
        for (px, py), v in zip(pts, values):
            d.ellipse([px - r, py - r, px + r, py + r], fill=C["accent"], outline=C["card"], width=S)
            if show_values:
                d.text((px, py - 6 * S), out(v), font=_font(label), fill=C["normal"], anchor="ms")
    widest = max(_width(s, small) for s in labels) if labels else 0
    every = 1 if widest <= slot - 3 else math.ceil((widest + 4) / slot)
    room = every * slot - 4
    for i, (x, s) in enumerate(zip(centre, labels)):
        if i % every == 0:
            s = _fit(s, room, small)
            half = _width(s, small) / 2
            x = min(max(x, PAD + half), W - PAD - half)  # a long first or last label stays on the panel
            d.text((x * S, (H - 7) * S), s, font=_font(small), fill=C["dim"], anchor="ms")
    return im.resize((W, H), Image.LANCZOS)
