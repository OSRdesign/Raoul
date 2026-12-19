"""Who can be on the screen: how each one sounds, answers and reacts. The drawings are firmware/assets/characters.py.

`wake` is what the speech model may write for the name; "Raoul" always works as well.
`voices` are Piper voices, (name, speaker or None). `pitch` and `slow` shape them (higher pitch = smaller creature,
slow > 1 = slower speech; `pitch_fr` when the French voice needs another), `lively` is how much the tone moves, `effect` a sound of its own (expression.py), `exclaim`
the way a sentence ending in "!" is said, `habits` the (moment, share of the answers) that may come before speaking,
`sign` the noise that is theirs.
`pace` is the animation (percent of Raoul's frame time). Lines are (English, French) and may carry expression marks.
"""
import pathlib
import difflib
import functools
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


# what the speech model has written for a name after "become": too loose to wake on, safe after that word
MISHEARD = {"raoul": "bobo|bop|rahoul|roule", "bip": "beep|bib|pip|vip", "hulotte": "holy|olly|ollie|ula|oly|howly|only|early",
            "grognon": "grampy|groumpy|grenon|gronion", "pik": "pick|peak|pig|sergeant pig|sergeant peak",
            "fantine": "ola|hola|oula|ula la|who la|fanta"}
SWITCH = re.compile(r"(?:(?:yeah|yes|oui|ok|okay|hey|now|maintenant|alors|il|tu|can you|could you|peux tu|please) )*"
                    r"(become|be|change into|turn into|switch character to|character|personnage|deviens|redeviens|devient|"
                    r"sois|transforme toi en|change de personnage pour|mets)\b ?(?:(?:a|an|un|une|le|la) )?(.*?)"
                    r"(?: (?:please|now|maintenant|s il te plait))?")
ASKS_WHO = ("become", "change into", "turn into", "switch character to", "deviens", "redeviens", "devient",
            "transforme toi en", "change de personnage pour")


def _names(key):
    who = CAST[key]
    return [plain(n) for n in [who["name"], who.get("en", ""), key, *who["wake"].split("|"), *MISHEARD[key].split("|")] if n]


def asked_for(text):
    """"become Bip", "deviens Hulotte", "redeviens Raoul": the key of the one asked for, or None."""
    m = SWITCH.fullmatch(plain(text))
    if not m or not m.group(2):
        return None
    said = m.group(2)
    for key in CAST:
        if said in _names(key):
            return key
    if m.group(1) not in ASKS_WHO:  # "be quiet", "sois gentil" are not about characters
        return None
    close = max(((difflib.SequenceMatcher(None, said, n).ratio(), key) for key in CAST for n in _names(key) if len(n) > 3))
    return close[1] if close[0] >= 0.75 else None


def unknown_name(text):
    """A switch to someone we could not make out ("become ...?"). Claude must not get it: it would play along."""
    m = SWITCH.fullmatch(plain(text))
    if not m or m.group(1) not in ASKS_WHO or asked_for(text):
        return False
    said = m.group(2).split()
    return len(said) <= 2 and (not said or said[0] not in ("plus", "moins", "more", "less", "very", "tres", "normal"))


MARK_RULE = ("Your words are read aloud: you may shape them with marks, a few at most: [shout], [excited], [soft], "
             "[slow], [fast] last until [/soft] and so on or the end of the sentence; [sigh], [gasp] and the others "
             "listed for you are mouth sounds and [pause] a silence. Put them at the start of a sentence.")


def manner(key):
    who = CAST[key]
    named = f"In French your name is {who['name']}, in English {who['en']}. " if who.get("en") else ""
    return (f"{named}{who['manner']}. {STYLE_RULE} {MARK_RULE} Yours: {who['marks']}. "
            f"[{who['sign']}] is your own noise: use it now and then, when it fits. "
            "Only the hub can change which character you are. If asked to become another one, never act as if you had: "
            "say you did not catch it and ask them to say 'become' and the name again.")


def package(key):
    """What the board stores: a header and the frames. None for Raoul, who is built into the firmware."""
    if key == "raoul":
        return None
    data = zlib.decompress((FOLDER / f"{key}.bin.z").read_bytes())
    who = CAST[key]
    return struct.pack("<4sIIHH", b"RCH1", len(data), zlib.crc32(data), who["pace"], who.get("flags", 0)) + data


@functools.lru_cache
def board_id(key):
    """What the board reports as char= when it wears this one."""
    blob = package(key)
    return "0" if blob is None else f"{struct.unpack_from('<I', blob, 8)[0]:08x}"
