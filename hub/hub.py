"""Raoul hub: owns the board, does speech both ways, serves Claude sessions on localhost.

Run:  .venv\\Scripts\\python hub.py          Stop:  .venv\\Scripts\\python hubctl.py quit
"""
import urllib.request
import base64
import json, os, pathlib, queue, random, re, secrets, struct, sys, textwrap, threading, time, unicodedata
from concurrent.futures import ThreadPoolExecutor
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO

import numpy as np

import characters
import expression
import serial
import serial.tools.list_ports
from PIL import Image

import boardstats
import extras
import house
import market
import weather
import sounds
import voicenotes
import webimage
import whiteboard
import wifilink

HERE = pathlib.Path(__file__).parent
PORT_HTTP = int(os.environ.get("RAOUL_PORT", "8765"))  # a second Raoul takes another
RATE = 16000
PAUSE = float(os.environ.get("RAOUL_PAUSE", "1.2"))  # seconds of silence that end what you say; thinking is allowed
NOTE_PAUSE = 2.5  # for a note, dictated after "take a note"
UNFINISHED = re.compile(r"(?:[,:;\-\u2026]|\.\.\.|\b(?:and|or|but|to|the|a|an|of|for|with|that|because|so|then|my|about|et|ou|mais|de|du|des|le|la|les|un|une|pour|que|qui|avec|parce|donc|puis|mon|ma|mes|sur|dans|\u00e0)) *$", re.I)
TOKEN_FILE = HERE / "token"
SETTINGS = HERE / ("settings-core2.json" if os.environ.get("RAOUL_BOARD") == "core2" else "settings.json")
BOARD_STATS = HERE / "board-stats.json"  # how often his own brain's answers used the board: counts only, never words
NOTES_FILE = pathlib.Path(os.environ.get("RAOUL_NOTES", str(HERE / "notes.json")))  # optional: [{"text": ..}] read aloud on request
ROTATE = int(os.environ.get("RAOUL_ROTATE", "270"))  # degrees anticlockwise for pictures
LATE_SECONDS, REACT_EVERY = 25, 90  # a request left waiting; no two remarks of a kind closer than this
TEST = os.environ.get("RAOUL_TEST") == "1"  # enables /inject and logs what is spoken
# enables POST /nav, for the documentation's screenshots: a touch board built with -DRAOUL_SHOTS goes to a screen by
# its name (frame 'g'), and its Clock app takes made-up alarms and timers as a chip's would come ('k'). Never shipped.
SHOTS = os.environ.get("RAOUL_SHOTS") == "1"
SHOT_PAGES = ("home1", "home2", "face", "shade", "clock-alarms", "alarm-edit", "clock-timer", "clock-stopwatch",
              "stopwatch-run", "clock-pomodoro", "settings", "board-list", "notes", "weather", "home-tiles", "close")
LEDS = {"off": (0, 0, 0), "live": (40, 0, 0), "think": (30, 18, 0), "talk": (0, 8, 40), "ready": (0, 4, 1),
        "ask": (40, 24, 0)}
FOLLOW_UP = 8          # seconds after an answer when you can reply without saying "Raoul"
ASK_SECONDS = 20       # then a permission request goes back to the keyboard
HOLD_MAX = 60          # a button held longer than this is a lost "button up": drop what was recorded
ASK_CHARS = 52         # two lines on the screen: longer requests cannot be approved with the button
APPROVE_FLAG = HERE / "approve.on"  # approvals are opt-in: hubctl.py approve on. Both Raouls on a server read it.
TOUCH_COLS, TOUCH_ROWS = 38, 6     # the fixed-width box on the Core2
TOUCH_TOOLS = {"Bash", "PowerShell", "Read", "WebFetch"}  # one string says all they do (an edit does not)
TOOL_FACE = {"Bash": "run", "PowerShell": "run", "Read": "read", "Edit": "type", "Write": "type",
             "NotebookEdit": "type", "Grep": "search", "Glob": "search", "WebFetch": "web", "WebSearch": "web",
             "Agent": "agents", "Task": "agents", "Workflow": "agents"}
TITLES = {"think": "Thinking", "type": "Coding", "read": "Reading", "search": "Searching", "run": "Running",
          "web": "Browsing", "agents": "Teamwork", "done": "Done!", "oops": "Oops", "ask": "Needs you"}
# the demo (POST /demo): made-up sessions on a touch board. Each: id, state while working, agents, seconds from the
# start when it appears and when it is done; a done row stays DEMO_DONE_FOR seconds, then goes.
DEMO_SWARM = [(1, "think", 2, 0, 10), (2, "run", 0, 0, 20), (3, "type", 3, 0, 20),  # one done, then two at once
              (4, "think", 2, 35, 55), (5, "type", 1, 37, 55), (6, "run", 1, 39, 55),  # three at once
              (7, "read", 2, 41, 62), (8, "search", 1, 43, 64), (9, "web", 1, 45, 66), (10, "type", 1, 47, 68)]
DEMO_DONE_FOR, DEMO_SECONDS = 4, 75


def ascii_text(s):
    s = str(s).replace("\u2019", "'").replace("\u0153", "oe")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().replace("\t", " ")


def speakable(s):
    s = re.sub(r"```.*?```", " (code) ", str(s), flags=re.S)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"https?://\S+", "a link", s)
    return re.sub(r"[*_`#>|]+", " ", s).strip()[:1200]


CORE2 = os.environ.get("RAOUL_BOARD") == "core2"  # M5Stack Core2: ../firmware_core2
CORE2_USB = {(0x1A86, 0x55D4), (0x10C4, 0xEA60)}  # its serial chip, CH9102 or CP2104
# RAOUL_USB=s3: a Core2 in all but the cable, on the chip's own USB (Freenove FNK0104)
SERIAL_CHIP = CORE2 and os.environ.get("RAOUL_USB") != "s3"


def usb_port():
    if SERIAL_CHIP:
        return next((p.device for p in serial.tools.list_ports.comports() if (p.vid, p.pid) in CORE2_USB), None)
    # With several ESP32-S3 boards plugged in, say which one is Raoul: RAOUL_MAC, or the file mac.txt
    own = HERE / ("mac-core2.txt" if CORE2 else "mac.txt")
    mac = os.environ.get("RAOUL_MAC") or (own.read_text().strip() if own.exists() else "")
    return next((p.device for p in serial.tools.list_ports.comports()
                 if p.vid == 0x303A and p.pid == 0x1001 and (p.serial_number or "").upper().startswith(mac)), None)


class UsbLink:
    def __init__(self, port):
        s = serial.Serial()
        s.port, s.baudrate, s.timeout, s.write_timeout = port, 921600 if SERIAL_CHIP else 115200, 1, 3
        s.dtr, s.rts = not SERIAL_CHIP, False  # on the Core2, DTR holds the mic's clock pin
        s.open()
        if hasattr(s, "set_buffer_size"):
            s.set_buffer_size(rx_size=1 << 20)
        self.ser, self.name, self.heard = s, port, time.time()

    def read(self):
        data = self.ser.read(max(1, self.ser.in_waiting))
        if data:
            self.heard = time.time()
        elif time.time() - self.heard > 8:  # the mic never stops: a silent port is a stuck one
            raise OSError("no data on USB")
        return data

    def write(self, data):
        self.ser.write(data)

    def close(self):
        self.ser.close()


class Board:
    """Frames to and from the board. Reconnects by itself; incoming frames go to queues."""

    greet = None  # called when the board says hello for the first time, or after it restarted
    command = None  # called with what was tapped on a touch board's screens

    def __init__(self):
        self.link = None
        self.lock = threading.Lock()
        self.audio = queue.Queue(maxsize=500)
        self.button = queue.Queue()
        self.taps = queue.Queue()    # answers from the Core2's Allow / Deny buttons
        self.images = queue.Queue()
        self.hello = queue.Queue()
        self.shots = queue.Queue()
        self.checks = queue.Queue()
        self.connected = threading.Event()
        self.skip_usb = 0.0  # after a stuck cable, use Wi-Fi for a minute
        self.closing = False
        self.status = ""
        self.reader = threading.Thread(target=self._reader, daemon=True)
        self.reader.start()

    def on_card(self, folder="snd"):
        """{name: bytes} of the sounds ("snd") or icons ("ico") on the board's SD card, or None when it has none."""
        found = re.search(r" sd=\d+ sdl=\d snd=(\S*)(?: ico=(\S*))?", self.status)
        if not found:
            return None
        listed = found.group(1) if folder == "snd" else found.group(2) or ""
        return {k: int(v) for k, v in (p.split(":") for p in listed.split(",") if ":" in p)}

    def _open(self):
        only = os.environ.get("RAOUL_LINK")  # "usb", "wifi" or "local" (the Pi's own mic, speaker and screen)
        if only == "local":
            from softboard import LocalLink
            return LocalLink()
        port = usb_port() if only != "wifi" else None
        if port and time.time() >= self.skip_usb:
            return UsbLink(port)
        return wifilink.connect() if only != "usb" else None

    def _reader(self):
        buf, checked, pinged = bytearray(), 0.0, 0.0
        while not self.closing:
            try:
                if self.link is None:
                    self.link = self._open()
                    if self.link is None:
                        time.sleep(2)
                        continue
                    print("board connected on", self.link.name, flush=True)
                    pinged = 0.0  # say hello at once
                    self.connected.set()
                    buf.clear()
                buf += self.link.read()
                self._parse(buf)
                now = time.time()
                if now - pinged > 5:  # tells the board the hub is alive
                    pinged = now
                    self.send("?")
                if now - checked > 3 and isinstance(self.link, wifilink.WifiLink) \
                        and os.environ.get("RAOUL_LINK") != "wifi":
                    checked = now
                    if usb_port() and time.time() >= self.skip_usb:
                        raise OSError("the cable is back")
            except (serial.SerialException, OSError, RuntimeError) as e:
                print("board link lost:", e, flush=True)
                if str(e) == "no data on USB" and wifilink.config():
                    self.skip_usb = time.time() + 60
                self._drop()
                time.sleep(2)

    def _drop(self):
        with self.lock:
            try:
                self.link.close()
            except Exception:
                pass
            self.link = None
            self.connected.clear()

    def close(self):
        self.closing = True
        self.reader.join(3)
        if self.link:
            self._drop()

    def _parse(self, buf):
        while True:
            i = buf.find(b"\xa5\x5a")
            if i < 0:
                del buf[:-1]
                return
            if len(buf) < i + 7:
                return
            kind, n = chr(buf[i + 2]), struct.unpack_from("<I", buf, i + 3)[0]
            if n > 4_000_000 or kind not in "ABIHXKYE":
                del buf[:i + 2]
                continue
            if len(buf) < i + 7 + n:
                return
            data = bytes(buf[i + 7:i + 7 + n])
            del buf[:i + 7 + n]
            if kind == "A":
                if self.audio.full():
                    self.audio.get_nowait()
                self.audio.put(data)
            elif kind == "B":
                self.button.put(data[0])
            elif kind == "I":
                self.images.put(data)
            elif kind == "H":
                if self.hello.qsize() > 3:
                    self.hello.get()
                status = data.decode("latin1")
                up = lambda s: int(m.group(1)) if (m := re.search(r" up=(\d+)", s)) else None
                fresh = up(status) is not None and (up(self.status) is None or up(status) < up(self.status))
                if fresh:
                    print("board status", time.strftime("%H:%M:%S"), status, flush=True)  # reset=9: power dip
                self.status = status
                if fresh and self.greet:
                    self.greet()
                self.hello.put(self.status)
            elif kind == "Y":
                self.taps.put(data)
            elif kind == "E":  # asked for on the screens; answered off the reading thread, which it may wait on
                if self.command:
                    threading.Thread(target=self.command, args=(data.decode(errors="replace"),), daemon=True).start()
            elif kind == "K":
                self.checks.put(data)
            else:
                self.shots.put(data)

    def caught_up(self, timeout=10):
        """Wait until the board has dealt with everything sent so far: it answers in order."""
        while not self.hello.empty():
            self.hello.get_nowait()
        self.send("?")
        try:
            self.hello.get(timeout=timeout)
        except queue.Empty:
            raise RuntimeError("the board stopped answering")

    def send(self, kind, data=b""):
        with self.lock:
            if self.link is None:
                raise RuntimeError("board is not connected")
            try:
                self.link.write(b"\xa5\x5a" + kind.encode() + struct.pack("<I", len(data)) + data)
            except OSError as e:
                raise RuntimeError(f"board link: {e}")


def language_of(text, fallback):
    """French or English, by the common words, so that an answer is read by the right voice."""
    w = re.findall(r"[a-z\u00e0-\u00ff']+", str(text).lower())
    fr = sum(x in FRENCH for x in w) + 2 * sum(any(c in x for c in "\u00e9\u00e8\u00e0\u00ea\u00e7") for x in w)
    en = sum(x in ENGLISH for x in w)
    return "fr" if fr > en else "en" if en > fr else fallback


FRENCH = set("le la les un une des est et je tu il elle nous vous c'est pas de du au oui non bonjour merci maison".split())
ENGLISH = set("the a an is are and i you it we they this that not of to yes no hello thanks home with".split())


def latin_only(text):
    """Parakeet guesses the language, and on a mumble or a noise it may answer in Russian or Greek: not heard."""
    return "" if any(c.isalpha() and not unicodedata.name(c, "").startswith("LATIN") for c in text) else text


def exact_rows(text):
    """The rows of the Core2's box, or None if it cannot show every single character."""
    if not text or len(text) > TOUCH_COLS * TOUCH_ROWS or not all(" " <= c <= "~" for c in text):
        return None
    return [text[i:i + TOUCH_COLS] for i in range(0, len(text), TOUCH_COLS)]


ROOMS = (r"(?:(?:a |dans )?(?:la |le |l'|au )(?:cuisine|salon|bureau|chambre|salle a manger|garage|entree|etage)|"
         r"(?:the )?(?:kitchen|living room|office|bedroom|dining room|garage|upstairs|downstairs))")
INTERCOM = re.compile(
    r"(?:(?:annonce|announce)(?: que| qu'| that)?|"
    r"(?:reponds|reply)(?: que| qu'| that)|"
    r"(?:dis|dit|tell)(?: (?:a |au )?(?:l'autre|the other)(?: one)?(?: raoul)?| " + ROOMS + r"| lui| them)(?: que| qu'| that)?)"
    r"(?:[\s,:]+|(?<=qu'))")


def intercom_message(text):
    """The words to pass on to the other Raoul ("dis \u00e0 la cuisine que c'est pr\u00eat"), or None."""
    text = str(text).replace("\u2019", "'").strip()
    # match without accents, cut the message out of the original: one character for one
    plain = "".join(unicodedata.normalize("NFD", c)[0] for c in text).lower()
    m = INTERCOM.match(plain)
    message = text[m.end():].strip() if m else ""
    return message if re.search(r"\w", message) else None


def peer_url():
    """The other Raoul: the first one mirrors to it, the second borrows its ears from the first."""
    stt = os.environ.get("RAOUL_STT", "")
    return os.environ.get("RAOUL_MIRROR") or (stt if stt.startswith("http") else None)


def post(url, obj, timeout):
    """One request to another hub, never through a proxy."""
    req = urllib.request.Request(url, json.dumps(obj).encode(),
                                 {"X-Raoul-Token": TOKEN_FILE.read_text(), "Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout) as r:
        return json.load(r)


def peer_post(path, obj, timeout=5):
    """Ask the other Raoul something; None when it is off or not there."""
    url = peer_url()
    if not url:
        return None
    try:
        return post(url + path, obj, timeout)
    except (OSError, ValueError):
        return None


def own_tool(tool):
    """Is this one of Raoul's tools? Installed by hand they are mcp__raoul__x, from the plugin a longer name."""
    return tool.startswith(("mcp__raoul__", "mcp__plugin_raoul_raoul__"))


def screen_text(s):
    """What the screen's fonts can draw: ASCII and the accented letters."""
    s = unicodedata.normalize("NFC", str(s).replace("\u2019", "'").replace("\t", " "))
    return "".join(c for c in s if c == "\n" or " " <= c <= "~" or "\xa1" <= c <= "\xff" or c in "\u0152\u0153")


SCREEN_FR = {
    "Thinking": "Je r\u00e9fl\u00e9chis", "Coding": "Je code", "Reading": "Lecture", "Searching": "Recherche",
    "Running": "En cours", "Browsing": "Sur le web", "Teamwork": "En \u00e9quipe", "Done!": "Termin\u00e9 !", "Oops": "Oups",
    "Needs you": "\u00c0 toi", "Your turn": "\u00c0 toi", "just talk": "parle", "Mic off": "Micro coup\u00e9", "mic off": "micro coup\u00e9",
    "double-press to wake": "2 appuis pour r\u00e9veiller", "Zzz": "Zzz", "say Raoul to wake me": "dis Raoul pour me r\u00e9veiller",
    "Ready": "Pr\u00eat", "no session is listening": "aucune session n'\u00e9coute", "say Raoul, or hold BOOT": "dis Raoul, ou tiens BOOT",
    "say Raoul, or touch me": "dis Raoul, ou touche-moi", "waiting at the keyboard": "au clavier", "Listening": "J'\u00e9coute", "release to send": "rel\u00e2che pour envoyer",
    "Hmm...": "Hmm...", "Hello!": "Salut !", "I heard you clap": "j'ai entendu un clap", "Sent!": "Envoy\u00e9 !",
    "now listening to you": "je t'\u00e9coute", "no session yet": "pas encore de session", "Look here": "Regarde",
    "Party!": "La f\u00eate !", "From the jar": "Du bocal", "Smile!": "Souris !", "BOOT to refuse": "BOOT pour refuser",
    "Choose": "Choisis", "Photo?": "Photo ?", "I am Raoul": "Je suis Raoul", "Bye": "\u00c0 plus", "the hub is off": "le hub est \u00e9teint",
}


def on_screen(s, lang):
    """The hub's own words in the screen's language; anything else is left as it is."""
    if lang != "fr":
        return s
    s = re.sub(r"^(.+) needs you at the keyboard$", r"\1 t'attend au clavier", str(s))
    s = re.sub(r"2x=yes hold=no$", "2x=oui long=non", s)
    s = re.sub(r"2x=pick$", "2x=choisir", s)
    return SCREEN_FR.get(s, s)


NUMBERS = {"dix": 10, "vingt": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60, "quatre vingt": 80, "cent": 100,
           "ten": 10, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "hundred": 100}


def level_command(text):
    """("volume" or "brightness", "up", "down" or a percent) for a request about the speaker or the screen, or None."""
    t = " ".join(re.findall(r"[a-z0-9%]+", ascii_text(text).lower()))
    t = re.sub(r" (s il te plait|s il vous plait|please|un peu|a bit|a little)\b", "", " " + t).strip()
    if re.fullmatch(r"(louder|plus fort|parle plus fort|speak up)", t):
        return "volume", "up"
    if re.fullmatch(r"(quieter|softer|moins fort|plus doucement|parle moins fort)", t):
        return "volume", "down"
    screen = r"(luminosite|brightness|ecran|screen)"
    what = "brightness" if re.search(screen + r"|lumineux|brighter|dimmer|\bdim\b", t) else \
        "volume" if re.search(r"\b(volume|son|sound|speaker)\b", t) else None
    if not what or len(t) > 60:
        return None
    filler = (r"\b(le|la|l|de|du|d|ton|ta|the|your|of|my|a|au|to|at|sur|volume|son|sound|speaker|luminosite|brightness|ecran|screen|"
              r"pour ?cent|pourcent|percent)\b|%")
    rest = " ".join(re.sub(filler, " ", t).split())
    up = r"(augmente|monte|hausse|increase|raise|turn up|turn it up|up|plus fort|plus lumineux|brighter|plus)"
    down = r"(baisse|diminue|reduis|decrease|lower|reduce|turn down|turn it down|down|dim|moins fort|moins lumineux|dimmer|moins)"
    if re.fullmatch(up, rest):
        return what, "up"
    if re.fullmatch(down, rest):
        return what, "down"
    m = re.fullmatch(r"(?:(?:mets|met|mais|mes|regle|passe|set|put) )?(\d{1,3}|maximum|max|fond|minimum|mini|moitie|half|" + "|".join(NUMBERS) + r")", rest)
    if m:
        v = m.group(1)
        named = {"maximum": 100, "max": 100, "fond": 100, "minimum": 10, "mini": 10, "moitie": 50, "half": 50, **NUMBERS}
        return what, min(100, int(v) if v.isdigit() else named[v])
    return None


ADD_TILE = re.compile(r"(?:add|put|pin|ajoute|ajouter|mets|met|epingle)\s+(.+?)\s+(?:to|on|onto|in|sur|dans|a|au)\s+"
                      r"(?:the |my |mon |ma |l'|l |la |le )?(?:ecran |page )?(?:d'|de )?(?:home|house|maison|accueil)(?: screen| page| tiles?| ecran)?")
TAKE_TILE = re.compile(r"(?:(?:remove|delete|drop|unpin|retire|enleve|enlever|supprime|efface)\s+(.+?)\s+(?:from|off|of|de|du|sur|dans|a)|"
                       r"take\s+(.+?)\s+off)\s+(?:the |my |mon |ma |l'|l |la |le |d')?(?:ecran |page )?(?:d'|de )?(?:home|house|maison|accueil)(?: screen| page| tiles?| ecran)?")


def tile_command(text):
    """("add" | "remove", name) for a request about the Home screen, or None. Only if it says the home screen."""
    t = " ".join(re.findall(r"[a-z0-9']+", ascii_text(text).lower().replace("\u2019", "'")))
    t = re.sub(r"^(?:(?:please|s'il te plait|raoul|bob|hey|ok|peux tu|can you|could you) )+", "", t)
    for kind, pattern in (("add", ADD_TILE), ("remove", TAKE_TILE)):
        m = pattern.fullmatch(t)
        if m:
            return kind, next(g for g in m.groups() if g)
    return None


class Voice:
    def __init__(self):
        from piper import PiperVoice, SynthesisConfig

        if os.environ.get("RAOUL_LEAN"):  # a Pi Zero 2 W: no memory arena, two threads: the voice takes far less room
            import onnxruntime
            plain = onnxruntime.SessionOptions

            def lean():
                options = plain()
                options.enable_cpu_mem_arena = options.enable_mem_pattern = False
                options.intra_op_num_threads = 2
                return options
            onnxruntime.SessionOptions = lean

        # Parakeet (RAOUL_STT=parakeet) is more accurate and faster than Whisper, and needs about 3 GB of memory.
        # Its compressed int8 export transcribes gibberish here: use the full one.
        self.parakeet = None
        stt = os.environ.get("RAOUL_STT", "")
        self.remote = stt if stt.startswith("http") else None  # a second Raoul borrows the first one's model
        if self.remote:
            pass
        elif stt == "sherpa":  # streaming zipformer models: small enough for a Pi Zero 2 W
            self.sherpa, self.sherpa_lang = None, None
        elif stt == "parakeet":
            import onnx_asr
            self.parakeet = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v3")
        else:
            from faster_whisper import WhisperModel

            self.stt = WhisperModel(os.environ.get("RAOUL_MODEL", "base"), device="cpu", compute_type="int8",
                                    cpu_threads=8)
        self.load_voice = lambda name: PiperVoice.load(HERE / "voices" / f"{name}.onnx")
        self.loaded = {}  # name -> voice: only Raoul's and those of whoever is worn
        self.make_config = SynthesisConfig
        self.wear("raoul")
        self.lang = os.environ.get("RAOUL_LANG", "fr")  # what he listens for; switched by voice
        if stt == "sherpa":  # read the model now: the first question must not wait for the SD card
            self.sherpa_text(np.zeros(RATE // 2, np.float32))

    def transcribe(self, pcm):
        if self.remote:
            try:
                return post(self.remote + "/transcribe", {"pcm": base64.b64encode(pcm).decode()}, 30)["text"]
            except OSError as e:
                print("the first Raoul's speech model did not answer:", e, flush=True)
                return ""
        audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
        if os.environ.get("RAOUL_STT") == "sherpa":
            return latin_only(self.sherpa_text(audio).strip())
        if self.parakeet:  # finds the language by itself
            return latin_only(self.parakeet.recognize(audio, sample_rate=RATE).strip())
        options = dict(beam_size=1, vad_filter=True, hotwords=" ".join(dict.fromkeys(("Raoul", self.who["en" if self.lang == "en" and "en" in self.who else "name"]))), temperature=0.0,
                       condition_on_previous_text=False)
        # one language at a time: guessing it would double the time and garble short phrases
        segs, _ = self.stt.transcribe(audio, language=self.lang, **options)
        return " ".join(s.text.strip() for s in segs if s.no_speech_prob < 0.6).strip()

    def sherpa_text(self, audio):
        import sherpa_onnx
        if self.sherpa_lang != self.lang:  # one model in memory: the Pi has 415 MB
            self.sherpa = None
            d = HERE / "models" / f"sherpa-onnx-streaming-zipformer-{self.lang}-kroko-2025-08-06"  # 54 MB each
            self.sherpa = sherpa_onnx.OnlineRecognizer.from_transducer(
                tokens=str(d / "tokens.txt"), encoder=str(d / "encoder.onnx"), decoder=str(d / "decoder.onnx"),
                joiner=str(d / "joiner.onnx"), num_threads=2 if os.environ.get("RAOUL_LEAN") else 4, sample_rate=RATE, decoding_method="greedy_search")
            self.sherpa_lang = self.lang
        stream = self.sherpa.create_stream()
        stream.accept_waveform(RATE, audio)
        stream.accept_waveform(RATE, np.zeros(RATE, np.float32))  # flush the last words
        stream.input_finished()
        while self.sherpa.is_ready(stream):
            self.sherpa.decode_stream(stream)
        text = self.sherpa.get_result(stream)
        return text if isinstance(text, str) else text.text

    def wear(self, key):
        self.who = characters.CAST[key]
        keep = {name for who in (self.who, characters.CAST["raoul"]) for name, _ in who["voices"].values()}
        self.loaded = {name: voice for name, voice in self.loaded.items() if name in keep}

    def voice_for(self, lang):
        """(piper voice, speaker id): Raoul's own when the character's has not been downloaded."""
        name, speaker = self.who["voices"][lang]
        if not (HERE / "voices" / f"{name}.onnx").exists():
            name, speaker = characters.CAST["raoul"]["voices"][lang]
        voice = self.loaded.get(name) or self.loaded.setdefault(name, self.load_voice(name))
        return voice, voice.config.speaker_id_map[speaker] if speaker else None

    def words(self, text, lang, style):
        voice, speaker = self.voice_for(lang)
        pitch, slow, gain = expression.STYLES[style]
        pitch *= self.who.get(f"pitch_{lang}", self.who["pitch"])
        length = pitch * slow * self.who["slow"] * (1.3 if lang == "en" else 1.0)  # English is spoken more slowly
        lively = self.who.get("lively", 1.0)
        config = self.make_config(length_scale=length, speaker_id=speaker, noise_scale=0.667 * lively,
                                  noise_w_scale=0.8 * lively)
        chunks = list(voice.synthesize(text, config))
        pcm = np.concatenate([np.frombuffer(c.audio_int16_bytes, np.int16) for c in chunks]).astype(np.float32) / 32768
        src = chunks[0].sample_rate * pitch  # said slower by `pitch`, then played that much faster
        out = expression.resample(pcm, src)
        return out * gain

    def synth(self, text, lang=None):
        lang = lang if lang in ("en", "fr") else language_of(expression.strip(text), self.lang)
        plan = expression.plan(text, self.who.get("exclaim", ""))
        if plan and plan[0][0] == "say":  # now and then, something of their own before the words
            draw = random.random()
            for name, share in self.who.get("habits", ()):
                if draw < share:
                    plan.insert(0, (name, "", ""))
                    break
                draw -= share
        effect = expression.EFFECTS.get(self.who.get("effect"))
        whole = self.who.get("effect") == "ghost"  # an echo belongs to everything; the others only to the words
        parts = []
        for kind, said, style in plan:
            part = self.words(said, lang, style) if kind == "say" else expression.moment(kind)
            parts.append(effect(part) if effect and not whole and kind == "say" else part)
        out = np.concatenate(parts or [np.zeros(160, np.float32)])
        if effect and whole:
            out = effect(out)
        out = expression.limit(out * 0.8)  # room for a shout to be louder, and never past the ceiling
        return (np.clip(out, -1, 1) * 32767).astype(np.int16).tobytes()


def spoken(pcm, floor):
    """Whether a held recording has a voice in it: a slow click records only the room, which the model hears as words."""
    x = np.frombuffer(pcm, np.int16, len(pcm) // 640 * 320).reshape(-1, 320)
    return int((x.std(axis=1) > max(350.0, floor * 3)).sum()) >= 8  # 0.16 s of sound


class Button:
    """The presses of the button, told apart into clicks and holds."""

    down_at, held = None, False  # held: down long enough to be recording
    clicks, click_at, first = 0, 0.0, 0.0

    def press(self, now):
        self.down_at, self.held = now, False

    def release(self, now, asking):
        """True when this ends a hold; a short press is counted."""
        if not self.down_at:
            return False
        duration, self.down_at = now - self.down_at, None
        if self.held:
            self.held = False
            return True
        if duration < 0.35 or (asking and duration < 1.2):
            self.first = now - duration if not self.clicks else self.first
            self.clicks, self.click_at = self.clicks + 1, now
        return False

    def long(self, now, asking):
        """Just become a hold."""
        return bool(self.down_at) and not self.held and now - self.down_at >= (1.2 if asking else 0.35)

    def stuck(self, now):
        return self.held and now - self.down_at >= HOLD_MAX

    def forget(self):
        self.down_at, self.held, self.clicks = None, False, 0

    def clicked(self, now):
        """(how many, when the first began) once no other click can follow, else None."""
        if self.clicks and not self.down_at and now - self.click_at > 0.4:
            n, self.clicks = self.clicks, 0
            return n, self.first


class Claps:
    """Two sharp claps. A clap is very loud and gone within 100 ms; speech and our own jingles are not."""

    def __init__(self):
        self.times, self.onset = deque(maxlen=2), 0

    def clear(self):
        self.times.clear()
        self.onset = 0

    def twice(self, level, floor, silent, now, mute_until):
        """One block of sound; `silent`: nothing was being said before it."""
        if level > 3500 and level > floor * 12 and not self.onset and silent:
            self.onset = now
        clapped = bool(self.onset) and level < 1200 and now - self.onset < 0.1
        if self.onset and (clapped or now - self.onset >= 0.1):
            print(f"bang {'short: clap' if clapped else 'too long: ignored'}, after {level:.0f} "
                  f"{time.strftime('%H:%M:%S')}", flush=True)
            self.onset = 0
        if not clapped:
            return False
        if self.times and now - self.times[-1] > 1.0:
            self.times.clear()
        self.times.append(now)
        if len(self.times) == 2 and self.times[1] - self.times[0] > 0.15 and now > mute_until + 2:
            self.times.clear()
            return True
        return False


class Hub:
    def __init__(self, board=None, voice=None):
        self.board, self.voice = board or Board(), voice or Voice()
        self.sessions = {}  # voice sessions (MCP): id -> {name, inbox, seen, hears_until}
        self.work = {}      # what Claude Code sessions are doing (hooks): id -> {name, state, detail, at}
        self.active = None
        self.started, self.lost = time.time(), set()  # to tell a session coming back from one just opened
        self.state_lock = threading.RLock()
        self.io_lock = threading.Lock()  # one speaker / camera user at a time
        self.talking = threading.Event()
        self.stop_talking = threading.Event()
        self.stops = 0  # times the user told him to be quiet: the rest of an answer is not said
        self.override = None  # (face, title, body, until)
        self.follow_until = 0.0
        self.mute_until = 0.0
        self.muted = False
        self.volume = 1.0
        self.card_lock = threading.Lock()
        self.board_lock = threading.Lock()  # a whiteboard card's frame, or one piece of its pictures
        self.board_turns = {}  # whiteboard card id -> how many times it was sent: an older send's pictures stop
        self.card_acts, self.chip_at = {}, 0.0  # the last cards' chips (id -> clock label, acts); the last tap taken
        self.fetch_images = webimage.fetch_all  # a card's web pictures (tests give it a fake network)
        self.fetch_quotes = market.fetch_all  # a card's price histories (the same)
        self.board_stats = boardstats.BoardStats(BOARD_STATS)  # how often his own brain's answers use the board
        self.photo_dir = HERE / "shots"  # where see() keeps its photos (both hubs): a photo block shows the latest
        self.manual = None  # the sound of a note recorded with the Rec button on the Notes page, until Stop
        self.manual_stop = threading.Event()
        self.note_until = 0.0  # after "take a note" alone: the next thing said is the note
        self.house = house.House() if CORE2 and (HERE / "ha.json").exists() else None
        self.weather = weather.Weather() if CORE2 and os.environ.get("RAOUL_WEATHER") == "1" else None
        self.tiled = None
        self.listed_house = []
        self.weather_line, self.weather_at = "", 0.0
        self.ask = None  # {event, answer}
        self.load_settings()
        self.board.command = self.screen_command
        self.board.greet = self.greeted  # again whenever the board (re)appears
        if self.board.status:  # its hello came before this was set (hub restarted, board kept running): greet it now
            threading.Thread(target=self.greeted, daemon=True).start()
        self.listed = []  # the session behind each row of the sessions screen
        self.shown, self.timed = None, 0.0  # the rows and the time the screen has
        self.shown_mic = None  # whether the screen was told the mic is off
        self.ask_lock = threading.Lock()
        self.last_face = None
        self.last_busy = time.time()
        self.quit = threading.Event()
        self.choice = None     # a question on screen: {options, at, event, answer}
        self.countdown = False  # a photo is about to be taken: the button refuses it
        self.refused = False
        self.last_said = None
        self.owed = {}  # session name -> when it was spoken to and has not answered aloud yet
        self.demo = None  # while made-up rows replace the sessions on a touch board: when they began
        self.demo_hues, self.demo_runs, self.demo_wake = {}, 0, threading.Event()

    # ---- what the screen shows
    def dots(self):
        with self.state_lock:
            out = []
            for k, s in self.sessions.items():
                state = self.work_named(s["name"])
                d = "a" if state == "ask" else "b" if state not in (None, "done", "idle") else "g"
                out.append(d.upper() if k == self.active else d)
        return "".join(out)[:8]

    def work_named(self, name):
        states = [w["state"] for w in self.work.values() if w["name"] == name]
        return states[-1] if states else None

    holding = False  # the button is down: the user has the floor, nothing else draws or speaks
    card = None  # (icon, value, label, until): a figure from the home, shown instead of the mascot

    def face(self, state, title="", body="", top=None, seconds=0, force=False):
        if self.card and time.time() < self.card[3] and state in ("speak", "turn", "idle", "think"):
            state, title, body = "card_" + self.card[0], self.card[1], self.card[2]
        if top is None:
            s = self.sessions.get(self.active)
            top = s["name"] if s else time.strftime("%H:%M")
        lang = getattr(self.voice, "lang", "en")
        title, body, top = (on_screen(x, lang) for x in (title, body, top))
        # whoever is worn goes by their own name: in titles, and in his own prompts (never in what is being said)
        name = characters.name_of(self.character, lang)
        title = str(title).replace("Raoul", name)
        if state in ("idle", "sleep", "listen", "turn", "wave"):
            body = str(body).replace("Raoul", name)
        title = screen_text(title)
        lines = []
        for para in screen_text(body).split("\n"):
            lines += textwrap.wrap(para, 26) or [""]
        msg = "\t".join((state, title[:18], "\n".join(lines[:2]), screen_text(top)[:22],
                         str(seconds), self.dots()))
        if msg != self.last_face or force:
            self.board.send("F", msg.encode()[:600])
            self.last_face = msg
            led = {"listen": "live", "turn": "live", "look": "live", "think": "think", "speak": "talk",
                   "ask": "ask", "approve": "ask", "muted": "off", "sleep": "off"}.get(state, "ready")
            self.board.send("L", bytes(LEDS[led]))

    def show_for(self, seconds, state, title="", body=""):
        self.override = (state, title, body, time.time() + seconds)
        self.render()

    def render(self):
        """The resting face: overrides first, then what the busiest Claude session is doing.
        Muted, a touch board shows the mic off itself (frame "m"): he still shows his work, only never listens."""
        with self.state_lock:
            now = time.time()
            if self.holding or self.ask or self.choice or self.talking.is_set():
                return
            if now < self.follow_until and not self.muted:
                return self.face("turn", "Raoul", "just talk")
            if self.override and now < self.override[3]:
                state, title, body = self.override[:3]
                return self.face(state, title, body)
            for w in self.work.values():
                if w["state"] in ("done", "oops") and now - w["at"] > 12:
                    w["state"] = "idle"
            busy = [w for w in self.work.values() if w["state"] != "idle" and now - w["at"] < 600]
            if self.muted and not CORE2:
                return self.face("muted", "Mic off", "double-press to wake")
            if busy:
                w = max(busy, key=lambda w: (w["state"] == "ask", w["at"]))
                self.last_busy = now
                return self.face(w["state"], TITLES.get(w["state"], w["state"]), w["detail"] or w["name"], w["name"])
            upcoming = self.timers and self.timers.next()
            if upcoming:  # the countdown
                return self.face("card_info", extras.clock(upcoming[0] - now), upcoming[1], time.strftime("%H:%M"))
            if self.muted:  # awake, but deaf: no wake word to offer
                return self.face("idle", "Ready", "mic off")
            if now - self.last_busy > 600:
                return self.face("sleep", "Zzz", "say Raoul to wake me", time.strftime("%H:%M"))
            if not self.sessions:
                return self.face("idle", "Ready", "no session is listening")
            self.face("idle", "Ready", "say Raoul, or touch me" if CORE2 else "say Raoul, or hold BOOT")

    def poke(self):
        self.last_busy = time.time()

    # ---- voice sessions
    def register(self, sid, name, wait=0):
        """A session takes the voice only when it starts to hear (channel or listen), not by merely existing."""
        with self.state_lock:
            new = sid not in self.sessions
            s = self.sessions.setdefault(sid, {"name": name, "inbox": queue.Queue(), "hears_until": 0})
            s["seen"] = time.time()
            starts = wait > 0 and s["hears_until"] < time.time()
            if wait > 0:
                s["hears_until"] = time.time() + wait + 5
            # a session that only reconnected must not take the voice from his own brain
            if starts and s["name"] != "home" and (sid in self.lost or time.time() - self.started < 60):
                starts = not any(x["name"] == "home" for x in self.sessions.values())
            self.lost.discard(sid)
            if starts or self.active not in self.sessions:
                self.active = sid
        return s, new

    def expire(self):
        with self.state_lock:
            gone = [k for k, s in self.sessions.items() if time.time() - s["seen"] > 40]
            for k in gone:
                del self.sessions[k]
                self.lost.add(k)
            if self.active not in self.sessions:
                # his own brain ("home") takes over when the session that had the voice is gone
                self.active = next((k for k, s in self.sessions.items() if s["name"] == "home"),
                                   next(reversed(self.sessions), None))
            for k in [k for k, w in self.work.items() if time.time() - w["at"] > 3600]:
                del self.work[k]

    def route(self, text):
        """Pick the target session; "switch to NAME" or a leading session name changes it."""
        norm = lambda s: re.sub(r"[^a-z0-9]", "", ascii_text(s).lower())
        with self.state_lock:
            words = re.sub(r"^\W*(switch to|go to|passe (?:a|sur|\u00e0))\W+", "", text, flags=re.I)
            switching = words != text
            if switching:  # his own brain answers to "home", which French ears hear otherwise
                words = re.sub(r"^\W*(?:(?:la|the) )?(maison|homme|om|home)\b", "home", words, flags=re.I)
            for k, s in self.sessions.items():
                # a session in the RAOUL folder is called like him: only an explicit "switch to raoul" means it
                if norm(s["name"]) == "raoul" and not switching:
                    continue
                if norm(s["name"]) and norm(words).startswith(norm(s["name"])):
                    self.active = k
                    if switching or norm(words) == norm(s["name"]):
                        return "switched"
            s = self.sessions.get(self.active)
        if not s:
            return "nobody"
        if s["hears_until"] < time.time():
            return "deaf"
        if s["name"] == "home" and CORE2:  # a turn of his own brain on the board's Raoul: counted, never its words
            self.board_stats.begin()
        s["inbox"].put(text)
        self.owed[s["name"]] = time.time()
        return s["name"]

    def next_session(self):
        with self.state_lock:
            ids = list(self.sessions)
            name = "Nobody"
            if ids:
                self.active = ids[(ids.index(self.active) + 1) % len(ids) if self.active in ids else 0]
                name = self.sessions[self.active]["name"]
        self.chime("switch")
        self.show_for(2.5, "wave", name, "now listening to you" if ids else "no session yet")

    # ---- Claude Code hooks
    def mirror(self, e):
        """Show the same activity on a second Raoul (RAOUL_MIRROR)."""
        if os.environ.get("RAOUL_MIRROR"):
            threading.Thread(target=peer_post, args=("/event", e), daemon=True).start()

    def event(self, e):
        sid = e.get("session_id") or "?"
        name = e.get("hook_event_name", "")
        folder = os.path.basename(str(e.get("cwd") or "")) or "claude"
        finished = False
        if os.environ.get("RAOUL_SESSIONS"):  # opt-in: anyone in earshot can ask about them
            self.remember_exchange(sid, folder, e)
        ask = self.ask
        if ask and ask.get("sid") == sid and (name in ("Stop", "SessionEnd", "UserPromptSubmit") or (
                name in ("PostToolUse", "PostToolUseFailure")
                and (e.get("tool_name"), e.get("tool_input")) == ask.get("call"))):
            ask["event"].set()  # answered at the keyboard: take the question off the screen
        with self.state_lock:
            if name == "SessionEnd":
                self.work.pop(sid, None)
            else:
                w = self.work.setdefault(sid, {"name": folder, "state": "idle", "detail": "", "at": 0, "since": 0})
                tool, args = e.get("tool_name", ""), e.get("tool_input") or {}
                detail = args.get("description") or os.path.basename(str(args.get("file_path") or "")) \
                    or args.get("pattern") or ""
                if name == "PreToolUse" and tool in ("Agent", "Task"):  # its description, for when the agent starts
                    w["briefs"] = (w.get("briefs", []) + [(args.get("subagent_type") or "general-purpose",
                                                          args.get("description") or "")])[-8:]
                elif name == "SubagentStart":
                    kind, briefs = e.get("agent_type") or "agent", w.get("briefs", [])
                    brief = next((b for b in briefs if b[0] == kind), None)
                    if brief:
                        briefs.remove(brief)
                    w.setdefault("agents", {})[e.get("agent_id")] = (kind, brief[1] if brief else "", time.time())
                elif name == "SubagentStop":
                    w.get("agents", {}).pop(e.get("agent_id"), None)
                if name == "UserPromptSubmit":
                    w.update(state="think", detail="", since=time.time())
                elif name == "PreToolUse" and not own_tool(tool):
                    w.update(state=TOOL_FACE.get(tool, "think"), detail=str(detail)[:52])
                elif name == "PostToolUse" and w["state"] != "idle":
                    w.update(state="think", detail="")
                elif name == "PostToolUseFailure":
                    w.update(state="oops", detail=tool)
                elif name == "Notification" and "permission" in str(e.get("message", "")).lower():
                    w.update(state="ask", detail="waiting at the keyboard")
                elif name == "Stop":
                    finished = bool(w["since"]) and time.time() - w["since"] > 30
                    w.update(state="done", detail=w["name"])
                w["at"] = time.time()
        # safety net: asked by voice, finished without calling say -> read the answer out
        if name == "Stop" and time.time() - self.owed.pop(folder, 0) < 900:
            reply = str(e.get("last_assistant_message") or "").split("Jar note:")[0]
            reply = speakable(reply)
            if len(reply) > 320:
                reply = reply[:320].rsplit(" ", 1)[0] + "... the rest is on your screen."
            if TEST:
                print("said:", ascii_text(reply), flush=True)
            if reply:
                threading.Thread(target=self.say, args=(reply,), daemon=True).start()
        if finished:
            self.chime("done")
            self.react("done")
        if name == "PostToolUseFailure":
            self.react("oops")
        if name == "Notification" and "permission" in str(e.get("message", "")).lower():
            timer = threading.Timer(LATE_SECONDS, self.still_waiting, (sid,))
            timer.daemon = True
            timer.start()
        if name == "Stop" and CORE2 and self.board.connected.is_set():
            try:  # a touch board sees the session finish before its face says done: the envelope comes first
                self.send_overview()
            except RuntimeError:
                pass
        self.render()

    history = {}  # id -> (folder, when, the last things said), in memory only

    def remember_exchange(self, sid, folder, e):
        who, field, most = {"UserPromptSubmit": ("user", "prompt", 500),
                            "Stop": ("claude", "last_assistant_message", 1200)}.get(e.get("hook_event_name"), ("", "", 0))
        text = str(e.get(field) or "").split("Jar note:")[0].strip()
        if not text:
            return
        with self.state_lock:
            said = self.history.get(sid, (None, None, []))[2]
            self.history = {**self.history, sid: (folder, time.time(), (said + [f"{who}: {text[:most]}"])[-6:])}
            while len(self.history) > 6:  # the sessions that spoke last
                del self.history[min(self.history, key=lambda k: self.history[k][1])]

    def recent_sessions(self):
        with self.state_lock:
            latest = sorted(self.history.items(), key=lambda kv: -kv[1][1])
            return "\n\n".join(f"## project {folder} ({self.work.get(sid, {}).get('state', 'closed')}, "
                               f"{int((time.time() - at) / 60)} minutes ago)\n" + "\n".join(said)
                               for sid, (folder, at, said) in latest) or "Nothing heard from any session yet."

    # ---- permission requests
    @property
    def approve(self):
        return APPROVE_FLAG.exists()

    @approve.setter
    def approve(self, on):
        APPROVE_FLAG.write_text("") if on else APPROVE_FLAG.unlink(missing_ok=True)

    def redraw(self):
        try:
            self.last_face = None
            self.render()
        except RuntimeError:
            pass  # this board is off

    def look_here(self, tool):
        self.chime("ask")
        try:
            self.show_for(8, "ask", "Look here", f"{tool} needs you at the keyboard")
        except RuntimeError:
            pass

    def new_ask(self, e):
        return {"event": threading.Event(), "answer": None, "at": time.time(), "sid": e.get("session_id") or "?",
                "call": (e.get("tool_name"), e.get("tool_input")), "ref": e.get("raoul_ask") or secrets.token_hex(8),
                "button": False}

    def cancel_ask(self, ref):
        ask = self.ask
        if ask and ask["ref"] == ref:
            ask["event"].set()

    def ask_touch(self, e, tool, text, folder):
        """The Core2: Allow and Deny on the glass, and only when the whole request is in front of you."""
        rows = exact_rows(text)
        if rows is None or tool not in TOUCH_TOOLS or (e.get("tool_input") or {}).get("dangerouslyDisableSandbox"):
            self.look_here(tool)
            return None
        if not self.board.connected.is_set() or not self.ask_lock.acquire(blocking=False):
            return None
        try:
            ask, number = self.new_ask(e), secrets.randbits(32)
            fr = self.voice.lang == "fr"
            while not self.board.taps.empty():
                self.board.taps.get()
            self.chime("ask")
            with self.state_lock:
                self.ask = ask
                self.board.send("R", struct.pack("<I", number) + "\t".join((
                    f"{tool} ?" if fr else f"{tool}?", screen_text(folder)[:24], "Refuser" if fr else "Deny",
                    "Autoriser" if fr else "Allow", "\n".join(rows))).encode())
            while time.time() < ask["at"] + ASK_SECONDS and not ask["event"].is_set():
                try:
                    tap = self.board.taps.get(timeout=0.1)
                except queue.Empty:
                    continue
                # it must answer this very question, and not come before anyone could have read it
                if len(tap) == 5 and struct.unpack_from("<I", tap)[0] == number and time.time() > ask["at"] + 0.6:
                    ask["answer"] = "allow" if tap[4] == 1 else "deny"
                    break
            print(f"permission {tool}: {ask['answer'] or 'keyboard'} (touch) {time.strftime('%H:%M:%S')}", flush=True)
            if ask["answer"]:
                self.chime("done" if ask["answer"] == "allow" else "switch")
            return ask["answer"]
        except RuntimeError:
            return None
        finally:
            self.ask = None
            self.ask_lock.release()
            self.redraw()

    def permission(self, e):
        """Returns "allow", "deny" or None (answer at the keyboard).

        This board answers with its button, the second Raoul (if any) with its touch screen: first answer wins.
        """
        tool, args = e.get("tool_name", "?"), e.get("tool_input") or {}
        text = str(args.get("command") or args.get("file_path") or args.get("url") or json.dumps(args))
        shown = screen_text(text)
        folder = os.path.basename(str(e.get("cwd") or ""))
        camera = own_tool(tool) and tool.endswith("__see")
        if camera:  # the camera: you decide with the button
            text = shown = "Claude wants a photo"
        elif tool in ("AskUserQuestion", "ExitPlanMode") or own_tool(tool):
            return None
        if self.muted:
            return None
        if not self.approve:  # only say that you are wanted
            self.look_here(tool)
            return None
        if CORE2:
            return self.ask_touch(e, tool, text, folder)
        # never approve what cannot be read in full
        button = self.board.connected.is_set() and len(text) <= ASK_CHARS and "\n" not in text \
            and shown == text and len(textwrap.wrap(shown, 26)) <= 2
        peer = bool(os.environ.get("RAOUL_MIRROR"))
        if not button and not peer:
            self.look_here(tool)
            return None
        if not self.ask_lock.acquire(blocking=False):
            return None
        ask = self.new_ask(e)
        ask["button"] = button
        try:
            self.ask = ask
            if peer:
                def touch():
                    got = peer_post("/permission", {**e, "raoul_ask": ask["ref"]}, ASK_SECONDS + 4)
                    decision = (got or {}).get("decision")
                    if decision in ("allow", "deny") and not ask["event"].is_set():
                        ask["answer"] = decision
                        ask["event"].set()
                    elif not button:  # nobody else can answer
                        ask["event"].set()

                threading.Thread(target=touch, daemon=True).start()
            try:
                self.chime("ask")
                with self.state_lock:
                    if button:
                        self.face("approve", "Photo?" if camera else f"{tool}?"[:18], shown,
                                  f"{folder[:10]}: 2x=yes hold=no", ASK_SECONDS, force=True)
                    else:
                        self.face("ask", "Look here", f"{tool} needs you at the keyboard", force=True)
            except RuntimeError:
                pass  # this board is off: the other one may still answer
            ask["event"].wait(ASK_SECONDS)
            print(f"permission {tool}: {ask['answer'] or 'keyboard'} {time.strftime('%H:%M:%S')}", flush=True)
            return ask["answer"]
        finally:
            self.ask = None
            self.ask_lock.release()
            if peer:
                threading.Thread(target=peer_post, args=("/cancel-ask", {"ref": ask["ref"]}), daemon=True).start()
            self.redraw()

    # ---- sound out
    def stream(self, pcm, pages=()):
        """Send audio slightly ahead of real time; pages = [(at_seconds, text)] subtitles."""
        pcm = (np.frombuffer(pcm, np.int16) * min(1.0, self.volume)).astype(np.int16).tobytes()
        start, step, pages = time.time(), 2048, list(pages)
        length = len(pcm) / (2 * RATE)
        off = 0
        while time.time() - start < length + 0.25:
            if self.stop_talking.is_set():
                self.board.send("Q")
                return
            while pages and time.time() - start >= pages[0][0]:
                self.face("speak", "Raoul", pages.pop(0)[1])
            if off < len(pcm) and off / (2 * RATE) - (time.time() - start) < 0.3:
                self.board.send("P", pcm[off:off + step])
                off += step
            else:
                time.sleep(0.02)

    def hush(self):
        self.stops += 1  # first: say() looks at it after clearing the event
        self.stop_talking.set()
        self.follow_until = 0

    def chime(self, name):
        if self.muted and name != "mute":
            return

        def play():
            with self.io_lock:
                self.stop_talking.clear()
                self.mute_until = time.time() + 3
                try:
                    pcm = sounds.get(name)
                    if (getattr(self.board, "on_card", lambda: None)() or {}).get(name) == len(pcm):
                        self.board.send("J", name.encode())  # the board plays it from its card
                        end = time.time() + len(pcm) / (2 * RATE) + 0.25
                        while time.time() < end and not self.stop_talking.is_set():
                            time.sleep(0.02)
                        if self.stop_talking.is_set():
                            self.board.send("Q")
                    else:
                        self.stream(pcm)
                except RuntimeError:
                    pass
                self.mute_until = time.time() + 0.25

        threading.Thread(target=play, daemon=True).start()

    def say(self, text, lang=None, follow=True, since=None):
        """since (/say only): the value of self.stops this text belongs to; stopped since then, it stays unsaid."""
        text = speakable(text)
        if not text or since not in (None, self.stops):
            return
        pcm = self.voice.synth(text, lang)
        seconds = len(pcm) / (2 * RATE)
        words = textwrap.wrap(screen_text(expression.strip(text)), 26)
        chunks = ["\n".join(words[i:i + 2]) for i in range(0, len(words), 2)] or [""]
        total, at, pages = sum(map(len, chunks)) or 1, 0.0, []
        for c in chunks:  # subtitle pages follow the voice
            pages.append((at, c))
            at += seconds * len(c) / total
        self.last_said = (text, lang)
        while self.holding and not self.quit.is_set():  # never over someone holding the button
            time.sleep(0.05)
        with self.io_lock:
            self.stop_talking.clear()
            if since not in (None, self.stops):  # stopped while the words were being made into sound
                return
            self.talking.set()
            self.follow_until = 0
            self.poke()
            try:
                self.face("speak", "Raoul", chunks[0])
                self.stream(pcm, pages)
            finally:
                self.mute_until = time.time() + 0.35
                self.talking.clear()
                self.override = None
                if follow and not self.stop_talking.is_set() and not self.muted:
                    self.follow_until = time.time() + FOLLOW_UP
                self.render()

    # ---- the eye
    def see(self, full=False, caption="What I see"):
        if CORE2:
            raise RuntimeError("this Raoul has no camera")
        with self.io_lock:
            self.stop_talking.clear()
            self.talking.set()  # nothing else touches the screen or listens meanwhile
            try:
                self.poke()
                self.refused, self.countdown = False, True
                self.face("look", "Smile!", "BOOT to refuse")
                self.stream(sounds.get("count"))
                self.countdown = False
                if self.refused:
                    raise RuntimeError("the user refused the photo with the button")
                while not self.board.images.empty():
                    self.board.images.get()
                self.board.send("S", bytes([full]))
                jpg = self.board.images.get(timeout=25)
                if jpg[:2] != b"\xff\xd8":
                    raise RuntimeError("the camera returned no picture")
                self.stream(sounds.get("shutter"))
                img = Image.open(BytesIO(jpg))
                if ROTATE:
                    img = img.rotate(ROTATE, expand=True)
                    out = BytesIO()
                    img.save(out, "JPEG", quality=92)
                    jpg = out.getvalue()
                shots = HERE / "shots"
                shots.mkdir(exist_ok=True)
                path = shots / time.strftime("%Y%m%d-%H%M%S.jpg")
                path.write_bytes(jpg)
                small = Image.new("RGB", (200, 150))
                thumb = img.convert("RGB")
                thumb.thumbnail((200, 150))
                small.paste(thumb, ((200 - thumb.width) // 2, (150 - thumb.height) // 2))
                a = np.asarray(small, np.uint16)
                rgb565 = ((a[..., 0] >> 3) << 11 | (a[..., 1] >> 2) << 5 | a[..., 2] >> 3).astype(">u2").tobytes()
                for off in range(0, len(rgb565), 2000):  # paced: the board must keep up
                    self.board.send("G", struct.pack("<I", off) + rgb565[off:off + 2000])
                    time.sleep(0.012)
            finally:
                self.countdown = False
                self.talking.clear()
                self.mute_until = time.time() + 0.3
                self.last_face = None
        self.show_for(6, "photo", caption)
        return path

    # ---- a question with choices
    def show_choice(self):
        c = self.choice
        if c:
            self.face("ask", "Choose", c["options"][c["at"]],
                      f"{c['at'] + 1}/{len(c['options'])}  2x=pick", force=True)

    def choose(self, question, options, lang=None):
        """Read the question and choices, then wait for the button or a spoken answer. None if neither."""
        options = [str(o)[:52] for o in options][:6]
        if len(options) < 2:
            raise ValueError("give at least two options")
        if not self.ask_lock.acquire(timeout=1):
            raise RuntimeError("Raoul is already asking something")
        try:
            stops = self.stops
            self.say(f"{question} {'. '.join(options)}.", lang, follow=False)
            self.stops = stops  # cutting the reading short is not "be quiet": the rest of the answer still comes
            choice = {"options": options, "at": 0, "event": threading.Event(), "answer": None}
            with self.state_lock:
                self.choice = choice
            self.show_choice()
            choice["event"].wait(30)
            return choice["answer"]
        finally:
            self.choice = None
            self.ask_lock.release()
            self.render()

    def pick(self, text):
        """Match speech against the choices: by words, or by number."""
        c = self.choice
        norm = lambda s: " ".join(re.findall(r"[a-z0-9]+", ascii_text(s).lower()))
        said = norm(characters.wake_pattern(self.character).sub("", text))
        numbers = [("one", "first", "un", "premier", "premiere", "1"), ("two", "second", "deux", "deuxieme", "2"),
                   ("three", "third", "trois", "troisieme", "3"), ("four", "fourth", "quatre", "4"),
                   ("five", "cinq", "5"), ("six", "6")]
        for i, option in enumerate(c["options"]):
            word = norm(option)
            short = set(said.split()) - {"the", "number", "option", "le", "la", "numero", "one"}
            if said and (word and word in said or short & set(numbers[i]) or said in numbers[i]):
                c["answer"] = option
                c["event"].set()
                return True
        return False

    # ---- who is on the screen
    character = "raoul"
    sent_look = (None, 0.0)  # what was last sent to the board, and when

    def wear(self, key):
        self.character = key
        if hasattr(self.voice, "wear"):
            self.voice.wear(key)

    arriving = None  # whose look is on its way to the board; they introduce themselves once it is there

    def introduce(self, key):
        name, fr = characters.name_of(key, self.voice.lang), self.voice.lang == "fr"
        sign = characters.CAST[key]["sign"]
        self.say(f"[{sign}] C'est moi, {name}." if fr else f"[{sign}] {name} here.", follow=False)

    def set_character(self, key):
        fr = self.voice.lang == "fr"
        if key == self.arriving:
            return self.say("J'arrive, encore un instant." if fr else "Nearly there, one moment.", follow=False)
        worn = re.search(r" char=([0-9a-f]+)", self.board.status)
        slow = bool(worn) and key != "raoul" and worn[1] != characters.board_id(key)
        if slow:  # said by the one still on the screen
            self.say("Je me change, une demi-minute." if fr else "Changing, give me half a minute.", follow=False)
        self.arriving = key if slow else None
        self.wear(key)
        self.save_settings()
        self.sent_look = (None, 0.0)
        print("character:", key, flush=True)
        if not slow:
            self.introduce(key)

    def wake_match(self, text):
        return characters.wake_pattern(self.character).match(text)

    def dress(self):
        """Send the look to a board that wears another one. Old firmware reports none, and is left alone."""
        worn = re.search(r" char=([0-9a-f]+)", self.board.status)
        if not worn or self.holding or self.ask or self.choice or self.talking.is_set():
            return
        key = self.character
        want = characters.board_id(key)
        if worn[1] == want or (self.sent_look[0] == want and time.time() - self.sent_look[1] < 120):
            return
        self.sent_look = (want, time.time())

        def send():
            data = characters.package(key) or b""
            try:
                with self.io_lock:
                    if data:
                        self.show_for(90, "think", characters.name_of(key, self.voice.lang), "getting ready...")
                    for off in range(0, max(len(data), 1), 4096):
                        self.board.send("C", struct.pack("<II", off, len(data)) + data[off:off + 4096])
                        if isinstance(getattr(self.board, "link", None), UsbLink):
                            self.board.caught_up()  # a cable does not make us wait: what it cannot keep is lost
                    print(f"look sent: {key}, {len(data) // 1024} KB", flush=True)
            except RuntimeError as e:
                print("the look did not get through:", e, flush=True)
            else:
                if self.arriving == key:
                    self.arriving, self.override = None, None
                    self.introduce(key)
            finally:
                self.override = None

        threading.Thread(target=send, daemon=True).start()

    reacted = {}

    def react(self, kind, wait=False):
        """A line of its own for some characters. Never over a question, and not again for a while."""
        line = characters.CAST[self.character].get(kind)
        if not line or self.ask or self.choice or time.time() - self.reacted.get(kind, 0) < REACT_EVERY:
            return
        self.reacted = {**self.reacted, kind: time.time()}
        text = line[1 if self.voice.lang == "fr" else 0]
        if wait:
            self.say(text, self.voice.lang, follow=False)
        else:
            threading.Thread(target=self.say, args=(text, self.voice.lang), kwargs={"follow": False}, daemon=True).start()

    def still_waiting(self, sid):
        with self.state_lock:
            waiting = self.work.get(sid, {}).get("state") == "ask"
        if waiting:
            self.react("late")

    last_heard = ("", 0.0)

    def heard_again(self, text):
        """The same words twice in a few minutes."""
        said = characters.plain(text)
        again = bool(said) and said == self.last_heard[0] and time.time() - self.last_heard[1] < 180
        self.last_heard = (said, time.time())
        return again

    # ---- things Raoul answers by himself
    def local_command(self, text):
        t = ascii_text(text).lower().strip(" .!?")
        fr = self.voice.lang == "fr"
        to = re.fullmatch(r"(?:(?:can you |peux[- ]tu )?(?:speak|talk|switch to|answer in|in|by|en|par(?:le[rz]?)?|passe en|reponds en)"
                          r"(?: the| en| le| l')? ?)(english|anglais|french|francais)(?: please| s'il te plait)?", t)
        if to:
            self.voice.lang = "en" if to.group(1) in ("english", "anglais") else "fr"
            print("language:", self.voice.lang, flush=True)
            self.send_settings()
            self.say("Okay, I'm listening in English." if self.voice.lang == "en" else "D'accord, je t'écoute en français.",
                     self.voice.lang)
        elif characters.asked_for(text):
            self.set_character(characters.asked_for(text))
        elif characters.unknown_name(text):
            names = ", ".join(characters.name_of(k, self.voice.lang) for k in characters.CAST)
            self.say(f"Qui ça ? Je peux devenir {names}." if fr else f"Who? I can be {names}.", follow=False)
        elif re.fullmatch(r"(who can you (be|become)|which characters.*|quels personnages.*|qui peux tu (etre|devenir))", characters.plain(text)):
            names = ", ".join(characters.name_of(k, self.voice.lang) for k in characters.CAST)
            self.say(f"Je peux être {names}." if fr else f"I can be {names}.")
        elif re.fullmatch(r"(do your (sound|noise|thing)|make your (sound|noise)|fais ton (bruit|cri|truc)|miaule|siffle)", characters.plain(text)):
            self.say(f"[{characters.CAST[self.character]['sign']}]", follow=False)
        elif re.fullmatch(r"(what time is it|what's the time|quelle heure est.?il|il est quelle heure)", t):
            self.say(f"Il est {time.strftime('%H heures %M')}." if fr else f"It is {time.strftime('%H:%M')}.")
        elif re.fullmatch(r"(stop|quiet|shut up|tais[- ]toi|silence|chut)", t):
            self.hush()
            self.override = None
            self.render()
        elif re.fullmatch(r"(mute|stop listening|arrete d'ecouter|coupe le micro)", t):
            self.set_muted(True)
        elif re.fullmatch(r"(repeat( that)?|say (that|it) again|repete|redis( le| ca)?)", t):
            if self.last_said:
                self.say(*self.last_said)
            else:
                self.say("Rien a repeter." if fr else "I have not said anything yet.", follow=False)
        elif len(t) < 40 and re.search(r"\b(dance|danse|party|fais la fete)\b", t):
            self.chime("party")
            self.show_for(6, "party", "Party!", "")
        elif re.match(r"(read( me)? (a|the) note|lis([- ]moi)? (une|la) note|jar note|a note from the jar)", t):
            self.read_note()
        elif re.fullmatch(r"(approvals? off|(turn off|disable|stop) (the )?(touch |button )?approvals?|"
                          r"(desactive|coupe|arrete) (les )?(validations|approbations|autorisations))", t):
            self.approve = False  # by voice only off: back on takes hubctl.py approve on
            if self.ask:
                self.ask["event"].set()
            self.say("D'accord, plus de validations." if fr else "Approvals are off.", follow=False)
        elif intercom_message(text):
            self.send_message(intercom_message(text))
        elif CORE2 and weather.weather_command(text):
            self.ask_weather(*weather.weather_command(text))
        elif CORE2 and tile_command(text):
            self.edit_tiles(*tile_command(text))
        elif level_command(text):
            self.set_level(*level_command(text))
        elif re.fullmatch(r"(take a (picture|photo|selfie)|prends une (photo|image))", t):
            self.see()
        else:
            return False
        return True

    def ask_weather(self, what, city, show_only=False):
        """A forecast on the screen and in words, for the home city or any other; or a new home city."""
        lang = self.voice.lang
        fr = lang == "fr"
        if not self.weather:
            return self.say("La météo est désactivée : mets RAOUL_WEATHER=1 dans raoul.env." if fr
                            else "The weather is off: put RAOUL_WEATHER=1 in raoul.env.", follow=False)
        try:
            if what == "set":  # the new home: remembered, then shown like any forecast
                place = self.weather.find(city, lang)
                if not place:
                    return self.say(f"Je ne trouve pas {city}." if fr else f"I can't find {city}.", follow=False)
                self.weather.remember(place)
                self.weather_at, self.weather_line = 0.0, ""
            home = self.weather.home()
            place = self.weather.find(city, lang) if city and what != "set" else home
            if not place:
                return self.say(f"Je ne trouve pas {city}." if fr else f"I can't find {city}.", follow=False)
            data = self.weather.forecast(place, fresh=what in ("set", "refresh"))
            if what in ("set", "refresh"):  # the clock's line follows at once
                self.weather_line, self.weather_at, self.tiled = self.weather.current_of(data, lang) if place == home else self.weather_line, time.time(), None
        except (OSError, ValueError, KeyError):
            return self.say("Je n'arrive pas à joindre la météo." if fr else "I can't reach the weather.", follow=False)
        fit = lambda s, most: screen_text(on_screen(" ".join(str(s).split()), lang))[:most]
        if CORE2:
            self.board.send("Z", self.weather.scene(place, data, lang, fit))
        if not show_only:
            said = self.weather.sentence(place, data, lang, place != home)
            if what == "set":
                said = (f"D'accord, j'habite à {place[0]}. " if fr else f"Okay, home is {place[0]}. ") + said
            self.say(said, follow=False)

    def edit_tiles(self, what, name):
        fr = self.voice.lang == "fr"
        if not self.house:
            return self.say("Home Assistant n'est pas relié." if fr else "Home Assistant is not linked.", follow=False)
        try:
            result, names = self.house.edit(what == "add", name)
        except OSError:
            result, names = "none", []
        said = {
            "done": (f"{names[0] if names else ''} est ajouté à l'écran maison." if what == "add" else f"{names[0] if names else ''} est retiré de l'écran maison.",
                     f"{names[0] if names else ''} added to the home screen." if what == "add" else f"{names[0] if names else ''} removed from the home screen."),
            "none": (f"Je ne trouve pas {name} dans la maison.", f"I can't find {name} in the house."),
            "absent": (f"{name} n'est pas sur l'écran maison.", f"{name} is not on the home screen."),
            "already": ("C'est déjà sur l'écran maison.", "It is already on the home screen."),
            "full": ("L'écran maison est plein : retire d'abord une tuile.", "The home screen is full: remove a tile first."),
            "many": (f"Lequel ? {', '.join(names)}.", f"Which one? {', '.join(names)}."),
        }[result]
        self.tiled = None  # shown again at once
        self.say(said[0] if fr else said[1], follow=result == "many")

    brightness = 80  # percent

    def set_level(self, what, to):
        fr = self.voice.lang == "fr"
        now = round(self.volume * 100) if what == "volume" else self.brightness
        if to == "up":
            new = min(100, round(now * 1.6) if what == "volume" else now + 20)
        elif to == "down":
            new = max(15, round(now / 1.6)) if what == "volume" else max(10, now - 20)
        else:
            new = max(15 if what == "volume" else 10, to)
        if what == "volume":
            self.volume = new / 100
        else:
            self.brightness = new
        self.send_settings()
        self.save_settings()
        if new == now and to in ("up", "down"):
            word = ("maximum" if to == "up" else "minimum")
            return self.say(f"C'est d\u00e9j\u00e0 au {word}." if fr else f"Already at the {word}.", follow=False)
        name = ("Volume" if what == "volume" else "Luminosit\u00e9") if fr else what.capitalize()
        self.say(f"{name} \u00e0 {new} pour cent." if fr else f"{name} {new} percent.", follow=False)

    def save_settings(self):
        SETTINGS.write_text(json.dumps({"volume": round(self.volume * 100), "brightness": self.brightness,
                                        "character": self.character, "muted": self.muted}))

    def load_settings(self):
        try:
            saved = json.loads(SETTINGS.read_text())
            self.muted = bool(saved.get("muted"))
            self.volume, self.brightness = saved["volume"] / 100, saved["brightness"]
            if saved.get("character") in characters.CAST:
                self.wear(saved["character"])
        except (OSError, ValueError, KeyError):
            pass

    timers = None  # extras.Timers, set when running for real

    def announce(self, text, card, times=1):
        """Say something nobody asked for: a timer, an alert. The card stays up with it."""
        for _ in range(times):
            self.card = (*card, time.time() + 30)
            self.chime("boot")
            time.sleep(1)
            self.say(text, follow=False)
        self.show_for(20, "idle", card[1], card[2])

    def send_message(self, message):
        """Intercom: the other Raoul says it aloud. Words go one way; no microphone is opened over there."""
        fr = self.voice.lang == "fr"
        got = peer_post("/announce", {"text": message, "lang": language_of(message, self.voice.lang)})
        if got and got.get("ok"):
            self.say("C'est transmis." if fr else "Passed on.", follow=False)
        else:
            self.say("L'autre Raoul n'est pas l\u00e0." if fr else "The other Raoul is not there.", follow=False)

    def receive_message(self, message, lang=None):
        message = speakable(message)[:300]
        if not message or not self.board.connected.is_set():
            return False

        def play():
            end = time.time() + ASK_SECONDS
            while self.ask and time.time() < end:  # never cover a question waiting for an answer
                time.sleep(0.2)
            try:
                self.card = None
                self.override = ("idle", "Message", message, time.time() + 25)
                self.chime("boot")
                time.sleep(1)
                self.say(message, lang, follow=False)
            except RuntimeError:
                pass

        threading.Thread(target=play, daemon=True).start()
        return True

    def send_settings(self):
        self.board.send("V", bytes([self.brightness, self.voice.lang == "fr"]))

    # ---- a touch board's other screens: clock, sessions, settings
    def greeted(self):
        self.shown, self.timed, self.tiled, self.shown_mic = None, 0.0, None, None
        self.send_settings()
        threading.Thread(target=self.sync_card, daemon=True).start()

    def sync_card(self):
        """The chimes the board's SD card lacks are copied onto it; from then on the board plays them itself."""
        have = self.board.on_card() if CORE2 else None
        if have is None or not self.card_lock.acquire(blocking=False):
            return
        try:
            for name in sounds.TUNES:
                pcm = sounds.get(name)
                if name in ("count", "shutter") or have.get(name) == len(pcm):
                    continue
                for off in range(0, len(pcm), 4096):
                    self.board.send("D", bytes([off > 0]) + name.encode() + b"\0" + pcm[off:off + 4096])
                    time.sleep(0.03)
            if self.weather:  # the pictures of the forecast
                icons = self.board.on_card("ico") or {}
                for name in weather.ICONS:
                    pic = weather.icon_file(name)
                    if icons.get(name) == len(pic):
                        continue
                    for off in range(0, len(pic), 4096):
                        self.board.send("D", bytes([off > 0]) + b"icons/" + name.encode() + b"\0" + pic[off:off + 4096])
                        time.sleep(0.03)
            self.board.send("?")
        finally:
            self.card_lock.release()

    def show_card(self, card):
        """A whiteboard card on a touch board (hub/whiteboard.py, firmware_core2/src/board.h): the card ('W'), then
        its pictures in pieces ('w'), paced as the other bulk sends are, from a thread: the answer comes once the card
        is sent. Nothing else changes: a conversation, the face and the mic go on. Its notes say what it gave up to fit."""
        frame = card.encode()
        pieces = list(card.image_chunks())
        with self.board_lock:  # a replaced card's pictures stop before its successor goes out
            turn = self.board_turns[card.id] = self.board_turns.get(card.id, 0) + 1
            self.board.send("W", frame)
            self.keep_acts(card)
        if pieces:
            threading.Thread(target=self.send_pictures, args=(card.id, turn, pieces), daemon=True).start()
        print(f"board card {card.id} \"{ascii_text(card.header)}\": {len(frame)} bytes, {len(pieces)} picture pieces, "
              f"{len(card.notes)} notes {time.strftime('%H:%M:%S')}", flush=True)
        return {"id": card.id, "bytes": len(frame), "notes": list(card.notes)}

    def card_pictures(self, card):
        """The pictures a card from the brain asks for, made image blocks before the card is sent (it needs their
        sizes): its web links fetched by webimage, all at once within webimage.DEADLINE (about 8 s, so the
        answer to POST /board may wait that long), its price histories (market.py, side by side with the pictures,
        same deadline) and the camera's latest photo. One that cannot be had is left out, with a note that says why.
        Returns what the brain is told about each chart drawn: the figures it can speak."""
        waiting = card.waiting()
        quotes, got_q = [b for b in waiting if b["source"] == "quote"], {}
        worker = threading.Thread(target=lambda: got_q.update(r=self.fetch_quotes([b["quote"] for b in quotes])),
                                  daemon=True)
        if quotes:
            worker.start()
        web = [b for b in waiting if b["source"] == "web"]
        got = self.fetch_images([b["url"] for b in web]) if web else []
        for b, (im, why) in zip(web, got):
            card.resolve(b, im, why)
        facts = []
        if quotes:
            worker.join(market.DEADLINE + 1)
            for b, (s, why) in zip(quotes, got_q.get("r") or [(None, market.TIMED_OUT)] * len(quotes)):
                im = None
                if s:
                    try:
                        im, b["caption"] = market.picture(s, b["kind"], b["caption"])
                        facts.append(market.line(s))
                    except Exception:
                        im, why = None, "the chart could not be drawn"
                card.resolve(b, im, why)
        for b in waiting:
            if b["source"] == "photo":
                card.resolve(b, *self.latest_photo())
        return facts

    def latest_photo(self):
        """(the latest photo see() took, fitted to a card's picture, None) or (None, why not)."""
        try:
            shots = sorted(p for p in self.photo_dir.glob("*.jpg") if re.fullmatch(r"\d{8}-\d{6}\.jpg", p.name))
        except OSError:
            shots = []
        if not shots:
            return None, "no photo yet"
        try:
            return webimage.picture(shots[-1].read_bytes()), None
        except (OSError, webimage.Refused):
            return None, "the last photo could not be read"

    def send_pictures(self, cid, turn, pieces):
        """A whiteboard card's pictures, piece by piece; they stop if a card with the same id is sent meanwhile (its
        pieces would land in the new card) or the board goes away."""
        for piece in pieces:
            time.sleep(0.03)
            with self.board_lock:
                if self.board_turns.get(cid) != turn:
                    return
                try:
                    self.board.send("w", piece)
                except RuntimeError:
                    return

    # ---- a whiteboard card's chips: a tap on one that does something comes as E "chip <card> <n>"
    CHIP_CARDS, CHIP_GAP = 5, 0.4  # the cards whose acts are kept; seconds between two taps taken

    def keep_acts(self, card):
        """The acts of a card just sent, by its id (the same id: the new card's), for the last CHIP_CARDS cards.
        The board has only "the hub's" for them: what a tap does is looked up here. Called with board_lock held."""
        self.card_acts.pop(card.id, None)
        self.card_acts[card.id] = (whiteboard.clock_label(card.header), card.chip_acts())
        while len(self.card_acts) > self.CHIP_CARDS:
            del self.card_acts[next(iter(self.card_acts))]

    def chip_tapped(self, text):
        """A chip tapped on the board: its act, found among the kept cards' (never words from the board), done: a
        timer, a one-off alarm or a pomodoro's focus on the board's Clock app (frame 'k': what, its minutes or HH:MM,
        the card's title as its name, then the card and the chip, for the board to tick it), or words to his own brain
        as if they were said (ask). Silent, but for the brain's answer to an ask. An unknown card or chip, one the
        board does itself, or a tap within CHIP_GAP of the last one taken: nothing, one line in the log."""
        m = re.fullmatch(r"chip ([0-9]{1,5}) ([0-9]{1,3})", text)
        with self.board_lock:
            label, acts = self.card_acts.get(int(m[1]), ("", [])) if m else ("", [])
            n = int(m[2]) if m else -1
            act = acts[n] if 0 <= n < len(acts) else None
            kind, _, arg = (act or "").partition(":")
            if kind not in whiteboard.HUB_ACTS:
                return print(f"chip: {ascii_text(text)[:40]!r} is no hub act of a card kept, ignored", flush=True)
            if time.monotonic() - self.chip_at < self.CHIP_GAP:
                return print("chip: tapped again too soon, ignored", flush=True)
            self.chip_at = time.monotonic()
        print(f"chip {m[1]} {n}: {kind}", flush=True)
        if kind == "ask":
            return self.ask_brain(arg)
        try:
            self.board.send("k", "\t".join((kind, arg, label if kind != "pomodoro" else "", m[1], str(n))).encode())
        except RuntimeError as e:
            print("chip:", e, flush=True)

    def ask_brain(self, words):
        """Words to his own brain ("home") as if the user had said them, and only to it: never a command of the hub's,
        never another session (the words are the model's own, from a card)."""
        with self.state_lock:
            s = next((s for s in self.sessions.values() if s["name"] == "home"), None)
        if not s:
            return self.say("No Claude session is connected.", "en", follow=False)
        if s["hears_until"] < time.time():
            return self.say("That session is not listening. Ask it to listen.", "en", follow=False)
        self.poke()
        self.override = None
        if CORE2:  # a turn of his own brain, counted as one said to it is (never its words)
            self.board_stats.begin()
        s["inbox"].put(words)
        self.owed[s["name"]] = time.time()
        self.chime("sent")
        self.show_for(30, "think", "Sent!", words)

    def overview(self):
        """"volume, timer end, timer label", then a row per session and per agent under it: depth, state, name,
        activity, since, and the session's colour number (on its agents too). Times are local."""
        local = lambda t: int(t + time.localtime(t).tm_gmtoff) if t else 0
        lang = getattr(self.voice, "lang", "en")
        fit = lambda s, most: screen_text(on_screen(" ".join(str(s).split()), lang))[:most]
        upcoming = self.timers and self.timers.next()
        lines = [f"{round(self.volume * 100)}\t{local(upcoming[0]) if upcoming else 0}\t"
                 f"{fit(upcoming[1], 24) if upcoming else ''}"]
        listed = []
        with self.state_lock:
            if self.demo is not None and time.time() - self.demo >= DEMO_SECONDS:
                self.end_demo()
            if self.demo is not None:  # made-up rows for a while; the hub's own sessions stay as they are
                self.listed = []
                return "\n".join((lines + self.demo_rows(time.time() - self.demo, local))[:17])
            self.colour_sessions()
            busy = lambda w: w["state"] not in ("idle", "done")
            for sid, w in sorted(self.work.items(), key=lambda kv: (kv[1]["state"] != "ask", not busy(kv[1]), -kv[1]["at"])):
                agents = w.get("agents", {})
                what = on_screen(TITLES.get(w["state"], "Ready"), lang)
                if w["detail"] and w["detail"] != w["name"]:
                    what += " - " + on_screen(w["detail"], lang)
                if agents:
                    what = f"{len(agents)} agent{'s' if len(agents) > 1 else ''} - {what}"
                since = (w["since"] or w["at"]) if busy(w) else w["at"]
                lines.append(f"0\t{w['state']}\t{fit(w['name'], 24)}\t{fit(what, 44)}\t{local(since)}\t{w['hue']}")
                listed.append(sid)
                for kind, brief, at in agents.values():
                    lines.append(f"1\tagents\t{fit(kind.split(':')[-1], 14)}\t{fit(brief, 30)}\t{local(at)}\t{w['hue']}")
                    listed.append(sid)
        self.listed = listed[:16]
        return "\n".join(lines[:17])

    def colour_sessions(self):
        """Each session keeps one number for its whole life, the lowest no other session has: the touch board's face
        shows it as a colour (number % 6) and knows the session by it. Called with state_lock held."""
        taken = {w["hue"] for w in self.work.values() if "hue" in w}
        for w in self.work.values():
            if "hue" not in w:
                w["hue"] = next(n for n in range(len(self.work) + 1) if n not in taken)
                taken.add(w["hue"])

    # ---- the demo: made-up sessions on a touch board's rows, to try its swarm without real work
    def start_demo(self, scenario="swarm", at=None):
        """Starts (again, if one runs) the scripted rows, or ends them at once with "stop". at: its start time."""
        if scenario == "stop":
            return self.end_demo()
        if scenario != "swarm":
            raise ValueError("scenario: swarm or stop")
        with self.state_lock:
            self.demo_wake.set()  # a demo already running: its timer goes, this one replaces it
            self.demo, self.demo_hues, self.demo_wake = time.time() if at is None else at, {}, threading.Event()
            self.demo_runs += 1
            run, wake, left = self.demo_runs, self.demo_wake, self.demo + DEMO_SECONDS - time.time()
        print("demo started", flush=True)
        threading.Thread(target=lambda: wake.wait(max(left, 0)) or self.end_demo(run), daemon=True).start()

    def end_demo(self, run=None):
        """The real rows again. run: only that demo (a timer must not end a newer one)."""
        with self.state_lock:
            if self.demo is None or run not in (None, self.demo_runs):
                return
            self.demo = None
            self.demo_wake.set()
        print("demo ended", flush=True)

    def demo_rows(self, t, local):
        """The demo's rows t seconds after its start, in the overview's format. Called with state_lock held."""
        rows = []
        for sid, state, agents, born, ends in DEMO_SWARM:
            if born <= t < ends + DEMO_DONE_FOR:
                rows.append((sid, "done" if t >= ends else state, 0 if t >= ends else agents, born))
        present = {r[0] for r in rows}
        for sid in [s for s in self.demo_hues if s not in present]:
            del self.demo_hues[sid]
        for sid, *_ in rows:  # as colour_sessions: the lowest number no other session holds
            if sid not in self.demo_hues:
                held = set(self.demo_hues.values())
                self.demo_hues[sid] = next(n for n in range(len(self.demo_hues) + 1) if n not in held)
        out = []
        for sid, state, agents, born in sorted(rows, key=lambda r: (r[1] == "done", -r[3])):
            hue, since = self.demo_hues[sid], local(self.demo + born)
            what = on_screen(TITLES.get(state, "Ready"), getattr(self.voice, "lang", "en"))
            if agents:
                what = f"{agents} agent{'s' if agents > 1 else ''} - {what}"
            out.append(f"0\t{state}\tdemo-{sid}\t{what}\t{since}\t{hue}")
            out += [f"1\tagents\thelper-{k + 1}\tdemo work\t{since}\t{hue}" for k in range(agents)]
        return out

    def send_overview(self):
        """The sessions and agents to a touch board, when they have changed."""
        msg = self.overview()
        if msg != self.shown:
            self.board.send("O", msg.encode()[:4000])
            self.shown = msg

    def show_mic(self):
        """The quick settings of a touch board show the mic: "m", 1 when it is off, sent when that changes."""
        if self.muted != self.shown_mic:
            self.board.send("m", bytes([self.muted]))
            self.shown_mic = self.muted

    def screens(self):
        if not CORE2:
            return
        now = time.time()
        if now - self.timed > 600:
            self.timed = now
            self.board.send("N", struct.pack("<I", int(now + time.localtime(now).tm_gmtoff)))
        self.show_mic()
        self.send_overview()
        if self.house or self.weather:
            lang = getattr(self.voice, "lang", "en")
            fit = lambda s, most: screen_text(on_screen(" ".join(str(s).split()), lang))[:most]
            if self.weather and time.time() - self.weather_at > 60:  # the clock's line, asked for away from this loop
                self.weather_at = time.time()
                threading.Thread(target=lambda: setattr(self, "weather_line", self.weather.current(lang)), daemon=True).start()
            line = self.weather_line
            tiles = self.house.tiles(fit) if self.house else []
            tiled = "\n".join([line, *("\t".join(t) for t in tiles)])
            if tiled != self.tiled:
                self.board.send("T", tiled.encode()[:2000])
                self.tiled = tiled
                if not self.house:
                    return
                self.listed_house = self.house.catalog()
                chosen = {s["entity_id"] for s in self.house.picked()}
                kinds = lambda d: "t" if d in house.TOGGLES else "b" if d in house.PRESSES else "s"
                rows = [f"{int(s['entity_id'] in chosen)}\t{kinds(s['entity_id'].split('.')[0])}\t"
                        f"{fit(s['attributes'].get('friendly_name', s['entity_id']), 25)}" for s in self.listed_house]
                self.board.send("M", "\n".join(rows).encode()[:6000])

    def screen_command(self, text):
        if text == "talk":
            return self.talk()
        if text in ("mute", "unmute"):  # the mic toggle of the quick settings, as the double press does it
            if self.muted != (text == "mute"):
                self.set_muted(text == "mute")
            return
        if text in ("record", "record stop"):
            return self.record_note(text == "record")
        if text.startswith("chip "):  # a whiteboard card's chip
            return self.chip_tapped(text)
        what, _, value = text.partition(" ")
        if not value.isdigit():
            return
        n = int(value)
        if what == "tile" and self.house:
            try:
                self.house.press(n)
            except (OSError, ValueError) as e:
                print("tile:", type(e).__name__, e, flush=True)
            self.tiled = None  # shown again as the house has it
        elif what == "forecast" and self.weather:
            self.ask_weather("show", "", show_only=True)
        elif what == "pick" and self.house:
            if not self.house.pick(n, self.listed_house):
                self.show_for(3, "card_info", "Full" if self.voice.lang != "fr" else "Plein", "6 tiles at most" if self.voice.lang != "fr" else "6 tuiles au plus")
            self.tiled = None
        elif what == "volume":
            self.volume = max(10, min(100, n)) / 100
            self.save_settings()
        elif what == "bright":
            self.brightness = max(10, min(100, n))
            self.save_settings()
            self.send_settings()
        elif what == "hear" and n < len(self.listed):  # that session's last answer, if he keeps them
            if not os.environ.get("RAOUL_SESSIONS"):
                return self.show_for(4, "card_info", "Off", "session questions are off")
            said = self.history.get(self.listed[n], (None, None, []))[2]
            last = next((s[8:] for s in reversed(said) if s.startswith("claude: ")), "")
            if not last:
                return self.show_for(4, "card_info", "...", "nothing heard from it yet")
            self.say(speakable(last)[:320], follow=False)

    # ---- voice notes: the Freenove board keeps them on its SD card; the hub only hears them and sends them there
    def notes_status(self):
        """(notes on the card, not heard yet), or None when this board keeps none."""
        m = re.search(r" notes=(\d+)/(\d+)", self.board.status)
        return (int(m.group(1)), int(m.group(2))) if m else None

    def tell(self, en, fr, follow=False):
        self.say(fr if self.voice.lang == "fr" else en, follow=follow)

    def notes_request(self, asked, pcm):
        total, fresh = self.notes_status()
        kind = asked[0]
        if kind == "take":
            return self.take_note(asked[1], pcm)
        if kind == "any":
            if not total:
                return self.tell("You have no notes.", "Tu n'as aucune note.")
            if not fresh:
                return self.tell(f"No new notes. You have {total}. Say: play the last note.",
                                 f"Pas de nouvelle note. Tu en as {total}. Dis : joue la dernière note.")
            self.tell(f"You have {fresh} new note{'s' * (fresh > 1)}.", f"Tu as {fresh} nouvelle{'s' * (fresh > 1)} note{'s' * (fresh > 1)}.")
            return self.board.send("n", b"play new")
        if not total:
            return self.tell("You have no notes.", "Tu n'as aucune note.")
        if kind == "play":
            at = {"last": 1, "first": total}.get(asked[1], asked[1])
            if not 1 <= at <= total:
                return self.tell(f"You have only {total} notes.", f"Tu n'as que {total} notes.")
            return self.board.send("n", f"play {at}".encode())
        if kind == "delete":
            at = {"last": "last", "open": "open", "first": str(total)}[asked[1]]
            self.board.send("n", f"delete {at}".encode())
            return self.tell("Note deleted.", "Note effacée.")
        if kind == "delete all":  # asked again, off the thread that listens: the answer is heard by it
            def confirm():
                fr = self.voice.lang == "fr"
                answer = self.choose("Tout effacer ?" if fr else "Delete all the notes?", ["Oui", "Non"] if fr else ["Yes", "No"])
                if answer in ("Yes", "Oui"):
                    self.board.send("n", b"delete all")
                    self.tell("All the notes are deleted.", "Toutes les notes sont effacées.")
            threading.Thread(target=confirm, daemon=True).start()

    def record_note(self, start):
        """The Rec button of the Notes page: everything the mic hears until Stop (or a minute) is the note."""
        if not start:
            return self.manual_stop.set()
        status = self.notes_status()
        if status is None or self.manual is not None:
            return
        if status[0] >= voicenotes.MAX_NOTES:
            self.board.send("n", b"rec done")
            return self.tell("The notes are full. Delete some first.", "Les notes sont pleines. Efface-en d'abord.")
        self.hush()
        self.manual_stop.clear()
        self.manual = bytearray()

    def recorded(self, pcm):
        """Off the thread that listens. The sound is kept at once, with "transcribing" for its words; the words are
        written down afterwards (a long note takes a while) and replace that."""
        self.board.send("n", b"rec done")
        if len(pcm) < RATE:  # under half a second
            return
        fr = self.voice.lang == "fr"
        nid = self.store_note("Transcription…" if fr else "Transcribing…", pcm)
        if nid is None:
            return
        words = " ".join(self.voice.transcribe(pcm).split())
        self.set_words(nid, words if re.search(r"\w", words) else "(sans texte)" if fr else "(no words)")

    def set_words(self, nid, words):
        if not self.card_lock.acquire(timeout=30):
            return print("note: the card is busy", flush=True)
        try:
            self.board.send("D", b"\0notet/" + nid + b"\0" + b"1" + voicenotes.clip_text(words).encode())
            self.board.caught_up()
        except RuntimeError as e:
            print("note:", e, flush=True)
        finally:
            self.card_lock.release()

    def take_note(self, words, pcm, whole=False):
        words = " ".join(str(words).split())
        if whole and re.fullmatch(r"(cancel|never ?mind|forget it|no|annule|laisse tomber|oublie|non)[ .!]*", voicenotes.plain(words).lower()):
            return self.tell("Okay, no note.", "D'accord, pas de note.")
        if not words:
            self.note_until = time.time() + 25
            return self.tell("Go ahead.", "Je t'écoute.", follow=True)
        if self.notes_status()[0] >= voicenotes.MAX_NOTES:
            return self.tell("The notes are full. Delete some first.", "Les notes sont pleines. Efface-en d'abord.")
        threading.Thread(target=self.store_note, args=(words, pcm), daemon=True).start()

    def store_note(self, words, pcm):
        """The sound, then the words (the board lists a note when its words are there), then wait until it has them."""
        nid = voicenotes.note_id(time.time() + time.localtime().tm_gmtoff).encode()
        sound = bytes(pcm[:RATE * 2 * voicenotes.MAX_SECONDS])
        text = b"1" + voicenotes.clip_text(words).encode()
        if not self.card_lock.acquire(timeout=30):
            return print("note: the card is busy", flush=True)
        try:
            for off in range(0, len(sound), 4096):
                self.board.send("D", bytes([off > 0]) + b"notes/" + nid + b"\0" + sound[off:off + 4096])
                time.sleep(0.03)
            self.board.send("D", b"\0notet/" + nid + b"\0" + text)
            self.board.caught_up()
        except RuntimeError as e:
            return print("note:", e, flush=True)
        finally:
            self.card_lock.release()
        lang = self.voice.lang
        self.chime("done")
        self.show_for(3, "card_info", "Note enregistrée" if lang == "fr" else "Note saved",
                      words[:60])
        print(f"note saved ({len(sound) // (2 * RATE)} s)", flush=True)
        return nid

    def read_note(self):
        try:
            note = random.choice(json.loads(NOTES_FILE.read_text(encoding="utf-8")))
            text = note["text"]
        except (OSError, ValueError, IndexError, KeyError):
            return self.say("The jar is empty.", "en")
        self.show_for(3, "wave", "From the jar", str(note.get("project", "")))
        time.sleep(1.2)
        self.say(text, "en")

    def set_muted(self, muted):
        self.muted, self.follow_until, self.override = muted, 0, None
        self.save_settings()  # a restart must not open a microphone that was off
        self.chime("mute" if muted else "wake")
        if CORE2:  # the screen marks the mic off itself: at once, with the face
            self.show_mic()
        self.render()

    # ---- listening
    def gesture(self, clicks, held, started=0.0):
        c = self.choice
        if c:
            if clicks >= 2:
                c["answer"] = c["options"][c["at"]]
                c["event"].set()
                self.chime("sent")
            elif clicks == 1:
                c["at"] = (c["at"] + 1) % len(c["options"])
                self.show_choice()
            return
        ask = self.ask
        if ask and (started < ask["at"] + 0.6 or not ask["button"]):
            return
        if ask:
            if clicks >= 2:
                ask["answer"] = "allow"
            elif held:
                ask["answer"] = "deny"
            ask["event"].set()
            self.chime("done" if ask["answer"] == "allow" else "switch")
        elif clicks >= 3:
            self.next_session()
        elif clicks == 2:
            self.set_muted(not self.muted)
        elif clicks == 1:
            self.hush()
            self.override = None
            self.render()

    def wake(self):
        """The wake word said alone: he answers, then the next thing said needs no wake word."""
        self.say("Oui ?" if self.voice.lang == "fr" else "Yes?")

    def talk(self):
        """The mic button on the screen: as if the wake word were said alone, cutting short whatever he was saying.
        Muted, a question waiting, or a note being recorded by hand: nothing but the face they already show."""
        if self.muted or self.ask or self.choice or self.manual is not None:
            return self.render()
        self.hush()
        self.note_until = 0.0  # a new request, not the rest of a note
        self.poke()
        threading.Thread(target=self.wake, daemon=True).start()  # not on the board's thread: saying takes a while

    def listen_forever(self):
        """Cut the mic stream into utterances: by button, or by loudness plus the wake word."""
        pre, clip = deque(maxlen=20), bytearray()
        floor, loud, quiet, recording = 200.0, 0, 0, False
        button, claps = Button(), Claps()
        early, worker = None, ThreadPoolExecutor(1)  # writes the words down while we wait out the pause
        said = queue.Queue()  # what to act on, one at a time and aside: the button is read while he speaks

        def act():
            while True:
                utterance = said.get()
                try:
                    self.heard(*utterance)
                except Exception as e:
                    print("listen error:", repr(e), flush=True)

        threading.Thread(target=act, daemon=True).start()
        while not self.quit.is_set():
            try:
                now = time.time()
                while not self.board.button.empty():
                    pressed = self.board.button.get()
                    print(f"button {'down' if pressed else 'up'} {time.strftime('%H:%M:%S')}", flush=True)
                    if pressed and self.countdown:
                        self.refused = True
                        self.stop_talking.set()
                        continue
                    if pressed:
                        button.press(now)
                        if not self.ask:
                            recording, clip = False, bytearray()
                            self.holding = True  # the press comes first, over whatever he is doing
                            if self.choice:  # pressing answers the question: the rest is still wanted
                                self.stop_talking.set()
                            else:
                                self.hush()
                            if not self.muted and not self.choice:
                                self.poke()
                                self.face("listen", "Raoul", "release to send")
                    elif button.release(now, self.ask):
                        if spoken(bytes(clip), floor):
                            said.put((bytes(clip), False, None, self.stops))
                        else:  # a slow click: just a click
                            self.holding = False
                            self.redraw()
                lost = not self.board.connected.is_set()
                if lost or button.stuck(now):  # the "button up" may never come
                    held = button.held
                    button.forget()
                    if lost:
                        recording = False
                    else:
                        clip = bytearray()
                        print("button held too long: dropped", flush=True)
                    if held:
                        self.redraw()
                self.holding = bool(button.down_at) and not self.ask
                if button.long(now, self.ask):
                    if self.ask:
                        button.down_at = None
                        self.gesture(0, True, now - 1.2)
                    elif not self.muted:
                        button.held = True
                        if self.choice:  # holding answers the question: what follows is still wanted
                            self.stop_talking.set()
                            self.follow_until = 0
                        else:
                            self.hush()
                        self.poke()
                        self.face("listen", "Raoul", "release to send")
                if clicked := button.clicked(now):
                    self.gesture(clicked[0], False, clicked[1])
                try:
                    chunk = self.board.audio.get(timeout=0.05)
                except queue.Empty:
                    continue
                if self.manual is not None:  # recording a note by hand: all of it, until Stop
                    self.manual += chunk
                    if self.manual_stop.is_set() or len(self.manual) >= voicenotes.MAX_SECONDS * 2 * RATE or lost:
                        sound, self.manual = bytes(self.manual), None
                        threading.Thread(target=self.recorded, args=(sound,), daemon=True).start()
                    continue
                if button.down_at and not self.ask and not self.muted:
                    clip += chunk
                    continue
                if self.muted or self.ask or self.talking.is_set() or time.time() < self.mute_until:
                    pre.clear()
                    claps.clear()
                    recording, loud = False, 0
                    continue
                x = np.frombuffer(chunk, np.int16).astype(np.float32)
                level = float(np.sqrt(np.mean((x - x.mean()) ** 2))) if len(x) else 0.0
                voiced = level > max(350.0, floor * 3)
                if not recording:
                    if claps.twice(level, floor, loud == 0, now, self.mute_until):  # say hello
                        pre.clear()
                        loud = 0
                        self.poke()
                        self.chime("wake")
                        print("two claps: waving", flush=True)
                        self.show_for(3, "wave", "Hello!", "I heard you clap")
                        continue
                    pre.append(chunk)
                    if not voiced:
                        floor = min(2000.0, 0.99 * floor + 0.01 * level)
                    loud = loud + 1 if voiced else 0
                    if loud >= 5:
                        recording, clip, quiet = True, bytearray(b"".join(pre)), 0
                        if self.note_until:
                            self.note_until = time.time() + 70  # a note being dictated does not expire while you speak
                        if time.time() < self.follow_until:
                            self.follow_until = time.time() + 30  # do not expire while you speak
                            self.face("listen", "Raoul", "Listening")
                else:
                    clip += chunk
                    quiet = 0 if voiced else quiet + 1
                    if voiced and early:  # you were not done: forget that draft
                        early.cancel()
                        early = None
                    elif quiet == 10:  # 0.2 s of silence: you may be done
                        early = worker.submit(self.voice.transcribe, bytes(clip))
                    dictating = time.time() < self.note_until  # a note is being dictated: longer pauses, longer clips
                    wait = NOTE_PAUSE if dictating else PAUSE
                    if not dictating and early and early.done() and not early.cancelled():
                        try:  # a sentence that stops on "and" or a comma is not finished: wait a second more
                            wait += 1.0 if UNFINISHED.search(early.result().strip()) else 0
                        except Exception:
                            pass
                    if quiet >= wait * 50 or len(clip) > (60 if dictating else 20) * 2 * RATE:
                        recording, loud = False, 0
                        said.put((bytes(clip), not time.time() < self.follow_until, early, self.stops))
                        self.follow_until = 0  # not left open while this waits to be written down
                        early = None
            except Exception as e:  # keep listening whatever happens
                print("listen error:", repr(e), flush=True)
                recording = False
                time.sleep(1)

    def heard(self, pcm, need_wake, draft=None, stops=None):
        if len(pcm) < RATE:  # under half a second
            if not need_wake:
                self.follow_until = 0
            return self.render()
        if not need_wake:
            self.face("think", "Hmm...", "")
        text = draft.result() if draft else self.voice.transcribe(pcm)
        if stops not in (None, self.stops):  # clicked away while it was being written down
            return self.render()
        self.card = None
        if self.choice:  # only an answer to the question counts; holding the button allows a free one
            if not self.pick(text) and not need_wake and text:
                self.choice["answer"] = text
                self.choice["event"].set()
            return self.show_choice()
        m = self.wake_match(text)
        if need_wake and not m:
            return self.render()  # not for us: dropped, never stored or printed
        text = text[m.end():].strip() if m else text
        self.follow_until = 0
        if not re.search(r"\w", text):
            if need_wake:
                self.wake()
            return self.render()
        self.poke()
        self.override = None
        if self.note_until:  # "take a note" was said alone: this is the note
            waiting, self.note_until = self.note_until > time.time() and not need_wake, 0.0
            if waiting:
                return self.take_note(text, pcm, whole=True)
        asked = voicenotes.command(text) if CORE2 and self.notes_status() is not None else None
        if asked:
            return self.notes_request(asked, pcm)
        if self.local_command(text):
            return
        if self.heard_again(text):
            self.react("again", wait=True)
        target = self.route(text)
        print(f"heard -> {target}: {text}", flush=True)
        if target == "nobody":
            self.say("No Claude session is connected.", "en", follow=False)
        elif target == "deaf":
            self.say("That session is not listening. Ask it to listen.", "en", follow=False)
        elif target == "switched":
            self.chime("switch")
            self.show_for(2.5, "wave", self.sessions[self.active]["name"], "now listening to you")
        else:
            self.chime("sent")
            self.show_for(30, "think", "Sent!", text)

    def run(self):
        while not self.quit.wait(0.5):
            try:
                if not self.board.connected.is_set():
                    self.last_face = None  # redraw when the board is back
                    continue
                self.expire()
                self.dress()
                self.render()
                self.screens()
            except RuntimeError:
                self.last_face = None


def picture_card():
    """A card with a picture of the hub's own, to try a board's pictures (the whiteboard samples have none): bars in
    red, green, blue and white, named under them (a wrong byte order swaps them), a grey ramp, a black dot top left."""
    from PIL import ImageDraw
    im = Image.new("RGB", (whiteboard.IMAGE_W, whiteboard.IMAGE_H), whiteboard.COLOURS["card"])
    d = ImageDraw.Draw(im)
    for i, (name, rgb) in enumerate((("red", (255, 0, 0)), ("green", (0, 255, 0)), ("blue", (0, 0, 255)),
                                     ("white", (255, 255, 255)))):
        d.rectangle([i * 75, 0, i * 75 + 74, 99], fill=rgb)
        d.text((i * 75 + 6, 104), name, fill=whiteboard.COLOURS["normal"])
    for x in range(whiteboard.IMAGE_W):
        d.line([x, 124, x, 159], fill=(x * 255 // (whiteboard.IMAGE_W - 1),) * 3)
    d.ellipse([4, 4, 20, 20], fill=(0, 0, 0))
    card = whiteboard.Card("Picture test", id=104)
    card.title("Picture test")
    card.text("Red, green, blue and white bars, then a grey ramp from black on the left.", tone="dim")
    card.image(im, caption="300 x 160, RGB565 big endian")
    card.text("Until all its pieces have come, the picture is a placeholder.")
    return card


BOARD_SAMPLES = {**whiteboard.SAMPLES, "picture": picture_card}  # POST /board {"sample": name}


def make_handler(hub, token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # read-only figures, behind the same token
            if self.headers.get("X-Raoul-Token") != token:
                self.close_connection = True
                return self.reply({"error": "bad token"}, 403)
            if self.path == "/stats/board":  # how often his own brain's answers used the board (counts only)
                return self.reply(hub.board_stats.stats())
            return self.reply({"error": "unknown"}, 404)

        def do_POST(self):
            # the token header keeps web pages and other users off the microphone and camera
            try:
                length = max(0, int(self.headers.get("Content-Length", 0)))
            except ValueError:
                length = 0
            if self.headers.get("X-Raoul-Token") != token:
                # its body read first (some of it): a reply that leaves it unread can reach the caller as a reset
                self.rfile.read(min(length, 1 << 16))
                self.close_connection = True
                return self.reply({"error": "bad token"}, 403)
            try:
                a = json.loads(self.rfile.read(length) or b"{}")
                if self.path == "/transcribe":
                    return self.reply({"text": hub.voice.transcribe(base64.b64decode(a["pcm"]))})
                if self.path == "/quit":
                    hub.quit.set()
                    return self.reply({"ok": True})
                if self.path == "/event":
                    hub.mirror(a)  # first: it must not depend on this board being there
                    hub.event(a)
                    return self.reply({"ok": True})
                if self.path == "/character":
                    key = str(a.get("name") or "").lower()
                    if key in characters.CAST:
                        threading.Thread(target=hub.set_character, args=(key,), daemon=True).start()
                    elif key:
                        return self.reply({"error": "unknown character: " + ", ".join(characters.CAST)}, 400)
                    return self.reply({"character": key or hub.character,
                                       "all": {k: c["about"] for k, c in characters.CAST.items()}})
                if self.path == "/approve":
                    hub.approve = bool(a.get("on"))
                    return self.reply({"on": hub.approve})
                if self.path == "/permission":
                    return self.reply({"decision": hub.permission(a)})
                if self.path == "/announce":
                    return self.reply({"ok": hub.receive_message(a.get("text", ""), a.get("lang"))})
                if self.path == "/cancel-ask":
                    hub.cancel_ask(a.get("ref"))
                    return self.reply({"ok": True})
                if self.path == "/screen":  # a picture of the little screen, for testing
                    while not hub.board.shots.empty():
                        hub.board.shots.get()
                    hub.board.send("X")
                    raw = np.frombuffer(hub.board.shots.get(timeout=20), ">u2").reshape((240, 320) if CORE2 else (280, 240))
                    rgb = np.dstack(((raw >> 11) << 3, (raw >> 5 & 63) << 2, (raw & 31) << 3)).astype(np.uint8)
                    path = HERE / ("screen-core2.png" if CORE2 else "screen.png")
                    Image.fromarray(rgb).save(path)
                    return self.reply({"path": str(path)})
                if self.path == "/note":  # play or stop a voice note on the board (deleting stays by voice)
                    cmd = str(a.get("cmd", ""))
                    if not re.fullmatch(r"stop|play (last|new|\d{1,2})", cmd):
                        return self.reply({"error": "stop, or play last | new | N"}, 400)
                    hub.board.send("n", cmd.encode())
                    return self.reply({"ok": True})
                if self.path == "/status":
                    now = time.time()
                    link = hub.board.link
                    return self.reply({"board": hub.board.connected.is_set(), "muted": hub.muted,
                                       "link": link.name if link else None, "device": hub.board.status, "sessions": [
                        {"name": s["name"], "hearing": s["hears_until"] > now, "active": k == hub.active}
                        for k, s in hub.sessions.items()]})
                if self.path == "/sessions":
                    return self.reply({"text": hub.recent_sessions()})
                if self.path == "/demo":  # made-up sessions on a touch board's rows, for trying its screens
                    if not CORE2:
                        return self.reply({"error": "this board has no sessions screen"}, 400)
                    scenario = str(a.get("scenario") or "swarm")
                    if scenario not in ("swarm", "stop"):
                        return self.reply({"error": "scenario: swarm or stop"}, 400)
                    hub.start_demo(scenario)
                    return self.reply({"demo": scenario})
                if self.path == "/nav":  # screenshots: a screen by name, or a Clock act (RAOUL_SHOTS only)
                    if not SHOTS:
                        return self.reply({"error": "screenshots are off: start the hub with RAOUL_SHOTS=1"}, 400)
                    if not CORE2:
                        return self.reply({"error": "this board has no screen"}, 400)
                    page, clock = a.get("page"), a.get("clock")
                    if page is not None:
                        if not isinstance(page, str) or page not in SHOT_PAGES:
                            return self.reply({"error": "page: " + " | ".join(SHOT_PAGES)}, 400)
                        hub.board.send("g", page.encode())
                        return self.reply({"page": page})
                    act, _ = whiteboard.chip_act(clock)
                    kind, _, arg = (act or "").partition(":")
                    if kind not in ("timer", "alarm", "pomodoro"):
                        return self.reply({"error": 'send {"page": name} or {"clock": "timer:N" | "alarm:HH:MM" | '
                                                    '"pomodoro", "label": ...}'}, 400)
                    label = whiteboard.clock_label(a.get("label") or "") if kind != "pomodoro" else ""
                    hub.board.send("k", "\t".join((kind, arg, label, "", "")).encode())  # no card to tick
                    return self.reply({"clock": act, "label": label})
                if self.path == "/board":  # a whiteboard card on a touch board: a sample, or a card's JSON
                    if not CORE2:
                        return self.reply({"error": "this board has no screen for cards"}, 400)
                    sample, spec, facts = a.get("sample"), a.get("card"), []
                    if sample is not None:
                        if str(sample) not in BOARD_SAMPLES:
                            return self.reply({"error": "sample: " + " | ".join(BOARD_SAMPLES)}, 400)
                        card = BOARD_SAMPLES[str(sample)]()
                    elif isinstance(spec, dict):
                        card = whiteboard.Card.from_json(spec)
                        if a.get("name") == "home":  # his own brain used the board in this answer: counted, no words
                            hub.board_stats.board(card._pictures())
                        facts = hub.card_pictures(card)  # its web pictures and quotes fetched first: up to 8 s
                    else:
                        return self.reply({"error": 'send {"sample": name} or {"card": {"title": ..., "blocks": [...]}}'}, 400)
                    return self.reply({**hub.show_card(card), **({"facts": facts} if facts else {})})
                if self.path == "/answered":  # his own brain finished an answer: the turn is counted (board-stats)
                    if a.get("name") == "home":
                        hub.board_stats.end()
                    return self.reply({"ok": True})
                if self.path == "/inject" and TEST:
                    return self.reply({"to": "local" if hub.local_command(a["text"]) else hub.route(a["text"])})  # as speech goes
                wait = min(float(a.get("wait", 0)), 25) if self.path == "/poll" else 0
                s, _ = hub.register(a["session"], a.get("name", "claude"), wait)
                if self.path == "/poll":
                    try:
                        text = s["inbox"].get(timeout=wait) if wait else s["inbox"].get_nowait()
                    except queue.Empty:
                        text = None
                    s["seen"] = time.time()
                    return self.reply({"text": text, "character": hub.character,
                                       "manner": characters.manner(hub.character)})
                if self.path == "/choose":
                    hub.owed.pop(a.get("name"), None)
                    return self.reply({"answer": hub.choose(a["question"], a["options"], a.get("lang"))})
                if self.path == "/say":
                    hub.owed.pop(a.get("name"), None)
                    if TEST:
                        print("said:", ascii_text(a["text"]), flush=True)
                    since = a.get("since")
                    since = hub.stops if since is None else since
                    if a.get("name") == "home":
                        hub.board_stats.said(a["text"])  # only how many words: never what
                    hub.say(a["text"], a.get("lang"), since=since)
                    return self.reply({"ok": True, "stops": hub.stops, "stopped": hub.stops != since})
                elif self.path == "/timer":
                    if a.get("cancel") is not None:
                        hub.timers.cancel(a["cancel"])
                    elif not hub.timers.add(a["when"], a["label"]):
                        return self.reply({"error": "bad time"}, 400)
                    hub.render()
                elif self.path == "/card":
                    hub.card = (a["icon"], a["value"], a.get("label", ""), time.time() + 20)
                    hub.show_for(20, "idle", a["value"], a.get("label", ""))
                elif self.path == "/update":  # new board firmware, from a file on this machine
                    data = pathlib.Path(a["path"]).read_bytes()
                    with hub.io_lock:  # a look being sent waits for the same answers from the board
                        for off in range(0, len(data), 4096):
                            hub.board.send("U", struct.pack("<II", off, len(data)) + data[off:off + 4096])
                            # as for a look: a cable loses what the board cannot keep. After the last block it restarts.
                            if isinstance(getattr(hub.board, "link", None), UsbLink) and off + 4096 < len(data):
                                hub.board.caught_up()
                    return self.reply({"sent": len(data)})
                elif self.path == "/show":
                    hub.poke()
                    hub.show_for(20, a.get("mood", "idle"), a["title"], a.get("body", ""))
                    return self.reply({"ok": True, "stops": hub.stops})  # an answer begins: a press now drops it
                elif self.path == "/see":
                    path = hub.see(bool(a.get("full")))  # the picture itself too: the hub may be on another PC
                    return self.reply({"path": str(path), "data": base64.b64encode(path.read_bytes()).decode()})
                else:
                    return self.reply({"error": "unknown"}, 404)
                self.reply({"ok": True})
            except Exception as e:
                self.reply({"error": str(e) or type(e).__name__}, 500)

    return Handler


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # Windows would let two hubs share the port; Linux only skips the wait


def main():
    if not TOKEN_FILE.exists():
        TOKEN_FILE.write_text(secrets.token_hex(24))
    try:
        server = Server(("127.0.0.1", PORT_HTTP), BaseHTTPRequestHandler)
    except OSError:
        print("a Raoul hub is already running", flush=True)
        return 1
    print("loading speech models...", flush=True)
    hub = Hub()
    server.RequestHandlerClass = make_handler(hub, TOKEN_FILE.read_text())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    hub.board.connected.wait(10)
    try:
        hub.override = ("wave", "Hello!", "I am Raoul", time.time() + 4)
        hub.render()
        hub.chime("boot")
    except RuntimeError as e:
        print(e, flush=True)
    threading.Thread(target=hub.listen_forever, daemon=True).start()
    hub.timers = extras.Timers()
    threading.Thread(target=extras.watch, args=(hub,), daemon=True).start()
    print("raoul hub ready", flush=True)
    try:
        hub.run()
    except KeyboardInterrupt:
        pass
    try:
        hub.face("sleep", "Bye", "the hub is off", "", force=True)
    except RuntimeError:
        pass
    print("raoul hub stopped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
