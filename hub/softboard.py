"""A board made of the Raspberry Pi's own parts: the Whisplay HAT's microphone, speaker, screen, LED and button.

The hub talks to a board in frames (A5 5A kind length payload). `LocalLink` looks like the serial or Wi-Fi link,
but the other end is this file: the microphone becomes 'A' frames, 'P' frames are played, 'F' frames are drawn.
RAOUL_LINK=local selects it. Only what the basic (non-touch) board does is here: face, sound, LED, button.
"""
import json
import os
import queue
import struct
import subprocess
import sys
import threading
import time
import zlib

RATE = 16000
SCREEN = (240, 280)
HERE = os.path.dirname(os.path.abspath(__file__))
MASCOT = [p for p in (os.path.join(HERE, "mascot.bin"), os.path.join(HERE, "..", "firmware", "assets", "mascot.bin"))
          if os.path.exists(p)]
# state -> (animation row in the sprite sheet, ms per frame); the same table as the ESP32 firmware's ui.h
ANIM = {"sleep": (0, 300), "idle": (1, 220), "think": (2, 180), "type": (3, 110), "read": (4, 200), "search": (5, 150),
        "run": (6, 90), "web": (7, 150), "agents": (8, 150), "ask": (9, 130), "approve": (2, 180), "done": (10, 100),
        "oops": (11, 140), "listen": (12, 140), "turn": (12, 180), "speak": (13, 0), "look": (14, 180), "wave": (15, 110),
        "party": (10, 90), "muted": (0, 350), "photo": (14, 200)}
FONTS = "/usr/share/fonts/truetype/dejavu/DejaVuSans{}.ttf"
# what the face shows for each state the hub names: background colour (r, g, b)
TINT = {"idle": (24, 24, 28), "listen": (120, 30, 30), "turn": (120, 30, 30), "look": (120, 30, 30),
        "think": (110, 80, 10), "speak": (20, 60, 130), "ask": (130, 90, 10), "approve": (130, 90, 10),
        "muted": (10, 10, 10), "sleep": (0, 0, 0), "done": (20, 90, 40), "oops": (130, 30, 30)}
ARECORD = ["arecord", "-q", "-D", "default", "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"]
APLAY = ["aplay", "-q", "-D", "default", "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"]


def rgb565(image):
    """A Pillow RGB image as the big-endian 16-bit pixels the LCD takes."""
    import numpy as np
    a = np.asarray(image.convert("RGB"), dtype=np.uint16)
    c = ((a[..., 0] & 0xF8) << 8) | ((a[..., 1] & 0xFC) << 3) | (a[..., 2] >> 3)
    return c.astype(">u2").tobytes()


PREFS = os.path.expanduser(os.environ.get("RAOUL_PI_PREFS", "~/raoul-pi/menu.json"))
DIM = (0.35, 0.65, 1.0)  # what "Screen" steps through: the picture is darkened, the backlight stays steadily on
ITEMS = ("Volume", "Screen", "Rotate", "Turn off Pi", "Close")
DOT = {"a": (255, 200, 60), "b": (90, 170, 255), "g": (90, 220, 120)}  # a session asking, busy, idle; a capital is the active one
MENU_AFTER, PICK_AFTER, IDLE_CLOSE = 4.0, 1.0, 10.0  # hold to open, hold to pick, seconds of no press before it closes


def sprites(data, anim):
    """The 8 frames (150 px RGBA) of one animation from a mascot.bin: u8 animations, u8 frames, u16 size,
    u32 offsets, then runs of [count, rgb565 hi, lo, alpha]."""
    import numpy as np
    from PIL import Image
    n, frames, size = struct.unpack_from("<BBH", data)
    out = []
    for f in range(frames):
        a, b = struct.unpack_from("<2I", data, 4 + 4 * (anim * frames + f))
        runs = np.frombuffer(data, np.uint8, b - a, a).reshape(-1, 4)
        px = np.repeat(runs[:, 1:], runs[:, 0], axis=0)[:size * size]
        v = px[:, 0].astype(np.uint16) << 8 | px[:, 1]
        rgba = np.stack([(v >> 11) << 3, ((v >> 5) & 63) << 2, (v & 31) << 3, px[:, 2]], axis=1).astype(np.uint8)
        out.append(Image.fromarray(rgba.reshape(size, size, 4), "RGBA"))
    return out


class LocalLink:
    name = "local"

    def __init__(self):
        self.out = queue.Queue()   # frames to the hub
        self.buf = bytearray()     # frames from the hub, not whole yet
        self.t0 = time.time()
        self.closing = False
        self.player = None
        self.lock = threading.Lock()
        self.hat = self._open_hat()
        self.face, self.shown = None, None  # the latest face asked for, and the picture on the glass
        # the mascot.bin worn, its speed (%), its id for the hub: one tuple, so no thread sees half a change
        self.worn = self._raoul()
        self.menu, self.press = None, None  # the menu on screen: {"sel", "ask", "at"}; the button press going on
        self.volume, self.dim, self.rot = 70, 2, 0  # percent, index into DIM, quarter turns of the picture
        try:
            prefs = json.load(open(PREFS))
            self.volume, self.dim = int(prefs["volume"]) % 101, int(prefs["dim"]) % len(DIM)
            self.rot = int(prefs.get("rot", 2 if prefs.get("flip") else 0)) % 4
        except (OSError, ValueError, KeyError):
            pass
        self._set_volume()
        self.rows = {}  # the animation on show: {key: (look, row), frames: its 8 frames}; only the screen thread writes it
        self.peak = 0.0
        self.mouth, self.mouth_at = 0, 0  # how open the mouth is (0..7) while speaking, and since when
        self.coming = None  # a look on its way
        self.wake = threading.Event()
        threading.Thread(target=self._screen, daemon=True).start()
        threading.Thread(target=self._mic, daemon=True).start()
        self._draw("idle", "Raoul", "", "", "0", "")

    # ---- the hub's end
    def read(self):
        try:
            return self.out.get(timeout=0.5)
        except queue.Empty:
            return b""

    def write(self, data):
        self.buf += data
        while True:
            i = self.buf.find(b"\xa5\x5a")
            if i < 0:
                del self.buf[:-1]
                return
            if len(self.buf) < i + 7:
                return
            kind, n = chr(self.buf[i + 2]), struct.unpack_from("<I", self.buf, i + 3)[0]
            if n > 1 << 20:  # no frame is that long: the stream lost its place, look for the next frame
                del self.buf[:i + 2]
                continue
            if len(self.buf) < i + 7 + n:
                return
            payload = bytes(self.buf[i + 7:i + 7 + n])
            del self.buf[:i + 7 + n]
            self._frame(kind, payload)

    def close(self):
        self.closing = True
        self._stop_player()
        if self.hat:
            self.hat.set_rgb(0, 0, 0)
            self.hat.cleanup()

    def _send(self, kind, data=b""):
        self.out.put(b"\xa5\x5a" + kind.encode() + struct.pack("<I", len(data)) + data)

    def _hello(self, reset):
        self._send("H", f"raoul 3 played=0 junk=0 up={int(time.time() - self.t0)} reset={reset} board=whisplay "
                        f"char={self.worn[2]} sd=0 sdl=0".encode())

    # ---- frames from the hub
    def _frame(self, kind, data):
        if kind == "?":
            self._hello(1)
        elif kind == "P":
            self._play(data)
        elif kind == "Q":
            self._stop_player()
        elif kind == "F":
            self._draw(*(data.decode("utf-8", "replace").split("\t") + [""] * 6)[:6])
        elif kind == "C":
            self._look(data)
        elif kind == "L" and self.hat and len(data) == 3:
            self.hat.set_rgb(*(255 if v else 0 for v in data))  # dimming is a Python thread: steady colours do not flicker
        # everything else (cards, sounds on a card, clock, settings) is for boards with more in them

    # ---- sound
    def _mic(self):
        while not self.closing:
            try:
                p = subprocess.Popen(ARECORD, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                while not self.closing:
                    chunk = p.stdout.read(640)  # the hub counts silence in 20 ms pieces
                    if not chunk:
                        break
                    self._send("A", chunk)
                p.kill()
            except OSError as e:
                print("microphone:", e, flush=True)
            time.sleep(1)

    def _play(self, pcm):
        import numpy as np
        x = np.frombuffer(pcm[:len(pcm) // 2 * 2], np.int16)
        loud = float(np.sqrt(np.mean(x.astype(np.float32) ** 2))) if len(x) else 0.0
        self.peak = max(loud, self.peak * 0.97)  # against the loudest lately: the hub's volume setting must not shut the mouth
        self.mouth = min(7, int(8 * loud / self.peak)) if self.peak > 100 else 0
        self.mouth_at = time.time()
        with self.lock:
            if self.player is None or self.player.poll() is not None:
                self.player = subprocess.Popen(APLAY, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
            try:
                self.player.stdin.write(pcm)
                self.player.stdin.flush()
            except OSError:
                self.player = None

    def _stop_player(self):
        with self.lock:
            if self.player:
                self.player.kill()
                self.player = None

    # ---- screen and button
    def _open_hat(self):
        try:
            sys.path.insert(0, os.environ.get("WHISPLAY_RUNTIME", os.path.expanduser("~/Whisplay/runtime")))
            from whisplay import WhisplayBoard
            hat = WhisplayBoard()
            hat.set_backlight_mode(False)  # the driver's dimming is a Python thread toggling a pin: it flickers under load
            hat.set_backlight(100)
            hat.on_button_press(self._down)
            hat.on_button_release(self._up)
            return hat
        except Exception as e:  # the hub still works with its ears and mouth
            print("Whisplay screen and button not available:", e, flush=True)
            return None

    def _draw(self, *face):
        if face[0].startswith("card_"):  # the hub shows a card over the face while it speaks, and this screen has no cards
            face = ("speak",) + face[1:]
        self.face = face  # the screen thread draws the newest one: faces arrive faster than the glass can take them
        self.wake.set()

    # ---- the button: the hub hears it (hold to talk) unless the menu is open; holding MENU_AFTER seconds opens the menu
    def _down(self):
        p = self.press = {"fired": False, "menu": self.menu is not None}
        if not p["menu"]:
            self._send("B", b"\x01")
        threading.Timer(PICK_AFTER if p["menu"] else MENU_AFTER, self._held, (p,)).start()

    def _up(self):
        p, self.press, menu = self.press, None, self.menu
        if not p or p["fired"]:
            return
        if not p["menu"]:
            self._send("B", b"\x00")
        elif menu:
            menu["at"] = time.time()
            if menu["ask"]:
                menu["ask"] = False  # a short press is "no" to a question
            else:
                menu["sel"] = (menu["sel"] + 1) % len(ITEMS)
            self.wake.set()

    def _held(self, p):
        if self.press is not p or p["fired"]:
            return
        p["fired"] = True
        if not p["menu"]:
            self._send("B", b"\x00")  # the hub stops listening; what it heard is a question nobody asked
            self.menu = {"sel": 0, "ask": False, "at": time.time()}
        else:
            self._pick()
        self.wake.set()

    def _pick(self):
        m = self.menu
        if not m:  # it closed by itself while the button was held
            return
        m["at"] = time.time()
        item = ITEMS[m["sel"]]
        if item == "Volume":
            self.volume = (self.volume + 10) % 110
            self._set_volume()
        elif item == "Screen":
            self.dim = (self.dim + 1) % len(DIM)
        elif item == "Rotate":
            self.rot = (self.rot + 1) % 4
        elif item == "Turn off Pi":
            if not m["ask"]:
                m["ask"] = True
                return
            self.menu = None
            self.face = ("sleep", "Bye", "wait 15 s, then unplug", "", "0", "")
            threading.Timer(3, self._power_off).start()
        else:
            self.menu = None
        self._save()

    def _power_off(self):
        try:
            error = subprocess.run(["sudo", "-n", "systemctl", "poweroff"]).returncode
        except OSError as e:
            error = e
        if error:
            print("power off refused:", error, flush=True)
            self._draw("oops", "Not turned off", "no permission", "", "0", "")

    def _set_volume(self):
        # the HAT's speaker control is silent or barely audible below ~45: 10% is the quietest that is heard, 0% is off
        mixer = 0 if self.volume == 0 else round(45 + 0.55 * self.volume)
        try:
            subprocess.run(["amixer", "-q", "-c", "whisplaysound", "cset", "name=speaker", str(mixer)],
                           stderr=subprocess.DEVNULL)
        except OSError as e:  # no ALSA tools: the hub still works
            print("volume:", e, flush=True)

    def _save(self):
        try:
            json.dump({"volume": self.volume, "dim": self.dim, "rot": self.rot}, open(PREFS, "w"))
        except OSError as e:
            print("menu: not saved:", e, flush=True)

    def _size(self, rot):
        return SCREEN[::-1] if rot % 2 else SCREEN  # a picture turned a quarter is wider than tall

    def _menu_picture(self, sel, ask, volume, dim, rot):
        from PIL import Image, ImageDraw, ImageFont
        w, h = self._size(rot)
        im = Image.new("RGB", (w, h), (16, 20, 30))
        d = ImageDraw.Draw(im)
        big, small = ImageFont.truetype(FONTS.format("-Bold"), 24), ImageFont.truetype(FONTS.format(""), 15)
        wide = w > h
        d.text((w // 2, 20 if wide else 30), "Menu", font=big, fill=(255, 255, 255), anchor="mm")
        values = (f"{volume}%", f"{DIM[dim]:.0%}", str(rot * 90), "", "")
        y0, step = (58, 32) if wide else (80, 36)
        for i, (name, value) in enumerate(zip(ITEMS, values)):
            y = y0 + step * i
            if i == sel:
                d.rounded_rectangle((10, y - step // 2 - 1, w - 10, y + step // 2 - 1), 8, fill=(40, 80, 140))
            d.text((22, y), name, font=big, fill=(255, 255, 255), anchor="lm")
            d.text((w - 22, y), value, font=big, fill=(150, 220, 255), anchor="rm")
        hint = "Sure? hold = yes, tap = no" if ask else "tap: next    hold: change"
        d.text((w // 2, h - 14 if wide else 262), hint, font=small, fill=(190, 190, 200), anchor="mm")
        return im

    def _raoul(self):
        return open(MASCOT[0], "rb").read() if MASCOT else None, 100, "0"

    def _look(self, data):
        """A character on its way: u32 offset, u32 total, then bytes. Whole, it is RCH1 + pace + the frames."""
        if len(data) < 8:
            return
        off, total = struct.unpack_from("<II", data)
        if 0 < total < 16 or total > 8 << 20:  # less than a header; the characters are about 2 MB
            return
        if off == 0 or self.coming is None:
            self.coming = bytearray(total)
        self.coming[off:off + len(data) - 8] = data[8:]
        if off + len(data) - 8 < total:
            return
        body, self.coming = bytes(self.coming), None
        if total == 0:  # Raoul himself
            self.worn = self._raoul()
        else:
            magic, _, crc, pace, _ = struct.unpack_from("<4sIIHH", body)
            if magic != b"RCH1" or zlib.crc32(body[16:]) != crc:
                return
            self.worn = body[16:], max(1, pace), f"{crc:08x}"
        print("look worn:", self.worn[2], flush=True)
        self._hello(0)
        self.wake.set()

    def _frames(self, sheet, look, anim):
        if self.rows.get("key") != (look, anim):  # one animation in memory at a time
            self.rows = {"key": (look, anim), "frames": sprites(sheet, anim)}
        return self.rows["frames"]

    def _due(self, state, sheet, pace):
        """Which frame of the state's animation is to be seen now."""
        if state == "speak":  # the mouth follows the sound being played
            return self.mouth if time.time() - self.mouth_at < 0.3 else 0
        return int(time.time() * 1000 / (ANIM.get(state, ANIM["idle"])[1] * pace / 100)) % sheet[1]

    def _screen(self):
        scene, done, drawn = None, {}, 0  # what is on show, its finished pixels by frame number, when it was last sent
        while not self.closing:
            self.wake.wait(0.1 if self.menu or self.worn[0] else None)
            time.sleep(max(0, drawn + 0.05 - time.monotonic()))  # faces arrive faster than the glass can take them
            self.wake.clear()
            try:
                menu, face, rot, dim, worn = self.menu, self.face, self.rot, self.dim, self.worn
                if menu and time.time() - menu["at"] > IDLE_CLOSE:
                    self.menu = menu = None
                if not self.hat or not face:
                    continue
                view = (menu["sel"], menu["ask"], self.volume) if menu else None
                n = self._due(face[0], *worn[:2]) if worn[0] and not menu else 0
                key = (view or (face, worn[2]), dim, rot)
                if key != scene:
                    scene, done = key, {}
                if n not in done:
                    done[n] = self._pixels(view, face, rot, dim, worn, n)
                if done[n] != self.shown:  # the same picture again would only flicker
                    self.hat.draw_image(0, 0, SCREEN[0], SCREEN[1], done[n])
                    self.shown, drawn = done[n], time.monotonic()
            except Exception as e:  # neither a broken sprite sheet nor the screen's wire must take the thread down
                print("screen:", repr(e), flush=True)
                self.shown = None  # the glass may hold half a picture
                time.sleep(0.5)
                self.wake.set()  # try again

    def _pixels(self, view, face, rot, dim, worn, n):
        picture = self._menu_picture(*view, dim, rot) if view else self._picture(*face, rot, worn, n)
        if DIM[dim] < 1:
            from PIL import ImageEnhance
            picture = ImageEnhance.Brightness(picture).enhance(DIM[dim])
        return rgb565(picture.rotate(90 * rot, expand=True))

    def _picture(self, state, title, body, top, seconds, dots, rot, worn, n):
        from PIL import Image, ImageDraw, ImageFont
        w, h = self._size(rot)
        wide = w > h
        im = Image.new("RGB", (w, h), TINT.get(state, TINT["idle"]))
        d = ImageDraw.Draw(im)
        bold = lambda size: ImageFont.truetype(FONTS.format("-Bold"), size)
        big, small = bold(20 if wide else 24), ImageFont.truetype(FONTS.format(""), 14 if wide else 16)
        d.text((w // 2, 8), top, font=small, fill=(200, 200, 200), anchor="mt")
        sheet, _, look = worn
        sprite = self._frames(sheet, look, ANIM.get(state, ANIM["idle"])[0])[n] if sheet else None
        # where the text goes: under the mascot (tall screen) or in a column beside it (wide screen)
        if wide:
            cx, cw, y = 219, 108, 70
            if sprite:
                im.paste(sprite, (6, 56), sprite)
            else:
                cx, cw = w // 2, w - 20
        else:
            cx, cw, y = w // 2, w - 20, (28 + sprite.height + 18) if sprite else 100
            if sprite:
                im.paste(sprite, ((w - sprite.width) // 2, 28), sprite)
        while big.getlength(title) > cw and big.size > 12:  # a long name shrinks rather than runs off the glass
            big = bold(big.size - 2)
        d.text((cx, y), title, font=big, fill=(255, 255, 255), anchor="mm")
        lines, line = [], ""
        for word in body.replace("\n", " ").split():
            if line and small.getlength(line + " " + word) > cw:
                lines, line = lines + [line], word
            else:
                line = (line + " " + word).strip()
        for k, text in enumerate((lines + [line])[:4 if wide else 2]):
            d.text((cx, y + 28 + 19 * k), text, font=small, fill=(230, 230, 230), anchor="mm")
        x, dy = w // 2 - 9 * (len(dots) - 1), h - 14 if wide else 266  # centred on the screen, not on the text column
        for k, ch in enumerate(dots):
            r = 7 if ch.isupper() else 4
            d.ellipse((x + 18 * k - r, dy - r, x + 18 * k + r, dy + r), fill=DOT.get(ch.lower(), (180, 180, 180)),
                      outline=(255, 255, 255) if ch.isupper() else None, width=2)
        return im
