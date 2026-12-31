"""A board made of the Raspberry Pi's own parts: the Whisplay HAT's microphone, speaker, screen, LED and button.

The hub talks to a board in frames (A5 5A kind length payload). `LocalLink` looks like the serial or Wi-Fi link,
but the other end is this file: the microphone becomes 'A' frames, 'P' frames are played, 'F' frames are drawn.
RAOUL_LINK=local selects it. Only what the basic (non-touch) board does is here: face, sound, LED, button.
"""
import os
import queue
import struct
import subprocess
import sys
import threading
import time

RATE = 16000
SCREEN = (240, 280)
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

    # ---- frames from the hub
    def _frame(self, kind, data):
        if kind == "?":
            self._send("H", f"raoul 3 played=0 junk=0 up={int(time.time() - self.t0)} reset=1 board=whisplay "
                            f"char=0 sd=0 sdl=0".encode())
        elif kind == "P":
            self._play(data)
        elif kind == "Q":
            self._stop_player()
        elif kind == "F":
            self._draw(*(data.decode("utf-8", "replace").split("\t") + [""] * 6)[:6])
        elif kind == "L" and self.hat and len(data) == 3:
            self.hat.set_rgb(*(255 if v else 0 for v in data))  # dimming is a Python thread: steady colours do not flicker
        # everything else (cards, sounds on a card, clock, settings) is for boards with more in them

    # ---- sound
    def _mic(self):
        while not self.closing:
            try:
                p = subprocess.Popen(ARECORD, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                while not self.closing:
                    chunk = p.stdout.read(2048)
                    if not chunk:
                        break
                    self._send("A", chunk)
                p.kill()
            except OSError as e:
                print("microphone:", e, flush=True)
            time.sleep(1)

    def _play(self, pcm):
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
            hat.on_button_press(lambda: self._send("B", b"\x01"))
            hat.on_button_release(lambda: self._send("B", b"\x00"))
            return hat
        except Exception as e:  # the hub still works with its ears and mouth
            print("Whisplay screen and button not available:", e, flush=True)
            return None

    def _draw(self, *face):
        self.face = face  # the screen thread draws the newest one: faces arrive faster than the glass can take them
        self.wake.set()

    def _screen(self):
        while not self.closing:
            self.wake.wait()
            self.wake.clear()
            if self.hat and self.face:
                pixels = rgb565(self._picture(*self.face))
                if pixels != self.shown:  # the same picture again would only flicker
                    self.hat.draw_image(0, 0, SCREEN[0], SCREEN[1], pixels)
                    self.shown = pixels
            time.sleep(0.1)

    def _picture(self, state, title, body, top, seconds, dots):
        from PIL import Image, ImageDraw, ImageFont
        im = Image.new("RGB", SCREEN, TINT.get(state, TINT["idle"]))
        d = ImageDraw.Draw(im)
        big, small = ImageFont.truetype(FONTS.format("-Bold"), 30), ImageFont.truetype(FONTS.format(""), 18)
        d.text((SCREEN[0] // 2, 24), top, font=small, fill=(200, 200, 200), anchor="mt")
        d.text((SCREEN[0] // 2, 120), title, font=big, fill=(255, 255, 255), anchor="mm")
        for n, line in enumerate(body.split("\n")[:2]):
            d.text((SCREEN[0] // 2, 170 + 24 * n), line, font=small, fill=(230, 230, 230), anchor="mm")
        d.text((SCREEN[0] // 2, 262), dots, font=small, fill=(180, 180, 180), anchor="mm")
        return im
