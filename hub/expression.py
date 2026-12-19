"""How something is said: marks in the text (shout, soft, a sigh...), the sound of each character and their signature noises.

A mark such as [soft] lasts until [/soft] or the end of what is being said; [sigh], [hiss], [pause] and the like are
moments of their own. Marks are never shown on the screen. Audio here is float32 mono at RATE.
"""
import re

import numpy as np

RATE = 16000
# mark: (pitch, slowness, loudness) on top of the character's own
STYLES = {"": (1.0, 1.0, 1.0), "shout": (1.08, 0.92, 1.8), "excited": (1.07, 0.93, 1.15),
          "soft": (0.96, 1.15, 0.7), "slow": (1.0, 1.35, 1.0), "fast": (1.0, 0.75, 1.0)}
SIGNATURES = ("chirp", "beep", "hoot", "meow", "whistle", "oooh")
SOUNDS = ("sigh", "gasp", "hiss", "swish", "sough", "rustle", "susurrus",
          "pop", "mhm", "click", "hmm", "tsk", "hmph", "yawn", "ahem", "pff", "sniff")  # made with the mouth, not words
MOMENTS = SOUNDS + ("pause",) + SIGNATURES
DROPPED = ("whisper",)  # no longer a way of speaking: still taken out of the text, never read aloud
MARK = re.compile(r"\[\s*(/?)\s*(" + "|".join([s for s in STYLES if s] + list(MOMENTS + DROPPED)) + r")\s*\]", re.I)


def strip(text):
    return re.sub(r"\s{2,}", " ", MARK.sub(" ", str(text))).strip()


def plan(text, exclaim=""):
    """[("say", words, style) | (moment, "", "")] in order. `exclaim` is the style a sentence ending
    in "!" takes when nothing else was asked."""
    out, style, at = [], "", 0

    def words(piece):
        for part in re.split(r"(?<=[.!?\u2026])\s+", piece.strip()):
            if not re.search(r"\w", part):
                continue
            used = style or (exclaim if part.rstrip("\"'\u00bb ").endswith("!") else "")
            if out and out[-1][0] == "say" and out[-1][2] == used:
                out[-1] = ("say", out[-1][1] + " " + part, used)
            else:
                out.append(("say", part, used))

    for m in MARK.finditer(str(text)):
        words(text[at:m.start()])
        at = m.end()
        closing, name = m[1], m[2].lower()
        if name in MOMENTS:
            out.append((name, "", ""))
        elif name in STYLES:
            style = "" if closing else name
    words(str(text)[at:])
    return out


def _spectra(x, size=512, hop=128):
    window = np.hanning(size).astype(np.float32)
    padded = np.concatenate([np.zeros(size, np.float32), x, np.zeros(size, np.float32)])
    starts = range(0, len(padded) - size, hop)
    return padded, window, starts, np.fft.rfft(np.stack([padded[i:i + size] * window for i in starts]), axis=1)


def _rebuild(spectra, length, window, starts, size=512):
    frames = np.fft.irfft(spectra, n=size, axis=1).astype(np.float32) * window
    out, norm = np.zeros(length, np.float32), np.zeros(length, np.float32)
    for frame, i in zip(frames, starts):
        out[i:i + size] += frame
        norm[i:i + size] += window * window
    return (out / np.maximum(norm, 1e-3))[size:-size]


def _level(x, like):
    """x at the loudness of `like`."""
    a, b = np.sqrt(np.mean(x * x)) if len(x) else 0, np.sqrt(np.mean(like * like)) if len(like) else 0
    return x * (b / a) if a > 1e-6 else x


def resample(x, src):
    """From `src` Hz to RATE. What RATE cannot hold is filtered out first, or it comes back as a harsh noise."""
    if src > RATE:
        n = np.arange(-48, 49)
        taps = np.sinc(0.92 * RATE / src * n) * np.hamming(len(n))
        x = np.convolve(x, taps / taps.sum(), "same")
    t = np.arange(int(len(x) * RATE / src)) * src / RATE
    return np.interp(t, np.arange(len(x)), x).astype(np.float32)


def limit(x, ceiling=0.85, width=160):
    """Turns the level down around a peak that would not fit, without bending the waveform."""
    if not len(x) or np.max(np.abs(x)) <= ceiling:
        return x.astype(np.float32)
    need = np.minimum(1.0, ceiling / np.maximum(np.abs(x), 1e-9))
    hold = np.lib.stride_tricks.sliding_window_view(np.pad(need, width, constant_values=1.0), 2 * width + 1).min(axis=1)
    gain = np.convolve(np.pad(hold, width, mode="edge"), np.ones(2 * width + 1) / (2 * width + 1), "valid")
    return (x * gain).astype(np.float32)


def robot(x):
    """A monotone buzz under the words, mixed with the voice so that they stay clear."""
    if len(x) < 512:
        return x
    padded, window, starts, s = _spectra(x, hop=128)
    flat = np.fft.fftshift(np.fft.irfft(np.abs(s), axis=1), axes=1)
    buzz = _rebuild(np.fft.rfft(flat, axis=1), len(padded), window, starts)
    return (0.75 * x + 0.25 * _level(buzz, x)).astype(np.float32)


def ghost(x):
    t = np.arange(len(x) + int(0.35 * RATE)) / RATE
    y = np.concatenate([x, np.zeros(len(t) - len(x), np.float32)])
    y = np.interp(t + 0.001 * np.sin(2 * np.pi * 5.5 * t), t, y)  # a wavering voice
    out = y.copy()
    for delay, gain in ((0.1, 0.18), (0.21, 0.08)):
        n = int(delay * RATE)
        out[n:] += gain * y[:-n]
    return (out * (0.95 + 0.05 * np.sin(2 * np.pi * 4 * t))).astype(np.float32)


def gravel(x):
    t = np.arange(len(x)) / RATE
    rough = 1 - 0.3 * (0.5 + 0.5 * np.sin(2 * np.pi * 34 * t + 2 * np.sin(2 * np.pi * 3 * t)))
    return _level((x * rough).astype(np.float32), x).astype(np.float32)


def bark(x):
    """A drill ground: hard edged."""
    peak = np.max(np.abs(x)) if len(x) else 0
    return x if peak < 1e-4 else (np.tanh(2.6 * x / peak) / np.tanh(2.6) * peak).astype(np.float32)


EFFECTS = {"robot": robot, "ghost": ghost, "gravel": gravel, "bark": bark}


def _shape(n, attack, release):
    t = np.arange(n) / RATE
    return np.clip(t / attack, 0, 1) * np.clip((n / RATE - t) / release, 0, 1)


def _voiced(seconds, pitch, formants, tilt=1.0):
    """A throat: harmonics of a gliding pitch, loudest where the gliding resonances are. `pitch` and each formant
    are lists of values spread over the sound; a formant is (frequencies, width, strength)."""
    n = int(seconds * RATE)
    at = np.linspace(0, 1, n)
    glide = lambda v: np.interp(at, np.linspace(0, 1, len(v)), v)
    f0 = glide(pitch)
    phase = 2 * np.pi * np.cumsum(f0) / RATE
    out = np.zeros(n)
    moving = [(glide(f), width, strength) for f, width, strength in formants]
    for k in range(1, int((RATE / 2) // max(pitch)) + 1):
        gain = sum(strength / (1 + ((k * f0 - f) / width) ** 2) for f, width, strength in moving)
        out += gain * np.sin(k * phase) / k ** (tilt - 1)
    return out


def _tone(seconds, freq, harmonics=(1.0,), attack=0.01, release=0.04):
    n = int(seconds * RATE)
    f = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(freq)), freq)
    phase = 2 * np.pi * np.cumsum(f) / RATE
    return sum(a * np.sin((i + 1) * phase) for i, a in enumerate(harmonics)) * _shape(n, attack, release)


def signature(name):
    """Each character's own noise, kept above 300 Hz so that a tiny loudspeaker can say it."""
    silence = lambda s: np.zeros(int(s * RATE))
    if name == "chirp":  # Raoul: three bright notes going up
        parts = [_tone(0.09, [f, f], (1, 0.35), release=0.06) for f in (660, 880)] + [_tone(0.2, [1320, 1320], (1, 0.3), release=0.16)]
    elif name == "beep":  # Bip
        parts = [_tone(0.09, [1250, 1250], (1, 0, 0.33, 0, 0.2)), silence(0.07), _tone(0.14, [1680, 1680], (1, 0, 0.33, 0, 0.2))]
    elif name == "hoot":  # Hulotte: hoo... hoo-ooo
        parts = [_tone(0.22, [430, 450, 420], (1, 0.3, 0.08), 0.05, 0.1), silence(0.16),
                 _tone(0.6, [430, 465, 440, 380], (1, 0.3, 0.08), 0.07, 0.25)]
    elif name == "meow":  # Grognon: a low, unimpressed "mrrrow" with a growl in the middle, falling at the end
        y = _voiced(0.9, [300, 345, 340, 330, 320, 230], [([430, 720, 850, 700, 450], 180, 1.0),
                                                          ([1000, 1900, 1600, 1100, 750], 250, 0.7), ([2700, 2700], 500, 0.15)])
        t = np.arange(len(y)) / RATE
        middle = np.exp(-(((t - 0.45) / 0.17) ** 2))  # where the "grrr" is
        rattle = np.abs(np.sin(np.pi * 27 * t + 0.6 * np.sin(2 * np.pi * 7 * t))) ** 3  # 27 rolls a second
        rough = np.random.default_rng(11).standard_normal(len(y) + 6)
        rough = np.convolve(rough, np.ones(7) / 7, "valid")
        growl = y * (1 - 0.9 * middle * (1 - rattle)) + 0.35 * np.std(y) * middle * rattle * rough / np.std(rough)
        parts = [growl * _shape(len(y), 0.1, 0.28)]
    elif name == "whistle":  # Sergent Pik: two blasts of 0.3 s, 0.1 s apart, round rather than shrill
        def blast():
            rattle = 0.8 + 0.2 * np.sin(2 * np.pi * 30 * np.arange(int(0.3 * RATE)) / RATE)
            return _tone(0.3, [1650, 1700], (1, 0.06), 0.025, 0.05) * rattle
        parts = [blast(), silence(0.1), blast()]
    else:  # "oooh", Fantine: up and down like a sheet in a draught
        t = np.arange(int(1.25 * RATE)) / RATE
        pitch = np.interp(t, [0, 0.5, 1.25], [380, 640, 340]) * (1 + 0.03 * np.sin(2 * np.pi * 5.5 * t))
        y = _voiced(1.25, pitch, [([360, 420, 340], 160, 1.0), ([800, 950, 750], 200, 0.45)], tilt=1.4)
        parts = [y * _shape(len(y), 0.25, 0.4)]
    out = np.concatenate(parts + [silence(0.12)]).astype(np.float32)
    return out * (0.55 / max(np.max(np.abs(out)), 1e-6))


def _air(seconds, centre, width, seed=3):
    """Breath through a mouth that moves: noise kept around `centre` Hz, give or take `width`, both of which glide."""
    n = int(seconds * RATE)
    noise = np.random.default_rng(seed).standard_normal(n).astype(np.float32)
    padded, window, starts, s = _spectra(noise)
    at = np.linspace(0, 1, len(starts))
    glide = lambda v: np.interp(at, np.linspace(0, 1, len(v)), v)[:, None]
    f = np.arange(s.shape[1]) * RATE / 512
    return _rebuild(s * np.exp(-0.5 * ((f - glide(centre)) / glide(width)) ** 2), len(padded), window, starts)


def mouth(name):
    """Sounds a mouth makes that are not speech."""
    rng = np.random.default_rng(5)
    curve = lambda n, *v: np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(v)), v)
    if name == "sigh":  # a breath let out, sinking
        y = _air(0.9, [1300, 900, 500], [650, 450, 300])
        y *= curve(len(y), 0, 1, 0.75, 0.45, 0.2, 0)
        loud = 0.34
    elif name == "gasp":  # a breath taken in, sharply
        y = _air(0.4, [700, 1500, 2300], [400, 700, 900])
        y *= curve(len(y), 0, 0.15, 0.45, 1, 0)
        loud = 0.34
    elif name == "hiss":  # "ssss"
        y = _air(0.7, [4800, 5200, 4600], [900, 900, 800])
        y *= curve(len(y), 0, 0.9, 1, 1, 0.8, 0)
        loud = 0.25
    elif name == "swish":  # one quick sweep
        y = _air(0.35, [700, 2600, 4800, 1800], [300, 800, 900, 600])
        y *= curve(len(y), 0, 0.3, 1, 0.4, 0)
        loud = 0.4
    elif name == "sough":  # wind in the trees: two slow swells
        y = _air(1.3, [350, 650, 420, 800, 350], [170, 280, 200, 320, 160])
        y *= curve(len(y), 0, 0.6, 0.95, 0.45, 0.7, 1, 0.5, 0)
        loud = 0.36
    elif name == "rustle":  # leaves or paper: many small dry ticks
        y = _air(0.9, [2900, 3500, 2500], [1300, 1500, 1100])
        ticks = np.zeros(len(y))
        for start in rng.integers(0, len(y) - 400, 55):
            ticks[start:start + 400] += rng.uniform(0.25, 1) * np.exp(-np.arange(400) / 70)
        y *= ticks * curve(len(y), 0.3, 1, 0.6, 0.9, 0)
        loud = 0.4
    elif name == "pop":  # a finger in the cheek
        t = np.arange(int(0.11 * RATE)) / RATE
        y = np.sin(2 * np.pi * np.cumsum(350 + 900 * np.clip(t / 0.06, 0, 1)) / RATE) * np.clip(t / 0.004, 0, 1) * np.exp(-t / 0.03)
        loud = 0.5
    elif name in ("click", "tsk"):  # the tongue: one hard cluck, or two thin "ts ts"
        one = _air(0.09, [1700, 1400] if name == "click" else [4300, 3800], [250, 200] if name == "click" else [900, 800])
        one *= np.exp(-np.arange(len(one)) / (90 if name == "click" else 260))
        y = one if name == "click" else np.concatenate([one, np.zeros(int(0.12 * RATE)), one])
        loud = 0.5 if name == "click" else 0.32
    elif name in ("mhm", "hmm"):  # closed mouth: "mm-HM" going up, or a long "hmmm" that wonders
        said = lambda seconds, pitch: _voiced(seconds, pitch, [([480, 480], 160, 1.0), ([1100, 1100], 300, 0.25)], tilt=1.5)
        if name == "mhm":
            low, high = said(0.16, [330, 320]), said(0.28, [410, 470])
            y = np.concatenate([low * _shape(len(low), 0.03, 0.06), np.zeros(int(0.06 * RATE)), high * _shape(len(high), 0.03, 0.12)])
        else:
            y = said(0.85, [260, 255, 250, 285, 320]) * _shape(int(0.85 * RATE), 0.1, 0.25)
        loud = 0.4
    elif name == "hmph":  # a short snort through the nose, mouth shut
        hum = _voiced(0.14, [300, 220], [([350, 300], 150, 1.0), ([1200, 1000], 350, 0.2)], tilt=1.5)
        hum *= _shape(len(hum), 0.01, 0.07)
        puff = _air(0.28, [1400, 700], [600, 350])
        puff *= curve(len(puff), 0, 1, 0.35, 0.1, 0)
        y = np.concatenate([hum / max(np.abs(hum).max(), 1e-6), 0.8 * puff / max(np.abs(puff).max(), 1e-6)])
        loud = 0.42
    elif name == "yawn":  # wide open, up and then all the way down
        y = _voiced(1.3, [250, 330, 310, 250, 190], [([400, 750, 800, 650, 400], 200, 1.0),
                                                     ([1500, 1150, 1100, 1000, 900], 300, 0.5)], tilt=1.3)
        y = y / max(np.abs(y).max(), 1e-6) * curve(len(y), 0, 0.6, 1, 0.8, 0.45, 0)
        air = _air(1.3, [900, 1100, 700], [500, 600, 400])
        y += 0.3 * air / max(np.abs(air).max(), 1e-6) * curve(len(y), 0, 0.7, 0.6, 0.4, 0.8, 0)
        loud = 0.4
    elif name == "ahem":  # a throat cleared: "a-HEM"
        def rasp(seconds, formant):
            v = _voiced(seconds, [210, 190], [([formant, formant], 180, 1.0), ([1300, 1200], 300, 0.4)])
            air = _air(seconds, [formant, formant], [400, 400])
            t = np.arange(len(v)) / RATE
            v = v / max(np.abs(v).max(), 1e-6) * (0.55 + 0.45 * np.abs(np.sin(np.pi * 45 * t)))
            return (v + 0.5 * air / max(np.abs(air).max(), 1e-6)) * _shape(len(v), 0.012, 0.06)
        y = np.concatenate([rasp(0.13, 650), np.zeros(int(0.07 * RATE)), 1.3 * rasp(0.3, 420)])
        loud = 0.45
    elif name == "pff":  # lips letting air go, flapping a little
        y = _air(0.5, [1600, 1000, 700], [900, 600, 450])
        y *= curve(len(y), 1, 0.8, 0.5, 0.25, 0) * (0.6 + 0.4 * np.abs(np.sin(np.pi * 24 * np.arange(len(y)) / RATE)))
        y *= np.clip(np.arange(len(y)) / 100, 0, 1)
        loud = 0.4
    elif name == "sniff":  # two quick breaths up the nose
        one = _air(0.17, [1800, 2900], [600, 900])
        one *= curve(len(one), 0, 0.5, 1, 0)
        y = np.concatenate([one, np.zeros(int(0.09 * RATE)), 1.2 * one])
        loud = 0.32
    else:  # susurrus: a soft, uneven murmur of air, several at once
        y = sum(_air(1.2, c, [220, 300, 220], seed) * curve(int(1.2 * RATE), *rng.uniform(0.05, 1, 14))
                for seed, c in enumerate(([700, 950, 650], [1500, 1200, 1700], [2900, 3300, 2600]), 20))
        y *= curve(len(y), 0, 1, 1, 1, 1, 0)
        loud = 0.3
    return (y * (loud / max(np.max(np.abs(y)), 1e-6))).astype(np.float32)


def moment(name):
    """The sounds that are not words."""
    if name in SIGNATURES:
        return signature(name).astype(np.float32)
    if name == "pause":
        return np.zeros(int(0.45 * RATE), np.float32)
    sound = mouth(name)
    return np.concatenate([sound, np.zeros(int(0.15 * RATE), np.float32)])
