"""Play a 3 s tone through the normal path and report gaps and lost bytes."""
import pathlib, sys, time

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "hub"))
from hub import RATE, Board

board = Board()
while not board.link:
    time.sleep(0.2)
time.sleep(2)
pcm = (np.sin(2 * np.pi * 1000 * np.arange(3 * RATE) / RATE) * 8000).astype(np.int16).tobytes()


def stats():
    board.send("?")
    return board.hello.get(timeout=3)


print("before:", stats())
while not board.audio.empty():
    board.audio.get()
start, rec = time.time(), bytearray()
for off in range(0, len(pcm), 2048):
    board.send("P", pcm[off:off + 2048])
    while off / (2 * RATE) - (time.time() - start) > 0.25:
        rec += board.audio.get(timeout=2)
while time.time() - start < 3.6:
    rec += board.audio.get(timeout=2)
print("after: ", stats(), f"sent={len(pcm)}")
x = np.frombuffer(bytes(rec), np.int16).astype(float)
ref = np.exp(-2j * np.pi * 1000 * np.arange(1600) / RATE)
print("mic s recorded:", round(len(x) / RATE, 2), "peak", int(abs(x).max()))
print("tone per 0.1s:", [int(abs(np.dot(x[i:i + 1600], ref)) / 800) for i in range(0, len(x) - 1599, 1600)])
