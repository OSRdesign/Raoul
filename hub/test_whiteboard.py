"""The whiteboard's toolbox: limits, the RWB1 bytes both ways, image chunks, previews. Quick on its own
(python test_whiteboard.py); test_logic.py runs it too."""
import pathlib, random, struct, sys, tempfile

import whiteboard as WB
from whiteboard import Card


def wired(blocks):
    """The blocks as the board gets them: a chip's act of the hub's is only "hub" there (its words stay on the hub)."""
    return [{**b, "acts": [WB.ACT_NAMES[WB._act_code(a)] for a in b["acts"]]} if b.get("acts") else b for b in blocks]


def same(a, b):
    return (a.header, a.id, wired(a.blocks)) == (b.header, b.id, wired(b.blocks))


def round_trip(card):
    return same(card, Card.decode(card.encode()))


def run(check):
    from PIL import Image
    rng = random.Random(7)
    pic = Image.new("RGB", (120, 60))
    pic.putdata([(rng.randrange(256), rng.randrange(256), rng.randrange(256)) for _ in range(120 * 60)])

    # every block, both ways
    every = (Card("All blocks", id=9).title("Big title", icon="bus").text("Plain").text("Quiet", tone="dim")
             .text("Teal", tone=3).heading("Section").kv([("Serves", "4"), ("Prep", "20 min")])
             .list(["a", "b"]).list(["one", "two"], numbered=True).steps(["First", "Second\nline"])
             .table(["A", "B", "C"], [["1", "2", "3"], ["4", "5", "6"]], hi=1, widths=[20, 30, 50])
             .table(["X", "Y"], [["p", "q"]]).image(pic, caption="noise").chips(["Yes", "No"]).divider().space(20))
    kinds = [b["type"] for b in every.blocks]
    check("whiteboard: a card holds every kind of block", set(kinds) == set(WB.BLOCKS) and not every.notes)
    back = Card.decode(every.encode())
    check("whiteboard: every block comes back the same from its bytes", same(every, back) and not back.notes)
    for b in every.blocks:
        check(f"whiteboard: a lone {b['type']} block comes back the same", _alone_round_trip(b))
    head = every.encode()[:7]
    check("whiteboard: the card starts RB, version 1, flags 0, id, block count",
          head == b"RB\x01\x00" + struct.pack("<H", 9) + bytes([len(every.blocks)]))
    check("whiteboard: tones are named, session colours are numbers",
          [b["tone"] for b in back.blocks if b["type"] == "text"] == ["normal", "dim", 3]
          and every.encode().count(bytes([2, 7, 0, 0x13]) + b"\x04\x00Teal") == 1)

    # limits: trimmed, never refused, and each change said
    big = Card("x" * 100)
    big.title("T" * 60).text("w " * 600).heading("h" * 90)
    big.table(["a", "b", "c", "d", "e", "f"], [[str(i)] * 6 for i in range(20)], hi=15, widths=[10, 10])
    big.list([f"item {i}" for i in range(30)]).steps([f"step {i}" for i in range(15)])
    big.kv([(f"k{i}", i) for i in range(10)]).chips(["a", "b", "c", "d", "e", "f"]).space(2).space(100)
    big.text("x", tone="purple")
    by = {b["type"]: b for b in big.blocks}
    t = by["table"]
    check("whiteboard: a table keeps 12 rows of 4 columns, a bad hi and bad widths are dropped",
          len(t["rows"]) == 12 and len(t["head"]) == 4 and all(len(r) == 4 for r in t["rows"])
          and t["hi"] is None and t["widths"] is None)
    check("whiteboard: lists keep 20 items, steps 12, kv 8 rows, chips 4",
          len(by["list"]["items"]) == 20 and len(by["steps"]["items"]) == 12 and len(by["kv"]["rows"]) == 8
          and len(by["chips"]["labels"]) == 4 and by["kv"]["rows"][3] == ["k3", "3"])
    check("whiteboard: strings are cut to 40, 60 and 400 characters with three dots (the board has no ellipsis character)",
          len(big.header) == 40 and big.header.endswith("x...") and len(by["title"]["text"]) == 40
          and len(by["heading"]["text"]) == 60
          and len(big.blocks[1]["text"]) == 400 and big.blocks[1]["text"].endswith("w..."))
    check("whiteboard: space stays within 4..48", [b["px"] for b in big.blocks if b["type"] == "space"] == [4, 48])
    check("whiteboard: an unknown tone is normal", big.blocks[-1]["tone"] == "normal")
    notes = " | ".join(big.notes)
    check("whiteboard: every trim is in the notes", all(s in notes for s in (
        "card title: cut to 40", "(text): cut to 400", "more than 12 rows", "more than 4 columns", "hi 15",
        "widths must be", "more than 20 items", "more than 12 steps", "more than 8 rows", "more than 4 chips",
        "px kept within 4..48", "unknown tone 'purple'")))
    check("whiteboard: a trimmed card still comes back the same", round_trip(big))
    many = Card("many")
    for i in range(45):
        many.text(f"line {i}")
    check("whiteboard: 40 blocks at most, the rest noted",
          len(many.blocks) == 40 and many.blocks[-1]["text"] == "line 39" and any("40 blocks" in n for n in many.notes))
    imgs = Card("pics")
    for _ in range(4):
        imgs.image(pic)
    check("whiteboard: 3 images at most, in slots 0..2",
          [b["slot"] for b in imgs.blocks] == [0, 1, 2] and any("3 images" in n for n in imgs.notes))
    huge = Card("big picture").image(Image.new("RGB", (600, 400), (10, 200, 30)))
    b = huge.blocks[0]
    check("whiteboard: a large image is scaled to fit 300x160, its shape kept",
          (b["w"], b["h"]) == (240, 160) and len(huge.pixels[0]) == 240 * 160 * 2 and "scaled down" in huge.notes[0])
    try:
        Card("raw").image(b"\0" * 10, w=4, h=4)
        check("whiteboard: raw pixels of the wrong size are the hub's own mistake", False)
    except ValueError:
        check("whiteboard: raw pixels of the wrong size are the hub's own mistake", True)

    # from the model: anything goes in, a card comes out
    deep = "x"
    for _ in range(500):
        deep = [deep]
    garbage = [None, "a string", 42, [], [1, 2], {}, {"blocks": None}, {"blocks": "just text"}, {"blocks": 7},
               {"title": ["nested", ["list"]], "blocks": {"type": "text", "text": "one block, not a list"}},
               {"title": "t", "id": {"x": 1}, "blocks": [None, 1, 2.5, True, "loose string", [1, [2, [3]]], deep,
                {"type": None}, {"type": "weird", "text": "x"}, {"type": 5}, {"type": "image", "slot": 0},
                {"type": "table", "rows": "x"}, {"type": "table", "head": None, "rows": [[1, 2, 3, 4, 5, 6]] * 30},
                {"type": "table", "head": ["a"], "rows": [[None], {"k": "v"}, "cell"], "hi": "0", "widths": "50"},
                {"type": "table"}, {"type": "kv", "rows": {"a": 1, "b": None}}, {"type": "kv", "rows": [["k"], "x", 3]},
                {"type": "text", "text": {"a": [1, 2]}}, {"type": "text", "text": deep}, {"type": "text", "text": "x" * 10 ** 6},
                {"type": "text", "text": "\U0001F600 emoji, caf\u00e9, na\u00efve, \u65e5\u672c\u8a9e"},
                {"type": "text", "text": "lone \ud83d surrogate, nul \x00 and bell \x07"},
                {"type": "list", "items": "not a list", "numbered": "false"}, {"type": "list", "items": [None, "", " "]},
                {"type": "steps", "items": [["a", ["b"]], {"c": "d"}]}, {"type": "chips", "items": ["via items"]},
                {"type": "space", "px": "lots"}, {"type": "space", "px": None}, {"type": "divider", "extra": 1},
                {"type": "TEXT", "text": "upper case type", "tone": ["dim"]}, {"type": "heading", "text": 10 ** 5000}]}]
    ok, why = True, ""
    for g in garbage:
        try:
            c = Card.from_json(g)
            c.encode()
            if not round_trip(c) or not isinstance(c.notes, list):
                ok, why = False, f"no round trip: {str(g)[:60]}"
            c.preview(None)
        except Exception as e:  # anything at all is a failure here
            ok, why = False, f"{type(e).__name__}: {e} on {str(g)[:60]}"
    check("whiteboard: garbage tool arguments make a card, never an error " + why, ok)
    c = Card.from_json(garbage[-1])
    texts = [b["text"] for b in c.blocks if b["type"] == "text"]
    notes = " | ".join(c.notes)
    check("whiteboard: unknown blocks and an image without a link are dropped with a note",
          "unknown type 'weird'" in notes and "block 11 (image): url must be a direct https link" in notes
          and "block 9" in notes)
    check("whiteboard: accents pass; emoji, other scripts, a lone surrogate and control characters do not",
          "? emoji, caf\u00e9, na\u00efve, ???" in texts and "lone ? surrogate, nul and bell" in texts
          and any(n.startswith("4 characters the screen cannot show were replaced") for n in c.notes))
    check("whiteboard: a huge string is cut, odd values become text",
          any(len(x) == 400 for x in texts) and "1 2" in texts and "upper case type" in texts)
    check("whiteboard: a missing title is noted, a non-list of blocks too",
          "the card has no title" in Card.from_json({"blocks": []}).notes
          and Card.from_json({"title": "x", "blocks": "hello"}).blocks[0]["text"] == "hello")
    tool = Card.from_json({"title": "Line 12", "id": "bus-12", "blocks": [
        {"type": "text", "text": "From Maple Street", "tone": "dim"},
        {"type": "table", "head": ["Leaves", "In"], "rows": [["14:32", "4 min"], ["14:47", 19]], "hi": 0},
        {"type": "chips", "labels": ["Remind me"]}]})
    check("whiteboard: a well-formed tool call is taken as it is, with no notes",
          not tool.notes and tool.blocks[1]["rows"][1] == ["14:47", "19"] and tool.blocks[1]["hi"] == 0)

    _pictures(check, pic)
    _chips(check)

    # ids
    a, b2 = Card("a"), Card("b")
    check("whiteboard: no id is an id of the hub's own, never twice in a row",
          0x8000 <= a.id <= 0xFFFF and 0x8000 <= b2.id <= 0xFFFF and a.id != b2.id)
    check("whiteboard: an id 1..32767 is kept, a word gives the same number each time",
          Card("x", id=7).id == 7 and Card("x", id="7").id == 7
          and Card("x", id="bus-12").id == Card("y", id="bus-12").id == tool.id and 1 <= tool.id <= 0x7FFF)
    odd = [Card("x", id=v) for v in (0, -1, 70000, 7.5, True)]
    check("whiteboard: an id out of range is replaced and noted",
          all(1 <= c.id <= 0x7FFF and c.notes for c in odd))
    check("whiteboard: the id goes into the bytes and comes back", Card.decode(Card("x", id=4242).encode()).id == 4242)

    # malformed bytes
    frame = every.encode()
    cuts = [k for k in range(len(frame)) if not _raises(frame[:k])]
    check("whiteboard: every truncated card is refused", not cuts)
    check("whiteboard: garbage, another version, trailing bytes are refused",
          _raises(b"") and _raises(b"XX" + frame[2:]) and _raises(frame[:2] + b"\x02" + frame[3:])
          and _raises(frame + b"\0") and _raises("RB") and _raises(bytes(rng.randrange(256) for _ in range(300))))
    bad_utf8 = Card("ok", id=1).text("abc").encode().replace(b"abc", b"\xff\xfe\xfd")
    check("whiteboard: text that is not UTF-8 is refused", _raises(bad_utf8))
    one = Card("skip", id=3).text("before").text("after")
    raw = one.encode()
    first = raw.index(b"\x02", 7 + 5)  # the first block: type 2 after the 7-byte head and the title
    unknown = bytes([99]) + struct.pack("<H", 3) + b"new"
    bumped = raw[:6] + bytes([raw[6] + 1]) + raw[7:first] + unknown + raw[first:]
    got = Card.decode(bumped)
    check("whiteboard: a block of an unknown type is skipped by its length",
          got.blocks == one.blocks and "unknown block type 99 skipped" in got.notes)
    longer = raw[:first] + bytes([2]) + struct.pack("<H", 1 + 2 + 6 + 2) + b"\x00\x06\x00before" + b"++" + \
        raw[first + 3 + 1 + 2 + 6:]
    check("whiteboard: bytes a newer hub adds at the end of a block are skipped",
          Card.decode(longer).blocks == one.blocks)

    # the 16 KB cap
    fat = Card("fat", id=5)
    for i in range(40):
        fat.text(("\u00e9" * 399) + str(i % 10))
    size = len(fat.encode())
    check("whiteboard: a card over 16 KB loses whole blocks at its end",
          size <= WB.MAX_BYTES and len(fat.blocks) == (WB.MAX_BYTES - 11) // 805 and size > WB.MAX_BYTES - 805
          and any("16384 bytes" in n for n in fat.notes) and round_trip(fat))
    emoji = Card("emoji")
    for i in range(40):
        emoji.list(["\U0001F600" * 400] * 20)
    check("whiteboard: emoji become \"?\", and the card still keeps within 16 KB",
          len(emoji.encode()) <= WB.MAX_BYTES and round_trip(emoji) and emoji.blocks[0]["items"][0] == "?" * 400
          and emoji.notes[0].startswith(f"{40 * 20 * 400} characters the screen cannot show"))

    # image pixels, in chunks
    card = Card("pictures", id=77).text("hi").image(pic, "noise").image(Image.new("RGB", (300, 160), (255, 0, 0)))
    chunks = list(card.image_chunks())
    whole = {}
    ok = all(len(c) <= WB.CHUNK for c in chunks)
    for c in chunks:
        cid, slot, total, off = struct.unpack("<HBII", c[:11])
        ok = ok and cid == 77
        buf = whole.setdefault(slot, bytearray(total))
        ok = ok and len(buf) == total and off + len(c) - 11 <= total
        buf[off:off + len(c) - 11] = c[11:]
    expect = bytearray()
    for r, g, b3 in pic.getdata():
        expect += struct.pack(">H", (r >> 3) << 11 | (g >> 2) << 5 | b3 >> 3)
    check("whiteboard: image chunks put back together are the pixels, RGB565 big endian",
          ok and whole[0] == expect and whole[1] == b"\xf8\x00" * 300 * 160 and len(chunks) == 4 + 24)
    small = list(card.image_chunks(max=1000))
    check("whiteboard: smaller chunks when asked", all(len(c) <= 1000 for c in small)
          and b"".join(c[11:] for c in small if c[2] == 0) == bytes(expect))
    rawcard = Card("raw", id=8).image(bytes(expect), w=120, h=60)
    check("whiteboard: raw pixels are taken as they are", rawcard.pixels[0] == bytes(expect)
          and rawcard.blocks[0] == {"type": "image", "slot": 0, "w": 120, "h": 60, "caption": ""})
    check("whiteboard: the image block carries slot, size and caption only",
          _alone_round_trip(card.blocks[1]) and Card.decode(card.encode()).blocks[1]["w"] == 120)

    # the preview
    tmp = pathlib.Path(tempfile.mkdtemp())
    ok = True
    for name, make in WB.SAMPLES.items():
        c = make()
        im = c.preview(tmp / f"{name}.png", scroll=10 ** 6)
        sheet = c.preview_sheet(tmp / f"{name}-sheet.png")
        ok = ok and im.size == (320, 240) and not c.notes and round_trip(c) and sheet.width > 320
        ok = ok and c.scrolls()[-1] == c.height() - 240 and c.scrolls()[0] == 0
    check("whiteboard: the samples draw, screen by screen, with no notes", ok)
    check("whiteboard: a card with images draws, pixels or placeholder",
          card.preview(scale=2).size == (640, 480) and Card.decode(card.encode()).preview(height=None).height > 240)
    _fonts(check)
    _characters(check)
    lines = WB.wrap("The quick brown fox jumps over the lazy dog. " * 6 + "W" * 80, WB.WRAP_TEXT)
    check("whiteboard: wrapped lines fit 296 px, a long word is broken",
          all(WB.text_width(x) <= WB.WRAP_TEXT for x in lines) and len(lines) >= 4
          and lines[-1].startswith("W") and "".join(lines).count("W") == 80
          and WB.wrap("a\n\nb", 296) == ["a", "", "b"])
    check("whiteboard: one colour table, also in RGB565",
          WB.COLOURS_565["normal"] == WB.rgb565((235, 238, 245)) and all(f"session{n}" in WB.COLOURS for n in range(1, 7))
          and all(t in WB.COLOURS for t in WB.TONES))


def _pictures(check, pic):
    """Pictures the brain asks for: a web link and a photo stay pending (no pixels) until the hub resolves them, and
    never reach the wire before; a chart is drawn at once."""
    import charts
    from PIL import Image
    asked = Card.from_json({"title": "Cats", "id": 30, "blocks": [
        {"type": "title", "text": "Cats"},
        {"type": "image", "url": " https://upload.example.org/cat.jpg ", "caption": "A cat", "w": 300, "h": 160,
         "slot": 2, "data": "AAAA", "path": "C:/Windows/win.ini", "pixels": [1, 2]},
        {"type": "photo", "caption": "Your desk"}, {"type": "text", "text": "after"}]})
    waiting = asked.waiting()
    check("whiteboard: an image or photo block from the model is pending: a link and a caption, never a size, slot, "
          "pixels or a path",
          [b["type"] for b in asked.blocks] == ["title", "pending", "pending", "text"] and not asked.pixels
          and waiting[0] == {"type": "pending", "source": "web", "where": "block 2 (image)", "caption": "A cat",
                             "url": "https://upload.example.org/cat.jpg"}
          and waiting[1] == {"type": "pending", "source": "photo", "where": "block 3 (photo)", "caption": "Your desk"}
          and not asked.notes)
    unsent = Card.from_json({"title": "Cats", "id": 31, "blocks": [{"type": "image", "url": "https://x.example.org/a.png"},
                                                                   {"type": "text", "text": "words"}]})
    data = unsent.encode()
    back = Card.decode(data)
    check("whiteboard: a pending picture never reaches the wire: encode() leaves it out, with a note",
          [b["type"] for b in back.blocks] == ["text"] and not list(unsent.image_chunks()) and b"x.example.org" not in data
          and "block 1 (image): image not shown: it was not loaded" in unsent.notes and round_trip(unsent))
    asked.resolve(waiting[0], pic)
    asked.resolve(waiting[1], None, "no photo yet")
    check("whiteboard: resolved, a picture is an image block in its place; one not had goes, the note says why",
          [b["type"] for b in asked.blocks] == ["title", "image", "text"]
          and asked.blocks[1] == {"type": "image", "slot": 0, "w": 120, "h": 60, "caption": "A cat"}
          and asked.notes == ["block 3 (photo): image not shown: no photo yet"]
          and Card.decode(asked.encode()).blocks[1]["w"] == 120 and len(list(asked.image_chunks())) == 4)
    four = Card.from_json({"title": "many", "blocks": [
        {"type": "image", "url": "https://a.example.org/1.png"}, {"type": "chart", "values": [1, 2]},
        {"type": "photo"}, {"type": "image", "url": "https://a.example.org/2.png"}, {"type": "image"},
        {"type": "image", "url": 7}]})
    check("whiteboard: 3 pictures at most, pending ones and charts counted",
          [b["type"] for b in four.blocks] == ["pending", "image", "pending"]
          and "block 4 (image): more than 3 images, dropped" in four.notes)
    nolink = Card.from_json({"title": "x", "blocks": [{"type": "image"}, {"type": "image", "url": 7},
                                                      {"type": "image", "url": "  "},
                                                      {"type": "image", "url": "https://a.org/" + "x" * 2100}]})
    check("whiteboard: an image without a usable link is dropped", not nolink.blocks and len(nolink.notes) == 4)

    # charts
    bars = Card.from_json({"title": "Rain", "blocks": [{"type": "chart", "kind": "bar", "title": "Rain per month",
                                                        "unit": "mm", "labels": ["Jan", "Feb", "Mar"],
                                                        "values": [80, 62.5, "55"]}]})
    b = bars.blocks[0]
    im = WB._from565(bars.pixels[0], b["w"], b["h"])
    colours = set(im.getdata())
    check("whiteboard: a chart is an image block 300x120 captioned with its title, in the board's colours",
          b == {"type": "image", "slot": 0, "w": 300, "h": 120, "caption": "Rain per month"} and not bars.notes
          and im.getpixel((0, 0)) == WB._from565(WB.rgb565(WB.COLOURS["bg"]).to_bytes(2, "big"), 1, 1).getpixel((0, 0))
          and im.getpixel((150, 2)) == WB._from565(WB.rgb565(WB.COLOURS["card"]).to_bytes(2, "big"), 1, 1).getpixel((0, 0))
          and WB._from565(WB.rgb565(WB.COLOURS["accent"]).to_bytes(2, "big"), 1, 1).getpixel((0, 0)) in colours)
    odd = Card.from_json({"title": "Odd", "blocks": [{"type": "chart", "kind": "pie", "labels": ["\U0001F600 up", "b"],
                                                      "values": [float("nan"), float("inf"), -1e300, 10 ** 400, "1,5",
                                                                 "abc", True, None, "1,234", 3] + [1] * 5}]})
    notes = " | ".join(odd.notes)
    check("whiteboard: a chart's odd input is mended and noted: kind, non-numbers, non-finite and huge values, "
          "more than 12, fewer labels, characters the screen lacks",
          [b["type"] for b in odd.blocks] == ["image"] and all(s in notes for s in (
              "kind 'pie' is not bar or line", "'abc' is not a number", "True is not a number", "nan kept within",
              "inf kept within", "more than 12 values", "2 labels for 12 values",
              "1 character the screen cannot show was replaced")))
    check("whiteboard: chart numbers: finite, within 1e12, decimal commas and thousands read",
          WB._number("1,5") == 1.5 and WB._number("1,234") == 1234 and WB._number("1,234,567") == 1234567
          and WB._number(" -7 ") == -7 and WB._number("1e5") == 1e5 and WB._number("nan") is None
          and WB._number("inf") is None and WB._number(True) is None and WB._number([1]) is None
          and WB._number(10 ** 400) == float("inf"))
    empty = Card.from_json({"title": "x", "blocks": [{"type": "chart"}, {"type": "chart", "values": []}]})
    check("whiteboard: a chart with no values is dropped", not empty.blocks and empty.notes)
    line = Card("Temps").chart("line", [str(m) for m in range(1, 13)], [2, 3.5, 8, 12, 16, 19.5, 22, 21.8, 18, 13, 7, 3],
                               "Mean temperature", "\u00b0C")
    check("whiteboard: a line chart of 12 points", line.blocks[0]["w"] == 300 and not line.notes)
    check("whiteboard: nice axes: whole steps of 1, 2 or 5, zero in a bar chart's range",
          charts.scale(0, 9.8) == (0, 10, 2) and charts.scale(-1200, 8900) == (-5000, 10000, 5000)
          and charts.scale(5, 5) == (4.4, 5.6, 0.2) and charts.scale(0.012, 0.05) == (0.01, 0.05, 0.01))
    check("whiteboard: chart numbers read short: 2.13M, 522k, -560, 0.012, 12k, 3.5",
          [charts.value_text(v) for v in (2133111, 522250, -560, 0.012, 12000, 3.5, 0)]
          == ["2.13M", "522k", "-560", "0.012", "12k", "3.5", "0"]
          and charts.tick_text(10000, 5000, 1e3, "k") == "10k" and charts.tick_text(0, 5000, 1e3, "k") == "0")
    for kind, values in (("bar", [-3, 0, 4]), ("bar", [0]), ("line", [7]), ("line", [1e12, -1e12]), ("bar", [5] * 12)):
        try:
            ok = charts.render(kind, ["a"] * len(values), values).size == (300, 120)
        except Exception as e:
            ok = f"{type(e).__name__}: {e}"
        check(f"whiteboard: a {kind} chart of {values[:3]}... draws", ok is True)


def _fonts(check):
    """The board's metrics, and its LVGL's own line breaks and dots, recorded from LVGL 8.3.11 run on a PC with the
    firmware's fonts (font14/16/24 with their accents): _lvgl_cases() went through _lv_txt_get_next_line and
    lv_txt_get_width (W), and a LV_LABEL_LONG_DOT label one line high (D); LVGL_LINES and LVGL_DOTS are what came out."""
    f14, f16, f24 = WB.FONTS[14], WB.FONTS[16], WB.FONTS[24]
    check("whiteboard: the board's font metrics are loaded (14, 16, 24 px; Montserrat, its kerning, the accents)",
          (f14.line_height, f16.line_height, f24.line_height) == (16, 18, 27) and len(f14.adv) == 95 + 2 + 60
          and len(f14.fallback) == 97 and len(f14.kern) > 1000 and f14.glyph("T", "o") < f14.glyph("T")
          and f24.glyph("A", "V") == 17 and WB.text_width("Hello") == 37 and WB.text_width("AV Ax") == 42
          and WB.text_width("\u00e9t\u00e9", "title") == 40)
    cases = _lvgl_cases()
    wraps = [c for c in cases if c[0] == "W"]
    dots = [c for c in cases if c[0] == "D"]
    bad = []
    for (_, w, role, _, s), gold in zip(wraps, LVGL_LINES.split(";")):
        starts, width = gold.split("/")
        mine = [a for a, _ in WB.lines_of(s, w, role)][:len(starts.split()) if s.endswith("\n") else None]
        if " ".join(map(str, mine)) != starts or WB.text_width(s, role) != int(width):
            bad.append((w, role, s[:40]))
    check(f"whiteboard: text wraps where the board's LVGL wraps it, the samples and 200 sentences {bad[:2] or ''}",
          len(wraps) == len(LVGL_LINES.split(";")) > 200 and not bad)
    samples = [len(WB.wrap(s, w)) for _, w, _, _, s in wraps[:14]]
    check("whiteboard: the samples' text blocks, items and steps have the board's line counts",
          samples == [1, 1, 1, 1, 1, 3, 3, 2, 1, 1, 6, 2, 2, 1] and wraps[13][4].startswith("Prices"))
    gold = LVGL_DOTS.split("\n")
    bad = [(w, role, align, s, g) for (_, w, role, align, s), g in zip(dots, gold)
           if WB.ellipsize(s, w, role, align) != g]
    check(f"whiteboard: one-line fields are cut where the board's LVGL puts its dots {bad[:2] or ''}",
          len(dots) == len(gold) == 60 and not bad and sum(g.endswith("...") for g in gold) > 20)


WORDS = ("the a of potatoes cream milk garlic nutmeg, salt; pepper: bake 160 \u00b0C until knife slides in without "
         "resistance. Caf\u00e9 cr\u00e8me na\u00efve r\u00e9sum\u00e9s \u0153uvre \u00e0 \u00e7a o\u00f9 \u00eele "
         "Donaudampfschifffahrtsgesellschaftskapit\u00e4nsm\u00fctze 9:00 13:00 14:32 well-known self_made e.g. "
         "Harbour Old-Mill WWWWWWWWWWWWWWWWWWWWWWWW iiiiiiiiiiiiiiii AVATAR Tuesday library \u00bfQu\u00e9? \u00abbon\u00bb "
         "1,5 kg (approx.) x\u00d7y 50% #1 @home 'quoted' \"double\" Ta Te To Yo Wa P. L'\u00e9t\u00e9 j'ai Fa").split()


def _lvgl_cases():
    """(W or D, width, role, align, text): the samples' wrapped texts, 200 random sentences, 60 one-line labels."""
    out = []
    for make in WB.SAMPLES.values():
        for b in make().blocks:
            if b["type"] == "text":
                out.append(("W", WB.WRAP_TEXT, "body", "l", b["text"]))
            elif b["type"] in ("list", "steps"):
                out += [("W", WB.WRAP_LIST if b["type"] == "list" else WB.WRAP_STEP, "body", "l", s) for s in b["items"]]
    rng = random.Random(11)
    for _ in range(200):
        s = " ".join(rng.choice(WORDS) + ("\n" if rng.random() < 0.05 else "") for _ in range(rng.randrange(1, 40)))
        out.append(("W", rng.choice((WB.WRAP_TEXT, WB.WRAP_LIST, WB.WRAP_STEP, rng.randrange(20, 300))),
                    rng.choice(("body", "body", "strong", "title")), "l", s.replace("\n ", "\n")))
    for _ in range(60):
        s = " ".join(rng.choice(WORDS) for _ in range(rng.randrange(1, 8)))
        out.append(("D", rng.randrange(20, 300), rng.choice(("body", "strong", "title")), rng.choice("lcr"), s))
    return out


def _characters(check):
    show = lambda s: WB.board_text(s)[0]
    plain = {"\u2018a\u2019": "'a'", "\u201cb\u201d": '"b"', "\u201ec\u201f": '"c"', "1\u20132": "1-2", "a\u2014b": "a-b",
             "\u2212" + "5": "-5", "wait\u2026": "wait...", "a\u00a0b": "a b", "9\u202f%": "9 %", "x\u2009y": "x y",
             "a\u2192b": "a->b", "a\u2190b": "a<-b", "a\u21d2b": "a=>b", "\u2264 \u2265 \u2260": "<= >= !=",
             "5\u20ac": "5EUR", "zero\u200bwidth\u200d\ufeff": "zerowidth", "soft\u00adhyphen": "softhyphen",
             "\u2715": "x", "\u2023 item": "- item", "\ufb01ne": "fine", "\u0101\u010d\u0151": "aco",
             "\uff21\uff22": "AB", "\U0001F600!": "?!", "\u2764\ufe0f": "?", "\U0001F44D\U0001F3FD": "?",
             "\u65e5\u672c": "??", "\uf001\uf8ff": "??", "\u0627": "?", "e\u0301": "\u00e9", "\u2028": ""}
    bad = [(k, show(k), v) for k, v in plain.items() if show(k) != v]
    check(f"whiteboard: characters the board lacks become their plain look, emoji and the rest '?' {bad[:3] or ''}",
          not bad)
    kept = ("\u00e9\u00e8\u00ea\u00eb\u00e0\u00e2\u00e7\u00f9\u00fb\u00fc\u00f4\u00f6\u00ee\u00ef\u00ff\u0153\u0152"
            "\u00c9\u00c0\u00c7 \u00b0 \u00ab\u00bb \u00bf\u00a1 \u00d7 \u00f7 \u00b7 \u2022 \u00a3 \u00a7 \u00bd ~`^|{}")
    check("whiteboard: what the board's font has is kept: French accents, oe, degree, guillemets, times, bullet",
          WB.board_text(kept) == (kept, 0) and "\u20ac" not in WB.COVERED and "\u2026" not in WB.COVERED
          and not WB.SYMBOLS & WB.COVERED and all(chr(c) in WB.COVERED for c in range(0x20, 0x7F)))
    messy = "\u201cOK\u201d \u2014 caf\u00e9\u2026 \U0001F600\u200b \u2192 5\u20ac\u00a0x"
    once = show(messy)
    check("whiteboard: replacing is idempotent, and counts what was not shown as it was",
          once == '"OK" - caf\u00e9... ? -> 5EUR x' and WB.board_text(once) == (once, 0)
          and WB.board_text(messy)[1] == 7 and all(WB.board_text(show(k)) == (show(k), 0) for k in plain))
    card = Card.from_json({"title": "Caf\u00e9\u2019s menu", "blocks": [
        {"type": "text", "text": "Open 9\u201317 \u2014 closed Sunday\u2026"}, {"type": "heading", "text": "Plats"},
        {"type": "table", "head": ["Plat", "Prix"], "rows": [["Cr\u00eape", "5\u20ac"], ["\U0001F369", "2\u20ac"]]},
        {"type": "chips", "labels": ["\u2192 Order"]}, {"type": "kv", "rows": [["\u2018a\u2019", "b"]]}]})
    flat = " ".join([card.header] + [str(b) for b in card.blocks])
    unshown = [n for n in card.notes if "the screen cannot show" in n]
    check("whiteboard: every string of a card is replaced, and one note says how many",
          card.header == "Caf\u00e9's menu" and card.blocks[0]["text"] == "Open 9-17 - closed Sunday..."
          and card.blocks[2]["rows"] == [["Cr\u00eape", "5EUR"], ["?", "2EUR"]]
          and card.blocks[3]["labels"] == ["-> Order"]
          and all(c in WB.COVERED for c in flat) and len(unshown) == 1 and len(card.notes) == 1
          and unshown[0].startswith("10 characters the screen cannot show were replaced"))
    built = Card("t", id=1).text("a \u2014 b").list(["\u2026", "x"]).chips(["\U0001F600"])
    check("whiteboard: the builder's strings too, the note counting them all",
          built.blocks[0]["text"] == "a - b" and built.blocks[1]["items"] == ["...", "x"]
          and built.notes == [WB._unshown_note(3)]
          and WB._unshown_note(1).startswith("1 character the screen cannot show was"))
    title = Card("\u2026" * 13 + "a").header
    cut = Card("\u2026" * 14).header
    long = Card("t").text("\u2019" * 400).blocks[0]["text"]
    check("whiteboard: limits are applied after the replacing: never longer than the limit, nothing cut that fits",
          title == "." * 39 + "a" and len(cut) == 40 and cut.endswith("...") and long == "'" * 400
          and len(Card("t").text("\u2026" * 400).blocks[0]["text"]) == 400 and not Card("\u2019" * 40).notes[1:])
    clean = Card.from_json({"title": "Next buses",
                            "blocks": [{"type": "text", "text": "Caf\u00e9 cr\u00e8me \u00e0 9 \u00b0C"}]})
    check("whiteboard: a card of plain and Latin-1 text has no note", not clean.notes)


def _old_chips(frame):
    """The labels of every chips block as a board from before acts reads them: n, the labels, the rest unread."""
    out, r = [], WB._Reader(frame)
    r.take(6)
    n = r.u8()
    r.s8()
    for _ in range(n):
        t, size = r.u8(), r.u16()
        p = WB._Reader(r.take(size))
        if t == WB.BLOCKS["chips"]:
            out.append([p.s8() for _ in range(p.u8())])
    return out


def _chips(check):
    """Tappable chips: the closed list of acts, the byte a chip after the labels, what an older board still reads."""
    good = {"timer:10": "timer:10", " Timer: 120 ": "timer:120", "timer:1": "timer:1", "alarm:7:30": "alarm:07:30",
            "alarm:23:59": "alarm:23:59", "alarm:00:00": "alarm:00:00", "pomodoro": "pomodoro", "POMODORO": "pomodoro",
            "close": "close", "open:Clock": "open:clock", "ask: give me the next buses ": "ask:give me the next buses",
            "ask:" + "x" * 80: "ask:" + "x" * 80, **{f"open:{p}": f"open:{p}" for p in WB.OPEN_PAGES}}
    bad = ["timer:0", "timer:121", "timer:-5", "timer:1.5", "timer:10 min", "timer:", "timer", "alarm:24:00",
           "alarm:07:60", "alarm:0730", "alarm:7", "alarm:", "pomodoro:25", "close:now", "open:garage", "open:",
           "open", "ask:", "ask:   ", "ask:!!!", "ask:" + "x" * 81, "hub", "delete:all", "shell:rm", "", "timer10",
           None, 5, ["timer:10"], {"act": "close"}]
    got = {k: WB.chip_act(k) for k in good}
    check("chips: every act of the closed list is taken, in its plain form",
          all(got[k] == (v, None) for k, v in good.items()))
    check("chips: anything else is no act, and says why (ranges, HH:MM, words, the pages)",
          all(WB.chip_act(v)[0] is None and WB.chip_act(v)[1] for v in bad)
          and "1 to 120" in WB.chip_act("timer:121")[1] and "80" in WB.chip_act("ask:" + "y" * 81)[1]
          and "HH:MM" in WB.chip_act("alarm:25:00")[1] and "clock" in WB.chip_act("open:x")[1])

    card = Card.from_json({"title": "Pasta", "id": 31, "blocks": [
        {"type": "chips", "labels": [{"label": "Timer 10 min", "act": "timer:10"}, "Plain",
                                     {"label": "Clock", "act": "open:clock"}, {"label": "Bad", "act": "shell:rm -rf"}]},
        {"type": "text", "text": "between"},
        {"type": "chips", "labels": [{"label": "Next buses", "act": "ask:give me the next buses"},
                                     {"label": "A label much longer than twenty-four", "act": "close"},
                                     {"act": "pomodoro"}, {"text": "Focus", "act": "pomodoro"}, "fourth", "fifth"]},
        {"type": "chips", "labels": {"label": "Alone", "act": "alarm:6:05"}},
        {"type": "chips", "items": ["Old style"]}]})
    blocks = [b for b in card.blocks if b["type"] == "chips"]
    notes = " | ".join(card.notes)
    check("chips: objects {label, act} and plain labels mix; a bad act only shows, with a note naming the acts",
          blocks[0] == {"type": "chips", "labels": ["Timer 10 min", "Plain", "Clock", "Bad"],
                        "acts": ["timer:10", None, "open:clock", None]}
          and "chip 'Bad': not an act (unknown), it only shows; acts: timer:MINUTES" in notes)
    check("chips: labels cut to 24 characters, a chip with no label dropped, 4 at most, a lone object is one chip",
          blocks[1]["labels"] == ["Next buses", "A label much longer t...", "Focus", "fourth"]
          and blocks[1]["acts"] == ["ask:give me the next buses", "close", "pomodoro", None]
          and "cut to 24 characters" in notes and "empty chips dropped" in notes and "more than 4 chips" in notes
          and blocks[2] == {"type": "chips", "labels": ["Alone"], "acts": ["alarm:06:05"]}
          and blocks[3] == {"type": "chips", "labels": ["Old style"]})
    check("chips: the card's acts in order, a tap's number counting every chip",
          card.chip_acts() == ["timer:10", None, "open:clock", None, "ask:give me the next buses", "close", "pomodoro",
                               None, "alarm:06:05", None])

    frame = card.encode()
    back = Card.decode(frame)
    acts = [b.get("acts") for b in back.blocks if b["type"] == "chips"]
    check("chips: on the wire the hub's acts are only 'hub'; the board's own come back as they are",
          acts == [["hub", None, "open:clock", None], ["hub", "close", "hub", None], ["hub"], None]
          and same(card, back) and not back.notes)
    check("chips: the words of the hub's acts never reach the board",
          all(w not in frame for w in (b"timer", b"alarm", b"pomodoro", b"ask", b"give me", b"06:05")))
    lone = [b for b in back.blocks if b["type"] == "chips"]
    check("chips: a byte a chip after the labels, only when one does something",
          Card("x", id=1).chips(["Yes", "No"]).encode().endswith(b"\x09\x08\x00\x02\x03Yes\x02No")
          and Card("x", id=1).chips([{"label": "Yes", "act": "close"}, "No"]).encode().endswith(
              b"\x09\x0a\x00\x02\x03Yes\x02No\x02\x00") and len(lone) == 4)
    check("chips: a board from before acts still reads every label",
          _old_chips(frame) == [b["labels"] for b in blocks]
          and _old_chips(WB.sample_chips().encode()) == [b["labels"] for b in WB.sample_chips().blocks
                                                          if b["type"] == "chips"])
    plain = Card("x", id=2).chips(["a", "b"]).encode()  # its chips block: 09 05 00, then 02 01 'a' 01 'b'
    odd = plain[:-8] + b"\x09\x07\x00" + plain[-5:] + b"\x63\x01"  # two act bytes: 99 (unknown) and hub
    got = Card.decode(odd)
    short = plain[:-8] + b"\x09\x06\x00" + plain[-5:] + b"\x02"  # one act byte for two chips: no acts
    check("chips: an unknown act code only shows (noted); too few act bytes are no acts",
          got.blocks[0].get("acts") == [None, "hub"] and "unknown chip act 99, it only shows" in got.notes
          and "acts" not in Card.decode(short).blocks[0])
    check("chips: a timer's or an alarm's name is the card's title, as many whole words as fit 11 bytes",
          WB.clock_label("Potato gratin") == "Potato" and WB.clock_label("Next buses") == "Next buses"
          and WB.clock_label("Donaudampfschiff") == "Donaudampfs" and WB.clock_label("") == ""
          and WB.clock_label("\u00e9t\u00e9 \u00e9t\u00e9 x") == "\u00e9t\u00e9 \u00e9t\u00e9"
          and WB.clock_label("\u00e9" * 9) == "\u00e9" * 5)
    im = Card("x", id=3).chips([{"label": "Tap", "act": "close"}, "Show"]).preview(height=None)
    second = 12 + WB.text_width("Tap") + 22 + 8  # where the second chip starts
    check("chips: the preview lights a chip that does something (the board's 'tap' fill), not the others",
          im.getpixel((15, WB.TOP + 14)) == WB.COLOURS["tap"] and im.getpixel((second + 3, WB.TOP + 14)) == WB.COLOURS["disc"])


def _alone_round_trip(b):
    one = Card("one", id=1)
    one.blocks = [b]
    return round_trip(one)


def _raises(data):
    try:
        Card.decode(data)
        return False
    except ValueError:
        return True


# what LVGL 8.3.11 made of _lvgl_cases(): see _fonts()
LVGL_LINES = (
    '0/134;0/83;0/69;0/101;0/154;0 32 64/531;0 29 61/609;0 37/442;0/190;0/174;0 39 69 103 142 179/1449;0 37/398;0 3'
    '6/352;0/231;0 35/540;0 33/369;0 39/487;0 38 74 77 114 151/1202;0 9 16 26 35 45 53 58 62 66 70 74 78 83 92 100 '
    '111 118 135 142 150 159 164 173 185 190 198 206 212/1739;0 4 8 14 20 23 28 32 37 40 45 48 54 61 65 71 74 80 84'
    ' 88 94 101 107 113 119 124 129 135/1725;0 4 16 27 32 43 50 62 68 73 78 83 88 93/948;0 32 54 61 98 120/950;0 37'
    ' 75 101/793;0 19 35 59 65/732;0 9 26 32 51 73 88 102 125 136 150 169 186 199 218/2813;0 3 34 57 93 112 146 177'
    '/1564;0 26 38 72 103 129/1111;0 3 6 9 14 17 19 22 29 36 41 44 48 49 51 54 59 63 68 71/780;0 37 44 59 95 109 14'
    '0 149 165/1397;0 49 86 125/846;0 32 58/560;0 11 42 52 62 76 96 123 130 150 169 191 200 223/3046;0 19/307;0 26 '
    '44 70 102 129 168 202 217/2021;0 27 45 61/812;0 8/89;0 21 42 61 86 107 116 125 140 158 173/1563;0 25 59 83 117'
    ' 154 187/1466;0 12 30 49 70 92 113 137 157/2105;0 7 15 22 31 37 42 50 58 67 76 92 93 109 110 117 125 134 143 1'
    '51 159 167 175 186 195/1312;0 31 63 102 135/1179;0 9 18 26 36 44 49 55 66/498;0 3 10 15 22 25 31 36 41 45 51 5'
    '6 64 70 75 78 84 88 93 98 105 111 118 124 130 135 142 147 149 155 162 167 172/2144;0/131;0 7 13 24 29 40 53 59'
    ' 71 76 84 91 102 112 123 133 144 150/1173;0 47 87 92/732;0 19 38 56/862;0 34 42 82 98 114 147 182 220/2208;0 1'
    '6 50 82 98 112 142/1386;0 33 64 91 122 155 158 198 210/1573;0 20 34 53 66 81 95 117 126 144 164 179 196 216 23'
    '5/3026;0 41/286;0/93;0 3 11 19 29 37 39 48 51 59 68 73 82 86 90 94 98 102 106 107/1718;0 25 57 66/698;0 40 58 '
    '64 101 141 190 201 238 272/2116;0 21 43 67 89 98 109 120 142 165 189/2891;0 17/242;0 33 38 67 97 130/1040;0 28'
    '/260;0 38 76 119/896;0 17 38 58 74 94 114/1369;0 33 69 102/915;0 5 9 13 18 23 29 33 35 40 44 45 51 56/712;0 10'
    ' 19 25 31 39 45 52 62 72 82 91 94 102 110 117 129 141 149 157 165 174 183 189 197 201 205 209 213 217 222/3118'
    ';0 22 40 61/975;0 36 41 78 119 158 170/1445;0 18 38 55 75 87 101 119 138 156 176 205 214 223 239 257/3518;0 22'
    ' 44 70 96 107 117 127 141 163/2274;0 27 75/551;0 17 34/570;0/244;0 37 67 101 129/1005;0/262;0 17 31 49 72 86 1'
    '01 116 133 151 161 171 179 187 196 223 249 268/2253;0 41 56 93 129 166/1355;0 19 42 67 77 94 105 114 123 130 1'
    '49/2064;0 18 34 52 70 89 111 128 141 155 167 185 199 216 224/2949;0 34/488;0 3 5 8 11 13 16 19 21 22 25 27 30 '
    '34 36 39 41 42 45 46 49 50 54 58 61 63 65 67 71 73 76 77 79 81 85 88 89 93 94 96 100 103 106 108 109 112 115 1'
    '19 120 122 125 127 129 132 135 138 142 145 148 152 155 157 160 162 163 167 172 176 178 180 184 189 191 193/160'
    '4;0 18 24 44 52 60 68/720;0 6 8 14 22 28 34 40 49 52 59 60 65 71 79 86 94 101 107 109 113 119 127 141 149 155 '
    '160 166 173 183 190 197 206 212/1536;0 21 37 61 92 118 153/1577;0 33 70/843;0 10/302;0 8 26 60 82 100 131 168/'
    '1672;0 17 51 87 122 158/1274;0 28 59 82 108 134/1164;0 3/154;0 16 44 62 95/932;0 24 40 65 77 93 120 150 181/18'
    '62;0 18 25 34 43 56 73 90 110 131 149 164 185 202/2982;0 23 37 57 66 80 94 113 127/1860;0 26 55 87 120 131 140'
    ' 149 165 174/1700;0 29 57 89 117 148 179 195 219/1901;0 11 48 83 109 115/1070;0/291;0 17 49 71 87 96 112 136/1'
    '446;0/37;0 6 9 16 20 29 35 44 54 60 68 73 81 87 94 102 111/1424;0/150;0 26 46 54 99 129/976;0 23 29 47 66 103/'
    '1041;0/198;0 13 22 34 49 62 74/639;0 19 35 59 91/951;0 25 35 66 92 118 141 147/1264;0/160;0/116;0 39/311;0 45 '
    '89 121 129 169/1318;0 9 19 28/257;0 8 28/310;0 26 55 93 126 164/1277;0 20 45 54 80 103 124/1024;0/63;0 29 61 9'
    '2 127 166 172 204 235/1810;0 20 40 61 83 101 120 142 160/2007;0 6 29 52 78/978;0 20 36 56 62 90/946;0 38 68 10'
    '0 117 133 156 162 206 245 272 278 294/2510;0 7 23 29/529;0 33 64 99/871;0 16 35 51 65/859;0 42/388;0/214;0 31 '
    '68 106/788;0 30 46 78 111 144 169 201 243 273/2034;0 18 35 48 63 82 100 116 132 154 175 190 214 231/2717;0 33 '
    '73 106 143 155 192 227 237 255 285 325/2724;0 10 20 34 56 77 98 113 131 137 151 174 189 208 230 245/3465;0 37/'
    '394;0 39 45 89 127 161 191/1483;0 28 47 73 102 130/1250;0 15 49 84 119 120 136 165/1478;0 34 70 102 135 168 19'
    '9 227/1813;0 22 38 60 91 118 153 178 210 238/2110;0 14 21 28 35 39 55 73 88 104 121 137 152 168 181 195 211 22'
    '7/2159;0 20 35 54 74 88 105 108 113 118 126 134 143/1273;0 15 40 58 76 84 106 123 139/1809;0 3 4 6 8 10 11 13 '
    '14 16 18 20 22 24 25 27 31 33 37 39 40 42 43 45 47 50 52 53 55 57 60 62 65 67 68 69 70 72 73 75 76 78 80 82 85'
    ' 87 89 91 93 96 98 100 102 104 106 108 110 111 112 114 116 117 119 120 122 123 125 126 129 130 133 134 135 136'
    ' 137 138 140 142 144 146 149 151 154 155 157 159 160 162 165 167 168 169 170 171 172 174 176 177 179 181 183 1'
    '85 187 190 192 195 197 198 200 202 205 207 208 210 211 212 214 217 218 220 221 223 224 225 227 228 229 230 231'
    ' 232 233 234 235 236 237 238 239 240 241 242 243 244 245 246 247 248 249 250 251 252 253 254 255 256 258 259 2'
    '61 263 265 267 268 270 271 272 274 275 277 279 280 282 283 286 287 289 290 291 293 295 298 299 301 302 303 305'
    ' 306 308 309 311 313 315 318 320 322 324 326 329 331 333 335 337 339 341 343 344 345 347/4690;0 32 65 95 123 1'
    '44 160 184/1803;0 15 28 45 53 61 69 82 94 103 126 144 158 171 181 196/2759;0 15 33 39 64/977;0 36 68 96 133 16'
    '5 196/1412;0/87;0 17 31 44 60 72 93/1276;0 3 33 52 82 105 137 164/1249;0 34/373;0 35 58 91 121 157 167 200 230'
    ' 256/2429;0/172;0 2 4 7 9 11 13 15 17 19 21 23 24 25 27 29 32 35 37 39 41 44 47 49 52 54 57 59 60 61 63 66 68 '
    '72 78 84 89 91 94 96 98 100 102 104 106 107 108 110 112 115 118 120 122 124 127 130 132 135 137 140 142 143 14'
    '4 146 149 151 154 156 158 160 162 165 167 171 173 174 176 178 180 183 186 188 192 194 197 199 201 203 205 207 '
    '209 212 214 216 218 219 221 224 226 228 229 232 234 236 237 240 243 246 249 252 255 257 259 261 263 265 267 27'
    '0 273 276 278 279 280 282 285 287 289/2354;0 8 38 66 78 103 133 159 198/1733;0 14 40 72/784;0 11 27 36 52 73 1'
    '19 147 179/1988;0 25/388;0 14 47 83 125/1045;0 17/401;0 15 49 83 108 145/1243;0 14 30 47 69 77 106/1414;0/207;'
    '0 27/304;0 12 46 73 109 139 173 188 222 253 265 300 316/2591;0 39 79 115/888;0/57;0 35 71 90 123/1134;0 4 18 3'
    '5 49 77 107 138 155 183 210 244 250 264 281 311/3049;0 11 29/253;0 25 61 90 98 134 137 153 172 207 234/2010;0 '
    '19 25 60 92 104 125/965;0/29;0 42 76 113 146 175/1525;0 28 60 67 104 113/830;0 28 57 66 96 126 159 188 218/200'
    '9;0 37/318;0/117;0 13 23 33 38 56 79 82 101 123 131 147 165 179 196 213 232 256/2156;0 37 44/323;0 33 61 91 11'
    '8 148 163 193 224/2104;0 38 75/556;0 33 49 77 100 133 167 205/1897;0 16 30 44 61 93 119 141/1554;0 29/502;0 9/'
    '135;0 28 67 77 112 152/1144;0 44 82/612;0 41 68 77 111 126 160 186 202 228 264 306 318 352/2915;0 20 41 61 81 '
    '103 127 143/1201;0 14 20 32/333;0 6 39 68/752;0 20 35 41 62 83 101 121 140 166 185/2536;0 33 66 104 139 175 18'
    '3 217 241/1929;0/192;0 31 65 95 128/1013;0 23 39 65 105 109 122 138 155 196/1783;0 29 58/529;0 23 43 64/510;0 '
    '29 62 87/671;0/131;0 10 26 49 69 107 113 147 173 206 245 279/2405;0 24 43/429;0/27;0 37/299;0 8 32 57 74 85 96'
    ' 107 128 154/1517;0 21 55 90 96/860;0 15 49 73/655;0 17 54 96 134 173/1352;0 38/431;0 7 35 66 101 128 160/1494'
    ';0 9 34 65 104/846;0 32 48 77 101 131 162 193 201/1597;0 2 11 20 25 30 36 38 41 44 47 50 53 56 59 63 72 78 87 '
    '93 99 105 111 119 127 133 139/1298;0 27 50 52 65 75 93 114 132 150 170 182 191 200 211 230 245/2199;0/266;0 37'
    ' 52 86 119 127 151 187 225 242 246 262 282/2423;0 12 16 30 60 79 85 91 111 129 146 162 179 188/2461;0/176;0 19'
    ' 44 60/419'
)
LVGL_DOTS = "\n".join([
    'p...',
    '14:32 P....',
    '\xabbon\xbb',
    'Tuesday nutmeg,',
    'Y...',
    'WWWWWWWWW...',
    'Tuesda...',
    '#...',
    'AVATAR 14:32 P....',
    'garli...',
    '#1 @home...',
    'P.',
    'iiiiiiiiiiiiii...',
    'Tuesday 14:32 1,5',
    '14...',
    '"double" Tuesda...',
    'Ta r\xe9sum\xe9s 160 e.g. 9:00 \xe7a',
    "j'ai L'\xe9t\xe9 Tuesday 13:00 e.g.",
    'Te...',
    'T...',
    'potatoes Tuesday 9...',
    'Old-Mill of \xb0C 9...',
    'until',
    'of \xe0...',
    'slides r\xe9sum\xe9s',
    'Caf\xe9 9:00 nutmeg,...',
    '\xb0C...',
    'cream',
    '#1...',
    'Ta cream...',
    'e.g. Tuesday',
    'nutmeg, cream',
    'knife \xbfQu\xe9? #...',
    '50% AVATAR...',
    "in L'\xe9t\xe9 j'ai...",
    'WWWWWWWW...',
    'Old-Mill cr\xe8me 50% well...',
    '\xb0C',
    '\xabbon\xbb Yo \xabbon\xbb',
    'potatoes without Wa the kg',
    '50...',
    'library librar...',
    'Te To...',
    'Te slides salt; To k...',
    'Caf\xe9 iiiiiiiiiiiiiiii...',
    'resistanc...',
    'potatoe...',
    'mi...',
    'P. Wa without Y...',
    'a \xb0...',
    '\xab...',
    '9...',
    '9:00 (approx.) \xbfQu\xe9? Wa',
    'Old...',
    '9:00 knife self...',
    '\xe0...',
    'of',
    '"double" of',
    'Te na\xefve x\xd7y',
    'Te cr\xe8me of 9:0...',
])


if __name__ == "__main__":
    failures = []

    def check(name, ok):
        print("ok  " if ok else "FAIL", name)
        if not ok:
            failures.append(name)

    run(check)
    print("FAILED:" if failures else "all passed", failures or "")
    sys.exit(1 if failures else 0)

