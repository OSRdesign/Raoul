"""Acoustic loop: the board speaks, its own mic records, the PC transcribes. Stop the hub first."""
import pathlib, sys, threading, time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "hub"))
import characters
from hub import RATE, Board, Voice

board, voice = Board(), Voice()
for _ in range(60):
    if board.link:
        break
    time.sleep(0.5)
time.sleep(1.5)

for lang, sentence in (("en", "Raoul, what is the weather like today?"),
                       ("fr", "Raoul, regarde cette photo et dis-moi ce que tu vois.")):
    pcm = voice.synth(sentence, lang)
    voice.lang = lang
    while not board.audio.empty():
        board.audio.get()

    def play():
        start = time.time()
        for off in range(0, len(pcm), 2048):
            board.send("P", pcm[off:off + 2048])
            ahead = off / (2 * RATE) - (time.time() - start)
            if ahead > 0.25:
                time.sleep(ahead - 0.25)

    threading.Thread(target=play).start()
    rec, end = bytearray(), time.time() + len(pcm) / (2 * RATE) + 1
    while time.time() < end:
        rec += board.audio.get(timeout=2)
    x = np.frombuffer(bytes(rec), np.int16)
    open(f"test_{lang}.pcm", "wb").write(bytes(rec))
    t0 = time.time()
    text = voice.transcribe(bytes(rec))
    print(f"[{lang}] said : {sentence}")
    print(f"[{lang}] heard: {text!r}  wake={bool(characters.wake_pattern("raoul").match(text))} lang={voice.lang}")
    print(f"      {len(rec) / 2 / RATE:.1f}s recorded, peak={np.abs(x).max()}, transcribed in {time.time() - t0:.1f}s")
