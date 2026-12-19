"""Speech NOT addressed to Raoul, and plain noise, must not wake it."""
import pathlib, sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "hub"))
import characters
from hub import Voice

v, rng = Voice(), np.random.default_rng(2)
noise = lambda n, s: (rng.normal(0, s, n) * 32768).astype(np.int16)
cases = [(l, s, np.frombuffer(v.synth(s, l), np.int16)) for l, s in (
    ("en", "Can you pass me the soldering iron?"), ("en", "I think it will rain all week."),
    ("en", "Roll the cable and put it away."), ("fr", "On mange quoi ce soir ?"),
    ("fr", "Il faut que je rappelle le plombier."), ("en", "Okay, that is all for today."))]
cases += [("-", "quiet noise", noise(48000, 0.005)), ("-", "loud noise", noise(48000, 0.08))]
bad = 0
for lang, said, pcm in cases:
    mixed = (pcm + noise(len(pcm), 0.004)).astype(np.int16)
    heard = v.transcribe(mixed.tobytes())
    woke = bool(characters.wake_pattern("raoul").match(heard))
    bad += woke
    print(f"{'WOKE' if woke else 'ok  '} {said!r} -> {heard!r}")
print(f"false wakes: {bad}/{len(cases)}")
