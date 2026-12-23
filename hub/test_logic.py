"""Button gestures, approvals, claps and Raoul's own commands, against a simulated board and recognizer."""
import queue, threading, time

import numpy as np

from hub import Hub
import pathlib, sys, tempfile
sys.modules["hub"].SETTINGS = pathlib.Path(tempfile.mkdtemp()) / "settings.json"  # never the real one
sys.modules["hub"].APPROVE_FLAG = sys.modules["hub"].SETTINGS.parent / "approve.on"
sys.modules["hub"].BOARD_STATS = sys.modules["hub"].SETTINGS.parent / "board-stats.json"  # never the real one
import os
os.environ.pop("RAOUL_MIRROR", None)


class FakeBoard:
    status = ""
    def __init__(self):
        self.audio, self.button, self.images = queue.Queue(), queue.Queue(), queue.Queue()
        self.taps = queue.Queue()
        self.sent, self.connected = [], threading.Event()
        self.connected.set()

    def send(self, kind, data=b""):
        self.sent.append((kind, data))

    def faces(self):
        return [d.decode().split("\t")[0] + ":" + d.decode().split("\t")[1] for k, d in self.sent if k == "F"]


class FakeVoice:
    lang, text, said = "en", "", []

    def transcribe(self, pcm):
        return self.text

    def synth(self, text, lang=None):
        self.said.append(text)
        return b"\0\0" * 1600


board, voice = FakeBoard(), FakeVoice()
hub = Hub(board, voice)
hub.approve = True
threading.Thread(target=hub.listen_forever, daemon=True).start()
rng = np.random.default_rng(5)
frame = lambda amp: rng.normal(0, amp, 320).astype(np.int16).tobytes()
failures = []


def check(name, ok):
    print("ok  " if ok else "FAIL", name)
    if not ok:
        failures.append(name)


def feed(amp, n):
    for _ in range(n):
        board.audio.put(frame(amp))
        time.sleep(0.02)


def press(seconds, amp=60):
    board.button.put(1)
    feed(amp, max(1, int(seconds / 0.02)))
    board.button.put(0)
    feed(60, 3)


def clicks(n):
    for _ in range(n):
        press(0.08)
        time.sleep(0.05)
    feed(60, 35)


def approval(gesture, command="git push origin main"):
    out = []
    t = threading.Thread(target=lambda: out.append(hub.permission(
        {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "C:/x/demo"})))
    t.start()
    time.sleep(0.9)
    gesture()
    t.join(25)
    return out[0] if out else "stuck"


time.sleep(2.2)
hub.register("a", "alpha", wait=20)
hub.register("b", "beta", wait=20)
hub.register("a", "alpha", wait=20)

check("double press approves", approval(lambda: clicks(2)) == "allow")
time.sleep(0.6)
check("holding denies", approval(lambda: press(1.6)) == "deny")
time.sleep(0.6)
check("one press hands it back to the keyboard", approval(lambda: clicks(1)) is None)
time.sleep(0.6)
board.button.put(1)  # a double press already under way when the question appears
feed(60, 4)
board.button.put(0)
feed(60, 2)
board.button.put(1)
feed(60, 2)


def finish_press():
    board.button.put(0)
    feed(60, 40)


out = []
t = threading.Thread(target=lambda: out.append(hub.permission(
    {"tool_name": "Bash", "tool_input": {"command": "git push"}, "cwd": "C:/x/demo"})))
sys.modules["hub"].ASK_SECONDS = 3  # nothing will answer this one: no need to wait the whole 20 s
t.start()
time.sleep(0.1)
finish_press()
t.join(25)
sys.modules["hub"].ASK_SECONDS = 20
check("presses begun before the question do not approve it", out == [None])
time.sleep(0.6)
check("a long command is never asked", hub.permission({"tool_name": "Bash", "cwd": "d",
      "tool_input": {"command": "rm -rf build && " * 8}}) is None and hub.ask is None)
check("a two-line command is never asked",
      hub.permission({"tool_name": "Bash", "cwd": "d", "tool_input": {"command": "ls\nrm x"}}) is None)
time.sleep(1.5)

before = hub.active
clicks(3)
check("triple press switches session", hub.active != before)
time.sleep(1)
clicks(2)
check("double press mutes", hub.muted)
time.sleep(1)
clicks(2)
check("double press unmutes", not hub.muted)
time.sleep(1.5)

hub.register(hub.active, "x", wait=20)
voice.text = "what is on my desk"
press(1.5, amp=900)
time.sleep(0.5)
check("hold to talk sends without the wake word",
      any(s["inbox"].qsize() and s["inbox"].queue[-1] == "what is on my desk" for s in hub.sessions.values()))
time.sleep(1.5)

total = lambda: sum(s["inbox"].qsize() for s in hub.sessions.values())
n = total()
voice.text = "this is just chatting"
feed(60, 30), feed(900, 40), feed(60, 60)
check("talk without the wake word is dropped", total() == n)
voice.text = "Raoul, open the pod bay doors"
feed(900, 40), feed(60, 60)
check("talk with the wake word is delivered", total() == n + 1)

time.sleep(1.5)
hub.override = None
for text, expect in (("what time is it", "It is "), ("read me a note", ""), ("louder", "Already at the maximum.")):
    said = len(voice.said)
    voice.text = text
    hub.heard(b"\0\0" * 20000, need_wake=False)
    check(f"'{text}' is answered by Raoul himself", len(voice.said) > said and voice.said[-1].startswith(expect))
    hub.follow_until = 0

time.sleep(3)
hub.override, hub.mute_until = None, 0
feed(60, 80)
mark = len(board.sent)
feed(9000, 2), feed(60, 12), feed(9000, 2), feed(60, 20)
check("two claps make him wave", any("heard you clap" in d.decode() for k, d in board.sent[mark:] if k == "F"))
time.sleep(4)
hub.override, hub.mute_until = None, 0
feed(60, 80)
mark = len(board.sent)
feed(9000, 40), feed(60, 40)
check("loud talking is not a clap", not any("heard you clap" in d.decode() for k, d in board.sent[mark:] if k == "F"))

hub.owed["demo"] = time.time()
said = len(voice.said)
hub.event({"hook_event_name": "Stop", "session_id": "s", "cwd": "C:/x/demo",
           "last_assistant_message": "Done. **All** tests pass.\n\nJar note: nothing"})
time.sleep(1)
check("a silent answer is read out", len(voice.said) > said and voice.said[-1] == "Done.  All  tests pass.")

# questions with choices
def ask_choice(act):
    out = []
    t = threading.Thread(target=lambda: out.append(hub.choose("Ship when?", ["Today", "Monday", "Never"], "en")))
    t.start()
    time.sleep(1.2)
    act()
    t.join(35)
    return out[0] if out else "stuck"


def speak(text):
    voice.text = text
    hub.mute_until = 0
    feed(900, 40), feed(60, 60)


time.sleep(2)
check("press moves, double press picks", ask_choice(lambda: (clicks(1), clicks(2))) == "Monday")
time.sleep(1)
check("a spoken option is picked", ask_choice(lambda: speak("never")) == "Never")
time.sleep(1)
check("a spoken number is picked", ask_choice(lambda: speak("number two")) == "Monday")
time.sleep(1)


def chat_then_pick():
    speak("I wonder what we eat tonight")
    check("chat does not answer a question", hub.choice is not None and hub.choice["answer"] is None)
    speak("today")


check("...and a real answer still does", ask_choice(chat_then_pick) == "Today")

time.sleep(2)
said = len(voice.said)
hub.say("Remember this.", "en", follow=False)
voice.text = "repeat that"
hub.heard(b"\0\0" * 20000, need_wake=False)
check("'repeat that' says it again", voice.said[-2:] == ["Remember this.", "Remember this."])

time.sleep(2)
errors = []


def shoot():
    try:
        hub.see()
    except RuntimeError as e:
        errors.append(str(e))


t = threading.Thread(target=shoot)
t.start()
time.sleep(0.5)
board.button.put(1)
feed(60, 4)
board.button.put(0)
t.join(10)
check("the button refuses a photo", errors and "refused" in errors[0] and not any(k == "S" for k, d in board.sent))

time.sleep(2)
for text, expect in (("speak English", "en"), ("Parle français.", "fr"), ("parle anglais", "en"), ("speak French", "fr"),
                     ("par l'anglais.", "en"), ("by the French", "fr")):
    voice.text = text
    hub.heard(b"\0\0" * 20000, need_wake=False)
    check(f"'{text}' switches to {expect}", voice.lang == expect)
    hub.follow_until = 0

# ---- the Core2's touch screen
import struct
import hub as H

H.CORE2 = True
hub.approve = True
hub.muted = False


def touch(answer, command="git push origin main", tool="Bash", other_id=False, after=0.9, extra=None):
    out = []
    before = len(board.sent)
    e = {"tool_name": tool, "tool_input": {"command": command, **(extra or {})}, "cwd": "C:/x/demo", "session_id": "s1"}
    t = threading.Thread(target=lambda: out.append(hub.permission(e)))
    t.start()
    time.sleep(after)
    asked = [d for k, d in board.sent[before:] if k == "R"]
    if asked and answer is not None:
        number = struct.unpack_from("<I", asked[0])[0]
        board.taps.put(struct.pack("<IB", number ^ int(other_id), answer))
    if asked and answer is None:
        hub.cancel_ask(hub.ask["ref"])
    t.join(25)
    return out[0] if out else "stuck", asked


got, asked = touch(1)
check("touch Allow approves", got == "allow" and len(asked) == 1)
check("touch Deny denies", touch(0)[0] == "deny")
long = "git log --oneline " + "x" * 80
got, asked = touch(1, long)
check("every character of the command is on the screen",
      got == "allow" and asked[0][4:].decode().split("\t")[4].replace("\n", "") == long)
check("too long for the box: keyboard", touch(1, "x" * 229) == (None, []))
check("two lines: keyboard", touch(1, "ls\nrm x") == (None, []))
check("a character the box cannot show: keyboard", touch(1, "echo \u202e hi") == (None, []))
check("an edit is never approved by touch", touch(1, "a.py", tool="Write") == (None, []))
check("outside the sandbox: keyboard", touch(1, extra={"dangerouslyDisableSandbox": True}) == (None, []))
check("answered at the keyboard: question withdrawn", touch(None)[0] is None and hub.ask is None)
H.ASK_SECONDS = 2
check("a tap for another question is ignored", touch(1, other_id=True)[0] is None)
check("a tap too early to have read it is ignored", touch(1, after=0.2)[0] is None)
voice.lang = "fr"
hub.local_command("d\u00e9sactive les validations")
check("voice turns approvals off", not hub.approve)
check("off means no buttons", touch(1) == (None, []))

# ---- first board and Core2 asked together
H.CORE2, H.ASK_SECONDS = False, 20
voice.lang = "en"
hub.approve = True
os.environ["RAOUL_MIRROR"] = "http://peer"
peer, cancelled = {"decision": "allow", "wait": 0.5}, []


def fake_peer(path, obj, timeout=5):
    if path == "/cancel-ask":
        return cancelled.append(obj["ref"])
    time.sleep(peer["wait"])
    return {"decision": peer["decision"]}


H.peer_post = fake_peer
ask = lambda command: hub.permission({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "d"})
check("the Core2 can answer for both", ask("git push") == "allow")
check("a command too long for the first screen still reaches the Core2", ask("echo " + "y" * 90) == "allow")
peer.update(decision=None, wait=0.1)
check("Core2 away, command too long: keyboard at once", ask("echo " + "y" * 90) is None)
peer.update(decision=None, wait=8)
check("the first board's button still wins", approval(lambda: clicks(2)) == "allow")
time.sleep(0.5)
check("and the Core2 question is withdrawn", len(cancelled) >= 1)

# ---- intercom
im = H.intercom_message
for said, message in [("dis \u00e0 la cuisine que c'est pr\u00eat", "c'est pr\u00eat"), ("Dis \u00e0 l'autre qu'on mange.", "on mange."),
                      ("annonce que le d\u00eener est servi", "le d\u00eener est servi"), ("Annonce, \u00e0 table !", "\u00e0 table !"),
                      ("r\u00e9ponds que j'arrive", "j'arrive"), ("tell the other one I'm coming", "I'm coming"),
                      ("tell the kitchen that dinner is ready", "dinner is ready"), ("announce dinner time", "dinner time")]:
    check(f"intercom: {ascii(said)}", im(said) == message)
for said in ["dis-moi quelle heure il est", "dis \u00e0 Paul que j'arrive", "r\u00e9ponds en anglais", "tell me a joke",
             "quelle est la temp\u00e9rature dans la cuisine", "annonce", "dis \u00e0 la session de continuer"]:
    check(f"not intercom: {ascii(said)}", im(said) is None)
sent = []
H.peer_post = lambda path, obj, timeout=5: sent.append((path, obj)) or {"ok": True}
voice.said.clear()
check("a message is passed on", hub.local_command("annonce que c'est pr\u00eat") and
      sent[-1][0] == "/announce" and sent[-1][1]["text"] == "c'est pr\u00eat")
H.peer_post = lambda *a, **k: None
hub.local_command("annonce que c'est pr\u00eat")
check("the other one off: said so", "not there" in voice.said[-1])
voice.said.clear()
check("a message received is said aloud", hub.receive_message("on mange") and (time.sleep(3) or voice.said == ["on mange"]))

# ---- characters
import struct, zlib
import characters
for said in ("Mets la luminosit\u00e9 \u00e0 30%.", "Mais la luminosit\u00e9 \u00e0 30%."):
    check(f"brightness as heard: {ascii(said)}", H.level_command(said) == ("brightness", 30))
for said, key in [("become Bip", "bip"), ("deviens Hulotte", "hulotte"), ("sois Sergent Pik !", "pik"),
                  ("transforme-toi en Grognon", "grognon"), ("change into Fantine", "fantine"), ("redeviens Raoul", "raoul")]:
    check(f"asked for: {said}", characters.asked_for(said) == key)
for said in ["be quiet", "switch to plane", "sois plus taquin", "become a doctor", "deviens le meilleur"]:
    check(f"not a character: {said}", characters.asked_for(said) is None)
for key in characters.CAST:
    blob = characters.package(key)
    if blob:
        magic, size, crc = struct.unpack_from("<4sII", blob)
        check(f"{key}: package is whole", magic == b"RCH1" and size == len(blob) - 16 and crc == zlib.crc32(blob[16:])
              and blob[16:18] == bytes((16, 8)) and size + 16 <= 0x360000)
check("Raoul is the built-in one", characters.package("raoul") is None and characters.board_id("raoul") == "0")
board.status = "raoul 3 up=5 char=0"
voice.said.clear()
check("become Bip: said and saved", hub.local_command("become Bip") and voice.said == ["Changing, give me half a minute."] and
      '"character": "bip"' in H.SETTINGS.read_text())
check("Bip answers to his name, and to Raoul", all(hub.wake_match(t) for t in ("Bip, what time is it", "Raoul, hello")))
check("Raoul does not answer to Bip's words", not characters.wake_pattern("raoul").match("Bip, hello"))
board.sent.clear()
hub.dress()
time.sleep(1.5)
chunks = [d for k, d in board.sent if k == "C"]
check("Bip introduces itself once its face has arrived", voice.said[-1] == "[beep] Bip here." and hub.arriving is None)
check("the look is sent to the board", chunks and b"".join(c[8:] for c in chunks) == characters.package("bip"))
board.sent.clear()
hub.dress()
time.sleep(0.3)
check("and not again while the board still says the old one", not [1 for k, _ in board.sent if k == "C"])
board.status, hub.sent_look = "raoul 3 up=5 char=0", (None, 0.0)
hub.local_command("redeviens Raoul")
board.status, board.sent[:] = "raoul 3 up=9 char=" + characters.board_id("bip"), []
hub.dress()
time.sleep(0.5)
check("back to Raoul: the board is told to drop the other", [d for k, d in board.sent if k == "C"] == [struct.pack("<II", 0, 0)])
board.status = "raoul 3 up=9"
board.sent.clear()
hub.dress()
check("old firmware is left alone", not board.sent)
hub.wear("fantine")
hub.reacted = {}
voice.said.clear()
hub.react("oops", wait=True)
hub.react("oops", wait=True)
check("a remark, once", voice.said == ["[gasp] Oh, tragedy!"])
hub.wear("raoul")
voice.said.clear()
hub.react("oops", wait=True)
check("Raoul keeps quiet", voice.said == [])
hub.set_muted(True)
hub.muted = False
hub.load_settings()
check("muted stays muted after a restart", hub.muted)
hub.set_muted(False)
def last_face():
    return [d.decode() for k, d in board.sent if k == "F"][-1].split("\t")

hub.wear("bip")
voice.lang = "en"
for state, body in (("speak", "Raoul is one of them"), ("listen", "Listening"), ("turn", "just talk"), ("sleep", "say Raoul to wake me")):
    hub.face(state, "Zzz" if state == "sleep" else "Raoul", body, force=True)
    shown = last_face()
    check(f"{state}: under the character's name", shown[1] == ("Zzz" if state == "sleep" else "Bip"))
    check(f"{state}: text", shown[2].replace("\n", " ") == body.replace("Raoul", "Bip" if state == "sleep" else "Raoul"))
board.sent.clear()
hub.say("one two three four five six seven eight nine ten eleven twelve thirteen fourteen", "en", follow=False)
titles = {d.decode().split("\t")[1] for k, d in board.sent if k == "F" and d.startswith(b"speak")}
check("every subtitle page keeps the name", titles == {"Bip"})
hub.wear("raoul")
import expression as X
check("marks are not shown", X.strip("[sigh] Again? [whisper] Fine. [/soft] Go.") == "Again? Fine. Go.")
check("a plan: moments and styles", [(k, s) for k, _, s in X.plan("[gasp] Oh no! [soft] It is gone. [/soft] Right.", "excited")]
      == [("gasp", ""), ("say", "excited"), ("say", "soft"), ("say", "")])
check("a mark left open stops with the text", [s for _, _, s in X.plan("[shout] Go. Now.")] == ["shout"])
check("other brackets are left alone", X.strip("read [chapter 2]") == "read [chapter 2]")
tone = (0.5 * np.sin(2 * np.pi * 220 * np.arange(16000) / 16000)).astype(np.float32)
for name, effect in list(X.EFFECTS.items()):
    y = effect(tone)
    check(f"effect {name}: sound of the same length or a short tail", y.dtype == np.float32 and np.isfinite(y).all()
          and len(tone) <= len(y) <= len(tone) + 8000 and 0.02 < np.sqrt(np.mean(y * y)) < 1)
    check(f"effect {name}: copes with a tiny sound", np.isfinite(effect(np.zeros(100, np.float32))).all())
for name in X.MOMENTS:
    check(f"moment {name}", 0 < len(X.moment(name)) <= 24000 and np.abs(X.moment(name)).max() <= 0.6)
voice.said.clear()
board.sent.clear()
hub.say("[sigh] Hello [hiss] there.", "en", follow=False)
shown = " ".join(d.decode().split("\t")[2] for k, d in board.sent if k == "F" and d.startswith(b"speak"))
check("said with its marks, shown without", voice.said == ["[sigh] Hello [hiss] there."] and "[" not in shown and "Hello there." in shown)
who = characters.CAST
check("Grognon: a pitch of his own in French", who["grognon"]["pitch_fr"] != who["grognon"]["pitch"])
wanted = {name for c in who.values() for name, _ in c["voices"].values()}
for path in ("../scripts/raoul.py", "../deploy/install-server.sh"):
    listed = pathlib.Path(__file__).parent / path
    if listed.exists():  # not beside an installed hub
        check(f"every voice is installed by {listed.name}", all(n in listed.read_text(encoding="utf-8") for n in wanted))
check("six characters, six noises of their own", sorted(c["sign"] for c in characters.CAST.values()) == sorted(X.SIGNATURES))
for name in X.SIGNATURES:
    y = X.signature(name)
    low = np.abs(np.fft.rfft(y))[: int(250 * len(y) / 16000)]
    check(f"{name}: finite, and above what a tiny speaker loses", np.isfinite(y).all() and
          (low ** 2).sum() < 0.05 * (np.abs(np.fft.rfft(y)) ** 2).sum())
    check(f"{name}: a mark, never shown", X.strip(f"[{name}] hi") == "hi" and X.plan(f"[{name}] hi")[0][0] == name)
hub.wear("grognon")
voice.said.clear()
check("asked for its noise", hub.local_command("fais ton cri") and voice.said == ["[meow]"])
hub.wear("raoul")
loud = (1.6 * np.sin(2 * np.pi * 300 * np.arange(8000) / 16000)).astype(np.float32)
kept = X.limit(loud)
spectrum = np.abs(np.fft.rfft(kept[1600:6400] * np.hanning(4800)))
check("limiter: nothing past the ceiling", np.abs(kept).max() <= 0.851)
check("limiter: a tone stays a tone", (spectrum[86:95] ** 2).sum() > 0.999 * (spectrum ** 2).sum())
check("limiter: quiet sound untouched", np.array_equal(X.limit(loud * 0.25), (loud * 0.25).astype(np.float32)))
check("no whispered voice left", "whisper" not in X.STYLES and "breathy" not in X.EFFECTS and
      "whisper" not in " ".join(characters.manner(k) for k in characters.CAST))
check("an old whisper mark is dropped in silence", [k for k, _, _ in X.plan("[whisper] Hello.")] == ["say"])
for name in X.SOUNDS:
    y = X.mouth(name)
    check(f"{name}: a mouth sound, soft and finite", np.isfinite(y).all() and 0.2 < np.abs(y).max() <= 0.51 and X.plan(f"[{name}]") == [(name, "", "")])
for said, key in (("become Owly", "hulotte"), ("be Grumpy", "grognon"), ("change into Hoola", "fantine"), ("become Bob", "raoul"),
                  ("deviens Hulotte", "hulotte")):
    check(f"asked for by either name: {said}", characters.asked_for(said) == key)
for key, said in (("raoul", "Bob, what time is it"), ("hulotte", "Hey Owly, hello"), ("grognon", "Grumpy stop"), ("fantine", "Hoola are you there")):
    check(f"wakes on the English name: {said}", characters.wake_pattern(key).match(said) is not None)
check("English names in English only", [characters.name_of(k, "en") for k in characters.CAST] ==
      ["Bob", "Bip", "Owly", "Grumpy", "Sergeant Pik", "Hoola"] and characters.name_of("raoul", "fr") == "Raoul")
check("Claude is told both names", "Owly" in characters.manner("hulotte") and "Hulotte" in characters.manner("hulotte"))
for said, key in (("Become Ula.", "hulotte"), ("become holy", "hulotte"), ("Yeah, become holy.", "hulotte"),
                  ("Il devient Raoul.", "raoul"), ("can you become Grumpy please", "grognon"), ("deviens Hulote", "hulotte")):
    check(f"a switch as it was heard: {said}", characters.asked_for(said) == key)
for said in ("be quiet", "sois gentil", "deviens plus taquin", "become more serious"):
    check(f"not a switch: {said}", characters.asked_for(said) is None and not characters.unknown_name(said))
check("an unclear name is caught here, not by Claude", characters.unknown_name("become Zorglub") and characters.unknown_name("devient"))
status = board.status
board.status, hub.arriving = status + " char=0", None
voice.said.clear()
hub.set_character("bip")
check("a slow switch is announced, not pretended", voice.said == ["Changing, give me half a minute."] and hub.arriving == "bip")
hub.set_character("bip")
check("asked again meanwhile: nearly there", voice.said[-1] == "Nearly there, one moment.")
board.status, hub.arriving = status, None
hub.wear("raoul")
class Cable(H.UsbLink):
    def __init__(self):
        self.name = "cable"


waits, link = [], getattr(board, "link", None)
board.link, board.caught_up = Cable(), lambda: waits.append(1)
board.status, hub.sent_look, board.sent[:] = "raoul 3 up=5 char=0", (None, 0.0), []
hub.wear("bip")
hub.dress()
time.sleep(1.5)
check("over a cable, each block of a look waits for the board", waits and len(waits) == len([1 for k, _ in board.sent if k == "C"]))
board.link = link
del board.caught_up
hub.wear("raoul")
check("heard again", not hub.heard_again("run the tests") and hub.heard_again("Run the tests."))

# ---- the button is read while he speaks or takes a photo, asked for by voice
H.CORE2 = False
voice.lang, hub.override, hub.mute_until, hub.follow_until = "en", None, 0, 0
os.environ.pop("RAOUL_MIRROR", None)
time.sleep(2)
board.sent.clear()
voice.text = "take a picture"
press(0.8, amp=900)
time.sleep(0.5)
press(0.08)
time.sleep(2)
check("a photo asked for by voice can be refused with the button", hub.refused and not any(k == "S" for k, _ in board.sent))
time.sleep(1)
short_synth = voice.synth
voice.synth = lambda text, lang=None: b"\0\0" * 16000 * 6
board.sent.clear()
voice.text = "what time is it"
press(0.8, amp=900)
time.sleep(1)
speaking = hub.talking.is_set()
clicks(1)
check("a press stops an answer he gives himself", speaking and not hub.talking.is_set() and any(k == "Q" for k, _ in board.sent))
voice.synth = short_synth

# ---- what follows a reply is not taken without the name while it is still being written down
time.sleep(1)
got, gate = [], threading.Event()
hub.heard = lambda pcm, need_wake, draft=None, stops=None: (got.append(need_wake), gate.wait(10))
hub.mute_until, hub.follow_until = 0, time.time() + 8
feed(900, 40), feed(60, 60)
feed(900, 40), feed(60, 60)
gate.set()
time.sleep(0.3)
check("only the reply itself goes without the name", got == [False, True])
del hub.heard

# ---- a lost "button up"
time.sleep(1)
H.HOLD_MAX = 1
heard = []
hub.heard = lambda pcm, need_wake, draft=None, stops=None: heard.append((len(pcm), need_wake))
board.button.put(1)
feed(900, 40)
feed(60, 40)  # the second runs out here
check("a button held too long is dropped, not sent", not heard)
hub.mute_until = 0
feed(900, 40), feed(60, 60)
check("and he listens for his name again", len(heard) == 1 and heard[0][1] and heard[0][0] < 2 * 16000 * 3)
H.HOLD_MAX = 60
heard.clear()
board.button.put(1)
feed(900, 30)
board.connected.clear()
time.sleep(0.3)
board.connected.set()
hub.mute_until = 0
feed(900, 40), feed(60, 60)
check("a lost link forgets the held button", len(heard) == 1 and heard[0][1])
del hub.heard

# ---- told to be quiet: the rest of the answer stays unsaid; sound made ahead; firmware over a cable
import json, urllib.request
from http.server import ThreadingHTTPServer

server = ThreadingHTTPServer(("127.0.0.1", 0), H.make_handler(hub, "t"))
threading.Thread(target=server.serve_forever, daemon=True).start()


def call(url, **body):
    req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{url}",
                                 json.dumps({"session": "t", "name": "home", **body}).encode(), {"X-Raoul-Token": "t"})
    return json.load(urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=20))


time.sleep(1)
voice.said.clear()
board.sent.clear()
first = call("/say", text="One.")
check("/say counts the stops", first == {"ok": True, "stops": hub.stops, "stopped": False})
hub.gesture(1, False)
check("a sentence from before the stop is not said",
      call("/say", text="Two.", since=first["stops"])["stopped"] and voice.said == ["One."])


def stopped_meanwhile(text, lang=None):
    hub.local_command("stop")
    return b"\0\0" * 1600


voice.synth, board.sent[:] = stopped_meanwhile, []
check("a stop while the sound is being made holds", call("/say", text="Three.")["stopped"]
      and not any(k == "P" for k, _ in board.sent))
voice.synth = short_synth
voice.said.clear()
board.sent.clear()
with hub.io_lock:  # waiting behind a long answer, which a click then stops
    waiting = threading.Thread(target=hub.say, args=("Time is up.", "en"), kwargs={"follow": False})
    waiting.start()
    time.sleep(0.3)
    hub.gesture(1, False)
waiting.join(10)
check("a stop never silences what is not part of an answer (timer, message)", any(k == "P" for k, _ in board.sent))


def cut_short(text, lang=None):
    hub.gesture(1, False)  # a click while he reads the question out
    return b"\0\0" * 1600


before = hub.stops
voice.synth = cut_short
threading.Timer(0.5, lambda: hub.gesture(2, False)).start()
check("cutting the reading of a question short does not drop the answer",
      hub.choose("Tea?", ["yes", "no"], "en") == "yes" and hub.stops == before)
voice.synth = short_synth

firmware = H.SETTINGS.parent / "firmware.bin"
firmware.write_bytes(bytes(10000))
waits = []
board.link, board.caught_up, board.sent[:] = Cable(), lambda: waits.append(1), []
call("/update", path=str(firmware))
check("over a cable, firmware blocks wait for the board",
      len([1 for k, _ in board.sent if k == "U"]) == 3 and len(waits) == 2)
board.link = link
del board.caught_up
server.shutdown()

# ---- alerts
import extras

alerts = extras.Alerts(lambda: 1 / 0, H.SETTINGS.parent / "alerts.json")
check("no rules: the house is not read", alerts.check() == [])

# ---- the brain
import brain

brain.HERE = H.SETTINGS.parent
brain.MEMORY, brain.PERSONA, brain.CORE2 = brain.HERE / "memory.md", brain.HERE / "persona.md", False
brain.MEMORY.write_text("- likes tea\n", encoding="utf-8")
popen, ran = brain.subprocess.Popen, []
brain.subprocess.Popen = lambda argv, **k: ran.append(argv)
brain.start()
brain.subprocess.Popen = popen
system = pathlib.Path(ran[0][ran[0].index("--system-prompt-file") + 1])
check("what he remembers is in a file, not on the command line",
      "likes tea" in system.read_text(encoding="utf-8") and not any("likes tea" in a for a in ran[0]))
check("and only its owner reads it", os.name == "nt" or system.stat().st_mode & 0o077 == 0)


def brain_on(board):
    """The brain's command line and prompt on a hub with this RAOUL_BOARD (None: the first board, no touch screen)."""
    kept = {k: os.environ.pop(k, None) for k in ("RAOUL_BOARD", "RAOUL_SESSIONS")}
    if board:
        os.environ["RAOUL_BOARD"] = board
    brain.subprocess.Popen, ran[:] = (lambda argv, **k: ran.append(argv)), []
    try:
        brain.start()
    finally:
        brain.subprocess.Popen = popen
        os.environ.pop("RAOUL_BOARD", None)
        os.environ.update({k: v for k, v in kept.items() if v is not None})
    flag = lambda f: ran[0][ran[0].index(f) + 1]
    return (flag("--tools"), flag("--allowedTools").split(","), flag("--disallowedTools").split(","),
            pathlib.Path(flag("--system-prompt-file")).read_text(encoding="utf-8"))


tools2, allowed2, denied2, prompt2 = brain_on("core2")
tools1, allowed1, denied1, prompt1 = brain_on(None)
check("the touch board's brain may put a page on the whiteboard; still no shell and no file tools",
      tools2 == "WebSearch,WebFetch" and allowed2 == ["WebSearch", "WebFetch", "mcp__raoul__show", "mcp__raoul__ask",
                                                      "mcp__raoul__board"]
      and "mcp__raoul__board" not in denied2 and {"mcp__raoul__say", "mcp__raoul__listen"} <= set(denied2)
      and "board tool" in prompt2 and "summary" in prompt2)
check("the board without a touch screen gets no whiteboard: not allowed, denied, not in its prompt",
      tools1 == "WebSearch,WebFetch" and allowed1 == ["WebSearch", "WebFetch", "mcp__raoul__see", "mcp__raoul__show",
                                                      "mcp__raoul__ask"]
      and "mcp__raoul__board" in denied1 and "board tool" not in prompt1)

posted, replies = [], [{"stops": 5, "stopped": False}, {"stops": 6, "stopped": True}]


def brain_hub(path, timeout=120, **body):
    posted.append((path, body))
    if path == "/say":
        time.sleep(0.3)
        return replies.pop(0)
    return {}


class Claude:
    def __init__(self):
        line = lambda **e: json.dumps({"type": "stream_event", "event": e}) + "\n"
        self.stdout = [line(type="content_block_delta", delta={"type": "text_delta", "text": "A. B. C. D."}),
                       line(type="content_block_stop"), json.dumps({"type": "result"}) + "\n"]
        self.stdin = self
        self.dead = False

    def write(self, text):
        pass

    def flush(self):
        pass

    def poll(self):
        return 1 if self.dead else None

    def kill(self):
        self.dead = True

    def wait(self):
        pass


brain.hub = brain_hub
brain.answer(Claude(), "hello")
said = [b for p, b in posted if p == "/say"]
check("the brain stops when told, and says which count it started from",
      [b["text"] for b in said] == ["A.", "B."] and said[1]["since"] == 5)

started = []
brain.start = lambda: started.append(Claude()) or started[-1]
brain.listen = lambda inbox: None
brain.TICK, brain.FORGET_AFTER = 0.05, 0.5
boxes = []


class Inbox(queue.Queue):
    def __init__(self):
        super().__init__()
        boxes.append(self)


brain.queue = type("q", (), {"Queue": Inbox, "Empty": queue.Empty})
threading.Thread(target=brain.main, daemon=True).start()
time.sleep(1)
check("a Claude is started before any question, and kept", len(started) == 1 and not started[0].dead)
brain.MEMORY.write_text("- likes coffee\n", encoding="utf-8")
time.sleep(0.3)
check("what he knows changed: the waiting one is replaced", len(started) == 2 and started[0].dead)
brain.queue = queue
replies[:] = [{"stops": 0}] * 4
boxes[0].put(("hello", ""))
time.sleep(2.5)
check("after a silence, a fresh one is started ahead", len(started) == 3 and started[1].dead and not started[2].dead)
started[2].dead = True
time.sleep(0.3)
check("one that dies unused is not started over and over", len(started) == 3)
replies[:] = [{"stops": 0}] * 4
posted.clear()
boxes[0].put(("again", ""))
time.sleep(2.5)
check("and the next question starts one", len(started) >= 4 and any(p == "/say" for p, _ in posted))

# a click takes back what was being listened to
kept = Hub(FakeBoard(), voice)
took = []
kept.route = lambda text: took.append(text) or "home"
voice.text = "what time is it"
before = kept.stops
kept.hush()
kept.heard(b"\1\0" * 16000, False, None, before)
check("words clicked away are not sent", not took)
quiet_room = np.zeros(8000, np.int16).tobytes()
talking = (np.random.default_rng(1).integers(-3000, 3000, 8000)).astype(np.int16).tobytes()
check("a slow click in a quiet room is not speech", not H.spoken(quiet_room, 80) and H.spoken(talking, 80))
# his brain can tell what the sessions were about, when that is turned on
kept = Hub(FakeBoard(), voice)
said = {"session_id": "s1", "cwd": "/x/radar", "hook_event_name": "UserPromptSubmit", "prompt": "fix the sweep"}
os.environ.pop("RAOUL_SESSIONS", None)
kept.event(said)
check("sessions are not kept unless asked for", "Nothing" in kept.recent_sessions())
os.environ["RAOUL_SESSIONS"] = "1"
kept.event(said)
kept.event({**said, "hook_event_name": "Stop", "last_assistant_message": "Sweep fixed. Jar note: hi"})
report = kept.recent_sessions()
check("sessions are reported", "radar" in report and "fix the sweep" in report and "Sweep fixed." in report
      and "Jar note" not in report)
os.environ.pop("RAOUL_SESSIONS")
# a press takes the floor: nothing draws or speaks over it
mine = FakeBoard()
quiet = Hub(mine, voice)
quiet.holding, quiet.last_face, quiet.muted, quiet.ask, quiet.choice = True, None, False, None, None
quiet.render()
check("nothing is drawn over a held button", not mine.sent)
talker = threading.Thread(target=quiet.say, args=("Ding.", "en"), daemon=True)
talker.start()
time.sleep(0.6)
check("nothing is said over a held button", not any(k == "P" for k, _ in mine.sent))
quiet.holding = False
talker.join(10)
check("it is said once the button is let go", any(k == "P" for k, _ in mine.sent))
# the screens of a touch board: sessions with their agents, and what is tapped there
tb = Hub(FakeBoard(), voice)
ev = lambda name, **more: tb.event({"session_id": "s1", "cwd": "/x/radar", "hook_event_name": name, **more})
ev("UserPromptSubmit")
ev("PreToolUse", tool_name="Agent", tool_input={"subagent_type": "Explore", "description": "survey screens"})
ev("SubagentStart", agent_id="a1", agent_type="Explore")
table = tb.overview().split("\n")
check("an agent is listed under its session", len(table) == 3 and table[1].split("\t")[2] == "radar"
      and table[2].split("\t")[:4] == ["1", "agents", "Explore", "survey screens"] and tb.listed == ["s1", "s1"])
ev("SubagentStop", agent_id="a1", agent_type="Explore")
check("a finished agent is gone", len(tb.overview().split("\n")) == 2)
# the touch board's face: a colour number per session, kept for its life, carried by its agents, given again once free
ev2 = lambda sid, name, **more: tb.event({"session_id": sid, "cwd": "/x/" + sid, "hook_event_name": name, **more})
ev2("s2", "UserPromptSubmit")
ev2("s2", "SubagentStart", agent_id="a2", agent_type="Plan")
rows_of = lambda depth: [r.split("\t") for r in tb.overview().split("\n")[1:] if r.startswith(depth + "\t")]
colours = lambda: {r[2]: r[5] for r in rows_of("0")}
check("each session has its own colour number, and its agents carry it",
      colours() == {"radar": "0", "s2": "1"} and [r[5] for r in rows_of("1")] == ["1"])
import re
check("the colour comes after the time: an older board still reads the time",
      all(re.fullmatch(r"\d+\t\d+", r.split("\t", 4)[4]) for r in tb.overview().split("\n")[1:]))
ev2("s2", "PreToolUse", tool_name="Read", tool_input={"file_path": "a.py"})
ev("SessionEnd")
ev2("s3", "UserPromptSubmit")
check("a colour stays with its session, and a freed one is given again", colours() == {"s2": "1", "s3": "0"})
# a session that finishes: a touch board gets the rows (its envelope) before the face that says done
H.CORE2 = True
ob = FakeBoard()
oh = Hub(ob, voice)
oh.save_settings = lambda: None
oh.ask, oh.choice, oh.muted, oh.override, oh.follow_until = None, None, False, None, 0
oh.event({"session_id": "f1", "cwd": "/x/radar", "hook_event_name": "UserPromptSubmit"})
del ob.sent[:]
oh.event({"session_id": "f1", "cwd": "/x/radar", "hook_event_name": "Stop"})
order = [k for k, _ in ob.sent if k in ("O", "F")]
check("touch board: a finished session reaches the rows before the face says done",
      order[:2] == ["O", "F"] and "\tdone\t" in dict(ob.sent)["O"].decode() and ob.faces()[-1].startswith("done:"))
# the demo: made-up rows replace the sessions on a touch board for a while; the real ones stay in the hub
dh = Hub(FakeBoard(), voice)
dh.event({"session_id": "r1", "cwd": "/x/radar", "hook_event_name": "UserPromptSubmit"})
real_rows = dh.overview().split("\n")[1:]
dh.start_demo(at=time.time())


def demo_at(t):
    dh.demo = time.time() - t  # as if started t seconds ago
    return [r.split("\t") for r in dh.overview().split("\n")[1:]]


def sessions_at(t):
    return {r[2]: (r[1], r[5]) for r in demo_at(t) if r[0] == "0"}


first = demo_at(5)
check("demo: three sessions working, their agents right after them, no real row",
      [(r[0], r[1], r[2]) for r in first] == [("0", "think", "demo-1"), ("1", "agents", "helper-1"), ("1", "agents", "helper-2"),
                                               ("0", "run", "demo-2"), ("0", "type", "demo-3"), ("1", "agents", "helper-1"),
                                               ("1", "agents", "helper-2"), ("1", "agents", "helper-3")]
      and [r[5] for r in first] == ["0"] * 3 + ["1"] + ["2"] * 4 and dh.listed == [])
check("demo: the first one done, its agents gone", sessions_at(12)["demo-1"] == ("done", "0")
      and [r for r in demo_at(12) if r[5] == "0" and r[0] == "1"] == [])
check("demo: a done one goes after 4 s", "demo-1" not in sessions_at(15) and len(sessions_at(15)) == 2)
check("demo: two done in the same second", sessions_at(21) == {"demo-2": ("done", "1"), "demo-3": ("done", "2")})
check("demo: then none", demo_at(25) == [])
many = demo_at(50)
check("demo: seven working, colours 0..6, each with 1 or 2 agents, within the 16 rows",
      sorted(int(r[5]) for r in many if r[0] == "0") == list(range(7)) and len(many) == 16
      and all(r[1] not in ("done", "idle") for r in many if r[0] == "0")
      and all(1 <= sum(1 for a in many if a[0] == "1" and a[5] == r[5]) <= 2 for r in many if r[0] == "0"))
hues = {name: hue for name, (_, hue) in sessions_at(50).items()}
check("demo: three done at once", sorted(n for n, (s, _) in sessions_at(56).items() if s == "done") == ["demo-4", "demo-5", "demo-6"])
later = sessions_at(65)
check("demo: then one by one, each keeping its colour",
      later == {"demo-7": ("done", hues["demo-7"]), "demo-8": ("done", hues["demo-8"]),
                "demo-9": ("web", hues["demo-9"]), "demo-10": ("type", hues["demo-10"])})
check("demo: the last one done", sessions_at(69)["demo-10"] == ("done", hues["demo-10"]))
check("demo: the hub's own sessions are untouched", list(dh.work) == ["r1"])
check("demo: it ends by itself and the real rows come back",
      ["\t".join(r) for r in demo_at(76)] == real_rows)
check("demo: ended", dh.demo is None)
dh.start_demo()
demo_at(50)
dh.start_demo()
check("demo: started again while running, it begins anew", len(sessions_at(1)) == 3)
dh.start_demo("stop")
check("demo: stop brings the real rows back at once", dh.demo is None and dh.overview().split("\n")[1:] == real_rows)
dh.start_demo(at=time.time() - 74.6)
time.sleep(1)
check("demo: its timer ends it without a screen asking", dh.demo is None)
server = ThreadingHTTPServer(("127.0.0.1", 0), H.make_handler(dh, "t"))  # the one above is shut down by now
threading.Thread(target=server.serve_forever, daemon=True).start()
H.CORE2 = False
try:
    call("/demo")
    refused = False
except urllib.error.HTTPError as e:
    refused = e.code == 400
check("demo: a board without the sessions screen gets none", refused and dh.demo is None)
H.CORE2 = True
started = call("/demo") == {"demo": "swarm"} and dh.demo is not None
check("/demo starts and stops it", started and call("/demo", scenario="stop") == {"demo": "stop"} and dh.demo is None)
# the whiteboard: POST /board sends a card ('W') to a touch board, then its pictures in pieces ('w')
import whiteboard as WB
dh.board.sent.clear()
r = call("/board", sample="transit")
check("/board: a sample is one 'W' frame, the card's own bytes",
      [k for k, _ in dh.board.sent] == ["W"] and dh.board.sent[0][1] == WB.sample_transit().encode()
      and r == {"id": 102, "bytes": len(dh.board.sent[0][1]), "notes": []})
dh.board.sent.clear()
n_pieces = -(-300 * 160 * 2 // (4096 - 11))
began = time.time()
r = call("/board", sample="picture")
answered = time.time() - began
while len(dh.board.sent) < n_pieces + 1 and time.time() - began < 10:
    time.sleep(0.01)
sent, took = list(dh.board.sent), time.time() - began
pieces = [(struct.unpack_from("<HBII", d), d[11:]) for k, d in sent[1:] if k == "w"]
offsets = [head[3] for head, _ in pieces]
check("/board: a picture follows its card, in pieces of 4 KB at most, in order, about 30 ms apart",
      sent[0][0] == "W" and WB.Card.decode(sent[0][1]).blocks[2]["type"] == "image" and len(pieces) == len(sent) - 1
      and len(pieces) == n_pieces and all(len(d) <= 4096 for _, d in sent[1:])
      and all(head[:3] == (r["id"], 0, 300 * 160 * 2) for head, _ in pieces)
      and offsets == [sum(len(p) for _, p in pieces[:i]) for i in range(len(pieces))]
      and sum(len(p) for _, p in pieces) == 300 * 160 * 2 and took >= 0.025 * len(pieces))
check("/board: the answer does not wait for the pictures", answered < 0.015 * n_pieces)
# the same id again while the pictures still go: the old ones stop, the new card's come whole and in order
old, new = H.picture_card(), H.picture_card()
new.pixels[0] = bytes(reversed(new.pixels[0]))
dh.board.sent.clear()
dh.show_card(old)
dh.show_card(new)
began = time.time()
while len(dh.board.sent) < n_pieces + 2 and time.time() - began < 10:
    time.sleep(0.01)
time.sleep(0.2)
kinds = [k for k, _ in dh.board.sent]
second = kinds.index("W", 1) if kinds.count("W") == 2 else None
check("/board: a card replaced while its pictures go: only the new card's pieces follow it",
      second is not None and [d for k, d in dh.board.sent[second + 1:]] == list(new.image_chunks())
      and len(kinds) - second - 1 == n_pieces)
dh.board.sent.clear()
r = call("/board", card={"title": "Shopping", "id": 7, "blocks": [{"type": "list", "items": ["eggs", "milk"]},
                                                                  {"type": "image", "w": 9}]})
card = WB.Card.decode(dh.board.sent[0][1]) if dh.board.sent else None
check("/board: a card from JSON, and what was changed in it said back",
      card is not None and card.header == "Shopping" and card.id == 7 == r["id"] and len(card.blocks) == 1
      and [k for k, _ in dh.board.sent] == ["W"] and any("image" in n for n in r["notes"]))
# pictures the brain asks for: fetched by the hub (a fake network here) before the card goes, then sent as pieces
import functools
import webimage
import test_webimage as TW
net = TW.Net({"pics.example.org": [TW.PUBLIC], "inside.example.org": ["192.168.1.2"]},
             {("pics.example.org", "/cat.png"): TW.image_page(TW.png((600, 400), (90, 200, 90))),
              ("pics.example.org", "/page.html"): TW.image_page(b"<html></html>", "text/html"),
              ("pics.example.org", "/slow.png"): lambda: time.sleep(3)})
kept_fetch, kept_photos = dh.fetch_images, dh.photo_dir
dh.fetch_images = functools.partial(webimage.fetch_all, resolver=net.resolve, transport=net.transport,
                                    log=lambda *a, **k: None)
dh.photo_dir = pathlib.Path(tempfile.mkdtemp())
try:
    dh.board.sent.clear()
    r = call("/board", card={"title": "Cats", "id": 40, "blocks": [
        {"type": "title", "text": "Cats"}, {"type": "image", "url": "https://pics.example.org/cat.png", "caption": "A cat"},
        {"type": "image", "url": "https://inside.example.org/router.png"},
        {"type": "chart", "kind": "bar", "labels": ["a", "b"], "values": [1, 2], "title": "Two"}]})
    began = time.time()
    while len(dh.board.sent) < 1 + 19 + 18 and time.time() - began < 10:  # the card, then 240x160 and 300x120
        time.sleep(0.01)
    sent = list(dh.board.sent)
    card = WB.Card.decode(sent[0][1]) if sent else None
    kinds = card and [(b["type"], b.get("w"), b.get("h"), b.get("caption")) for b in card.blocks]
    check("/board: a web picture is fetched and fitted before its card, a chart drawn; refused ones are noted",
          kinds == [("title", None, None, None), ("image", 240, 160, "A cat"), ("image", 300, 120, "Two")]
          and "block 3 (image): image not shown: not a public https address" in r["notes"]
          and r["notes"] == ["block 3 (image): image not shown: not a public https address"]
          and [k for k, _ in sent[1:]] == ["w"] * (len(sent) - 1) and {d[2] for k, d in sent[1:]} == {0, 1}
          and net.lookups == ["pics.example.org", "inside.example.org"])
    time.sleep(0.3)
    dh.board.sent.clear()
    r = call("/board", card={"title": "Desk", "blocks": [{"type": "text", "text": "words"}, {"type": "photo"}]})
    check("/board: a photo block with no photo taken yet says so", r["notes"] == ["block 2 (photo): image not shown: no photo yet"]
          and [k for k, _ in dh.board.sent] == ["W"])
    from PIL import Image
    Image.new("RGB", (800, 600), (200, 30, 30)).save(dh.photo_dir / "20260101-120000.jpg")
    Image.new("RGB", (800, 600), (30, 30, 200)).save(dh.photo_dir / "20260102-120000.jpg")
    (dh.photo_dir / "zzz-not-a-shot.jpg").write_bytes(b"junk")
    dh.board.sent.clear()
    r = call("/board", card={"title": "Desk", "blocks": [{"type": "photo", "caption": "Just now"},
                                                         {"type": "image", "url": "https://pics.example.org/page.html"}]})
    card = WB.Card.decode(dh.board.sent[0][1]) if dh.board.sent else None
    check("/board: a photo block shows the latest shot; a link to a page is not an image",
          card is not None and card.blocks == [{"type": "image", "slot": 0, "w": 213, "h": 160, "caption": "Just now"}]
          and r["notes"] == ["block 2 (image): image not shown: not an image"])
    time.sleep(1)  # its pieces go out
    first = next((d for k, d in dh.board.sent if k == "w"), b"")
    check("/board: ... and it is the latest one (blue, not the older red)", len(first) > 12 and (first[11] >> 3) < (first[12] & 31))
    dh.fetch_images = functools.partial(webimage.fetch_all, timeout=0.5, resolver=net.resolve,
                                        transport=net.transport, log=lambda *a, **k: None)
    dh.board.sent.clear()
    began = time.time()
    r = call("/board", card={"title": "Slow", "blocks": [{"type": "text", "text": "words"},
                                                         {"type": "image", "url": "https://pics.example.org/slow.png"}]})
    took = time.time() - began
    check("/board: a picture that does not come in time is dropped, the card goes anyway, soon after the deadline",
          took < 2 and [k for k, _ in dh.board.sent] == ["W"] and r["notes"] == ["block 2 (image): image not shown: timed out"])
finally:
    dh.fetch_images, dh.photo_dir = kept_fetch, kept_photos


def board_refused(token="t", **body):
    req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/board", json.dumps(body).encode(),
                                 {"X-Raoul-Token": token})
    try:
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=20)
    except urllib.error.HTTPError as e:
        return e.code
    return 200


dh.board.sent.clear()
codes = [board_refused(sample="nope"), board_refused(), board_refused(card="a card"), board_refused(card=[1])]
H.CORE2 = False
codes.append(board_refused(sample="recipe"))
H.CORE2 = True
check("/board: 400 for an unknown sample, no card, a card not an object, a board without a screen; nothing sent",
      codes == [400] * 5 and not dh.board.sent)
check("/board: the token is needed", board_refused(token="wrong", sample="recipe") == 403 and not dh.board.sent)


# screenshots: POST /nav sends a screen's name ('g') or a Clock act ('k') to a -DRAOUL_SHOTS firmware, only when the
# hub was started with RAOUL_SHOTS=1
def nav(token="t", **body):
    req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/nav", json.dumps(body).encode(),
                                 {"X-Raoul-Token": token})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=20) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as e:
        return e.code, None


kept_shots = H.SHOTS
check("/nav: off unless the hub is started with RAOUL_SHOTS=1", os.environ.get("RAOUL_SHOTS") == "1" or not H.SHOTS)
dh.board.sent.clear()
H.SHOTS = False
off = [nav(page="home1")[0], nav(clock="timer:10")[0]]
H.SHOTS, H.CORE2 = True, False
no_screen = nav(page="home1")[0]
H.CORE2 = True
check("/nav: 400 without RAOUL_SHOTS=1, and for a board without a screen; nothing sent",
      off == [400, 400] and no_screen == 400 and not dh.board.sent)
check("/nav: the token is needed", nav(token="wrong", page="home1")[0] == 403 and not dh.board.sent)
codes = [nav(page="nope")[0], nav(page=7)[0], nav()[0], nav(clock="ask:hello")[0], nav(clock="timer:500")[0],
         nav(clock="open:clock")[0]]
check("/nav: 400 for an unknown page, nothing asked, a Clock act that is not a timer, an alarm or a pomodoro; "
      "nothing sent", codes == [400] * 6 and not dh.board.sent)
answers = [nav(page="home1"), nav(page="alarm-edit"), nav(page="close"), nav(clock="alarm:7:30", label="Wake up"),
           nav(clock="timer:10"), nav(clock="pomodoro", label="ignored"), nav(clock="alarm:14:00", label="Meeting with the team")]
check("/nav: a screen's name as a 'g' frame; a Clock act as a chip's 'k' frame, its label fitted, no card to tick",
      [c for c, _ in answers] == [200] * 7 and answers[0][1] == {"page": "home1"}
      and answers[3][1] == {"clock": "alarm:07:30", "label": "Wake up"}
      and dh.board.sent == [("g", b"home1"), ("g", b"alarm-edit"), ("g", b"close"), ("k", b"alarm\t07:30\tWake up\t\t"),
                            ("k", b"timer\t10\t\t\t"), ("k", b"pomodoro\t\t\t\t"), ("k", b"alarm\t14:00\tMeeting\t\t")])
pages_h = (H.HERE.parent / "firmware_core2" / "src" / "pages.h").read_text(encoding="utf-8")
shots_h = pages_h.split("static void shotsGo(", 1)[-1].split("#endif", 1)[0]
check("/nav: the screens the hub sends are exactly those the firmware knows, and hubctl.py lists them",
      sorted(re.findall(r'!strcmp\(name, "([a-z0-9-]+)"\)', shots_h)) == sorted(H.SHOT_PAGES)
      and all(p in (H.HERE / "hubctl.py").read_text(encoding="utf-8") for p in H.SHOT_PAGES))
H.SHOTS = kept_shots
dh.board.sent.clear()
# a card while the mic is in a conversation: the conversation, the face and the mic are left alone
dh.talking.set()
dh.follow_until, dh.override = time.time() + 20, None
kept_follow = dh.follow_until
dh.board.sent.clear()
call("/board", card={"title": "Mid-talk", "blocks": [{"type": "text", "text": "hello"}]})
check("/board: a card during a conversation sends only the card, and the conversation goes on",
      [k for k, _ in dh.board.sent] == ["W"] and dh.talking.is_set() and dh.follow_until == kept_follow
      and dh.override is None)
dh.talking.clear()
dh.follow_until = 0
# a price history on the board: fetched by the hub (a fake CoinGecko and Stooq here), drawn, its figures said back
import market as MK
import test_market as TM
qnet = TM.Net(TM.services())
dh.fetch_quotes = functools.partial(MK.fetch_all, resolver=qnet.resolve, transport=qnet.transport,
                                    log=lambda *a, **k: None)  # kept: no test may reach the real services
TM.fresh()
dh.board.sent.clear()
r = call("/board", card={"title": "Bitcoin", "blocks": [
    {"type": "title", "text": "Bitcoin"}, {"type": "chart", "quote": {"kind": "crypto", "symbol": "BTC", "range": "3m"}},
    {"type": "chart", "quote": {"kind": "crypto", "symbol": "NOPE"}}]})
card = WB.Card.decode(dh.board.sent[0][1]) if dh.board.sent else None
check("/board: a quote chart is fetched and drawn before the card goes, its figures in the answer; one with no data "
      "is left out and the note says why",
      card is not None and [(b["type"], b.get("w"), b.get("h"), b.get("caption")) for b in card.blocks]
      == [("title", None, None, None), ("image", 300, 120, "Bitcoin, 3m")]
      and len(r.get("facts", [])) == 1 and r["facts"][0].startswith("chart BTC 3m: ")
      and r["facts"][0].endswith("currency USD")
      and r["notes"] == ["block 3 (chart): chart not shown: no price data for that symbol"]
      and {c[1] for c in qnet.calls} <= {"api.coingecko.com"})
time.sleep(0.5)  # its pieces go out


def get(path, token="t"):
    req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}{path}", headers={"X-Raoul-Token": token})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=20) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as e:
        return e.code, None


# how often his own brain's answers use the board: one turn per thing said to it, counted, never its words
import boardstats
dh.board_stats = boardstats.BoardStats(pathlib.Path(tempfile.mkdtemp()) / "board-stats.json")  # from nothing
dh.register("t", "home", 20)
dh.route("how is bitcoin doing lately")
call("/say", text="Bitcoin rose eleven percent in three months.")
call("/board", card={"title": "Bitcoin", "blocks": [{"type": "text", "text": "up"}, {"type": "photo"}]})
call("/answered")
dh.route("thanks a lot")
call("/say", text="You are welcome, anytime you need a figure just ask me and I will look it up for you.")
call("/answered")
code, stats = get("/stats/board")
while not dh.sessions["t"]["inbox"].empty():
    dh.sessions["t"]["inbox"].get_nowait()
check("GET /stats/board: a turn with a board call (one picture) and one without, by length of the spoken reply",
      code == 200 and stats["turns"] == 2 and stats["with_board"] == 1 and stats["pictures"] == 1
      and stats["by_length"]["0-8"]["with_board"] == 1 and stats["by_length"]["21+"] == {"turns": 0, "with_board": 0, "rate": None}
      and stats["by_length"]["9-20"]["turns"] == 1 and stats["last"]["rate"] == 0.5)
saved = dh.board_stats.path.read_text(encoding="utf-8") if dh.board_stats.path.exists() else ""
check("GET /stats/board needs the token; the counts file never holds what was said",
      get("/stats/board", "wrong")[0] == 403 and get("/stats/other")[0] == 404 and saved
      and not any(w in saved for w in ("bitcoin", "Bitcoin", "thanks", "welcome", "percent")))
# the brain's board tool (mcp_server.py): its schema is whiteboard.Card.from_json's, its call goes to POST /board
os.environ.setdefault("RAOUL_CHANNEL", "0")  # importing it must not look for a channel
import mcp_server as M
tool = next((t for t in M.TOOLS if t["name"] == "board"), None)
schema = tool and tool["inputSchema"]
item = schema and schema["properties"]["blocks"]["items"]
check("the board tool is listed: title and blocks required, at most 40 blocks, an id to replace a card",
      tool is not None and schema["required"] == ["title", "blocks"] and set(schema["properties"]) == {"title", "id", "blocks"}
      and schema["properties"]["blocks"]["maxItems"] == WB.MAX_BLOCKS and item["required"] == ["type"]
      and item["properties"]["tone"]["enum"] == list(WB.TONES))
check("its block fields are exactly those Card.from_json reads; pictures by link, chart or photo, never pixels",
      tool is not None and set(item["properties"]["type"]["enum"]) == set(WB.Card.FIELDS)
      and set(item["properties"]) == {"type"} | {f for fs in WB.Card.FIELDS.values() for f in fs}
      and {"image", "chart", "photo"} <= set(item["properties"]["type"]["enum"])
      and not {"w", "h", "slot", "data", "path", "pixels", "file"} & set(item["properties"]))
desc = tool["description"] if tool else ""
example = json.loads(desc.split("Example: ", 1)[1]) if "Example: " in desc else None
shown = WB.Card.from_json(example) if example else None
check("the example in its description is a whole card, nothing trimmed",
      shown is not None and shown.encode() and shown.notes == [] and len(shown.blocks) == len(example["blocks"])
      and shown.blocks[0]["type"] == "title" and any(b["type"] == "table" and b["hi"] == 0 for b in shown.blocks)
      and all(w in desc for w in ("320 px", "say", "one-fact", "40 blocks", "12 rows", "20 items", "emoji", "id",
                                  "https", "upload.wikimedia.org", "at most 3", "chart", "why a picture")))
kept_port, kept_state = os.environ.get("RAOUL_PORT"), M.STATE
token_dir = pathlib.Path(tempfile.mkdtemp())
(token_dir / "token").write_text("t")
os.environ["RAOUL_PORT"], M.STATE = str(server.server_port), token_dir
try:
    dh.board.sent.clear()
    said = M.call("board", example)[0]["text"]
    first = WB.Card.decode(dh.board.sent[0][1]) if dh.board.sent else None
    dh.board.sent.clear()
    again = M.call("board", example)[0]["text"]
    second_card = WB.Card.decode(dh.board.sent[0][1]) if dh.board.sent else None
    check("board tool: the card goes to POST /board, 'shown'; the same id again replaces it",
          said == again == "shown" and first is not None and first.header == example["title"]
          and second_card is not None and second_card.id == first.id)
    dh.board.sent.clear()
    said = M.call("board", {"title": "Long", "blocks": [{"type": "title", "text": "Long", "icon": "../../secret"},
                                                         {"type": "list", "items": [str(i) for i in range(25)]},
                                                         {"type": "image", "url": "http://example.com/x.png"}]})[0]["text"]
    sent_card = WB.Card.decode(dh.board.sent[0][1]) if dh.board.sent else None
    check("board tool: what the hub trimmed is said back, why a picture is not shown first; an icon that is a path "
          "and an http image are left out",
          said.startswith("shown (trimmed: block 3 (image): image not shown: not a public https address; ") and "more than 20" in said and "icon" in said and "image" in said
          and sent_card is not None and sent_card.blocks[0]["icon"] == "" and len(sent_card.blocks[1]["items"]) == 20
          and len(sent_card.blocks) == 2)
    time.sleep(0.5)
    said = M.call("board", {"title": "BTC", "blocks": [
        {"type": "chart", "quote": {"kind": "crypto", "symbol": "BTC", "range": "3m"}}]})[0]["text"]
    check("board tool: a quote chart's figures are said back to the brain, to speak",
          said.startswith("shown; chart BTC 3m: ") and " -> " in said and said.endswith("currency USD"))
    H.CORE2 = False
    dh.board.sent.clear()
    said = M.call("board", example)[0]["text"]
    check("board tool: a Raoul without a whiteboard says so, nothing sent", said == M.NO_BOARD and not dh.board.sent)
finally:
    H.CORE2 = True
    M.STATE = kept_state
    os.environ.pop("RAOUL_PORT", None)
    if kept_port is not None:
        os.environ["RAOUL_PORT"] = kept_port
server.shutdown()
H.CORE2 = False
kept_volume, kept_bright = tb.volume, tb.brightness
tb.save_settings = lambda: None  # not the user's own settings file
tb.screen_command("volume 60")
tb.screen_command("bright 3")
check("the sliders set volume and brightness", tb.volume == 0.6 and tb.brightness == 10)
tb.screen_command("volume loud")
check("nonsense from the screen is ignored", tb.volume == 0.6)
# the mic button on the screen: as if the wake word were said alone
mic = FakeBoard()
tk = Hub(mic, voice)
tk.save_settings = lambda: None
tk.muted, tk.ask, tk.choice = True, None, None
heard_before = len(voice.said)
tk.screen_command("talk")
time.sleep(0.8)
check("muted, the mic button says nothing and opens nothing", len(voice.said) == heard_before
      and tk.follow_until == 0 and mic.faces()[-1] == "muted:Mic off")
tk.muted = False
tk.note_until = time.time() + 25
stops_before = tk.stops
tk.screen_command("talk")
time.sleep(0.2)
check("the mic button cuts him short and drops a pending note", tk.stops == stops_before + 1 and tk.note_until == 0)
time.sleep(1.2)
check("then answers like the wake word and listens without it", voice.said[-1] == "Yes?"
      and time.time() < tk.follow_until and any(f.startswith("speak:") for f in mic.faces())
      and mic.faces()[-1].startswith("turn:"))
# the mic toggle of the quick settings, and what the screen is told of it
told = lambda: [d for k, d in mic.sent if k == "m"]
tk.show_mic()
tk.screen_command("mute")
tk.screen_command("mute")
tk.show_mic()
check("the mic toggle mutes, and the screen is told once", tk.muted and told() == [b"\x00", b"\x01"]
      and mic.faces()[-1] == "muted:Mic off")
tk.screen_command("unmute")
tk.show_mic()
tk.show_mic()
check("the mic toggle unmutes, and the screen is told once", not tk.muted and told() == [b"\x00", b"\x01", b"\x00"])
# a touch board marks the mic off itself: muted, he still shows what he is doing, and never looks like listening
H.CORE2 = True
tm = FakeBoard()
th = Hub(tm, voice)
th.save_settings = lambda: None
th.ask, th.choice, th.muted, th.override = None, None, False, None
th.screen_command("mute")
check("touch board: muting tells the screen at once", th.muted and [d for k, d in tm.sent if k == "m"] == [b"\x01"])
check("touch board, muted and idle: awake, not the muted face", tm.faces()[-1] == "idle:Ready")
th.event({"session_id": "m1", "cwd": "/x/radar", "hook_event_name": "UserPromptSubmit"})
th.render()
check("touch board, muted: what the session does is shown", tm.faces()[-1] == "think:Thinking")
th.work.clear()
th.follow_until, th.last_busy = time.time() + 8, time.time() - 700
th.render()
check("touch board, muted: no follow-up listening, and no sleep", tm.faces()[-1] == "idle:Ready")
th.follow_until = 0
heard_before = len(voice.said)
th.screen_command("talk")
time.sleep(0.5)
check("touch board, muted: the mic button still opens nothing", len(voice.said) == heard_before
      and not any(f.split(":")[0] in ("listen", "turn", "muted", "sleep") for f in tm.faces()))
th.screen_command("unmute")
check("touch board: unmuting tells the screen at once", [d for k, d in tm.sent if k == "m"] == [b"\x01", b"\x00"])
H.CORE2 = False
# the house on a touch board: tiles from Home Assistant, a tap that presses one, the weather in words
import house
calls = []
home = house.House(path=pathlib.Path("nowhere.json"), tiles=pathlib.Path("no-tiles.json"))
home._call = lambda path, body=None: calls.append((path, body)) if "services" in path else (home.states if path.endswith("states") else None)
home.states = [
    {"entity_id": "switch.plug", "state": "on", "attributes": {"friendly_name": "Plug"}},
    {"entity_id": "light.lamp", "state": "off", "attributes": {"friendly_name": "Lamp"}},
    {"entity_id": "light.gone", "state": "unavailable", "attributes": {"friendly_name": "Gone"}},
    {"entity_id": "scene.movie", "state": "unknown", "attributes": {"friendly_name": "Movie"}},
    {"entity_id": "sensor.kitchen", "state": "19.0", "attributes": {"friendly_name": "Kitchen", "device_class": "temperature",
                                                                    "unit_of_measurement": "\u00b0C"}}]
shown = home.tiles(lambda s, n: str(s)[:n])
check("the house shows lights first, then switches and temperatures",
      [t[:2] for t in shown] == [("t", "Lamp"), ("t", "Plug"), ("s", "Kitchen")] and shown[2][2] == "19.0\u00b0C")
home.press(0)
check("a tapped tile toggles that light", calls[-1] == ("/api/services/homeassistant/toggle", {"entity_id": "light.lamp"}))
home.press(2)
check("a sensor is only read, never pressed", len(calls) == 1)
import weather as W
check("the weather words follow the language", W.sky(61, "en")[1] == "Rain" and W.sky(61, "fr")[1] == "Pluie" and W.sky(0, "en", day=False)[0] == "moon")
check("a weather request is understood", W.weather_command("What's the weather in New York please") == ("show", "new york")
      and W.weather_command("m\u00e9t\u00e9o \u00e0 Lyon") == ("show", "lyon") and W.weather_command("quel temps fait-il") == ("show", ""))
check("a new home city is understood", W.weather_command("set my location to Lille") == ("set", "lille")
      and W.weather_command("change ma ville pour Nantes") == ("set", "nantes"))
check("what was really heard is understood", W.weather_command("Pour la m\u00e9t\u00e9o, param\u00e8tres ma position sur Carri\u00e8res-sur-Sc\u00e8ne.") == ("set", "carrieres sur scene")
      and W.weather_command("\u00e0 jour la m\u00e9t\u00e9o.") == ("refresh", "") and W.weather_command("refresh the weather forecast") == ("refresh", ""))
check("other talk is left alone", W.weather_command("turn on the light") is None and W.weather_command("what time is it") is None)
check("an icon is its size and pixels", all(len(W.icon_file(k)) == 4 + 36 * 36 * 3 for k in W.ICONS))
data = {"current": {"time": "2026-12-21T14:30", "temperature_2m": 7.2, "weather_code": 61, "is_day": 1},
        "hourly": {"time": [f"2026-12-21T{h:02d}:00" for h in range(24)] + [f"2026-12-22T{h:02d}:00" for h in range(24)],
                   "temperature_2m": list(range(48)), "weather_code": [61] * 48, "is_day": [1] * 48},
        "daily": {"time": [f"2026-12-{21 + i}" for i in range(6)], "weather_code": [61, 3, 2, 0, 95, 71],
                  "temperature_2m_max": [9, 10, 12, 13, 11, 2], "temperature_2m_min": [4, 5, 5, 6, 7, -1]}}
w = W.Weather(saved=pathlib.Path("nowhere-weather.json"))
check("the next 8 hours start after now", [x[0] for x in w.hours(data)] == list(range(15, 23)))
scene = json.loads(w.scene(("Lyon", "France", 45.7, 4.8), data, "fr", lambda s, n: str(s)[:n]))
check("the forecast screen fits one frame and names its pictures", len(json.dumps(scene)) < 7500
      and {i["n"] for i in scene["i"] if i["k"] == "i"} <= set(W.ICONS) and sum(i["k"] == "i" for i in scene["i"]) == 13)
check("the forecast is said", "Lyon" in w.sentence(("Lyon", "France", 0, 0), data, "fr", False) and "7 degrees" in w.sentence(("Lyon", "France", 0, 0), data, "en", False))
saved = pathlib.Path(tempfile.mkdtemp()) / "tiles.json"
home.wanted = saved
check("the first tile phrase is understood", H.tile_command("Add the kitchen to the home screen") == ("add", "the kitchen"))
check("a phrase in French is understood", H.tile_command("retire Plug de l'\u00e9cran maison") == ("remove", "plug"))
check("a plain house command is left alone", H.tile_command("turn on the kitchen light") is None and H.tile_command("mets la lumi\u00e8re") is None)
check("a tile is added by its name", home.edit(True, "movie") == ("done", ["Movie"]) and json.loads(saved.read_text())[-1] == "scene.movie")
check("a tile is not added twice", home.edit(True, "movie")[0] == "already")
check("an unknown name is told", home.edit(True, "garage door")[0] == "none")
check("a tile is taken off by its name", home.edit(False, "plug") == ("done", ["Plug"]) and "switch.plug" not in json.loads(saved.read_text()))
check("a tile that is not there is told", home.edit(False, "plug")[0] == "absent")
listed = home.catalog()
check("the Choose screen lists lights, switches, scenes and temperatures",
      [x["entity_id"] for x in listed] == ["light.lamp", "switch.plug", "scene.movie", "sensor.kitchen"])
saved.write_text(json.dumps(["light.lamp"]))
check("a tick adds a tile", home.pick(1, listed) and json.loads(saved.read_text()) == ["light.lamp", "switch.plug"])
home.pick(1, listed)
check("a tick again takes it off", json.loads(saved.read_text()) == ["light.lamp"])
home.states += [{"entity_id": f"light.x{i}", "state": "on", "attributes": {}} for i in range(3)]
saved.write_text(json.dumps(["light.lamp", "switch.plug", "scene.movie", "sensor.kitchen", "light.x0", "light.x1"]))
more = home.catalog()
check("a seventh tile is refused", home.pick([x["entity_id"] for x in more].index("light.x2"), more) is False
      and len(json.loads(saved.read_text())) == 6)
# voice notes: asked for in words, sent to the board's SD card, played and deleted there
import voicenotes
check("a note is taken in English and in French", voicenotes.command("Take a note: call the plumber") == ("take", "Call the plumber")
      and voicenotes.command("Prends une note : appeler le plombier \u00e0 No\u00ebl") == ("take", "Appeler le plombier \u00e0 No\u00ebl")
      and voicenotes.command("take a note") == ("take", ""))
check("notes are listed, played and deleted by voice",
      voicenotes.command("do I have any notes?") == ("any",) and voicenotes.command("play the last note") == ("play", "last")
      and voicenotes.command("supprime la derni\u00e8re note") == ("delete", "last")
      and voicenotes.command("delete this note") == ("delete", "open") and voicenotes.command("delete all my notes") == ("delete all",))
check("ordinary talk about notes is left alone", voicenotes.command("note the time") is None
      and voicenotes.command("what is the capital of France") is None and voicenotes.command("read me a note") is None)
nb = FakeBoard()
nb.caught_up = lambda *a, **k: None
nb.status = "raoul 3 sd=7453 sdl=4 snd= ico= notes=2/1"
nh = Hub(nb, voice)
nh.chime = lambda name: None
check("the board's count of notes is read", nh.notes_status() == (2, 1) and Hub(FakeBoard(), voice).notes_status() is None)
nh.store_note("Buy milk", b"\1\0" * 16000)
sent = [(k, d) for k, d in nb.sent if k == "D"]
sound = [d for k, d in sent if d[1:7] == b"notes/"]
words = [d for k, d in sent if d[1:7] == b"notet/"]
check("a note's sound goes to the card, in pieces, before its words", len(sound) == 8 and sent[-1][1] == words[0]
      and sound[0][0] == 0 and sound[1][0] == 1 and sum(len(d) - 15 for d in sound) == 32000)
check("a note's words follow, not yet heard", words[0].endswith(b"\0" + b"1Buy milk") and words[0][7:14].startswith(b"n"))
check("the sound is named like the words", sound[0][7:14] == words[0][7:14] and len(sound[0][7:14]) == 7)
nb.sent.clear()
nh.take_note("", b"")
check("take a note alone waits for the note", nh.note_until > time.time() and "Go ahead." in voice.said)
nh.note_until = time.time() + 10
voice.text = "call the plumber"
nh.heard(b"\0\0" * 32000, False)
time.sleep(0.5)
check("what is said next is the note", any(k == "D" and d[1:7] == b"notet/" and d.endswith(b"1call the plumber") for k, d in nb.sent)
      and nh.note_until == 0)
nb.sent.clear()
nh.notes_request(("play", "last"), b"")
nh.notes_request(("any",), b"")
nh.notes_request(("delete", "open"), b"")
check("the board is told what to play and delete", [d for k, d in nb.sent if k == "n"] == [b"play 1", b"play new", b"delete open"])
nb.status = "raoul 3 sd=7453 sdl=4 snd= ico= notes=40/0"
nb.sent.clear()
nh.take_note("one more", b"\0\0" * 16000)
time.sleep(0.2)
check("a full card takes no more", not any(k == "D" for k, _ in nb.sent))
# the Rec button of the Notes page
nb.sent.clear()
nh.record_note(True)
check("a full card does not start a recording and tells the board", nh.manual is None and ("n", b"rec done") in nb.sent)
nb.status = "raoul 3 sd=7453 sdl=4 snd= ico= notes=3/0"
nb.sent.clear()
nh.record_note(True)
check("the Rec button starts a recording by hand", isinstance(nh.manual, bytearray) and not nh.manual_stop.is_set())
nh.record_note(False)
check("Stop asks the listener to end it", nh.manual_stop.is_set())
voice.text = "remember the eggs"
nh.manual = None
nh.recorded(b"\0\0" * 32000)
firsts = [d for k, d in nb.sent if k == "D" and d[1:7] == b"notet/"]
check("a recording is kept at once, then its words replace 'transcribing'",
      ("n", b"rec done") in nb.sent and len(firsts) == 2 and firsts[0].endswith("1Transcribing\u2026".encode())
      and firsts[1].endswith(b"1remember the eggs") and firsts[0][1:14] == firsts[1][1:14])
nb.sent.clear()
voice.text = " "
nh.recorded(b"\0\0" * 32000)
check("a recording with no words says so", [d for k, d in nb.sent if k == "D" and d[1:7] == b"notet/"][-1].endswith(b"1(no words)"))
# the whiteboard's toolbox: cards, their bytes, their previews (test_whiteboard.py runs alone too)
import test_whiteboard
test_whiteboard.run(check)
# a whiteboard card's tappable chips, the hub's side (test_chips.py runs alone too)
import test_chips
test_chips.run(check)
# the web pictures' guards (test_webimage.py runs alone too)
TW.run(check)
# market charts and the board trigger counter (test_market.py, test_boardstats.py run alone too)
TM.run(check)
import test_boardstats
test_boardstats.run(check)
print("FAILED:" if failures else "all passed", failures or "")
hub.quit.set()
sys.exit(1 if failures else 0)
