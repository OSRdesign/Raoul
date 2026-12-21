"""Voice notes: what is asked for, in words. The notes themselves live on the board's SD card, not here."""
import re
import unicodedata

MAX_NOTES = 40     # what the board lists
MAX_SECONDS = 60   # of sound kept for one note
MAX_TEXT = 160     # bytes of words kept for one note


def plain(text):
    s = str(text).replace("\u2019", "'").replace("\u0153", "oe")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


TAKE = re.compile(
    r"(?:(?:take|make|record|save|leave|add|write|create|start)(?: me| myself)? (?:a|another|one|a new) (?:new |quick |short |voice )*(?:note|memo)"
    r"|new (?:voice )?note|voice note|note (?:to self|this down|that down|down)"
    r"|(?:prends?|fais|enregistre|garde|ajoute|cree|ecris|laisse)(?: moi)?(?: encore)? une (?:nouvelle |petite |courte )?(?:note|memo)(?: vocale)?"
    r"|nouvelle note|note vocale|prends en note|note[- ]moi(?: que)?)"
    r"\b[ ,:;.\-]*(.*)", re.S)
ANY = re.compile(
    r"(?:(?:do i have|have i got|are there|is there|any)(?: any| new)* (?:new |voice )?notes?(?: for me| waiting| left)?"
    r"|what(?:'s| is| are) my (?:new |voice )?notes?|(?:read|play|show)(?: me)?(?: all)? (?:my|the) (?:new |voice )?notes"
    r"|(?:lis|joue|montre)(?:[- ]moi)? (?:mes|les) (?:nouvelles |vocales )?notes"
    r"|(?:est-ce que |est ce que )?(?:j'ai|ai[- ]je|y a[- ]t[- ]il)(?: des| de nouvelles?| de) (?:nouvelles )?notes?(?: pour moi)?)")
PLAY = re.compile(r"(?:play|read|replay|joue|lis|rejoue)(?:[- ]moi)? (?:me )?(?:the |my |la |ma |une )?"
                  r"(last|latest|newest|derniere|dernier|first|oldest|premiere|ancienne) (?:voice |vocale )?(?:note|memo)")
PLAY_N = re.compile(r"(?:play|read|joue|lis) (?:the )?note (?:number |numero )?(\d+)")
DELETE = re.compile(r"(?:delete|remove|erase|discard|supprime|efface|enleve|jette)(?: moi)? (?:the |my |la |ma |cette |ce )?"
                    r"(last|latest|newest|derniere|this|current|that|cette|first|oldest|premiere) (?:voice |vocale )?(?:note|memo)")
DELETE_ALL = re.compile(r"(?:delete|remove|erase|clear|supprime|efface|vide|jette)(?: moi)? (?:all|every|toutes?|tous)(?: of)? "
                        r"(?:my |mes |les |the |ces )?(?:voice |vocales )?(?:notes?|memos?)|(?:vide|clear|empty) (?:my |mes |the |les )?notes")


def command(text):
    """("take", words) | ("any",) | ("play", "last" | "first" | N) | ("delete", "last" | "open" | "first") |
    ("delete all",) for a request about voice notes, or None."""
    a = " ".join(plain(text).lower().replace("\u2019", "'").split())
    a = re.sub(r"^(?:(?:please|s'il te plait|raoul|bob|hey|ok|peux tu|can you|could you|tu peux|dis)[ ,]+)+", "", a)
    t = a.strip(" .!?,")
    m = TAKE.match(t)
    if m:
        words = m.group(1)
        o = " ".join(str(text).replace("\u2019", "'").split()).strip(" .!?,")
        if words and len(plain(o)) == len(o) and len(o) >= len(words):  # the same words, with their accents
            words = o[len(o) - len(words):]
        words = re.sub(r"^(?:that|que|qu')\s*(?=\S)", "", words.strip(" ,:;.-"), flags=re.I)
        return "take", words[:1].upper() + words[1:]
    if DELETE_ALL.fullmatch(t):
        return ("delete all",)
    m = DELETE.fullmatch(t)
    if m:
        w = m.group(1)
        return "delete", "open" if w in ("this", "current", "that", "cette") else "first" if w in ("first", "oldest", "premiere") else "last"
    m = PLAY.fullmatch(t)
    if m:
        return "play", "first" if m.group(1) in ("first", "oldest", "premiere", "ancienne") else "last"
    m = PLAY_N.fullmatch(t)
    if m:
        return "play", int(m.group(1))
    if ANY.fullmatch(t):
        return ("any",)
    return None


def base36(n):
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = digits[r] + out
    return out.rjust(6, "0")


def note_id(local_seconds):
    """"n" and the local time in base 36: sorting the names sorts the notes by time."""
    return "n" + base36(int(local_seconds))


def clip_text(words):
    return words.encode("utf-8")[:MAX_TEXT].decode("utf-8", "ignore")
