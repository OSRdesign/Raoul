"""The Pi board without a Pi: pixels, menu, character switches and reconnections against a fake HAT.

python test_softboard.py   (about a minute; no hardware, no network beyond this machine)
LOOKS holds the pixels drawn before the screen code was simplified: they only hold with Windows' Arial and Pillow 11.
A wanted change of the layout is recorded with: python -c "import test_softboard as t; print(t.looks())"
"""
import contextlib, hashlib, io, os, socket, struct, subprocess, tempfile, threading, time, zlib
import _socket

import PIL
from PIL import ImageFont

import piboard
import softboard as sb
import wifilink

HERE = os.path.dirname(os.path.abspath(__file__))
ARIAL = "C:/Windows/Fonts/arial{}.ttf"
if os.path.exists(ARIAL.format("")):
    truetype = ImageFont.truetype
    ImageFont.truetype = lambda path, size: truetype(ARIAL.format("bd" if "Bold" in path else ""), size)
elif not os.path.exists(sb.FONTS.format("")):
    raise SystemExit("needs Arial (Windows) or DejaVu (Linux)")
sb.PREFS = os.path.join(tempfile.mkdtemp(), "menu.json")
socket.socket.bind = lambda self, at: _socket.socket.bind(self, ("127.0.0.1", at[1]))  # no firewall question
T = 1_800_000_000.0
FACE = ("idle", "Raoul", "listening to you", "14:05", "0", "Gbab")
LONG = ("think", "A session with a very long name", "one two three four five six seven\neight nine ten eleven twelve "
        "thirteen fourteen fifteen sixteen seventeen", "opus 42%", "12", "aBg")
LOOKS = {
    "rot0 dim0": "5976bc5b7088", "rot0 dim1": "c285e99208e5", "rot0 dim2": "8268b511ff20",
    "menu rot0": "f2e8880ff7ab", "sure rot0": "ee1d21abafba", "rot1 dim0": "7e6af7a12cc5",
    "rot1 dim1": "d8622fe04ce0", "rot1 dim2": "398de59a3acb", "menu rot1": "867bb7336ff6",
    "sure rot1": "7b1f9c8f478d", "rot2 dim0": "3a04a81df1cd", "rot2 dim1": "913b4190167a",
    "rot2 dim2": "231183577012", "menu rot2": "e2e4246d1fdd", "sure rot2": "f362ebfc8c16",
    "rot3 dim0": "992a9ebdb0e5", "rot3 dim1": "773d97ccdd95", "rot3 dim2": "a5e474ed8c0d",
    "menu rot3": "e6aeb5446fa3", "sure rot3": "baa6ab8dffb4", "volume 0 rot0": "073895f6d4bd",
    "one dot rot0": "ae801115885f", "no text rot0": "0e7ca84d6833", "long rot0": "a37a1f96aeeb",
    "mouth 0 rot0": "62bf5c7fa5fe", "mouth 3 rot0": "9823aa7fa685", "mouth 7 rot0": "187d94ef557d",
    "volume 0 rot1": "bd9c51013a0b", "one dot rot1": "1d352d84042b", "no text rot1": "67951c579679",
    "long rot1": "9e20adac2a66", "mouth 0 rot1": "e267b7a5884e", "mouth 3 rot1": "6c015343f4fe",
    "mouth 7 rot1": "9a38dacbad48", "idle 0": "8268b511ff20", "idle 1": "5d58852f7d9e", "idle 2": "5d58852f7d9e",
    "idle 3": "091dbba2d35e", "idle 4": "091dbba2d35e", "idle 5": "5d58852f7d9e", "idle 6": "5d58852f7d9e",
    "idle 7": "3820161f3ebd", "sleep": "bc2a4fa07e51", "idle": "8268b511ff20", "think": "1074ff784333",
    "type": "7f1117223f36", "read": "5e1becef54eb", "search": "9cb9475ddf63", "run": "7d0ae3f9ff9a",
    "web": "5de7c2d8c7dd", "agents": "dab039953af8", "ask": "6e4431e58289", "approve": "713119ff68cf",
    "done": "cb808a1509c0", "oops": "4f1e3f77cdb3", "listen": "f3cb0d60a1f0", "turn": "f3cb0d60a1f0",
    "speak": "62bf5c7fa5fe", "look": "e074b837947a", "wave": "21635738a7ea", "party": "dcbe690d5a72",
    "muted": "435e21155619", "photo": "e83b9a6393f4", "unheard of": "8268b511ff20", "bip 0": "e8b224e3ebbf",
    "bip 1": "e8b224e3ebbf", "bip 2": "fe0a8c96f56c", "raoul again": "8268b511ff20", "no mascot": "8b0a08f83293",
    "no mascot rot1": "da1ca8c964b4",
}


class Hat:
    def __init__(self, link):
        self.link, self.draws, self.last, self.fail = link, 0, None, 0

    def draw_image(self, x, y, w, h, pixels):
        assert (x, y, w, h, len(pixels)) == (0, 0, 240, 280, 240 * 280 * 2)
        if self.fail:
            self.fail -= 1
            raise OSError("SPI")
        self.draws, self.last = self.draws + 1, pixels
        if not self.link.live:
            self.link.closing = True  # one pass of the screen loop

    def set_rgb(self, *rgb):
        pass


class Link(sb.LocalLink):
    def __init__(self, live=False):
        self.live, self.renders = live, 0
        super().__init__()

    def _open_hat(self):
        self.closing = not self.live  # not live: the screen thread ends at once, and shoot() runs it by hand
        return Hat(self)

    def _mic(self):
        pass

    def _set_volume(self):
        pass

    def _picture(self, *a):
        self.renders += 1
        return super()._picture(*a)

    def _menu_picture(self, *a):
        self.renders += 1
        return super()._menu_picture(*a)


def frame(kind, data=b""):
    return b"\xa5\x5a" + kind.encode() + struct.pack("<I", len(data)) + data


def package(name, pace=90):
    with open(os.path.join(HERE, "characters", name + ".bin.z"), "rb") as f:
        body = zlib.decompress(f.read())
    return struct.pack("<4sIIHH", b"RCH1", len(body), zlib.crc32(body), pace, 0) + body


def wear(link, data):
    for off in range(0, max(len(data), 1), 4096):
        link.write(frame("C", struct.pack("<II", off, len(data)) + data[off:off + 4096]))


def menu(sel=0, ask=False):
    return {"sel": sel, "ask": ask, "at": time.time()}


def shoot(link, at=T, **state):
    """The pixels the screen loop sends for this state with the clock stopped."""
    real, time.time = time.time, lambda: at
    try:
        link.__dict__.update({"face": FACE, "menu": None, "rot": 0, "dim": 2, "volume": 70, "mouth": 0, **state})
        link.mouth_at, link.closing, link.shown = at, False, None
        if link.menu:
            link.menu["at"] = at
        link.wake.set()
        link._screen()
        return link.hat.last
    finally:
        time.time = real


def looks():
    link, out = Link(), {}
    def take(name, *a, **k):
        out[name] = hashlib.sha1(shoot(link, *a, **k)).hexdigest()[:12]
    for rot in range(4):
        for dim in range(3):
            take(f"rot{rot} dim{dim}", rot=rot, dim=dim)
        take(f"menu rot{rot}", rot=rot, menu=menu(2))
        take(f"sure rot{rot}", rot=rot, menu=menu(3, True), dim=1)
    for rot in range(2):
        take(f"volume 0 rot{rot}", rot=rot, menu=menu(), volume=0)
        take(f"one dot rot{rot}", rot=rot, face=FACE[:5] + ("G",))
        take(f"no text rot{rot}", rot=rot, face=("sleep", "", "", "", "0", ""))
        take(f"long rot{rot}", rot=rot, face=LONG)
        for mouth in (0, 3, 7):
            take(f"mouth {mouth} rot{rot}", rot=rot, mouth=mouth, face=("speak",) + FACE[1:])
    for k in range(8):
        take(f"idle {k}", T + k * 0.22)
    for state in (*sb.ANIM, "unheard of"):
        take(state, face=(state,) + FACE[1:])
    wear(link, package("bip"))
    for k in range(3):
        take(f"bip {k}", T + k * 0.198)
    wear(link, b"")
    take("raoul again")
    mascot, sb.MASCOT = sb.MASCOT, []
    link = Link()
    sb.MASCOT = mascot
    take("no mascot")
    take("no mascot rot1", rot=1)
    return out


def test_looks():
    if not os.path.exists(ARIAL.format("")) or not PIL.__version__.startswith("11."):
        return print("looks: skipped, recorded with Arial and Pillow 11")
    now = looks()
    assert LOOKS and now == LOOKS, [k for k in now if now[k] != LOOKS.get(k)]


def rates(state, warm, **more):
    """(pictures rendered, pictures sent) per second once the animation has gone round."""
    link = Link(live=True)
    link.face = (state,) + FACE[1:]
    link.__dict__.update(more)
    link.wake.set()
    time.sleep(warm)
    renders, draws = link.renders, link.hat.draws
    time.sleep(4)
    link.closing = True
    return (link.renders - renders) / 4, (link.hat.draws - draws) / 4


def test_steady():
    for name, warm, most in (("idle", 4, 1000 / 220), ("type", 4, 1000 / 110), ("menu", 1, 0)):
        renders, draws = rates("type", warm, menu=menu()) if name == "menu" else rates(name, warm)
        print(f"{name}: {renders:.1f} renders/s, {draws:.1f} draws/s")
        assert renders == 0 and draws <= most + 0.3, name


def test_switching():
    link, packs, end = Link(live=True), [package(n) for n in ("bip", "fantine", "pik")] + [b""], time.time() + 5
    errors = []
    def keep(job):
        def run():
            k = 0
            try:
                while time.time() < end:
                    job(k)
                    k += 1
            except Exception as e:
                errors.append(e)
        t = threading.Thread(target=run)
        t.start()
        return t
    states = list(sb.ANIM)
    def turn(k):
        link.rot, link.dim = k % 4, k // 4 % 3
        link.menu = menu(k % 5, k % 2 == 1) if k % 3 == 0 else None
        link.wake.set()
        time.sleep(0.013)
    def face(k):
        link._draw(states[k % len(states)], f"face {k}", "body", "", "0", "Gb")
        time.sleep(0.007)
    jobs = [keep(lambda k: wear(link, packs[k % 4])), keep(face), keep(turn)]
    with contextlib.redirect_stdout(io.StringIO()):  # a line for each look worn
        for t in jobs:
            t.join()
    assert not errors, errors
    last = {"face": ("speak",) + FACE[1:], "rot": 1, "dim": 1, "menu": None}  # speaking in silence: a still picture
    wear(link, packs[1])
    link.__dict__.update(last)
    link.wake.set()
    time.sleep(1)
    still = Link()
    wear(still, packs[1])
    assert link.hat.last == shoot(still, **last)
    draws = link.hat.draws
    link._draw("ask", "alive", "", "", "0", "")
    time.sleep(0.5)
    assert link.hat.draws > draws, "the screen thread died"
    link.closing = True


def test_cache():
    """One thing changes at a time on a live screen: what is cached must not outlive it."""
    link, fresh = Link(live=True), Link()
    now = {"face": ("speak",) + FACE[1:], "menu": None, "rot": 0, "dim": 2, "volume": 70}  # silent: a still picture
    time.sleep(1.5)  # the first picture waits for the imports
    for change in ({"dim": 0}, {"rot": 1}, {"menu": (0, False)}, {"volume": 80}, {"menu": (3, False)}, {"menu": (3, True)},
                   {"rot": 2}, {"dim": 1}, {"menu": None}, {"look": "bip"}, {"face": ("speak",) + LONG[1:]}):
        if "look" in change:
            wear(link, package("bip")), wear(fresh, package("bip"))
        else:
            now.update(change)
        state = lambda: {**now, "menu": now["menu"] and menu(*now["menu"])}
        link.__dict__.update(state())
        link.wake.set()
        time.sleep(0.4)
        assert link.hat.last == shoot(fresh, **state()), change
    link.closing = True


def test_screen_error():
    """The thread survives, and sends again even the picture it sent last: the failed one may have half covered it."""
    link, still = Link(live=True), ("speak",) + FACE[1:]
    link._draw(*still)
    time.sleep(1.5)
    draws, before, link.hat.fail = link.hat.draws, link.hat.last, 1
    link._draw("speak", "another", "", "", "0", "")
    time.sleep(0.2)
    link._draw(*still)
    time.sleep(0.8)
    assert not link.hat.fail and link.hat.draws == draws + 1 and link.hat.last == before
    link.closing = True


def sent(link):
    out = b""
    while not link.out.empty():
        out += link.out.get()
    return out


def test_bad_length():
    link = Link()
    link.write(b"junk\xa5\x5aF" + struct.pack("<I", 2_000_000_000) + b"lost" + frame("?"))
    assert sent(link).startswith(b"\xa5\x5aH")
    wear(link, b"")
    link.write(frame("C", struct.pack("<II", 0, 9 << 20) + b"x"))
    assert link.coming is None, "9 MB taken for a character"
    sent(link)
    for bad in (b"", b"1234567", struct.pack("<II", 0, 15) + b"x" * 15):
        link.write(frame("C", bad))
    assert not sent(link) and link.worn[2] == "0"
    wear(link, package("bip", pace=0))
    assert link.worn[1] == 1, "a pace of 0 divides by zero"


def test_menu():
    errors, threading.excepthook = [], lambda a: errors.append(a.exc_value)
    held, sb.PICK_AFTER, sb.MENU_AFTER = (sb.PICK_AFTER, sb.MENU_AFTER), 0.1, 0.3
    try:
        link = Link()
        def press(seconds=0):
            link._down()
            time.sleep(seconds)
            link._up()
        press()
        assert sent(link) == frame("B", b"\x01") + frame("B", b"\x00") and not link.menu
        press(0.5)
        assert sent(link) == frame("B", b"\x01") + frame("B", b"\x00") and link.menu["sel"] == 0
        press(0.2)
        assert link.volume == 80 and link.menu["sel"] == 0
        press(), press()
        press(0.2)
        assert link.rot == 1 and link.menu["sel"] == 2
        press()
        press(0.2)
        assert link.menu["ask"]
        press()
        assert link.menu["sel"] == 3 and not link.menu["ask"]
        press(), press()
        assert link.menu["sel"] == 0
        link._down()
        link.menu = None  # it closed by itself while the button was held
        time.sleep(0.2)
        link._up()
        assert not link.menu and not sent(link) and link.volume == 80
        link.menu = menu(4)
        press(0.2)
        assert not link.menu and not errors, errors
    finally:
        threading.excepthook = threading.__excepthook__
        sb.PICK_AFTER, sb.MENU_AFTER = held
    link = Link(live=True)
    link.menu = {**menu(), "at": time.time() - sb.IDLE_CLOSE + 0.3}
    link.wake.set()
    time.sleep(0.2)
    assert link.menu
    time.sleep(0.5)
    assert link.menu is None
    link.closing = True


def test_power_off():
    run = subprocess.run
    try:
        for code, title in ((1, "Not turned off"), (None, "Not turned off"), (0, "Bye")):
            asked = []
            def answer(cmd):
                asked.append(cmd)
                if code is None:
                    raise FileNotFoundError("sudo")
                return subprocess.CompletedProcess(cmd, code)
            subprocess.run = answer
            link = Link()
            link.menu = menu(3, True)
            link._pick()
            assert link.face[:3] == ("sleep", "Bye", "wait 15 s, then unplug") and not link.menu and not asked
            time.sleep(3.3)
            assert asked == [["sudo", "-n", "systemctl", "poweroff"]] and link.face[1] == title, link.face
    finally:
        subprocess.run = run


def board(link):
    """piboard serving this link: returns a function that connects a hub."""
    token = os.urandom(32)
    with socket.socket() as s:
        s.bind(("", 0))
        port = s.getsockname()[1]
    threading.Thread(target=piboard.serve, args=(link, port, token), daemon=True).start()
    def hub():
        sock = socket.socket()
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        sock.settimeout(5)
        sock.connect(("127.0.0.1", port))
        return wifilink.handshake(sock, token)
    time.sleep(0.5)
    return hub


def test_half_frame():
    link = Link()
    hub = board(link)
    first = hub()
    first.write(frame("F", b"x" * 100)[:20])
    time.sleep(0.3)
    first.close()
    second = hub()
    second.write(frame("?"))
    assert second.read().startswith(b"\xa5\x5aH")
    second.close()


class Flood:
    buf, coming, on = bytearray(), None, True

    def read(self):
        time.sleep(0.001 if self.on else 1)
        return b"x" * 65536 if self.on else b""

    def write(self, data):
        pass


def test_reconnect():
    link = Flood()
    hub = board(link)
    first = hub()
    time.sleep(1)  # nobody reads: the board is stuck sending
    first.sock.shutdown(socket.SHUT_WR)
    time.sleep(0.3)
    second, start, got = hub(), time.time(), 0
    while time.time() < start + 3:
        got += len(second.read())  # raises if the board closes the link
        assert got or time.time() < start + 2, "the second hub hears nothing"
    last = len(second.read())
    link.on = False
    assert got > 65536 and last
    second.close(), first.close()


if __name__ == "__main__":
    failed = []
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            try:
                test()
                print("ok  ", name, flush=True)
            except Exception as e:
                failed.append(name)
                print("FAIL", name, type(e).__name__, str(e)[:300], flush=True)
    print("failed: " + ", ".join(failed) if failed else "all passed")
    raise SystemExit(bool(failed))
