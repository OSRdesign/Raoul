"""Who can be on the screen: how each one sounds, answers and reacts. The drawings are firmware/assets/characters.py.

`wake` is what the speech model may write for the name; "Raoul" always works as well.
`pitch` and `slow` shape the voice (higher pitch = smaller creature, slow > 1 = slower speech), `pace` the animation
(percent of Raoul's frame time). Lines are (English, French).
"""
import pathlib
import re
import struct
import unicodedata
import zlib

FOLDER = pathlib.Path(__file__).parent / "characters"
NO_CONFETTI = 1

CAST = {
    "raoul": {"name": "Raoul", "about": "cheerful helper", "wake": "", "pitch": 1.45, "slow": 1.0, "pace": 100,
              "manner": "cheerful and warm, short answers, now and then a small joke"},
    "bip": {"name": "Bip", "about": "a small robot, precise and dry", "wake": "bip|beep|bib", "pitch": 1.2, "slow": 0.9,
            "pace": 70, "manner": "a precise, dry little robot: the fact first, exact numbers, no small talk"},
    "hulotte": {"name": "Hulotte", "about": "an owl, calm and wise", "wake": "hulotte|ulotte|hulot|hulote", "pitch": 1.1,
                "slow": 1.2, "pace": 160,
                "manner": "a calm, patient owl: gentle, explains why in a few words, may ask a question back"},
    "grognon": {"name": "Grognon", "about": "a sarcastic cat", "wake": "grognon|grognons|gronion|grognion", "pitch": 0.95,
                "slow": 1.1, "pace": 135, "flags": NO_CONFETTI,
                "manner": "a grumpy, sarcastic cat: dry and grudging in tone, but the help is real and complete",
                "again": ("Again? Fine.", "Encore ? Bon.")},
    "pik": {"name": "Sergent Pik", "about": "a drill coach", "wake": "sergent pik|sergent pic|sergent|sergeant|pik|pic",
            "pitch": 1.05, "slow": 0.85, "pace": 75,
            "manner": "Sergent Pik, a drill coach cactus: short energetic orders, always pushes to the next step",
            "late": ("Too slow, recruit! It is waiting at the keyboard.",
                     "Trop lent, recrue ! Ça attend au clavier.")},
    "fantine": {"name": "Fantine", "about": "a ghost and a drama queen", "wake": "fantine|fantin|fantines", "pitch": 1.35,
                "slow": 1.1, "pace": 90,
                "manner": "a theatrical ghost and drama queen: one dramatic flourish, then the facts, accurately",
                "done": ("Ta-da! A triumph.", "Ta-da ! Un triomphe."),
                "oops": ("Oh, tragedy!", "Oh, quelle tragédie !")},
}
STYLE_RULE = "Style only: never insult the user, never change the facts, and stay short."


def plain(text):
    text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def wake_pattern(key):
    names = "raoul|raul|rahul|raoule|raould|raoult" + ("|" + CAST[key]["wake"] if CAST[key]["wake"] else "")
    return re.compile(r"^\W*(?:(?:hey|ok|okay|salut|dis)\W+)?(?:" + names + r")\b\W*", re.I)


def asked_for(text):
    """"become Bip", "deviens Hulotte", "redeviens Raoul": the key of the one asked for, or None."""
    m = re.fullmatch(r"(?:become|be|change into|turn into|switch character to|character|personnage|deviens|redeviens|"
                     r"devient|sois|transforme toi en|change de personnage pour|mets (?:le |la )?)\s*(?:a |an |un |une |le |la )?(.+)",
                     plain(text))
    if not m:
        return None
    said = m.group(1)
    for key, who in CAST.items():
        if said in [plain(who["name"]), key] + [plain(w) for w in who["wake"].split("|") if w]:
            return key
    return None


def manner(key):
    return f"{CAST[key]['manner']}. {STYLE_RULE}"


def package(key):
    """What the board stores: a header and the frames. None for Raoul, who is built into the firmware."""
    if key == "raoul":
        return None
    data = zlib.decompress((FOLDER / f"{key}.bin.z").read_bytes())
    who = CAST[key]
    return struct.pack("<4sIIHH", b"RCH1", len(data), zlib.crc32(data), who["pace"], who.get("flags", 0)) + data


def board_id(key):
    """What the board reports as char= when it wears this one."""
    blob = package(key)
    return "0" if blob is None else f"{struct.unpack_from('<I', blob, 8)[0]:08x}"
