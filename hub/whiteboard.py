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

Text is measured with the board's own fonts (fontmetrics.py, made by make_fontmetrics.py from the firmware's font
tables: Montserrat Medium's advances and kerning, the accented letters behind it), and wrapped as the board's LVGL wraps
it (lv_txt_get_next_line, copied below): a text body breaks at "\\n", and a line ends after the last word that fits
the block's text width (WRAP_TEXT = 296 px for a text block on the 320 px screen; list items and steps are indented, so
WRAP_LIST = 270 and WRAP_STEP = 256), a word ending at a space or after one of , . ; : - _ ; a word wider than a
whole line is broken before its first character that does not fit. Lines are LINE = 18 px apart, in the 14 px font.
One-line fields (titles, headings, cells, keys, values, chips) are cut by LVGL with "..." (LV_LABEL_LONG_DOT, copied
in ellipsize()). Every string is first made of characters the board's font has (board_text()): the rest are replaced.
"""
import math, os, re, struct, unicodedata, zlib

import fontmetrics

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
MAX_CHIP = 24           # characters: a chip's label
MAX_ASK = 80            # characters: the words of a chip's ask: act
MAX_IMAGES = 3
IMAGE_W, IMAGE_H = 300, 160
CHART_POINTS = 12       # a chart's values (and labels)
CHART_MAX = 1e12        # a chart's numbers are kept within +-this
SPACE_MIN, SPACE_MAX = 4, 48
CHUNK = 4096            # largest 'w' payload, its 11-byte header included
CHUNK_HEAD = struct.calcsize("<HBII")

BLOCKS = {"title": 1, "text": 2, "heading": 3, "kv": 4, "list": 5, "steps": 6, "table": 7, "image": 8, "chips": 9,
          "divider": 10, "space": 11}
NAMES = {v: k for k, v in BLOCKS.items()}
TONES = ("normal", "dim", "accent", "ok", "warn", "bad")  # wire codes 0..5
SESSION_TONE = 0x10     # a session colour n (1..6) is the tone code 0x10 + n
FLAG_DEFLATE = 0x01     # card flags bit 0, reserved: image pixels deflated. TODO: never set yet, pixels go raw
# What a tapped chip does: a closed list. The hub's own acts (a timer, an alarm, a pomodoro, an ask) travel as "hub"
# only: their words stay on the hub, which a tap asks (E "chip <card> <n>", hub.py chip_tapped). The board does the
# others itself. On the wire, a byte a chip after its block's labels (0: it only shows).
OPEN_PAGES = ("home", "notes", "weather", "clock", "settings")
ACT_CODES = {None: 0, "hub": 1, "close": 2, **{f"open:{p}": 3 + i for i, p in enumerate(OPEN_PAGES)}}
ACT_NAMES = {v: k for k, v in ACT_CODES.items()}
HUB_ACTS = ("timer", "alarm", "pomodoro", "ask")
ACTS_HELP = ("timer:MINUTES (1..120), alarm:HH:MM, pomodoro, ask:WORDS (80 characters at most), "
             "open:" + "|".join(OPEN_PAGES) + ", close")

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
    "tap": (44, 52, 80), "pressed": (60, 74, 136),  # a chip that does something; under the finger (the board's own)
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


# ---- the board's fonts: font14, font16 and font24 of the firmware (common/accents.h), measured as LVGL measures
class _Font:
    def __init__(self, size, f):
        self.size, self.line_height, self.base_line = size, f["line_height"], f["base_line"]
        self.adv = {**f["adv"], **f["symbol_adv"]}  # 1/16 px
        self.fallback = f["fallback_adv"]           # the accented letters: another font, never kerned
        self.kern = {a + b: v for a, (rights, values) in f["kern"].items() for b, v in zip(rights, values)}

    def glyph(self, c, nxt=""):
        """lv_font_get_glyph_width(): whole pixels, kerned with the next letter when both are Montserrat's."""
        a = self.adv.get(c)
        if a is not None:
            return (a + (self.kern.get(c + nxt, 0) if nxt else 0) + 8) >> 4
        a = self.fallback.get(c)
        if a is not None:
            return (a + 8) >> 4
        o = ord(c)  # not in the font: LVGL draws a box (LV_USE_FONT_PLACEHOLDER), or nothing for these
        return 0 if o < 0x20 or o in (0xF8FF, 0x200C) else self.line_height // 2 + 2

    def width(self, s, i=0, j=None):
        """lv_txt_get_width() of s[i:j]; its last letter kerned with the one after it, as LVGL reads on."""
        j = len(s) if j is None else j
        return sum(self.glyph(s[k], s[k + 1] if k + 1 < len(s) else "") for k in range(i, j))


FONTS = {size: _Font(size, f) for size, f in fontmetrics.FONTS.items()}
ROLE_SIZE = {"body": 14, "strong": 16, "title": 24}
SYMBOLS = frozenset(map(chr, fontmetrics.SYMBOLS))
# what every size of the board's font can draw, its LV_SYMBOL_ glyphs left out
COVERED = frozenset.intersection(*(frozenset(f.adv) | frozenset(f.fallback) for f in FONTS.values())) - SYMBOLS


# ---- characters: only what the board's font has reaches a card
_PLAIN = {  # for characters the font lacks; used only when the font lacks them
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'", "\u02bc": "'", "\u02b9": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"', "\u2033": '"', "\u02ba": '"',
    "\u00ab": '"', "\u00bb": '"', "\u2039": "<", "\u203a": ">",
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-", "\u2212": "-",
    "\u2043": "-", "\u2022": "-", "\u2023": "-", "\u2219": "-", "\u25e6": "-", "\u25aa": "-", "\u25cf": "-",
    "\u00b7": "-", "\u2026": "...", "\u00d7": "x", "\u2715": "x", "\u2716": "x", "\u2a2f": "x", "\u00f7": "/",
    "\u2044": "/", "\u2215": "/", "\u2192": "->", "\u27f6": "->", "\u21d2": "=>", "\u2190": "<-", "\u27f5": "<-",
    "\u21d0": "<=", "\u2194": "<->", "\u21d4": "<=>", "\u2191": "^", "\u2193": "v", "\u2264": "<=", "\u2265": ">=",
    "\u2260": "!=", "\u2248": "~", "\u2122": "TM", "\u00a9": "(c)", "\u00ae": "(R)", "\u20ac": "EUR",
    "\u0152": "OE", "\u0153": "oe",
}
_GONE = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\u20e3"
                   "\u3164\ufe00-\ufe0f\ufeff\uffa0\U0001f3fb-\U0001f3ff\U000e0000-\U000e0fff]")  # invisible: dropped


def board_text(s):
    """s made of characters the board's font has, and how many it could not show as they are: typographic ones
    become their plain look ("\u2019" ', "\u2014" -, "\u2026" ..., "\u2192" ->), invisible ones go, odd spaces are spaces,
    a letter the font lacks loses its accent ("\u0101" a), and anything else (emoji, other scripts, the board's own
    symbols) is "?". The same string again is unchanged."""
    s = _GONE.sub("", unicodedata.normalize("NFC", s))
    if all(c in COVERED or c == "\n" for c in s):
        return s, 0
    out, n = [], 0
    for c in s:
        if c in COVERED or c == "\n":
            out.append(c)
            continue
        cat = unicodedata.category(c)
        if cat == "Zs":
            out.append(" ")
            continue
        if cat in ("Cc", "Cf", "Mn", "Me", "Zl", "Zp"):
            continue
        n += 1
        plain = _PLAIN.get(c)
        if plain is None or not all(x in COVERED for x in plain):
            plain = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x))
            if not plain.strip() or not all(x in COVERED for x in plain):
                plain = "?"
        out.append(plain)
    return "".join(out), n


def _unshown_note(n):
    return (f"{n} character{'s' if n > 1 else ''} the screen cannot show {'were' if n > 1 else 'was'} replaced "
            "(it has ASCII and the Latin-1 accents; no emoji, curly quotes, long dashes or other symbols)")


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


def _number(v):
    """A float from a number or a numeric string ("12.5", "3,5", "1,234", "-7"), else None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        try:
            return float(v)
        except OverflowError:  # an int too large for a float
            return math.inf if v > 0 else -math.inf
    if not isinstance(v, str) or len(v) > 40:
        return None
    s = v.strip().replace("_", "").replace(" ", "").replace("\u00a0", "").replace("\u202f", "")
    if "," in s:
        s = s.replace(",", ".") if "." not in s and s.count(",") == 1 and not re.fullmatch(r"-?\d{1,3},\d{3}", s) \
            else s.replace(",", "")
    if not re.fullmatch(r"[-+]?(\d+(\.\d*)?|\.\d+)([eE][-+]?\d{1,3})?", s):
        return None
    return float(s)


def _flag(v):
    if isinstance(v, str):
        return v.strip().lower() not in ("", "0", "false", "no", "off", "none")
    return bool(v)


def _show(v):  # a short picture of a bad value, for a note
    try:
        s = repr(v)
    except ValueError:  # an int too long to print
        return "a huge number"
    return s if len(s) <= 24 else s[:21] + "..."


# ---- what a chip does
def chip_act(v):
    """(the act in its plain form, None), or (None, why not): only what ACTS_HELP lists. timer:10, alarm:7:30 (made
    alarm:07:30), pomodoro, ask:give me the next buses, open:clock, close. The kind may be in capitals; nothing else
    is mended: a number out of range or words too long make no act."""
    if not isinstance(v, str):
        return None, "not text"
    kind, colon, arg = v.strip().partition(":")
    kind, arg = kind.strip().lower(), arg.strip()
    if kind == "timer":
        if re.fullmatch(r"\d{1,3}", arg) and 1 <= int(arg) <= 120:
            return f"timer:{int(arg)}", None
        return None, "a timer is 1 to 120 minutes"
    if kind == "alarm":
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", arg)
        if m and int(m[1]) <= 23 and int(m[2]) <= 59:
            return f"alarm:{int(m[1]):02d}:{m[2]}", None
        return None, "an alarm is a time of day, HH:MM"
    if kind in ("pomodoro", "close"):
        return (kind, None) if not arg else (None, f"{kind} takes nothing after it")
    if kind == "open" and arg.lower() in OPEN_PAGES:
        return f"open:{arg.lower()}", None
    if kind == "open":
        return None, "open takes " + "|".join(OPEN_PAGES)
    if kind == "ask":
        words = _clean(arg, False)
        if not re.search(r"\w", words):
            return None, "ask needs words"
        if len(words) > MAX_ASK:
            return None, f"ask is {MAX_ASK} characters at most"
        return "ask:" + words, None
    return None, "unknown"


def _act_code(act):
    """The byte a chip's act travels as: the hub's own acts as "hub", never their words."""
    if act in ACT_CODES:
        return ACT_CODES[act]
    return ACT_CODES["hub"] if isinstance(act, str) and act.partition(":")[0] in HUB_ACTS else 0


def clock_label(title, most=11):
    """A timer's or an alarm's name on the board, from a card's title: its first words that fit `most` UTF-8 bytes
    (the board keeps 11), or the start of its first word; whole characters always."""
    out = ""
    for word in str(title).split():
        more = f"{out} {word}" if out else word
        if len(more.encode("utf-8")) > most:
            break
        out = more
    if not out:
        out = str(title).strip().encode("utf-8")[:most].decode("utf-8", "ignore")
    return out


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
    elif t == "chips":  # the acts after the labels, only when one does something: an older board reads up to them
        n, acts = len(b["labels"]), b.get("acts") or []
        p = bytes([n]) + b"".join(_s8(x) for x in b["labels"])
        if any(acts):
            p += bytes(_act_code(a) for a in (list(acts) + [None] * n)[:n])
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
    if t == "chips":  # a byte a chip after the labels, if they are there (an older hub sends none: all only show)
        block = {"type": t, "labels": [r.s8() for _ in range(r.u8())]}
        if len(r.d) - r.i >= len(block["labels"]) > 0:
            acts = []
            for code in r.take(len(block["labels"])):
                if code not in ACT_NAMES:
                    card._note(f"unknown chip act {code}, it only shows")
                acts.append(ACT_NAMES.get(code))
            if any(acts):
                block["acts"] = acts
        return block
    if t == "divider":
        return {"type": t}
    return {"type": t, "px": r.u8()}  # space


# ---- the preview's geometry, in screen pixels (drawn twice as large, then scaled down)
SC = 2
HDR = 26                # header bar
TOP = HDR + 4           # where the first block starts
LINE = 18               # body text line pitch
WRAP_TEXT, WRAP_LIST, WRAP_STEP = 296, 270, 256   # on the 320 px screen; see the module's doc
DY = {"body": 2, "strong": 2, "title": 4}           # board.h wbLabel: a label's text sits this much below its y
BREAK = " ,.;:-_"                                    # LV_TXT_BREAK_CHARS
# The preview draws with the board's own Montserrat Medium when the firmware's LVGL is here (its build's libdeps);
# else with Segoe UI or DejaVu Sans, each glyph still where the board puts it.
MONTSERRAT = ("firmware_core2/.pio/libdeps/core2/lvgl/scripts/built_in_font/Montserrat-Medium.ttf",
              "firmware/.pio/libdeps/*/lvgl/scripts/built_in_font/Montserrat-Medium.ttf")
ROLES = {"body": ("segoeui.ttf", "DejaVuSans.ttf"), "strong": ("seguisb.ttf", "DejaVuSans-Bold.ttf"),
         "title": ("seguisb.ttf", "DejaVuSans-Bold.ttf")}
FONT_DIRS = ("C:/Windows/Fonts", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/TTF", "/usr/share/fonts/dejavu")
_fonts = {}


def montserrat():
    """The path of the board's TTF, or None."""
    import glob
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return next((p for pat in MONTSERRAT for p in sorted(glob.glob(os.path.join(root, pat)))), None)


def font(role, scale=SC):
    """The PIL font the preview draws a role with (its metrics are not used: see _Font)."""
    if (role, scale) not in _fonts:
        from PIL import ImageFont
        size = ROLE_SIZE[role]
        path = montserrat() or next((p for p in (os.path.join(d, f) for d in FONT_DIRS for f in ROLES[role])
                                     if os.path.exists(p)), None)
        _fonts[role, scale] = ImageFont.truetype(path, size * scale) if path else ImageFont.load_default(size * scale)
    return _fonts[role, scale]


def text_width(s, role="body"):
    """Width in screen pixels, as the board measures it (lv_txt_get_width): a whole number."""
    return FONTS[ROLE_SIZE[role]].width(s)


def _next_word(f, t, i, max_w, force):
    """lv_txt_get_next_word() at t[i]: (how many letters to take, their width). A word ends before a space, a newline
    or a break character, which is a word of its own; a word that does not fit is taken only when it starts the
    line (force), cut before its first letter that does not fit."""
    n, j, cur, word_len, brk, word_w, at_break = len(t), i, 0, 0, None, 0, False
    while j < n:
        c = t[j]
        word_len += 1
        cur += f.glyph(c, t[j + 1] if j + 1 < n else "")
        if brk is None and cur > max_w:
            brk = j
        if c in "\n\r" or c in BREAK:
            if j == i and brk is None:
                word_w = cur
            word_len -= 1
            at_break = True
            break
        if brk is None:
            word_w = cur
        j += 1
    if brk is None:
        if word_len == 0 and at_break:
            j += 1
        return j - i, word_w
    return (brk - i, word_w) if force else (0, 0)


def _next_line(f, t, start, max_w):
    """_lv_txt_get_next_line(): where the line starting at t[start] ends (its newline included)."""
    i = start
    while i < len(t) and max_w > 0:
        take, w = _next_word(f, t, i, max_w, i == start)
        max_w -= w
        if not take:
            break
        i += take
        if t[start] in "\n\r":
            break
        if i < len(t) and t[i] in "\n\r":
            i += 1
            break
    return i if i > start else start + 1  # always a letter at least


def lines_of(t, width, role="body"):
    """[(start, end)] of the lines LVGL wraps t into at that width (lv_txt_get_size counts these)."""
    f, spans, s = FONTS[ROLE_SIZE[role]], [], 0
    while s < len(t):
        e = _next_line(f, t, s, width)
        spans.append((s, e))
        s = e
    if not spans or t[-1] in "\n\r":
        spans.append((len(t), len(t)))
    return spans


def wrap(text, width, role="body"):
    """The lines of a text body at that width, as the board draws them (their newline left out)."""
    return [text[s:e - 1] if e > s and text[e - 1] == "\n" else text[s:e] for s, e in lines_of(text, int(width), role)]


def ellipsize(s, width, role="body", align="l"):
    """What a one-line label `width` px wide shows of s: LVGL's LV_LABEL_LONG_DOT. s wraps there; with more than one
    line, the first line keeps its letters up to the one that would end past width minus three dots, or up to its
    last letter, and that letter and those after it become "..."."""
    width, f = max(int(width), 1), FONTS[ROLE_SIZE[role]]
    spans = lines_of(s, width, role)
    if len(spans) < 2:
        return s
    s0, e0 = spans[0]
    if len(s) <= 3:
        return s[s0:e0]  # LVGL does not dot so short a text: its first line shows
    x, px = 0, width - 3 * f.glyph(".", ".")
    if align != "l":
        lw = f.width(s, s0, e0)
        x = width // 2 - lw // 2 if align == "c" else width - lw
    k = s0
    while k < e0:
        gw = f.glyph(s[k], s[k + 1] if k + 1 < len(s) else "")
        if px < x + gw or k + 1 == e0:
            break
        x, k = x + gw, k + 1
    return s[:min(k, len(s) - 3)] + "..."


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
        self.text(x, y, s, "body", "accent", "c", w)

    def text(self, x, y, s, role="body", colour="normal", align="l", box=0):
        """One line of a label at (x, y), as the board draws it: aligned in a box `box` px wide ("c" or "r"), each
        glyph at LVGL's pen position, the baseline where the board's font has it."""
        if self.d and s:
            f = FONTS[ROLE_SIZE[role]]
            if align != "l":
                x += (box - f.width(s)) // 2 if align == "c" else box - f.width(s)
            base = y + DY[role] + f.line_height - f.base_line
            fill = colour if isinstance(colour, tuple) else tone_colour(colour)
            face = font(role)
            for k, c in enumerate(s):
                if c in COVERED or c in SYMBOLS:
                    if not c.isspace():
                        self.d.text((x * SC, base * SC), c, font=face, fill=fill, anchor="ls")
                elif f.glyph(c):  # LVGL's placeholder: a box half the line high, for a letter its font lacks
                    self.d.rectangle([x * SC, (base - f.line_height) * SC, (x + f.line_height // 2) * SC - 1,
                                      base * SC - 1], outline=fill, width=SC)
                x += f.glyph(c, s[k + 1] if k + 1 < len(s) else "")

    def paste(self, im, x, y):
        if self.canvas is not None:
            from PIL import Image
            self.canvas.paste(im.resize((im.width * SC, im.height * SC), Image.NEAREST), (int(x * SC), int(y * SC)))


class Card:
    """A card: its title (the header bar and the history list), an id (the same id replaces a live card), blocks."""

    def __init__(self, title="", id=None):
        self.notes, self.blocks, self.pixels, self.flags, self._n, self._unshown = [], [], {}, 0, 0, 0
        self.header = self._s(title, MAX_TITLE, "card title")
        self.id = self._card_id(id)

    # ---- bookkeeping
    def _note(self, s):
        if s not in self.notes:
            self.notes.append(s)

    def _replaced(self, n):
        """n more characters the board cannot show were replaced: one note for the card, its count kept up."""
        old = _unshown_note(self._unshown) if self._unshown else None
        self._unshown += n
        new = _unshown_note(self._unshown)
        if old in self.notes:
            self.notes[self.notes.index(old)] = new
        else:
            self._note(new)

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
        shown, n = board_text(v)
        if n:
            self._replaced(n)
        if shown != v:
            v = _clean(shown, lines)  # an invisible character gone, an odd space a space: the spaces again
        if len(v) > limit:  # after the characters are replaced: "..." for one is three
            v = v[:limit - 3].rstrip() + "..."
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

    def _pictures(self):
        return sum(1 for b in self.blocks if b["type"] in ("image", "pending"))

    def image(self, pixels, caption="", w=None, h=None):
        """A picture of the hub's own (a file, a chart): a PIL image, or RGB565 big-endian bytes with w and h.
        Larger than IMAGE_W x IMAGE_H, it is scaled down. Its pixels travel apart, see image_chunks()."""
        where = self._at("image")
        if not where:
            return self
        if self._pictures() >= MAX_IMAGES:
            self._note(f"{where}: more than {MAX_IMAGES} images, dropped")
            return self
        return self._add(where, self._picture(pixels, caption, where, w, h))

    def _picture(self, pixels, caption, where, w=None, h=None):
        """An image block of these pixels in the first free slot (its pixels kept in self.pixels), or None."""
        slots = {b["slot"] for b in self.blocks if b["type"] == "image"}
        if len(slots) >= MAX_IMAGES:
            self._note(f"{where}: more than {MAX_IMAGES} images, dropped")
            return None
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
        return {"type": "image", "slot": slot, "w": w, "h": h, "caption": self._s(caption, MAX_SHORT, where)}

    # ---- pictures the brain asks for: a chart drawn here at once; a web link or the camera's photo the hub fetches
    def chart(self, kind=None, labels=None, values=None, title="", unit="", quote=None):
        """A bar or line chart of at most CHART_POINTS numbers, drawn by the hub (charts.py) into an image block
        captioned with its title. Numbers that are not finite or are huge are mended and noted. With a quote
        {kind crypto|stock, symbol, range, currency} instead of numbers, it is pending: /board fetches the price
        history (market.py) and draws it, a line unless kind says bar."""
        where = self._at("chart")
        if not where:
            return self
        if self._pictures() >= MAX_IMAGES:
            self._note(f"{where}: more than {MAX_IMAGES} images, dropped")
            return self
        k = kind.strip().lower() if isinstance(kind, str) else kind
        if quote is not None:
            return self._quote(where, k, quote, title, labels is not None or values is not None)
        if k is None:
            k = "bar"
        if k not in ("bar", "line"):
            self._note(f"{where}: kind {_show(kind)} is not bar or line, bar used")
            k = "bar"
        if isinstance(values, dict):
            labels, values = (list(values) if labels is None else labels), list(values.values())
        if values is None or isinstance(values, (str, int, float)):
            values = [] if values is None else [values]
        nums = []
        for v in list(values)[:CHART_POINTS + 1]:
            n = _number(v)
            if n is None:
                self._note(f"{where}: {_show(v)} is not a number, 0 used")
                n = 0.0
            elif not math.isfinite(n) or abs(n) > CHART_MAX:
                self._note(f"{where}: {_show(v)} kept within -{CHART_MAX:g}..{CHART_MAX:g}")
                n = 0.0 if math.isnan(n) else max(-CHART_MAX, min(CHART_MAX, n))
            nums.append(n)
        if len(nums) > CHART_POINTS:
            self._note(f"{where}: more than {CHART_POINTS} values, the rest dropped")
            nums = nums[:CHART_POINTS]
        if not nums:
            return self._add(where, None)
        names = self._strings(labels, where, CHART_POINTS, MAX_SHORT, "labels", keep_empty=True)
        if len(names) != len(nums):
            if labels is not None:
                self._note(f"{where}: {len(names)} labels for {len(nums)} values")
            names = (names + [""] * len(nums))[:len(nums)]
        import charts
        im = charts.render(k, names, nums, self._s(unit, 16, where + " unit"))
        return self._add(where, self._picture(im, title, where))

    def _quote(self, where, kind, quote, title, numbers):
        """A chart of a price history, pending until /board fetches it (market.py checks the quote here already)."""
        import market
        try:
            q, notes = market.check(quote)
        except market.Refused as e:
            self._note(f"{where}: chart not shown: {e}")
            return self
        for n in notes:
            self._note(f"{where}: {n}")
        if numbers:
            self._note(f"{where}: labels and values are left out: a quote brings its own numbers")
        if kind not in (None, "bar", "line"):
            self._note(f"{where}: kind {_show(kind)} is not bar or line, line used")
        block = {"type": "pending", "source": "quote", "where": where, "quote": q, "kind": kind if kind == "bar" else "line",
                 "caption": self._s(title, MAX_SHORT, where) if title else ""}
        return self._add(where, block)

    def pending(self, source, caption="", url=None):
        """A picture the hub has yet to fetch (source "web", a link) or take from its camera's last photo ("photo").
        It holds no pixels: until resolve() makes it an image block, encode() leaves it out."""
        kind = "image" if source == "web" else source
        where = self._at(kind)
        if not where:
            return self
        if self._pictures() >= MAX_IMAGES:
            self._note(f"{where}: more than {MAX_IMAGES} images, dropped")
            return self
        block = {"type": "pending", "source": source, "where": where, "caption": self._s(caption, MAX_SHORT, where)}
        if source == "web":
            if not isinstance(url, str) or not url.strip() or len(url) > 2048:
                self._note(f"{where}: url must be a direct https link to a picture, dropped")
                return self
            block["url"] = url.strip()
        return self._add(where, block)

    def waiting(self):
        """The pending picture blocks, in card order."""
        return [b for b in self.blocks if b["type"] == "pending"]

    def resolve(self, block, im, reason=None):
        """A pending picture becomes an image block in its place (im: a PIL image the hub made or fetched and
        decoded), or goes with a note saying why it is not shown."""
        i = next((k for k, b in enumerate(self.blocks) if b is block), None)
        if i is None:
            return
        new = self._picture(im, block["caption"], block["where"]) if im is not None else None
        if new is None:
            del self.blocks[i]
            if im is None:
                what = "chart" if block.get("source") == "quote" else "image"
                self._note(f"{block['where']}: {what} not shown: {reason or 'it could not be loaded'}")
        else:
            self.blocks[i] = new

    def chips(self, labels):
        """Up to MAX_CHIPS pills. Each a label, or {label, act}: an act of the closed list (chip_act) makes it
        tappable; any other act is dropped with a note, and the chip only shows."""
        w = self._at("chips")
        if not w:
            return self
        if isinstance(labels, dict) and ("label" in labels or "act" in labels):
            labels = [labels]
        elif isinstance(labels, dict):
            labels = list(labels.values())
        elif not isinstance(labels, (list, tuple)):
            labels = [] if labels is None else [labels]
        names, acts, empty = [], [], False
        for x in labels:
            if len(names) == MAX_CHIPS:
                self._note(f"{w}: more than {MAX_CHIPS} chips, the rest dropped")
                break
            act = None
            if isinstance(x, dict):
                x, act = x.get("label", x.get("text")), x.get("act")
            s = self._s(x, MAX_CHIP, w)
            if not s:
                empty = True
                continue
            if act is not None and act != "":
                act, why = chip_act(act)
                if why:
                    self._note(f"{w}: chip {s!r}: not an act ({why}), it only shows; acts: {ACTS_HELP}")
            names.append(s)
            acts.append(act)
        if empty:
            self._note(f"{w}: empty chips dropped")
        block = names and {"type": "chips", "labels": names}
        if block and any(acts):
            block["acts"] = acts
        return self._add(w, block)

    def chip_acts(self):
        """The act of every chip of the card, in order (a tap names a chip by this number), None where it only shows."""
        return [a for b in self.blocks if b["type"] == "chips" for a in (b.get("acts") or [None] * len(b["labels"]))]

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
              "chips": ("labels",), "divider": (), "space": ("px",),
              "image": ("url", "caption"), "chart": ("kind", "labels", "values", "title", "unit", "quote"), "photo": ("caption",)}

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
            if kind not in cls.FIELDS:
                card._note(f"block {i}: unknown type {_show(kind)}, dropped (types: {' '.join(cls.FIELDS)})")
                continue
            if kind == "chips" and "labels" not in b and "items" in b:
                b = {**b, "labels": b["items"]}
            fields = {k: b[k] for k in cls.FIELDS[kind] if k in b and b[k] is not None}
            if kind in ("image", "photo"):  # never pixels, a size or a slot from the model: the hub fetches or takes
                card.pending("web" if kind == "image" else "photo", fields.get("caption", ""), fields.get("url"))
                continue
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
        card too so that its preview is what the board shows, and a note says so. A picture still pending (never
        fetched and decoded by the hub, see resolve()) is left out the same way: nothing unchecked reaches the board."""
        for b in self.waiting():
            self._note(f"{b['where']}: image not shown: it was not loaded")
        self.blocks = [b for b in self.blocks if b["type"] in BLOCKS]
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
        card.notes, card.blocks, card.pixels, card._n, card._unshown = [], [], {}, 0, 0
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
                rows, val_w = b["rows"], (W - 40) * 6 // 10
                pen.rect(10, y, W - 20, len(rows) * 26 + 8, "card", 10)
                for i, (k, v) in enumerate(rows):
                    vw, v = min(text_width(v, "strong"), val_w), ellipsize(v, val_w, "strong", "r")
                    pen.text(W - 20 - val_w, y + 6 + i * 26, v, "strong", "normal", "r", val_w)
                    pen.text(20, y + 8 + i * 26, ellipsize(k, W - 52 - vw), "body", "dim")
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
                x = (W - b["w"]) // 2
                if b["slot"] in self.pixels:
                    pen.paste(_from565(self.pixels[b["slot"]], b["w"], b["h"]), x, y)
                else:
                    pen.rect(x, y, b["w"], b["h"], "card", 10)
                    pen.text(0, y + b["h"] // 2 - 9, f"image {b['w']}x{b['h']}", "body", "dim", "c", W)
                y += b["h"] + 8
                if b["caption"]:
                    pen.text(12, y - 4, ellipsize(b["caption"], W - 24), "body", "dim")
                    y += LINE + 2
            elif t == "chips":  # one that does something is lit (board.h has the same "tap" fill)
                x = 12
                for s, act in zip(b["labels"], b.get("acts") or [None] * len(b["labels"])):
                    tw = min(text_width(s), W - 24 - 22)
                    w = tw + 22
                    if x > 12 and x + w > W - 12:
                        x, y = 12, y + 36
                    pen.rect(x, y, w, 28, "tap" if act else "disc", 14)
                    pen.text(x + 11, y + 4, ellipsize(s, tw, "body", "c"), "body", "accent", "c", tw)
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
        xs = [int(16 + sum(px[:i])) for i in range(n)]  # the board's labels are at whole pixels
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
        pen.text(W - 36 - 80, 5, sub, "body", "dim", "r", 80)  # the board has its close chevron right of it
        pen.text(12, 3, ellipsize(self.header, W - 56 - text_width(sub), "strong"), "strong")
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
    c.chips([{"label": "Start 70 min timer", "act": "timer:70"}])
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


def sample_chips():
    """Every kind of chip, to try them on a board: the hub's acts, the board's own, and one that only shows (no text
    blocks: the tests' recorded LVGL line breaks are the other samples')."""
    c = Card("Chips", id=105)
    c.title("Tap a chip")
    c.heading("Done by the hub")
    c.chips([{"label": "Timer 1 min", "act": "timer:1"}, {"label": "Alarm 07:30", "act": "alarm:07:30"},
             {"label": "Focus", "act": "pomodoro"}, {"label": "What time is it?", "act": "ask:what time is it"}])
    c.heading("Done by the board")
    c.chips([{"label": "Clock", "act": "open:clock"}, {"label": "Notes", "act": "open:notes"},
             {"label": "Close", "act": "close"}])
    c.heading("Only shows")
    c.chips(["Just a label"])
    return c


SAMPLES = {"recipe": sample_recipe, "transit": sample_transit, "notes": sample_notes, "chips": sample_chips}
