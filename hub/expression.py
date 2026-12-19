"""How something is said: marks in the text (whisper, shout, a sigh...), the sound of each character and their signature noises.

A mark such as [whisper] lasts until [/whisper] or the end of what is being said; [sigh], [gasp] and [pause] are
moments of their own. Marks are never shown on the screen. Audio here is float32 mono at RATE.
"""
import re

import numpy as np

RATE = 16000
# mark: (pitch, slowness, loudness) on top of the character's own
STYLES = {"": (1.0, 1.0, 1.0), "whisper": (1.0, 1.22, 1.7), "shout": (1.08, 0.92, 1.8), "excited": (1.07, 0.93, 1.15),
          "soft": (0.96, 1.15, 0.7), "slow": (1.0, 1.35, 1.0), "fast": (1.0, 0.75, 1.0)}
SIGNATURES = ("chirp", "beep", "hoot", "meow", "whistle", "oooh")
MOMENTS = ("sigh", "gasp", "pause") + SIGNATURES
MARK = re.compile(r"\[\s*(/?)\s*(" + "|".join([s for s in STYLES if s] + list(MOMENTS)) + r")\s*\]", re.I)


def strip(text):
    return re.sub(r"\s{2,}", " ", MARK.sub(" ", str(text))).strip()


def plan(text, exclaim=""):
    """[("say", words, style) | ("sigh"/"gasp"/"pause", "", "")] in order. `exclaim` is the style a sentence ending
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
        else:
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


def whisper(x, seed=1):
    """The shape of the voice with breath instead of the buzz of the vocal cords."""
    if len(x) < 512:
        return x
    padded, window, starts, s = _spectra(x)
    mag = np.abs(s)
    kernel = np.ones(9) / 9  # the envelope without the harmonics
    env = np.apply_along_axis(lambda m: np.convolve(m, kernel, "same"), 1, mag)
    f = np.arange(env.shape[1]) * RATE / 512  # no chest, a little air, and no hiss at the top
    env *= np.clip(f / 500, 0.1, 1) * (1 + 0.4 * np.clip((f - 1000) / 2000, 0, 1)) / (1 + (f / 5000) ** 6)
    noise = np.random.default_rng(seed).standard_normal(len(padded)).astype(np.float32)
    air = np.fft.rfft(np.stack([noise[i:i + 512] * window for i in starts]), axis=1)  # one breath, not one per frame
    breath = _level(_rebuild(env * air / np.sqrt(np.sum(window ** 2)), len(padded), window, starts), x)
    return (0.85 * breath + 0.15 * x).astype(np.float32)  # a trace of the voice keeps the words clear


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


def breathy(x):
    return (0.8 * x + 0.35 * whisper(x, 7)).astype(np.float32)


EFFECTS = {"robot": robot, "ghost": ghost, "gravel": gravel, "bark": bark, "breathy": breathy}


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


def moment(name):
    """The sounds that are not words."""
    if name in SIGNATURES:
        return signature(name).astype(np.float32)
    rng = np.random.default_rng(3)
    if name == "pause":
        return np.zeros(int(0.45 * RATE), np.float32)
    n = int((0.75 if name == "sigh" else 0.4) * RATE)
    noise = np.convolve(rng.standard_normal(n + 8), np.ones(9) / 9, "valid")[:n]
    t = np.linspace(0, 1, n)
    shape = np.sin(np.pi * t ** 0.5) * (1 - t) if name == "sigh" else t ** 2 * np.clip((1 - t) * 8, 0, 1)
    breath = (noise * shape).astype(np.float32)
    breath *= (0.16 if name == "sigh" else 0.2) / max(np.max(np.abs(breath)), 1e-6)
    return np.concatenate([breath, np.zeros(int(0.15 * RATE), np.float32)])
