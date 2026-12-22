"""The whiteboard's toolbox: limits, the RWB1 bytes both ways, image chunks, previews. Quick on its own
(python test_whiteboard.py); test_logic.py runs it too."""
import pathlib, random, struct, sys, tempfile

import whiteboard as WB
from whiteboard import Card


def same(a, b):
    return (a.header, a.id, a.blocks) == (b.header, b.id, b.blocks)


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
    check("whiteboard: strings are cut to 40, 60 and 400 characters with an ellipsis",
          len(big.header) == 40 and big.header.endswith("\u2026") and len(by["title"]["text"]) == 40
          and len(by["heading"]["text"]) == 60
          and len(big.blocks[1]["text"]) == 400 and big.blocks[1]["text"].endswith("w\u2026"))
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
    check("whiteboard: unknown and image blocks are dropped with a note",
          "unknown type 'weird'" in notes and "images are added by the hub" in notes and "block 9" in notes)
    check("whiteboard: emoji and accents pass, a lone surrogate and control characters do not",
          "\U0001F600 emoji, caf\u00e9, na\u00efve, \u65e5\u672c\u8a9e" in texts
          and "lone ? surrogate, nul and bell" in texts)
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
    check("whiteboard: four-byte characters too", len(emoji.encode()) <= WB.MAX_BYTES and round_trip(emoji))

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
        expect += struct.pack("<H", (r >> 3) << 11 | (g >> 2) << 5 | b3 >> 3)
    check("whiteboard: image chunks put back together are the pixels, RGB565 little endian",
          ok and whole[0] == expect and whole[1] == b"\x00\xf8" * 300 * 160 and len(chunks) == 4 + 24)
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
    lines = WB.wrap("The quick brown fox jumps over the lazy dog. " * 6 + "W" * 80, WB.WRAP_TEXT)
    check("whiteboard: wrapped lines fit 296 px, a long word is broken",
          all(WB.text_width(x) <= WB.WRAP_TEXT for x in lines) and len(lines) >= 4
          and lines[-1].startswith("W") and "".join(lines).count("W") == 80
          and WB.wrap("a\n\nb", 296) == ["a", "", "b"])
    check("whiteboard: one colour table, also in RGB565",
          WB.COLOURS_565["normal"] == WB.rgb565((235, 238, 245)) and all(f"session{n}" in WB.COLOURS for n in range(1, 7))
          and all(t in WB.COLOURS for t in WB.TONES))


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


if __name__ == "__main__":
    failures = []

    def check(name, ok):
        print("ok  " if ok else "FAIL", name)
        if not ok:
            failures.append(name)

    run(check)
    print("FAILED:" if failures else "all passed", failures or "")
    sys.exit(1 if failures else 0)
