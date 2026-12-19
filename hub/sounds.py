"""Raoul's little noises, synthesized (16 kHz s16 mono)."""
from functools import lru_cache

import numpy as np

RATE = 16000


def note(freq, ms, vol=0.22, wave="soft"):
    t = np.arange(int(RATE * ms / 1000)) / RATE
    y = np.sin(2 * np.pi * freq * t)
    if wave == "chip":
        y = 0.6 * np.sign(y) * 0.5 + 0.4 * y
    else:
        y += 0.25 * np.sin(4 * np.pi * freq * t)
    env = np.minimum(1, t / 0.008) * np.exp(-3.5 * t / (ms / 1000))
    return y * env * vol


def rest(ms):
    return np.zeros(int(RATE * ms / 1000))


C, D, E, F, G, A, B = 523, 587, 659, 698, 784, 880, 988
TUNES = {
    "boot": [note(C, 90), note(E, 90), note(G, 90), note(C * 2, 260)],
    "wake": [note(E, 70), note(A, 140)],
    "sent": [note(G, 60), note(C * 2, 110)],
    "switch": [note(A, 60), note(E, 90)],
    "done": [note(G, 90, wave="chip"), note(G, 70, wave="chip"), note(C * 2, 240, wave="chip")],
    "ask": [note(A, 130), rest(40), note(D * 2, 220)],
    "mute": [note(E, 100), note(C / 2, 220)],
    "count": [note(A, 90), rest(330), note(A, 90), rest(330), note(A * 2, 120), rest(120)],
    "shutter": [np.random.default_rng(3).normal(0, 0.12, 700) * np.linspace(1, 0, 700), rest(60), note(C * 3, 90, 0.1)],
    "party": [note(f, 110, wave="chip") for f in (C, E, G, C * 2, B, G, A, F, G, E, F, D, C, G, C * 2, C * 2)],
}


@lru_cache(maxsize=None)
def get(name):
    y = np.concatenate([rest(30), *TUNES[name], rest(60)])
    return (np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes()
