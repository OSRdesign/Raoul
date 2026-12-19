"""How something is said: marks in the text (whisper, shout, a sigh...) and the sound of each character.

A mark such as [whisper] lasts until [/whisper] or the end of what is being said; [sigh], [gasp] and [pause] are
moments of their own. Marks are never shown on the screen. Audio here is float32 mono at RATE.
"""
import re

import numpy as np

RATE = 16000
# mark: (pitch, slowness, loudness) on top of the character's own
STYLES = {"": (1.0, 1.0, 1.0), "whisper": (1.0, 1.22, 0.85), "shout": (1.08, 0.92, 1.8), "excited": (1.07, 0.93, 1.15),
          "soft": (0.96, 1.15, 0.7), "slow": (1.0, 1.35, 1.0), "fast": (1.0, 0.75, 1.0)}
MOMENTS = ("sigh", "gasp", "pause")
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
    env *= np.clip(np.arange(env.shape[1]) / 16, 0.1, 1) * (1 + np.arange(env.shape[1]) / 128)  # no chest, more air
    phase = np.random.default_rng(seed).uniform(0, 2 * np.pi, env.shape)
    breath = _level(_rebuild(env * np.exp(1j * phase), len(padded), window, starts), x)
    return (0.85 * breath + 0.15 * x).astype(np.float32)  # a trace of the voice keeps the words clear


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


def moment(name):
    """The sounds that are not words."""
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
