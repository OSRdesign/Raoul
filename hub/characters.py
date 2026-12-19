"""Who can be on the screen: how each one sounds, answers and reacts. The drawings are firmware/assets/characters.py.

`wake` is what the speech model may write for the name; "Raoul" always works as well.
`voices` are Piper voices, (name, speaker or None). `pitch` and `slow` shape them (higher pitch = smaller creature,
slow > 1 = slower speech; `pitch_fr` when the French voice needs another), `lively` is how much the tone moves, `effect` a sound of its own (expression.py), `exclaim`
the way a sentence ending in "!" is said, `habits` the (moment, share of the answers) that may come before speaking,
`sign` the noise that is theirs.
`pace` is the animation (percent of Raoul's frame time). Lines are (English, French) and may carry expression marks.
"""
import pathlib
import re
import struct
import unicodedata
import zlib

FOLDER = pathlib.Path(__file__).parent / "characters"
NO_CONFETTI = 1

CAST = {
    "raoul": {"sign": "chirp", "habits": (("chirp", 0.15),),
              "name": "Raoul", "en": "Bob", "about": "cheerful helper", "wake": "bob|bobby", "pitch": 1.45, "slow": 1.0, "pace": 100,
              "voices": {"en": ("en_US-ryan-medium", None), "fr": ("fr_FR-upmc-medium", "pierre")}, "exclaim": "excited",
              "marks": "[excited] for good news, [swish] when something is quickly done, [pop] for a find, [mhm] to agree",
              "manner": "cheerful and warm, short answers, now and then a small joke"},
    "bip": {"sign": "beep", "habits": (("beep", 0.3),),
              "name": "Bip", "about": "a small robot, precise and dry", "wake": "bip|beep|bib", "pitch": 1.12, "slow": 0.9,
            "voices": {"en": ("en_US-hfc_male-medium", None), "fr": ("fr_FR-upmc-medium", "pierre")}, "lively": 0.15,
            "effect": "robot", "marks": "[click] when something locks in, [pop] for a result, [pause] before a figure, never any emotion",
            "pace": 70, "manner": "a precise, dry little robot: the fact first, exact numbers, no small talk"},
    "hulotte": {"sign": "hoot", "habits": (("hoot", 0.2),),
              "name": "Hulotte", "about": "an owl, calm and wise", "en": "Owly", "wake": "hulotte|ulotte|hulot|hulote|owly|owlie|owley", "pitch": 0.97,
                "slow": 1.25, "pace": 160, "voices": {"en": ("en_GB-cori-medium", None), "fr": ("fr_FR-siwis-medium", None)},
                "lively": 0.6, "marks": "[pause] to let a thought land, [soft] for reassurance, [sough] or [rustle] while musing, [hmm] while thinking",
                "manner": "a calm, patient owl: gentle, explains why in a few words, may ask a question back"},
    "grognon": {"sign": "meow", "habits": (("sigh", 0.3), ("meow", 0.25)),
              "name": "Grognon", "en": "Grumpy", "about": "a sarcastic cat", "wake": "grognon|grognons|gronion|grognion|grumpy|grumpie", "pitch": 1.38, "pitch_fr": 1.15,
                "slow": 1.12, "pace": 135, "flags": NO_CONFETTI,
                "voices": {"en": ("en_GB-alan-medium", None), "fr": ("fr_FR-tom-medium", None)},
                "lively": 0.5, "effect": "gravel",                 "marks": "[sigh] when put upon, [slow] for heavy sarcasm, [hiss] when annoyed, [tsk] or [hmph] at nonsense, [yawn] at dull work",
                "manner": "a grumpy, sarcastic cat: dry and grudging in tone, but the help is real and complete",
                "again": ("[sigh] Again? Fine.", "[sigh] Encore ? Bon.")},
    "pik": {"sign": "whistle", "habits": (("whistle", 0.2),),
              "name": "Sergent Pik", "about": "a drill coach", "en": "Sergeant Pik", "wake": "sergeant pik|sergent pik|sergent pic|sergent|sergeant|pik|pic",
            "pitch": 1.0, "slow": 0.82, "pace": 75, "voices": {"en": ("en_US-joe-medium", None), "fr": ("fr_FR-tom-medium", None)},
            "lively": 1.3, "effect": "bark", "exclaim": "shout",
            "marks": "[shout] for orders, [hiss] through the teeth at slackers, [swish] for a quick move, [ahem] before an order, [pff] at excuses",
            "manner": "Sergent Pik, a drill coach cactus: short energetic orders, always pushes to the next step",
            "late": ("[shout] Too slow, recruit! [/shout] It is waiting at the keyboard.",
                     "[shout] Trop lent, recrue ! [/shout] Ça attend au clavier.")},
    "fantine": {"sign": "oooh", "habits": (("oooh", 0.2),),
              "name": "Fantine", "about": "a ghost and a drama queen", "en": "Hoola", "wake": "fantine|fantin|fantines|hoola|hula|hulla", "pitch": 1.1,
                "slow": 1.08, "pace": 90, "voices": {"en": ("en_US-lessac-medium", None), "fr": ("fr_FR-upmc-medium", "jessica")},
                "lively": 1.1, "effect": "ghost", "exclaim": "excited",
                "marks": "[gasp] at any surprise, [susurrus] or [sough] for drama, [sniff] when wounded, [excited] for triumph, [pause] before the reveal",
                "manner": "a theatrical ghost and drama queen: one dramatic flourish, then the facts, accurately",
                "done": ("Ta-da! [swish] A triumph.", "Ta-da ! [swish] Un triomphe."),
                "oops": ("[gasp] Oh, tragedy!", "[gasp] Oh, quelle tragédie !")},
}
STYLE_RULE = "Style only: never insult the user, never change the facts, and stay short."


def plain(text):
    text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def name_of(key, lang):
    """What someone is called: English names where the French one is no English word."""
    who = CAST[key]
    return who.get("en", who["name"]) if lang == "en" else who["name"]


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
        if said in [plain(who["name"]), plain(who.get("en", "")), key] + [plain(w) for w in who["wake"].split("|") if w]:
            return key
    return None


MARK_RULE = ("Your words are read aloud: you may shape them with marks, a few at most: [shout], [excited], [soft], "
             "[slow], [fast] last until [/soft] and so on or the end of the sentence; [sigh], [gasp] and the others "
             "listed for you are mouth sounds and [pause] a silence. Put them at the start of a sentence.")


def manner(key):
    who = CAST[key]
    named = f"In French your name is {who['name']}, in English {who['en']}. " if who.get("en") else ""
    return (f"{named}{who['manner']}. {STYLE_RULE} {MARK_RULE} Yours: {who['marks']}. "
            f"[{who['sign']}] is your own noise: use it now and then, when it fits.")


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
