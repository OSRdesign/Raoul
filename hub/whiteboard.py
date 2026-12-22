"""The whiteboard: a scrollable card of blocks (title, text, table, list...) that the hub composes and a touch board draws.

docs/WHITEBOARD.md is the spec. Here a card is built, kept inside the board's limits (trimmed, never refused, each
change said in card.notes so the model learns the limits), encoded to the RWB1 bytes of a 'W' frame, decoded back
(tests), and drawn with PIL so a layout can be judged without a board.

    card = Card("Line 12 to Harbour", id=7)
    card.text("From Maple Street, stop B", tone="dim")
    card.table(["Leaves", "In", "To"], rows, hi=0)
    frame = card.encode()              # the 'W' frame's payload
    chunks = list(card.image_chunks()) # the 'w' frames' payloads, if the card has images
    card.preview("card.png")           # one 320x240 screen; card.preview_sheet(...) the whole card

Text wrapping (the preview's rule, for the firmware to copy): a text body is split into paragraphs at "\\n"; each
paragraph into words at spaces; words are added to a line while the line, measured in the 14 px body font, is at most
the block's text width (WRAP_TEXT = 296 px for a text block on the 320 px screen; list items and steps are indented,
so WRAP_LIST = 270 and WRAP_STEP = 256). A word wider than a whole line is broken after its last character that fits.
Lines are LINE = 18 px apart. One-line fields (titles, headings, cells, keys, values, chips) are cut with "\u2026".
"""
import os, re, struct, zlib

VERSION = 1
MAX_BYTES = 16384       # one encoded card
MAX_BLOCKS = 40
MAX_TITLE = 40          # characters: the card's title and a title block
MAX_SHORT = 60          # u8 strings: heading, keys and values, cells, chips, captions, icon names
MAX_BODY = 400          # u16 strings: text bodies, list items, steps
MAX_KV = 8
MAX_LIST = 20
MAX_STEPS = 12
MAX_ROWS = 12
MAX_COLS, MIN_COLS = 4, 2
MAX_CHIPS = 4
MAX_IMAGES = 3
IMAGE_W, IMAGE_H = 300, 160
SPACE_MIN, SPACE_MAX = 4, 48
CHUNK = 4096            # largest 'w' payload, its 11-byte header included
CHUNK_HEAD = struct.calcsize("<HBII")

BLOCKS = {"title": 1, "text": 2, "heading": 3, "kv": 4, "list": 5, "steps": 6, "table": 7, "image": 8, "chips": 9,
          "divider": 10, "space": 11}
NAMES = {v: k for k, v in BLOCKS.items()}
TONES = ("normal", "dim", "accent", "ok", "warn", "bad")  # wire codes 0..5
SESSION_TONE = 0x10     # a session colour n (1..6) is the tone code 0x10 + n
FLAG_DEFLATE = 0x01     # card flags bit 0, reserved: image pixels deflated. TODO: never set yet, pixels go raw

# the swarm's session hues (firmware_core2/src/swarm.h HUE_DEG, its hues 0..5 are session colours 1..6 here)
HUE_DEG = (209, 137, 299, 43, 252, 349)


def _hsv(deg, mx=255, mn=115):  # swarm.h hsv(): a light colour of that hue
    d, f = mx - mn, deg % 60
    q, t = mx - d * f // 60, mn + d * f // 60
    return [(mx, t, mn), (q, mx, mn), (mn, mx, t), (mn, q, mx), (t, mn, mx), (mx, mn, q)][deg // 60 % 6]


# Every colour of a card, by meaning. The board keeps the same table (COLOURS_565), so a theme is changed in one place.
COLOURS = {
    "bg": (7, 9, 13), "card": (24, 28, 36), "line": (30, 34, 44), "disc": (38, 42, 56), "hi_row": (44, 52, 80),
    "bar": (70, 76, 92), "bullet": (222, 124, 90), "hi_text": (255, 214, 90),
    "normal": (235, 238, 245), "dim": (140, 148, 165), "accent": (176, 196, 255), "ok": (90, 220, 120),
    "warn": (255, 214, 90), "bad": (255, 138, 138),
    **{f"session{n}": _hsv(HUE_DEG[n - 1]) for n in range(1, 7)},
}


def rgb565(c):
    return (c[0] >> 3) << 11 | (c[1] >> 2) << 5 | c[2] >> 3


COLOURS_565 = {k: rgb565(v) for k, v in COLOURS.items()}


def tone_colour(tone):
    return COLOURS[f"session{tone}"] if isinstance(tone, int) else COLOURS[tone]


# ---- strings: whatever the model sends becomes clean text of a bounded length
_CTRL = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028\u2029]")


def _flat(v, depth=0):
    """Text from anything: lists and objects are joined, at most 4 deep and 50 wide."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        v = list(v.values())
    if isinstance(v, (list, tuple)):
        return " ".join(t for t in (_flat(x, depth + 1) for x in v[:50]) if t) if depth < 4 else ""
    try:
        return str(v)
    except (ValueError, TypeError):  # an int too long to print, an object that will not say
        return ""


def _clean(s, lines):
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    s = s.encode("utf-8", "replace").decode("utf-8")  # a lone surrogate becomes "?"
    s = _CTRL.sub("", s)
    if not lines:
        return " ".join(s.split())
    s = "\n".join(" ".join(x.split()) for x in s.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", s).strip("\n")


def _int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str) and re.fullmatch(r"\s*-?\d{1,9}\s*", v):
        return int(v)
    return None


def _flag(v):
    if isinstance(v, str):
        return v.strip().lower() not in ("", "0", "false", "no", "off", "none")
    return bool(v)


def _show(v):  # a short picture of a bad value, for a note
    s = repr(v)
    return s if len(s) <= 24 else s[:21] + "..."


# ---- pixels: RGB565, big endian (the board draws with LV_COLOR_16_SWAP)
def _to565(im):
    import numpy as np
    a = np.asarray(im.convert("RGB"), dtype=np.uint16)
    return ((a[..., 0] >> 3) << 11 | (a[..., 1] >> 2) << 5 | a[..., 2] >> 3).astype(">u2").tobytes()


def _from565(data, w, h):
    import numpy as np
    from PIL import Image
    v = np.frombuffer(data, dtype=">u2").reshape(h, w).astype(np.uint32)
    r, g, b = (v >> 11) & 31, (v >> 5) & 63, v & 31
    rgb = np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], -1).astype(np.uint8)
    return Image.fromarray(rgb, "RGB")


# ---- wire
def _s8(s):
    b = s.encode("utf-8")
    if len(b) > 255:  # never with the limits above; kept whole characters if it ever happens
        b = b[:255].decode("utf-8", "ignore").encode("utf-8")
    return bytes([len(b)]) + b


def _s16(s):
    b = s.encode("utf-8")[:65535]
    return struct.pack("<H", len(b)) + b


def _tone_code(tone):
    return SESSION_TONE + tone if isinstance(tone, int) else TONES.index(tone)


def _encode_block(b):
    t = b["type"]
    if t == "title":
        p = _s16(b["text"]) + _s8(b["icon"])
    elif t == "text":
        p = bytes([_tone_code(b["tone"])]) + _s16(b["text"])
    elif t == "heading":
        p = _s8(b["text"])
    elif t == "kv":
        p = bytes([len(b["rows"])]) + b"".join(_s8(k) + _s8(v) for k, v in b["rows"])
    elif t == "list":
        p = bytes([1 if b["numbered"] else 0, len(b["items"])]) + b"".join(_s16(x) for x in b["items"])
    elif t == "steps":
        p = bytes([len(b["items"])]) + b"".join(_s16(x) for x in b["items"])
    elif t == "table":
        n = len(b["head"])
        p = bytes([n, len(b["rows"]), 255 if b["hi"] is None else b["hi"]]) + bytes(b["widths"] or [0] * n)
        p += b"".join(_s8(x) for x in b["head"]) + b"".join(_s8(x) for row in b["rows"] for x in row)
    elif t == "image":
        p = struct.pack("<BHH", b["slot"], b["w"], b["h"]) + _s8(b["caption"])
    elif t == "chips":
        p = bytes([len(b["labels"])]) + b"".join(_s8(x) for x in b["labels"])
    elif t == "divider":
        p = b""
    else:  # space
        p = bytes([b["px"]])
    return struct.pack("<BH", BLOCKS[t], len(p)) + p


class _Reader:
    def __init__(self, data):
        self.d, self.i = data, 0

    def take(self, n):
        if self.i + n > len(self.d):
            raise ValueError("whiteboard card: truncated")
        self.i += n
        return self.d[self.i - n:self.i]

    def u8(self):
        return self.take(1)[0]

    def u16(self):
        return struct.unpack("<H", self.take(2))[0]

    def text(self, n):
        try:
            return self.take(n).decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("whiteboard card: text is not UTF-8")

    def s8(self):
        return self.text(self.u8())

    def s16(self):
        return self.text(self.u16())


def _decode_block(card, t, r):
    if t == "title":
        return {"type": t, "text": r.s16(), "icon": r.s8()}
    if t == "text":
        code = r.u8()
        if code < len(TONES):
            tone = TONES[code]
        elif SESSION_TONE + 1 <= code <= SESSION_TONE + 6:
            tone = code - SESSION_TONE
        else:
            tone = "normal"
            card._note(f"unknown tone code {code}, normal used")
        return {"type": t, "tone": tone, "text": r.s16()}
    if t == "heading":
        return {"type": t, "text": r.s8()}
    if t == "kv":
        return {"type": t, "rows": [[r.s8(), r.s8()] for _ in range(r.u8())]}
    if t == "list":
        flags = r.u8()
        return {"type": t, "numbered": bool(flags & 1), "items": [r.s16() for _ in range(r.u8())]}
    if t == "steps":
        return {"type": t, "items": [r.s16() for _ in range(r.u8())]}
    if t == "table":
        ncols, nrows, hi = r.u8(), r.u8(), r.u8()
        widths = list(r.take(ncols))
        head = [r.s8() for _ in range(ncols)]
        rows = [[r.s8() for _ in range(ncols)] for _ in range(nrows)]
        return {"type": t, "head": head, "rows": rows, "hi": hi if hi < nrows else None,
                "widths": widths if any(widths) else None}
    if t == "image":
        slot, w, h = struct.unpack("<BHH", r.take(5))
        return {"type": t, "slot": slot, "w": w, "h": h, "caption": r.s8()}
    if t == "chips":
        return {"type": t, "labels": [r.s8() for _ in range(r.u8())]}
    if t == "divider":
        return {"type": t}
    return {"type": t, "px": r.u8()}  # space


# ---- the preview's geometry, in screen pixels (drawn twice as large, then scaled down)
SC = 2
HDR = 26                # header bar
TOP = HDR + 4           # where the first block starts
LINE = 18               # body text line pitch
WRAP_TEXT, WRAP_LIST, WRAP_STEP = 296, 270, 256   # on the 320 px screen; see the module's doc
ROLES = {"body": ("segoeui.ttf", "DejaVuSans.ttf", 14), "strong": ("seguisb.ttf", "DejaVuSans-Bold.ttf", 16),
         "title": ("seguisb.ttf", "DejaVuSans-Bold.ttf", 24)}
FONT_DIRS = ("C:/Windows/Fonts", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/TTF", "/usr/share/fonts/dejavu")
_fonts, _measure = {}, []


def font(role, scale=SC):
    if (role, scale) not in _fonts:
        from PIL import ImageFont
        win, other, size = ROLES[role]
        paths = [os.path.join(d, f) for d in FONT_DIRS for f in (win, other)]
        path = next((p for p in paths if os.path.exists(p)), None)
        _fonts[role, scale] = ImageFont.truetype(path, size * scale) if path else ImageFont.load_default(size * scale)
    return _fonts[role, scale]


def text_width(s, role="body"):
    """Width in screen pixels."""
    if not _measure:
        from PIL import Image, ImageDraw
        _measure.append(ImageDraw.Draw(Image.new("L", (1, 1))))
    return _measure[0].textlength(s, font=font(role)) / SC


def wrap(text, width, role="body"):
    """The lines of a text body at that width: the rule in the module's doc."""
    lines = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            joined = f"{line} {word}" if line else word
            if text_width(joined, role) <= width:
                line = joined
                continue
            if line:
                lines.append(line)
            while text_width(word, role) > width and len(word) > 1:
                k = 1
                while k < len(word) and text_width(word[:k + 1], role) <= width:
                    k += 1
                lines.append(word[:k])
                word = word[k:]
            line = word
        lines.append(line)
    return lines


def ellipsize(s, width, role="body"):
    if text_width(s, role) <= width:
        return s
    lo, hi = 0, len(s)
    while lo < hi:  # the longest start that fits with its ellipsis
        mid = (lo + hi + 1) // 2
        if text_width(s[:mid].rstrip() + "\u2026", role) <= width:
            lo = mid
        else:
            hi = mid - 1
    return s[:lo].rstrip() + "\u2026"


class _Pen:
    """Draws in screen pixels on a canvas SC times larger; with no canvas it only measures."""

    def __init__(self, canvas):
        from PIL import ImageDraw
        self.canvas, self.d = canvas, None if canvas is None else ImageDraw.Draw(canvas)

    def rect(self, x, y, w, h, colour, r=8):
        if self.d:
            self.d.rounded_rectangle([x * SC, y * SC, (x + w) * SC - 1, (y + h) * SC - 1], r * SC, fill=COLOURS[colour])

    def disc(self, x, y, size, colour):
        if self.d:
            self.d.ellipse([x * SC, y * SC, (x + size) * SC, (y + size) * SC], fill=COLOURS[colour])

    def number(self, x, y, n):  # a numbered disc, 18 px; stretched into a pill when the number is wider
        s = str(n)
        w = max(18, text_width(s) + 6)
        self.rect(x, y, w, 18, "disc", 9)
        self.text(x + w / 2, y, s, "body", "accent", "c")

    def text(self, x, y, s, role="body", colour="normal", align="l"):
        if self.d:
            w = text_width(s, role)
            x = x - w / 2 if align == "c" else x - w if align == "r" else x
            fill = colour if isinstance(colour, tuple) else tone_colour(colour)
            self.d.text((x * SC, y * SC), s, font=font(role), fill=fill)

    def paste(self, im, x, y):
        if self.canvas is not None:
            from PIL import Image
            self.canvas.paste(im.resize((im.width * SC, im.height * SC), Image.NEAREST), (int(x * SC), int(y * SC)))


class Card:
    """A card: its title (the header bar and the history list), an id (the same id replaces a live card), blocks."""

    def __init__(self, title="", id=None):
        self.notes, self.blocks, self.pixels, self.flags, self._n = [], [], {}, 0, 0
        self.header = self._s(title, MAX_TITLE, "card title")
        self.id = self._card_id(id)

    # ---- bookkeeping
    def _note(self, s):
        if s not in self.notes:
            self.notes.append(s)

    def _card_id(self, v):
        """1..0x7FFF as given; a word is turned into a number in that range, the same each time; none: an id of
        the hub's own, 0x8000..0xFFFF, so it never replaces a card by chance."""
        n = _int(v)
        if v is None or (isinstance(v, str) and not v.strip()):
            Card._auto = 0x8000 + (getattr(Card, "_auto", int.from_bytes(os.urandom(2), "little")) + 1) % 0x8000
            return Card._auto
        if n is not None and 1 <= n <= 0x7FFF:
            return n
        if n is None and isinstance(v, str):
            return zlib.crc32(_clean(v, False).encode("utf-8", "replace")) % 0x7FFF + 1
        self._note(f"card id {_show(v)} is not 1..32767: another number used")
        return zlib.crc32(_show(v).encode()) % 0x7FFF + 1

    def _s(self, v, limit, where, lines=False):
        if not isinstance(v, str):
            if v is not None and not isinstance(v, (int, float)):
                self._note(f"{where}: {type(v).__name__} turned into text")
            v = _flat(v)
        v = _clean(v[:limit * 8 + 64], lines)
        if len(v) > limit:
            v = v[:limit - 1].rstrip() + "\u2026"
            self._note(f"{where}: cut to {limit} characters")
        return v

    def _strings(self, v, where, limit, size, what, lines=False, keep_empty=False):
        """A list of strings from anything: a lone value is a list of one, at most `limit` kept."""
        if v is None:
            return []
        if isinstance(v, dict):
            v = list(v.values())
        elif not isinstance(v, (list, tuple)):
            v = [v]
        out, empty = [], False
        for x in v:
            if len(out) == limit:
                self._note(f"{where}: more than {limit} {what}, the rest dropped")
                break
            s = self._s(x, size, where, lines)
            if s or keep_empty:
                out.append(s)
            else:
                empty = True
        if empty:
            self._note(f"{where}: empty {what} dropped")
        return out

    def _at(self, kind):
        """The name of the block being added, for notes; None once the card is full."""
        self._n += 1
        if len(self.blocks) >= MAX_BLOCKS:
            self._note(f"more than {MAX_BLOCKS} blocks: the rest dropped")
            return None
        return f"block {self._n} ({kind})"

    def _add(self, where, block):
        if block:
            self.blocks.append(block)
        else:
            self._note(f"{where}: empty, dropped")
        return self

    def _tone(self, v, where):
        if v is None:
            return "normal"
        n = _int(v)
        if n is not None and 1 <= n <= 6:
            return n
        if isinstance(v, str) and v.strip().lower() in TONES + ("",):
            return v.strip().lower() or "normal"
        self._note(f"{where}: unknown tone {_show(v)}, normal used (tones: {' '.join(TONES)})")
        return "normal"

    # ---- the blocks
    def title(self, text, icon=""):
        w = self._at("title")
        if not w:
            return self
        s = self._s(text, MAX_TITLE, w)
        return self._add(w, s and {"type": "title", "text": s, "icon": self._s(icon, MAX_SHORT, w + " icon")})

    def text(self, text, tone="normal"):
        w = self._at("text")
        if not w:
            return self
        s = self._s(text, MAX_BODY, w, lines=True)
        return self._add(w, s and {"type": "text", "tone": self._tone(tone, w), "text": s})

    def heading(self, text):
        w = self._at("heading")
        if not w:
            return self
        s = self._s(text, MAX_SHORT, w)
        return self._add(w, s and {"type": "heading", "text": s})

    def kv(self, rows):
        w = self._at("kv")
        if not w:
            return self
        if isinstance(rows, dict):
            rows = list(rows.items())
        elif not isinstance(rows, (list, tuple)):
            rows = [] if rows is None else [rows]
        pairs = []
        for r in rows:
            if len(pairs) == MAX_KV:
                self._note(f"{w}: more than {MAX_KV} rows, the rest dropped")
                break
            if isinstance(r, dict):
                r = list(r.values())
            if not isinstance(r, (list, tuple)):
                self._note(f"{w}: a row is not a [key, value] pair")
                r = [r]
            if len(r) > 2:
                self._note(f"{w}: a row has more than a key and a value, the rest dropped")
            k, v = (list(r) + ["", ""])[:2]
            k, v = self._s(k, MAX_SHORT, w), self._s(v, MAX_SHORT, w)
            if k or v:
                pairs.append([k, v])
        return self._add(w, pairs and {"type": "kv", "rows": pairs})

    def list(self, items, numbered=False):
        w = self._at("list")
        if not w:
            return self
        items = self._strings(items, w, MAX_LIST, MAX_BODY, "items", lines=True)
        return self._add(w, items and {"type": "list", "numbered": _flag(numbered), "items": items})

    def steps(self, items):
        w = self._at("steps")
        if not w:
            return self
        items = self._strings(items, w, MAX_STEPS, MAX_BODY, "steps", lines=True)
        return self._add(w, items and {"type": "steps", "items": items})

    def table(self, head, rows, hi=None, widths=None):
        w = self._at("table")
        if not w:
            return self
        head = self._strings(head, w, MAX_COLS, MAX_SHORT, "columns", keep_empty=True)
        if rows is None:
            rows = []
        elif isinstance(rows, dict) or not isinstance(rows, (list, tuple)):
            self._note(f"{w}: rows must be a list of lists")
            rows = [rows]
        cells = []
        for r in rows:
            if len(cells) == MAX_ROWS:
                self._note(f"{w}: more than {MAX_ROWS} rows, the rest dropped")
                break
            r = self._strings(r, w, MAX_COLS, MAX_SHORT, "columns", keep_empty=True)
            if any(r):
                cells.append(r)
            else:
                self._note(f"{w}: empty rows dropped")
        n = len(head) or max((len(r) for r in cells), default=0)
        if not n:
            return self._add(w, None)
        if n < MIN_COLS:
            self._note(f"{w}: a table has {MIN_COLS} to {MAX_COLS} columns, an empty one added")
            n = MIN_COLS
        if any(len(r) > n for r in cells):
            self._note(f"{w}: rows longer than the head cut to {n} cells")
        head = (head + [""] * n)[:n]
        cells = [(r + [""] * n)[:n] for r in cells]
        h = _int(hi)
        if hi is not None and hi != "" and (h is None or not 0 <= h < len(cells)):
            self._note(f"{w}: hi {_show(hi)} is not a row index (0..{len(cells) - 1}), ignored")
            h = None
        ws = None
        if widths is not None:
            ws = [_int(x) for x in widths] if isinstance(widths, (list, tuple)) else []
            if len(ws) != n or any(x is None or not 0 <= x <= 100 for x in ws) or sum(ws) > 100:
                self._note(f"{w}: widths must be {n} percentages adding up to 100 at most, ignored")
                ws = None
            elif not any(ws):
                ws = None
        return self._add(w, {"type": "table", "head": head, "rows": cells, "hi": h, "widths": ws})

    def image(self, pixels, caption="", w=None, h=None):
        """A picture of the hub's own (a file, a chart): a PIL image, or RGB565 big-endian bytes with w and h.
        Larger than IMAGE_W x IMAGE_H, it is scaled down. Its pixels travel apart, see image_chunks()."""
        where = self._at("image")
        if not where:
            return self
        slots = {b["slot"] for b in self.blocks if b["type"] == "image"}
        if len(slots) >= MAX_IMAGES:
            self._note(f"{where}: more than {MAX_IMAGES} images, dropped")
            return self
        im = None
        if isinstance(pixels, (bytes, bytearray, memoryview)):
            data = bytes(pixels)
            if not (isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0 and len(data) == w * h * 2):
                raise ValueError("raw RGB565 pixels need w and h, and w * h * 2 bytes")
            if w > IMAGE_W or h > IMAGE_H:
                im = _from565(data, w, h)
        else:
            im = pixels.convert("RGB")
        if im is not None:
            if im.width > IMAGE_W or im.height > IMAGE_H:
                from PIL import Image
                im = im.copy()
                im.thumbnail((IMAGE_W, IMAGE_H), Image.LANCZOS)
                self._note(f"{where}: scaled down to {im.width}x{im.height}")
            w, h, data = im.width, im.height, _to565(im)
        slot = min(set(range(MAX_IMAGES)) - slots)
        self.pixels[slot] = data
        return self._add(where, {"type": "image", "slot": slot, "w": w, "h": h,
                                 "caption": self._s(caption, MAX_SHORT, where)})

    def chips(self, labels):
        w = self._at("chips")
        if not w:
            return self
        labels = self._strings(labels, w, MAX_CHIPS, MAX_SHORT, "chips")
        return self._add(w, labels and {"type": "chips", "labels": labels})

    def divider(self):
        w = self._at("divider")
        return self._add(w, {"type": "divider"}) if w else self

    def space(self, px=12):
        w = self._at("space")
        if not w:
            return self
        n = _int(px)
        if n is None:
            self._note(f"{w}: px {_show(px)} is not a number, 12 used")
            n = 12
        if not SPACE_MIN <= n <= SPACE_MAX:
            n = min(SPACE_MAX, max(SPACE_MIN, n))
            self._note(f"{w}: px kept within {SPACE_MIN}..{SPACE_MAX}")
        return self._add(w, {"type": "space", "px": n})

    # ---- from the model
    FIELDS = {"title": ("text", "icon"), "text": ("text", "tone"), "heading": ("text",), "kv": ("rows",),
              "list": ("items", "numbered"), "steps": ("items",), "table": ("head", "rows", "hi", "widths"),
              "chips": ("labels",), "divider": (), "space": ("px",)}

    @classmethod
    def from_json(cls, args):
        """A card from the board tool's arguments {title, blocks: [{type, ...}], id?}. Never raises: what cannot be
        used is dropped or mended, and card.notes says so."""
        if not isinstance(args, dict):
            card = cls("")
            card._note("the arguments were not an object: empty card")
            return card
        card = cls(args.get("title"), id=args.get("id"))
        if not card.header:
            card._note("the card has no title")
        blocks = args.get("blocks")
        if isinstance(blocks, dict):
            blocks = [blocks]
        elif isinstance(blocks, str):
            card._note("blocks must be a list of objects: the text was shown as a text block")
            blocks = [{"type": "text", "text": blocks}]
        elif not isinstance(blocks, (list, tuple)):
            card._note("blocks must be a list of objects" if blocks is not None else "the card has no blocks")
            blocks = []
        for i, b in enumerate(blocks, 1):
            card._n = i - 1
            if len(card.blocks) >= MAX_BLOCKS:
                card._note(f"more than {MAX_BLOCKS} blocks: the rest dropped")
                break
            if isinstance(b, str):
                card._note(f"block {i}: a string, shown as a text block")
                b = {"type": "text", "text": b}
            if not isinstance(b, dict):
                card._note(f"block {i}: not an object, dropped")
                continue
            kind = b.get("type")
            kind = kind.strip().lower() if isinstance(kind, str) else kind
            if kind == "image":
                card._note(f"block {i}: images are added by the hub, not by the tool; dropped")
                continue
            if kind not in cls.FIELDS:
                card._note(f"block {i}: unknown type {_show(kind)}, dropped (types: {' '.join(cls.FIELDS)})")
                continue
            if kind == "chips" and "labels" not in b and "items" in b:
                b = {**b, "labels": b["items"]}
            fields = {k: b[k] for k in cls.FIELDS[kind] if k in b and b[k] is not None}
            if kind == "table":
                fields.setdefault("head", None)
                fields.setdefault("rows", None)
            elif kind in ("title", "text", "heading"):
                fields.setdefault("text", "")
            elif kind in ("list", "steps"):
                fields.setdefault("items", None)
            elif kind == "kv":
                fields.setdefault("rows", None)
            elif kind == "chips":
                fields.setdefault("labels", None)
            getattr(card, kind)(**fields)
        return card

    # ---- bytes
    def encode(self):
        """The payload of the 'W' frame. Beyond MAX_BYTES the last blocks are dropped (whole, never split), from the
        card too so that its preview is what the board shows, and a note says so."""
        title = _s8(self.header)
        size, out = 7 + len(title), []
        for b in self.blocks:
            e = _encode_block(b)
            if size + len(e) > MAX_BYTES:
                break
            size += len(e)
            out.append(e)
        if len(out) < len(self.blocks):
            self._note(f"card larger than {MAX_BYTES} bytes: its last {len(self.blocks) - len(out)} blocks dropped")
            self.blocks = self.blocks[:len(out)]
        return b"RB" + struct.pack("<BBHB", VERSION, self.flags, self.id, len(out)) + title + b"".join(out)

    def image_chunks(self, max=CHUNK):
        """The payloads of the 'w' frames: id:u16 slot:u8 total:u32 offset:u32 then pixels, each at most `max` bytes
        with its header. Raw RGB565, big endian (the board draws with LV_COLOR_16_SWAP) (TODO: deflate, FLAG_DEFLATE)."""
        room = max - CHUNK_HEAD
        if room < 1:
            raise ValueError(f"chunks need more than {CHUNK_HEAD} bytes")
        for b in self.blocks:
            data = self.pixels.get(b["slot"]) if b["type"] == "image" else None
            for off in range(0, len(data or b""), room):
                yield struct.pack("<HBII", self.id, b["slot"], len(data), off) + data[off:off + room]

    @classmethod
    def decode(cls, data):
        """A card from a 'W' payload (without pixels). Blocks of an unknown type are skipped by their length;
        anything truncated or malformed raises ValueError."""
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise ValueError("whiteboard card: not bytes")
        r = _Reader(bytes(data))
        if r.take(2) != b"RB":
            raise ValueError("whiteboard card: not RWB")
        if r.u8() != VERSION:
            raise ValueError("whiteboard card: unknown version")
        card = cls.__new__(cls)
        card.notes, card.blocks, card.pixels, card._n = [], [], {}, 0
        card.flags, card.id = r.u8(), r.u16()
        n = r.u8()
        card.header = r.s8()
        for _ in range(n):
            t, size = r.u8(), r.u16()
            payload = _Reader(r.take(size))
            if t not in NAMES:
                card._note(f"unknown block type {t} skipped")
                continue
            card.blocks.append(_decode_block(card, NAMES[t], payload))  # bytes left in a block: a newer field
        if r.i != len(r.d):
            raise ValueError("whiteboard card: bytes after the last block")
        return card

    # ---- the preview
    def _paint(self, canvas, W):
        """Lays the blocks out from TOP down (drawing them when there is a canvas); returns where they end."""
        pen, y = _Pen(canvas), TOP
        for b in self.blocks:
            t = b["type"]
            if t == "title":
                pen.text(12, y, ellipsize(b["text"], W - 24, "title"), "title")
                y += 34
            elif t == "text":
                lines = wrap(b["text"], W - 24)
                for j, line in enumerate(lines):
                    pen.text(12, y + j * LINE, line, "body", b["tone"])
                y += len(lines) * LINE + 4
            elif t == "heading":
                pen.text(12, y + 2, ellipsize(b["text"], W - 24, "strong"), "strong", "accent")
                y += 26
            elif t == "kv":
                rows = b["rows"]
                pen.rect(10, y, W - 20, len(rows) * 26 + 8, "card", 10)
                for i, (k, v) in enumerate(rows):
                    v = ellipsize(v, (W - 40) * 0.6, "strong")
                    pen.text(20, y + 8 + i * 26, ellipsize(k, W - 52 - text_width(v, "strong")), "body", "dim")
                    pen.text(W - 20, y + 6 + i * 26, v, "strong", "normal", "r")
                y += len(rows) * 26 + 16
            elif t == "list":
                for i, s in enumerate(b["items"]):
                    if b["numbered"]:
                        pen.number(12, y, i + 1)
                    else:
                        pen.disc(16, y + 8, 5, "bullet")
                    lines = wrap(s, W - 50)
                    for j, line in enumerate(lines):
                        pen.text(38, y + j * LINE, line)
                    y += len(lines) * LINE + 8
                y += 6
            elif t == "steps":
                for i, s in enumerate(b["items"]):
                    lines = wrap(s, W - 64)
                    pen.rect(10, y, W - 20, LINE * len(lines) + 14, "card", 10)
                    pen.number(18, y + 8, i + 1)
                    for j, line in enumerate(lines):
                        pen.text(44, y + 7 + j * LINE, line)
                    y += LINE * len(lines) + 20
            elif t == "table":
                y = self._paint_table(pen, b, y, W)
            elif t == "image":
                x = (W - b["w"]) / 2
                if b["slot"] in self.pixels:
                    pen.paste(_from565(self.pixels[b["slot"]], b["w"], b["h"]), x, y)
                else:
                    pen.rect(x, y, b["w"], b["h"], "card", 10)
                    pen.text(W / 2, y + b["h"] / 2 - 9, f"image {b['w']}x{b['h']}", "body", "dim", "c")
                y += b["h"] + 8
                if b["caption"]:
                    pen.text(12, y - 4, ellipsize(b["caption"], W - 24), "body", "dim")
                    y += LINE + 2
            elif t == "chips":
                x = 12
                for s in b["labels"]:
                    s = ellipsize(s, W - 24 - 22)
                    w = text_width(s) + 22
                    if x > 12 and x + w > W - 12:
                        x, y = 12, y + 36
                    pen.rect(x, y, w, 28, "disc", 14)
                    pen.text(x + w / 2, y + 4, s, "body", "accent", "c")
                    x += w + 8
                y += 38
            elif t == "divider":
                pen.rect(12, y + 6, W - 24, 1, "line", 0)
                y += 13
            elif t == "space":
                y += b["px"]
        return y

    @staticmethod
    def _paint_table(pen, b, y, W):
        n, rows = len(b["head"]), b["rows"]
        inner = W - 32
        ws = b["widths"] or [0] * n
        free = [i for i in range(n) if not ws[i]]
        share = (100 - sum(ws)) / len(free) if free else 0
        px = [inner * (ws[i] or share) / 100 for i in range(n)]
        xs = [16 + sum(px[:i]) for i in range(n)]
        pen.rect(10, y, W - 20, 24 + len(rows) * 26 + 6, "card", 10)
        for i, h in enumerate(b["head"]):
            pen.text(xs[i], y + 4, ellipsize(h, px[i] - 6), "body", "dim")
        yy = y + 26
        for r, row in enumerate(rows):
            hi = r == b["hi"]
            if hi:
                pen.rect(14, yy - 2, W - 28, 24, "hi_row", 8)
            role = "strong" if hi else "body"
            for i, c in enumerate(row):
                pen.text(xs[i], yy if not hi else yy - 1, ellipsize(c, px[i] - 6, role), role,
                         "hi_text" if hi and i == 0 else "normal")
            yy += 26
        return y + 24 + len(rows) * 26 + 14

    def height(self, width=320):
        """The whole card's height on screen, header and bottom margin included."""
        return self._paint(None, width) + 8

    def preview(self, path=None, width=320, height=240, scroll=0, scale=1):
        """One screen of the card scrolled by `scroll` px (height=None: the whole card at once), as the board would
        show it: header bar, scrollbar. Drawn at 2x and scaled down unless scale=2. Saved to path if given."""
        from PIL import Image
        W, total = width, self.height(width)
        H = height or total
        top = max(0, min(int(scroll), total - H))
        canvas = Image.new("RGB", (W * SC, max(total, H) * SC), COLOURS["bg"])
        self._paint(canvas, W)
        view = canvas.crop((0, top * SC, W * SC, (top + H) * SC))
        pen = _Pen(view)
        pen.rect(0, 0, W, HDR, "bg", 0)
        pen.rect(0, HDR, W, 1, "line", 0)
        sub = ""
        if total > H:
            page, pages = H - HDR, -(-(total - HDR) // (H - HDR))
            sub = f"{pages if top >= total - H else min(pages, 1 + round(top / page))} / {pages}"
            bar = max(20, page * page / (total - HDR))
            pen.rect(W - 5, HDR + 4 + (page - 8 - bar) * top / (total - H), 3, bar, "bar", 2)
        pen.text(W - 12, 5, sub, "body", "dim", "r")
        pen.text(12, 3, ellipsize(self.header, W - 32 - text_width(sub), "strong"), "strong")
        pen.rect(W / 2 - 30, H - 5, 60, 3, "bar", 2)  # the grab handle
        if scale != SC:
            view = view.resize((W * scale, H * scale), Image.LANCZOS)
        if path:
            view.save(path)
        return view

    def scrolls(self, width=320, height=240):
        """The scroll positions that show the whole card screen by screen, the last one at the very bottom."""
        end = max(0, self.height(width) - height)
        return sorted(set(list(range(0, end, height - HDR)) + [end]))

    def preview_sheet(self, path=None, width=320, height=240, columns=3):
        """Every screen of the card side by side, each labelled with its scroll position."""
        from PIL import Image, ImageDraw
        frames = [(s, self.preview(None, width, height, s)) for s in self.scrolls(width, height)]
        cols = min(columns, len(frames))
        rows = -(-len(frames) // cols)
        sheet = Image.new("RGB", (cols * (width + 20) + 20, rows * (height + 40) + 20), (40, 40, 50))
        d = ImageDraw.Draw(sheet)
        for i, (s, im) in enumerate(frames):
            x, y = 20 + i % cols * (width + 20), 20 + i // cols * (height + 40)
            sheet.paste(im, (x, y))
            d.text((x, y + height + 4), f"scroll {s}", font=font("body", 1), fill=(200, 200, 210))
        if path:
            sheet.save(path)
        return sheet


# ---- sample cards (made-up content), for hubctl.py board preview and the tests
def sample_recipe():
    c = Card("Potato gratin", id=101)
    c.title("Potato gratin")
    c.kv([("Serves", "4"), ("Prep", "20 min"), ("Oven", "1 h 10 at 160 \u00b0C")])
    c.heading("Ingredients")
    c.list(["1 kg waxy potatoes", "40 cl cream", "20 cl milk", "2 garlic cloves", "Nutmeg, salt, pepper"])
    c.heading("Steps")
    c.steps(["Slice the potatoes thin. Do not rinse them: the starch thickens the sauce.",
             "Warm the milk and cream with crushed garlic and nutmeg, pour over the potatoes.",
             "Bake 1 h 10 at 160 \u00b0C, until a knife slides in without resistance."])
    c.chips(["Start 70 min timer"])
    return c


def sample_transit():
    c = Card("Next buses", id=102)
    c.title("Line 12 to Harbour")
    c.text("From Maple Street, stop B", tone="dim")
    c.table(["Leaves", "In", "To"], [["14:32", "4 min", "Harbour"], ["14:47", "19 min", "Harbour"],
                                     ["15:02", "34 min", "Old Mill"], ["15:17", "49 min", "Harbour"],
                                     ["15:32", "64 min", "Harbour"]], hi=0, widths=[30, 30, 40])
    c.text("Live data, updated 14:28", tone="dim")
    c.chips(["Remind me"])
    return c


def sample_notes():
    c = Card("Meeting notes", id=103)
    c.title("Garden club, Tuesday")
    c.text("We met in the community hall at seven. Eleven members came, two sent apologies. The main topic was the "
           "spring plant sale, and whether to move it to the larger car park behind the library this year.")
    c.heading("Decisions")
    c.list(["Plant sale on the second Saturday of April, 9:00 to 13:00",
            "Move to the library car park if the council agrees",
            "Prices stay the same as last year"], numbered=True)
    c.divider()
    c.heading("Open questions")
    c.text("Who brings the folding tables? The hall's tables are booked that weekend.", tone="warn")
    c.text("The greenhouse roof is fixed and watertight again.", tone="ok")
    c.text("The seed order missed the deadline: no tomato seedlings this year.", tone="bad")
    c.space(12)
    c.text("Caf\u00e9 cr\u00e8me and na\u00efve r\u00e9sum\u00e9s: accents come through. A very long word such as "
           "Donaudampfschifffahrtsgesellschaftskapit\u00e4nsm\u00fctze is broken where it stops fitting.", tone="dim")
    return c


SAMPLES = {"recipe": sample_recipe, "transit": sample_transit, "notes": sample_notes}
